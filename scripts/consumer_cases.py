"""Confirm the lifecycle cases ran before crediting a workflow job."""
import sys
from pathlib import Path
from xml.etree import ElementTree


def required_cases(language):
    if language == "go":
        return ("test_consumer[go]", "test_go_fresh_candidate", "test_go_same_version", "test_go_patch_candidate")
    return (f"test_consumer[{language}]", f"test_recorded_upgrade[{language}-release]")


def confirm(language, xml):
    cases = list(ElementTree.fromstring(xml).iter("testcase"))
    for name in required_cases(language):
        matches = [case for case in cases if case.get("name") == name
                   and case.get("classname") == "acceptance.lifecycle"]
        if len(matches) != 1 or any(matches[0].find(k) is not None for k in ("skipped", "failure", "error")):
            raise ValueError(f"{name} needs exactly one passing result")
        print(f"Passed {name}")


if __name__ == "__main__":
    confirm(sys.argv[1], Path(sys.argv[2]).read_bytes())
