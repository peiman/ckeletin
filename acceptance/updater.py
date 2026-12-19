"""UPD-002 on disposable projects with different explicit and default targets."""

import json
import os
from pathlib import Path
import sys
import tempfile

import pytest

from .consumer import python_cli
from .consumer.project import (
    assert_preserved, check_result, commit, git, install_candidate, snapshot, update_result,
)
from .lifecycle import initialize
from .machine import ADAPTERS


class Violation(AssertionError):
    """The updater demonstrably changed protected state or misreported an update."""


def preserve(project, before, exclude=(), same_head=True):
    try:
        assert_preserved(project, before, exclude, same_head)
    except AssertionError as error:
        raise Violation(str(error)) from error


def report(result, adapter, before, after, discarded):
    if adapter is python_cli:
        data = json.loads(result.stdout)["data"]
        if data["kept"] is not True or data["stopped"] is not False:
            raise AssertionError("Expected Python to keep the update")
        versions = data["before"], data["after"]
    else:
        data = update_result(result)
        versions = data["from"], data["to"]
    if versions != (before, after) or data["discarded"] is not discarded:
        raise Violation(f"Expected {before} -> {after}, discarded={discarded}. Got {data}")


def challenge_consumer(language, project, upstream):
    """Only the current working tree contains this defect. HEAD and the index are clean."""
    path, edit = {
        "go": ("main.go", "\nvar _ = consumerPreviewProbe\n"),
        "rust": ("crates/cli/src/main.rs", '\ncompile_error!("consumerPreviewProbe");\n'),
        "python": ("app/__main__.py", 'import sys\nif "catalog" in sys.argv:\n    raise SystemExit("consumerPreviewProbe")\n'),
    }[language]
    entry = project / path
    original = entry.read_bytes()
    try:
        # The Python entry also launches the updater. Fail only the preview invocation.
        change = edit.encode()
        entry.write_bytes(change + original if language == "python" else original + change)
        before = snapshot(project)
        result = ADAPTERS[language].update(project, upstream, "preview", ref=None)
        preserve(project, before)
        check_result(result, False)
        if result.returncode < 0 or "consumerPreviewProbe" not in result.stdout + result.stderr:
            raise AssertionError("Compatibility failure did not identify the consumer edit")
        print("UPD-002", language, "working consumer edit detected and preserved", flush=True)
    finally:
        entry.write_bytes(original)


def exercise(language, work):
    adapter = ADAPTERS[language]
    project, upstream = initialize(work, "py" if language == "python" else language, adapter, "next")
    tree = project / adapter.framework
    version = tree / "VERSION"
    local = tree / "local-note.txt"
    tag = "v8.7.6"
    # Keep main at the installed revision. Neither pin names a framework version.
    git(upstream, "switch", "-c", "stable")
    install_candidate(upstream, adapter, "0.9.1")
    git(upstream, "tag", tag)
    (upstream / adapter.framework / "stable-only.txt").write_text("stable\n")
    install_candidate(upstream, adapter, "0.9.2")

    def observe(mode, *, ref=None, discard=False, reason=None):
        before = snapshot(project)
        result = adapter.update(project, upstream, mode, ref=ref, discard=discard)
        preserve(project, before)
        if result.returncode < 0:
            raise AssertionError("Update interrupted")
        if reason and not result.returncode:
            raise Violation(f"{mode} accepted {reason}")
        check_result(result, not reason)
        if reason:
            if adapter is python_cli:
                error = json.loads(result.stdout)["error"]
                if error["code"] != "update_stopped" or reason not in error["message"]:
                    raise AssertionError(error)
            else:
                status = update_result(result)
                expected = "uncommitted" if reason == "uncommitted" else "local_difference"
                if status["status"] != "stopped" or status["reason"] != expected:
                    raise AssertionError(status)
                if status["discarded"] is not False or status["committed"] is not False:
                    raise Violation("Stopped update reported a discard or commit")
        if local.name not in result.stdout + result.stderr:
            raise Violation(f"{mode} did not identify the local difference")
        print("UPD-002", language, mode, local.read_text().strip(), "discard", discard, flush=True)

    def apply(target, ref=None, discard=False):
        before = version.read_text().strip()
        protected = snapshot(project, adapter.managed)
        result = adapter.update(project, upstream, "apply", ref=ref, discard=discard)
        check_result(result, True)
        preserve(project, protected, adapter.managed, same_head=adapter is python_cli)
        if version.read_text().strip() != target or local.exists():
            raise Violation(f"Expected a complete replacement with {target}")
        report(result, adapter, before, target, discard)
        if (tree / "lifecycle.txt").read_text().strip() != target:
            raise Violation("Installed framework contents disagree with VERSION")
        if adapter is python_cli:
            commit(project, "Accept the fixture update")
        print("UPD-002", language, ref or "default", before, target, "discard", discard, flush=True)

    local.write_text("uncommitted\n")
    observe("dry", reason="uncommitted" if adapter is python_cli else None)
    observe("apply", reason="uncommitted")
    observe("apply", reason="uncommitted", discard=True)
    local.write_text("committed\n")
    commit(project, "Record a local framework change")
    observe("dry")
    observe("apply", reason="committed local")
    # Python checks an isolated copy. The other two refuse before replacement.
    observe("preview", reason=None if adapter is python_cli else "committed local")
    apply("0.9.1", ref=tag, discard=True)
    stable = tree / "stable-only.txt"
    if stable.exists():
        raise Violation("Explicit ref imported files from the default branch")
    clean = snapshot(project)
    dry = adapter.update(project, upstream, "dry", ref=None)
    preserve(project, clean)
    check_result(dry, True)
    if adapter is python_cli:
        if json.loads(dry.stdout)["data"]["after"] != "0.9.2":
            raise Violation("Dry run selected the wrong version")
    elif stable.name not in dry.stdout:
        raise Violation("Dry run did not show the default branch addition")
    challenge_consumer(language, project, upstream)
    apply("0.9.2")
    if stable.read_text() != "stable\n":
        raise Violation("Missing default branch contents")

    # A successful no-op cannot prove compatibility testing. Demand the
    # diagnostic from this candidate and the exact pre-check state afterwards.
    install_candidate(upstream, adapter, "0.9.3", broken=True)
    before = snapshot(project)
    preview = adapter.update(project, upstream, "preview", ref=None)
    preserve(project, before)
    check_result(preview, False)
    signature = {"go": "missingDemoSymbol", "rust": "deliberately broken lifecycle fixture",
                 "python": "lifecycle.py"}[language]
    if preview.returncode < 0 or signature not in preview.stdout + preview.stderr:
        raise AssertionError("Compatibility failure did not identify the planted defect")
    print("UPD-002", language, "broken default candidate detected and discarded", flush=True)


def record(status):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"upd002={status}", file=out)


def check(language, work):
    try:
        exercise(language, work)
    except Violation:
        record("failed")
        raise
    record("verified")
    print("UPD-002", language, "verified")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_update_contract(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
