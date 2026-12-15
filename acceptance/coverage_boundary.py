"""Run the pinned implementation's coverage boundary test and reject skips."""
import json
from pathlib import Path
import sys
import tempfile
from xml.etree import ElementTree

from .consumer import python_cli
from .consumer.project import run, unpack


def check(language, work):
    if language == "go":
        source = unpack(work, "go", "next")
        name = "TestStatementCoverageBoundary"
        output = run(source, "go", "test", "-json", "-count=1", "-run", f"^{name}$", "./test/conformance")
        events = [json.loads(line) for line in output.stdout.splitlines()]
        matched = [item for item in events if item.get("Test") == name and item["Action"] == "pass"]
    elif language == "python":
        source = unpack(work, "py", "next")
        run(source, python_cli.python(), "-m", "venv", ".venv")
        python = python_cli.build(source)[0]
        run(source, python, "-m", "pip", "install", "-q", "-r", "requirements.txt")
        name = "test_exact_coverage_floor"
        xml = work / "floor.xml"
        run(source, python, "-m", "pytest", "-q", "--junitxml", xml,
            f"tests/test_conform.py::ConformTest::{name}")
        matched = [case for case in ElementTree.parse(xml).iter("testcase")
                   if case.get("name") == name and not any(
                       case.find(tag) is not None for tag in ("skipped", "failure", "error"))]
    else:
        raise ValueError(f"No statement coverage test for {language}")
    if len(matched) != 1:
        raise ValueError(f"{name} needs exactly one passing result")
    print(f"Passed {name} (849 and 850 covered statements out of 1000)")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
