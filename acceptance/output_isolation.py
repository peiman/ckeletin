"""OUT-005. Call business logic without a renderer and challenge each native guard."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import pytest

from .consumer import golang, python_cli, rust
from .consumer.project import FIXTURES, replace, run
from .lifecycle import initialize

DRIVERS = FIXTURES / "isolation"


@dataclass(frozen=True)
class Control:
    stream: str
    file: str
    before: str
    addition: str


CONTROLS = {
    "go": (
        Control("stdout", "internal/ping/ping.go", "\tresponse := &PingResponse{",
                '\tfmt.Println("OUT-005")\n'),
        Control("stderr", "internal/customers/customers.go", "\t\treturn Result{}, invalidID{}",
                '\t\tos.Stderr.WriteString("OUT-005\\n")\n'),
    ),
    "python": (
        Control("stdout", "app/logic/greeting.py", "    return message",
                '    print("OUT-005")\n'),
        Control("stderr", "app/logic/customers.py", '        raise ValueError("expected a numeric ID")',
                '        import sys\n        sys.stderr.write("OUT-005\\n")\n'),
    ),
    "rust": (
        Control("stdout", "crates/domain/src/ping.rs", "    PingResult {\n",
                '    println!("OUT-005");\n'),
        Control("stderr", "crates/domain/src/customers.rs", "    !id.is_empty()",
                '    if id == "bad" { eprintln!("OUT-005"); }\n'),
    ),
}


def observe(project, language):
    """Build separately so compiler output cannot be mistaken for business output."""
    if language == "go":
        program = [project.parent / "business"]
        run(project, "go", "build", "-o", program[0], "./outprobe")
    elif language == "rust":
        run(project, "cargo", "build", "--locked", "-p", "domain", "--bin", "business")
        program = [project / "target/debug/business"]
    else:
        program = [python_cli.build(project)[0], "-c", (DRIVERS / "probe.py").read_text()]
    (project / "customers.txt").write_text("")
    result = run(project, *program)
    return result.stdout, result.stderr


def clippy_hits(output, control):
    hits = []
    for line in output.splitlines():
        event = json.loads(line)
        if event["reason"] != "compiler-message":
            continue
        error = event["message"]
        if error["level"] != "error":
            continue
        if (error["code"] or {}).get("code") != "clippy::print_" + control.stream:
            raise ValueError("Unrelated Rust compiler error")
        hits.extend((span["file_name"], span["line_start"]) for span in error["spans"] if span["is_primary"])
    return hits


def guard(project, language, control=None, line=None):
    """A nonzero exit alone is never evidence that a specific write was detected."""
    if language == "go":
        result = run(project, "task", "validate:output", check=False)
        lines = result.stdout.splitlines()
        if control is None:
            return result.returncode == 0 and "Output patterns are compliant" in lines
        hits = [item.split(":", 2) for item in lines if item.startswith("internal/")]
        return (result.returncode != 0 and "Direct output in business logic" in lines
                and hits == [[control.file, str(line), control.addition.rstrip()]])
    if language == "python":
        script = ("from framework.checks.layers import direct_writes\n"
                  "from pathlib import Path\nimport json\nprint(json.dumps(direct_writes(Path('.'))))")
        result = run(project, python_cli.build(project)[0], "-c", script)
        expected = [f"{control.file}:{line}: layer writes a stream directly"] if control else []
        return json.loads(result.stdout) == expected
    result = run(project, "cargo", "clippy", "--locked", "-p", "domain", "--lib",
                 "--message-format=json", check=False)
    if control is None:
        return result.returncode == 0 and any(
            json.loads(item).get("reason") == "build-finished" for item in result.stdout.splitlines())
    return result.returncode == 101 and clippy_hits(result.stdout, control) == [(control.file, line)]


class Violation(AssertionError):
    """Only output from an unmodified, successful business driver can fail OUT-005."""


def exercise(project, language):
    stdout, stderr = observe(project, language)
    if stdout or stderr:
        raise Violation(f"{language} business driver emitted stdout={stdout[:120]!r} stderr={stderr[:120]!r}")
    if not guard(project, language):
        raise AssertionError("Native output check did not confirm the baseline")
    print("OUT-005", language, "business results checked, stdout and stderr empty")
    controls = CONTROLS[language]
    if [control.stream for control in controls] != ["stdout", "stderr"]:
        raise AssertionError("Expected one control for each stream")
    for control in controls:
        path = project / control.file
        original = path.read_bytes()
        try:
            replace(path, control.before, control.addition + control.before)
            # The final inserted line contains the write.
            line = path.read_text().split(control.before)[0].count("\n")
            expected = ("OUT-005\n", "") if control.stream == "stdout" else ("", "OUT-005\n")
            if observe(project, language) != expected:
                raise AssertionError(f"Missed or misrouted {control.stream} control")
            if not guard(project, language, control, line):
                raise AssertionError(f"Native check did not identify {control.file}:{line}")
            print("OUT-005", language, control.stream, f"{control.file}:{line}", "observed and rejected")
        finally:
            path.write_bytes(original)


def check(language, work):
    adapter = {"go": golang, "rust": rust, "python": python_cli}[language]
    project, _ = initialize(work, "py" if language == "python" else language, adapter, "next")
    adapter.customize(project)
    if language == "go":
        # Go permits internal imports only within the generated module.
        (project / "outprobe").mkdir()
        shutil.copyfile(DRIVERS / "main.go", project / "outprobe/main.go")
    elif language == "rust":
        driver = project / "crates/domain/src/bin/business.rs"
        driver.parent.mkdir(exist_ok=True)
        if driver.exists():
            raise ValueError("Business driver would overwrite existing code")
        shutil.copyfile(DRIVERS / "main.rs", driver)
    exercise(project, language)


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_output_isolation(tmp_path, language):
    check(language, tmp_path)


def main(language):
    try:
        with tempfile.TemporaryDirectory() as work:
            check(language, Path(work))
    except Violation as exc:
        print(f"OUT-005 violation: {exc}", file=sys.stderr)
        status = "failed"
    else:
        status = "verified"
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"out005={status}", file=out)
    return int(status == "failed")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
