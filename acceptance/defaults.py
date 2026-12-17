"""UPD-004 on a project-owned default before and after a framework update."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest

from .consumer.project import check_result, commit, environment, install_candidate
from .lifecycle import initialize
from .machine import ADAPTERS, ENV_KEYS, check_json, check_text, preference, settings

COMMAND = "customer list"
UNKNOWN = "upd004_unknown"


class Violation(AssertionError):
    """A completed observation contradicts the project defaults requirement."""


def observe(result, expected):
    if expected == "reject" and result.returncode > 0:
        body = check_json(result, COMMAND, None)
        error = body["error"]
        message = error["message"] if isinstance(error, dict) else error
        if UNKNOWN not in message or "unknown" not in message.replace(UNKNOWN, "").lower():
            raise AssertionError(f"Unrelated configuration failure: {message}")
        return
    if result.returncode:
        raise AssertionError(f"Unexpected exit {result.returncode}: {result.stderr[:300]}")
    if result.stdout.lstrip().startswith("{"):
        body = check_json(result, COMMAND)
        if body["data"].get("customers") != ["123"]:
            raise AssertionError("Unexpected customer list")
        actual = "json"
    else:
        check_text(result, COMMAND, 0)
        actual = "text"
    if expected == "reject":
        raise Violation("Accepted an unknown project option")
    if actual != expected:
        raise Violation(f"Expected {expected}, observed {actual}")


def exercise(language, work):
    adapter = ADAPTERS[language]
    project, upstream = initialize(work, "py" if language == "python" else language, adapter, "next")
    adapter.customize(project)
    (project / "customers.txt").write_text("123\n")
    commit(project, "Set project JSON default and add a customer")
    framework = project / adapter.framework
    owner = project / "internal/projectdefaults" if language == "go" else project
    path = owner / "ckeletin-project.toml"
    if not path.resolve().is_relative_to(project.resolve()) or path.resolve().is_relative_to(framework.resolve()):
        raise Violation("Expected the project to own its defaults outside the framework")
    original = path.read_bytes()
    setting = b'json = true' if language == "rust" else b'"app.output_format" = "json"'
    if original.count(setting) != 1:
        raise AssertionError("Expected one JSON project default")

    def probe(program, phase, expected, file=None, env=None, flag=None):
        args = list(program)
        variables = environment(project)
        if file:
            options = work / "options.toml"
            options.write_text(settings(language, file))
            args.extend(["--config", str(options)])
        if env:
            variables[ENV_KEYS[language]] = preference(language, env)
        if flag:
            args.extend(["--output", flag])
        print("UPD-004", language, phase, file, env, flag, "expect", expected, flush=True)
        result = subprocess.run([*args, *COMMAND.split()], cwd=project, env=variables,
                                capture_output=True, text=True, timeout=60)
        observe(result, expected)

    def verify(phase):
        program = adapter.build(project)
        probe(program, phase, "json")
        probe(program, phase, "text", file="text")
        probe(program, phase, "text", env="text")
        probe(program, phase, "text", flag="text")
        for file, env in [("text", "json"), ("json", "text")]:
            probe(program, phase, env, file=file, env=env)
            probe(program, phase, file, file=file, env=env, flag=file)

    verify("before")
    marker = framework / "lifecycle.txt"
    if marker.exists():
        raise AssertionError("Update marker already present")
    install_candidate(upstream, adapter, "0.9.1")
    check_result(adapter.update(project, upstream, "apply"), True)
    if marker.read_text() != "0.9.1\n" or (framework / "VERSION").read_text().strip() != "0.9.1":
        raise AssertionError("Framework update was not installed")
    if not path.is_file() or path.read_bytes() != original:
        raise Violation("Update changed the project defaults file")
    verify("after")
    try:
        path.write_bytes(original.replace(setting, b""))
        probe(adapter.build(project), "framework", "text")
        path.write_bytes(original.replace(setting, setting + f"\n{UNKNOWN} = true".encode()))
        probe(adapter.build(project), "unknown", "reject", flag="json")
    finally:
        path.write_bytes(original)


def record(status):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"upd004={status}", file=out)


def check(language, work):
    try:
        exercise(language, work)
    except Violation:
        record("failed")
        raise
    record("verified")
    print("UPD-004", language, "verified")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_project_defaults(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
