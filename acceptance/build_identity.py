"""CKSPEC-OUT-006: compare generated CLI output with independent build inputs."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import tomllib

import pytest

from .consumer import golang, python_cli, rust
from .consumer.project import git, run
from .lifecycle import prepare

ADAPTERS = {"go": golang, "python": python_cli, "rust": rust}


class Mismatch(AssertionError):
    """An observed output violation, distinct from setup or build failure."""


def expect(field, actual, expected):
    if type(actual) is not type(expected) or actual != expected:
        raise Mismatch(f"{field}: expected {expected!r}, got {actual!r}")


def verify(language, data, text, version, commit, date, dirty):
    if not isinstance(data, dict):
        raise Mismatch("Missing version data")
    expect("version", data.get("version"), version)
    reported = data.get("commit")
    if language == "rust" and commit != "unknown":
        if not isinstance(reported, str) or not re.fullmatch("[0-9a-f]{7,40}", reported) or not commit.startswith(reported):
            raise Mismatch(f"{reported!r} does not identify {commit}")
    else:
        expect("commit", reported, commit)
    if language == "go":
        start, end = date
        stamp = data.get("date")
        try:
            built = datetime.strptime(stamp, "%Y-%m-%d_%H:%M:%S").replace(tzinfo=timezone.utc)
        except (ValueError, TypeError) as error:
            raise Mismatch(f"Invalid UTC build date: {stamp!r}") from error
        if not start <= built <= end:
            raise Mismatch(f"{built} outside build interval {start}..{end}")
        state = "unknown" if dirty is None else "dirty" if dirty else "clean"
        expect("tree", data.get("tree"), state)
        line = f"demo version {version}, commit {commit}, built at {stamp}, tree {state}"
    else:
        expect("date", data.get("date"), date)
        state = "unknown" if dirty is None else dirty
        if language == "python":
            state = str(state).lower()
            line = f"{version}\ncommit: {commit}\ndate: {date}\ndirty: {state}"
        else:
            marker = " (tree unknown)" if dirty is None else " (dirty)" if dirty else ""
            line = f"{version}, commit {reported}, built {date}{marker}"
        expect("dirty", data.get("dirty"), state)
    expect("text version", text, line)


def observe(project, language, version, commit, date, dirty):
    if language == "go":
        start = datetime.now(timezone.utc).replace(microsecond=0)
        run(project, "task", "build")
        date = start, datetime.now(timezone.utc)
        program = [project / ("demo.exe" if golang.WINDOWS else "demo")]
    else:
        program = ADAPTERS[language].build(project)

    def invoke(*args):
        result = run(project, *program, *args, check=False)
        expect("exit", result.returncode, 0)
        return result.stdout.strip()

    command = "--version" if language == "go" else "version"
    try:
        envelope = json.loads(invoke("--output", "json", command))
    except ValueError as error:
        raise Mismatch("Invalid version JSON") from error
    if not isinstance(envelope, dict):
        raise Mismatch("Missing version envelope")
    expect("command", envelope.get("command"), "version")
    expect("status", envelope.get("status"), "success")
    text = invoke("--output", "text", command)
    verify(language, envelope.get("data"), text, version, commit, date, dirty)
    if language == "rust":
        expect("--version", invoke("--version"), "demo " + text)
    print(language, text, flush=True)


def exercise(work, language):
    project, _ = prepare(work, "py" if language == "python" else language,
                         ADAPTERS[language], "next", project_tests=False)
    if language == "go":
        version = "v2.3.4"
        git(project, "tag", version)
    elif language == "python":
        version = (project / "VERSION").read_text().strip()
    else:
        version = tomllib.loads((project / "Cargo.toml").read_text())["workspace"]["package"]["version"]
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", version):
        raise ValueError(f"Expected a stable version fixture, got {version!r}")
    commit = git(project, "rev-parse", "HEAD")
    date = git(project, "show", "-s", "--format=%cI", "HEAD")[:10]
    path = project / "README.md"
    git(project, "ls-files", "--error-unmatch", path.name)
    original = path.read_bytes()
    assert not git(project, "status", "--porcelain", "--untracked-files=no")
    observe(project, language, version, commit, date, False)
    (project / "untracked-note").write_text("Not a tracked change")
    observe(project, language, version, commit, date, False)
    # Do not refresh the Git index between these builds. A cached binary can
    # retain a stale state when only tracked working files change.
    path.write_bytes(original + b"\nModified tracked source\n")
    observe(project, language, version + ("-dirty" if language == "go" else ""), commit, date, True)
    path.write_bytes(original)
    observe(project, language, version, commit, date, False)
    # Only the disposable project loses its repository. Keep package metadata.
    (project / ".git").rename(work / "saved-git")
    if run(project, "git", "rev-parse", "--show-toplevel", check=False).returncode == 0:
        raise ValueError("An enclosing repository would supply unrelated provenance")
    observe(project, language, "unknown" if language == "go" else version, "unknown", "unknown", None)
    if language == "python":
        (project / "VERSION").unlink()
        observe(project, language, "unknown", "unknown", "unknown", None)


@pytest.mark.parametrize("language", ADAPTERS)
def test_build_identity(tmp_path, language):
    exercise(tmp_path, language)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        try:
            exercise(Path(tmp), sys.argv[1])
        except Mismatch:
            if "GITHUB_OUTPUT" in os.environ:
                with open(os.environ["GITHUB_OUTPUT"], "a") as out:
                    print("violation=true", file=out)
            raise
