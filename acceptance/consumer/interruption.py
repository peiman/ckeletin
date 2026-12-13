"""Interrupt only a disposable update at a known replacement boundary."""

import os
import signal
import subprocess
import time

from . import golang, python_cli
from .project import assert_preserved, environment, git, snapshot

# Pause the child after the new tree is installed and before publishing the pin.
PYTHON_BARRIER = """
import os, runpy, sys, time
def pause(event, args):
    if event == 'os.rename' and str(args[1]).endswith('/.ckeletin-imported'):
        with open(os.environ['UPDATE_BARRIER'], 'w') as stream:
            stream.write('replacing import record')
        time.sleep(120)
sys.addaudithook(pause)
runpy.run_module('app', run_name='__main__')
"""

# A temporary Git hook runs after the update has written its index, before
# the framework validation and commit. Preparing the repository never uses it.
INDEX_BARRIER = """#!/bin/sh
if [ "$(cat .ckeletin/lifecycle.txt 2>/dev/null)" = 0.9.2 ]; then
    echo installed > "$UPDATE_BARRIER"
    sleep 120
fi
"""


def interrupt_and_recover(project, upstream, adapter):
    before = snapshot(project)
    managed = adapter.managed
    owned = snapshot(project, managed)
    ready = project.parent / "update-paused"
    hook = project / ".git/hooks/post-index-change"
    assert not hook.exists() and not ready.exists()
    if adapter is python_cli:
        command = [
            python_cli.build(project)[0],
            "-c",
            PYTHON_BARRIER,
            "--output",
            "json",
            "update",
            "--upstream",
            upstream,
            "--ref",
            "main",
        ]
    else:
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(INDEX_BARRIER)
        hook.chmod(0o755)
        command = (
            ["task", "--silent", "ckeletin:update", "version=main"]
            if adapter is golang
            else ["just", "ckeletin-update", "main"]
        )

    env = environment(project)
    env["UPDATE_BARRIER"] = str(ready)
    try:
        # A separate session confines termination to this test's child processes.
        with subprocess.Popen(
            command,
            cwd=project,
            env=env,
            start_new_session=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as proc:
            try:
                deadline = time.monotonic() + 180
                while not ready.exists():
                    assert time.monotonic() < deadline, "update never reached replacement"
                    try:
                        output, _ = proc.communicate(timeout=0.1)
                    except subprocess.TimeoutExpired:
                        continue
                    raise AssertionError(f"update exited before interruption: {output[-1800:]}")
                assert (project / adapter.framework / "lifecycle.txt").read_text() == "0.9.2\n"
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate(timeout=15)
            assert proc.returncode == -signal.SIGKILL
    finally:
        if adapter is not python_cli:
            hook.unlink()
        ready.unlink(missing_ok=True)

    if adapter is python_cli:
        # The old framework still lives alongside the interrupted rename.
        (staging,) = project.glob(".ckeletin-update-*")
        assert_preserved(project, owned, (*managed, staging.name))
        (project / adapter.framework).rename(staging / "interrupted")
        (staging / "previous").rename(project / adapter.framework)
        staging.rename(project.parent / "abandoned-update")
    else:
        assert_preserved(project, owned, managed)
        # Only the framework has been touched at this checkpoint.
        git(project, "restore", "--source=HEAD", "--staged", "--worktree", "--", adapter.framework)
    assert_preserved(project, before)
