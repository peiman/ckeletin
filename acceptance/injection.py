"""TEST-003. Exercise one real injection point and challenge each local policy."""
import json
import os
import re
from pathlib import Path
import sys
import tempfile

import pytest

from .consumer.project import replace, run, unpack

PROBES = Path(__file__).with_name("writers")
BYPASS = {
    "go": (".ckeletin/pkg/render/json.go", "out.Write(encoded)", "io.Discard.Write(encoded)"),
    "rust": (".ckeletin/crate/src/output.rs", "self.write_json(out, &envelope.status",
             "self.write_json(&mut io::sink(), &envelope.status"),
    "python": ("framework/output.py", "out = sys.stdout if out is None else out",
               'out = __import__("io").StringIO()'),
}


class LocalPolicyFinding(AssertionError):
    """The pinned source triggered a native gate. Its justification needs review."""


def probe(project, language):
    if language == "go":
        run(project, "go", "build", "-o", "probe", "probe.go")
        return run(project, "./probe", check=False)
    if language == "rust":
        run(project, "cargo", "build", "--locked", "-p", "commands", "--example", "probe")
        return run(project, "./target/debug/examples/probe", check=False)
    return run(project, sys.executable, "-B", "probe.py", check=False)


def writers(project, language):
    relative, before, after = BYPASS[language]
    path = project / relative
    original = path.read_bytes()
    target = project / {"go": "probe.go", "rust": "crates/commands/examples/probe.rs",
                        "python": "probe.py"}[language]
    target.parent.mkdir(exist_ok=True)
    with target.open("xb") as out:
        out.write((PROBES / target.name).read_bytes())

    def verify():
        result = probe(project, language)
        expected = [{"command": "probe", "status": "success", "data": data, "error": None}
                    for data in ("first", "second")]
        if result.returncode or result.stderr or json.loads(result.stdout) != expected:
            raise ValueError(f"Writer injection failed: {result}")

    verify()
    try:
        replace(path, before, after)
        result = probe(project, language)
        if (result.returncode, result.stdout, result.stderr) != (42, "", "TEST-003 writer bypassed\n"):
            raise ValueError(f"Missing writer bypass diagnostic: {result}")
    finally:
        path.write_bytes(original)
    verify()
    print("TEST-003", language, "writer failure, recovery, bypass and restoration confirmed")


def native_result(result, name, diagnostic=None):
    """Require the named test result and, on rejection, the planted violation."""
    log = result.stdout + result.stderr
    if name.startswith("Test"):
        signal = r"_test\.go:\d+:\d+: TEST-003 mock import \S+"
        passed, failed = f"--- PASS: {name} ", f"--- FAIL: {name} "
    else:
        signal = r'TEST-003 mock packages: \["[^"]+"(?:, "[^"]+")*\]'
        passed, failed = f"test {name} ... ok", f"test {name} ... FAILED"
    rejected = result.returncode > 0 and log.count(failed) == 1 and passed not in log
    if diagnostic is None:
        if rejected and re.search(signal, log):
            raise LocalPolicyFinding(log[-1500:])
        if result.returncode == 0 and log.count(passed) == 1 and failed not in log:
            return
    elif rejected and log.count(diagnostic) == 1:
        return
    raise ValueError(f"Unexpected {name} result: {log[-1500:]}")


def go_imports(project):
    cmd = ["go", "test", "-count=1", "-v", "-run", "^TestMockImports$", "./test/conformance"]
    native_result(run(project, *cmd, check=False), "TestMockImports")
    path = project / "test/probe_test.go"
    with path.open("x") as out:
        out.write('package probe\nimport fake "github.com/vektra/mockery/v2/pkg"\n')
    try:
        native_result(run(project, *cmd, check=False), "TestMockImports",
                      "probe_test.go:2:8: TEST-003 mock import github.com/vektra/mockery/v2/pkg")
    finally:
        path.unlink()


def rust_packages(project):
    # Run the compiled test directly so Cargo cannot repair the planted lockfile.
    build = run(project, "cargo", "test", "--locked", "-p", "cli", "--test",
                "mock_dependencies", "--no-run", "--message-format=json")
    artifacts = map(json.loads, build.stdout.splitlines())
    binary, = [a["executable"] for a in artifacts if a.get("executable")
               and a["target"]["name"] == "mock_dependencies"]
    name = "workspace_uses_no_known_mock_packages"
    cmd = [binary, name, "--exact"]
    native_result(run(project, *cmd, check=False), name)
    path = project / "Cargo.lock"
    original = path.read_bytes()
    try:
        with path.open("a") as out:
            out.write('\n[[package]]\nname = "mockall"\nversion = "1.0.0"\n')
        native_result(run(project, *cmd, check=False), name, 'TEST-003 mock packages: ["mockall"]')
    finally:
        path.write_bytes(original)


def python_imports(project):
    cmd = [sys.executable, "-c", "import json, pathlib; "
           "from framework.checks.mocks import find_mock_violations; "
           "print(json.dumps(find_mock_violations(pathlib.Path.cwd())))"]
    findings = json.loads(run(project, *cmd).stdout)
    if findings != []:
        if isinstance(findings, list) and all(
            isinstance(f, str) and re.fullmatch(r"tests/.+\.py:\d+: mock framework import", f)
            for f in findings
        ):
            raise LocalPolicyFinding(findings)
        raise ValueError(f"Unexpected mock report: {findings}")
    path = project / "tests/test_injection_control.py"
    with path.open("x") as out:
        out.write("from unittest import mock as fake\nfrom .unittest.mock import local\n")
    try:
        if json.loads(run(project, *cmd).stdout) != ["tests/test_injection_control.py:1: mock framework import"]:
            raise ValueError("Expected only the absolute mock import")
    finally:
        path.unlink()


def record(scope):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"test003={scope}", file=out)


def check(language, work):
    project = unpack(work, "py" if language == "python" else language, "next")
    guard = {"go": go_imports, "rust": rust_packages, "python": python_imports}[language]
    writers(project, language)
    try:
        guard(project)
    except LocalPolicyFinding:
        record("policy")
        raise
    print("TEST-003", language, "native check accepted pin and rejected planted dependency")
    record("partial")
    print("TEST-003", language, "partial")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_dependency_injection(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
