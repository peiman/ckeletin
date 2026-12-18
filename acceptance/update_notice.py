"""UPD-001. Observe ordinary quality gates against a private, instrumented Git remote."""

import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

import pytest

from .consumer import python_cli
from .consumer.project import commit, environment, git, replace, seed, unpack
from .coverage_boundary import go_project, rust_project
from .lifecycle import initialize


class Violation(AssertionError):
    """The notice contradicted the version comparison or contacted a disabled remote."""


COMMANDS = {"go": "task ckeletin:update", "rust": "just ckeletin-update",
            "python": "python -m app update --upstream PATH"}
HEADINGS = {"go": "Framework update available:", "rust": "Update available:", "python": " is available (you have "}


def observe(language, result, current, latest, expected, contacted, allowed):
    if contacted and not allowed:
        raise Violation("A suppressed notice contacted the remote")
    if result.returncode:
        raise AssertionError(f"Quality gate failed: {result.stdout[-900:]} {result.stderr[-900:]}")
    if allowed and not contacted:
        raise AssertionError("Could not confirm contact with the test remote")
    text = result.stdout + "\n" + result.stderr
    lines = [line for line in text.splitlines() if HEADINGS[language] in line]
    command = re.search(r"Run: " + re.escape(COMMANDS[language]) + r"(?=\s|$)", text)
    if not expected:
        if lines or command:
            raise Violation(f"Unexpected update notice for {current} and {latest}")
        return
    if len(lines) != 1 or not command:
        raise Violation(f"Expected one update notice and the apply command: {lines}")
    if language == "python":
        correct = lines[0].startswith(f"framework {latest} is available (you have {current}).")
    else:
        suffix = "." if language == "go" else ""
        correct = lines[0].endswith(f"{HEADINGS[language]} v{current} → v{latest}{suffix}")
    if not correct:
        raise Violation(f"Incorrect version comparison: {lines[0]}")


def prepare(language, work):
    if language == "python":
        project, upstream = initialize(work, "py", python_cli, "next")
        return project, upstream, [*python_cli.build(project), "check"], "framework", "origin"
    source = unpack(work, language, "next")
    project = work / "demo"
    # Keep the actual quality gates and use the small passing TEST-002 packages.
    builder, tool = {"go": (go_project, "task"), "rust": (rust_project, "just")}[language]
    builder(source, project)(850)
    if language == "go":
        # The real Go gate checks that every installed framework has a changelog entry.
        changelog = project / ".ckeletin/CHANGELOG.md"
        with changelog.open("a") as out:
            out.write("\n## [1.9.9]\n\n- Release fixture.\n\n## [1.9.9-rc.1]\n\n- Prerelease fixture.\n")
    else:
        replace(project / "Cargo.toml", "peiman/ckeletin-rust", "peiman/demo")
    commit(project, "Passing derived project")
    upstream = work / "upstream"
    (upstream / ".ckeletin").mkdir(parents=True)
    (upstream / ".ckeletin/VERSION").write_text("1.0.0\n")
    seed(upstream)
    return project, upstream, [tool, "check"], ".ckeletin", "ckeletin-upstream"


def exercise(language, work):
    project, upstream, command, folder, remote = prepare(language, work)
    git(project, "remote", "add", remote, upstream.as_uri())
    # Log actual attempts on the server side. A quiet message alone does not
    # prove that CI and opt-out avoided the network.
    marker = work / "contact"
    offline = work / "offline"
    server = work / "serve"
    server.write_text(
        "#!/bin/sh\n"
        f"touch {shlex.quote(str(marker))}\n"
        f"test ! -f {shlex.quote(str(offline))} || exit 1\n"
        'exec git-upload-pack "$@"\n'
    )
    server.chmod(0o755)
    git(project, "config", f"remote.{remote}.uploadpack", shlex.quote(str(server)))
    env = environment(project, redirect_log=False)
    for key in ("CI", "GITHUB_ACTIONS", "CKELETIN_NO_UPDATE_NOTICE"):
        env.pop(key, None)
    env["CKELETIN_UPDATE_CHECK_TTL"] = "0"
    local_version = project / folder / "VERSION"
    remote_version = upstream / folder / "VERSION"

    def gate(label, latest, expected=False, *, current="1.9.9", contact=True, **extra):
        if local_version.read_text().strip() != current:
            local_version.write_text(current + "\n")
            git(project, "add", str(local_version.relative_to(project)))
            git(project, "commit", "-qm", "Install " + current)
        if remote_version.read_text().strip() != latest:
            remote_version.write_text(latest + "\n")
            commit(upstream, "Advertise " + latest)
        marker.unlink(missing_ok=True)
        result = subprocess.run(command, cwd=project, env={**env, **extra}, capture_output=True,
                                text=True, timeout=900)
        observe(language, result, current, latest, expected, marker.exists(), contact)
        print("UPD-001", language, label, current, latest, "shown", expected, "contact", contact, flush=True)

    newer = "1.10.0+build.5"
    gate("newer", newer, True)
    gate("equal", "1.9.9")
    gate("local ahead", "1.9.8")
    gate("metadata", "1.9.9+other")
    gate("prerelease", "1.9.9-rc.2")
    gate("two prereleases", "1.9.9-rc.2", current="1.9.9-rc.1")
    gate("release", "1.9.9", True, current="1.9.9-rc.1")
    gate("CI", newer, contact=False, CI="true")
    gate("numeric CI", newer, contact=False, CI="1")
    flag = "CKELETIN_NO_UPDATE_NOTICE" if language == "python" else "CKELETIN_SKIP_UPDATE_CHECK"
    gate("opt-out", newer, contact=False, **{flag: "1"})
    offline.touch()
    gate("offline", newer)
    git(project, "remote", "remove", remote)
    gate("no remote", newer, contact=False)


def record(status):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"upd001={status}", file=out)


def check(language, work):
    try:
        exercise(language, work)
    except Violation:
        record("failed")
        raise
    record("verified")
    print("UPD-001", language, "verified")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_update_notice(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
