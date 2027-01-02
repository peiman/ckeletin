"""Exercise the pinned reference report generators on isolated ENF-007 gaps."""

import json
import os
import re
import sys
import tempfile
from pathlib import Path

import pytest
import yaml

from scripts.schema import load_schema

from .consumer.project import run, unpack
from .consumer.reports import COMMANDS, FILES, patch

TARGET = "CKSPEC-ARCH-001"


class Violation(AssertionError):
    """A completed report contradicted the controlled input."""


def inspect_rows(rows, expected, other):
    if not isinstance(rows, list):
        raise Violation("Expected a feedback list")
    indexed = {}
    for row in rows:
        key = row.get("id") if isinstance(row, dict) else None
        if not isinstance(key, str) or not key or key in indexed:
            raise Violation(f"Invalid or duplicate feedback ID: {key!r}")
        if not isinstance(row.get("reason"), str) or not row["reason"].strip():
            raise Violation(f"Missing explanation for {key}")
        indexed[key] = row
    target = indexed.pop(TARGET, None)
    if indexed != other:
        raise Violation(f"Changing {TARGET} changed unrelated feedback")
    actual = target.get("signals") if target else []
    if (not isinstance(actual, list) or not all(isinstance(s, str) for s in actual)
            or sorted(actual) != sorted(expected) or bool(target) != bool(expected)):
        raise Violation(f"{TARGET}: expected {expected}, got {target}")


def mapping_fields(language, fields):
    # Python pairs the honor-system level with a local audit status.
    # Only the public fields should round-trip through the JSON report.
    if language == "python" and fields["enforcement_level"] == "honor-system":
        return dict(fields, coverage="honor-system")
    return fields


def ladder_levels(description, values):
    """Match the numbered ENF-002 labels to the raw enum before any set conversion."""
    aliases = {"static analysis / SAST": "sast", "validator script": "script",
               "automated test": "test", "CI-only check": "ci", "honor system": "honor-system"}
    parts = re.split(r"\((\d+)\)", description)
    if parts[1::2] != list("12345678"):
        raise ValueError("Expected the eight numbered ENF-002 levels")
    labels = [re.split(r"[;—(]", item, maxsplit=1)[0].strip() for item in parts[2::2]]
    levels = [aliases.get(label, label) for label in labels]
    if len(set(levels)) != len(levels) or sorted(levels) != sorted(values):
        raise ValueError(f"ENF-002 ladder {levels} disagrees with enforcement_level {values}")
    return levels


def level_cases():
    """Probe the published vocabulary, holding the underlying check fixed."""
    path = Path(__file__).resolve().parents[1] / "spec" / "02-enforcement.yaml"
    requirements = yaml.safe_load(path.read_text(encoding="utf-8"))["requirements"]
    rule, = (row for row in requirements if row["id"] == "CKSPEC-ENF-002")
    values = load_schema()["conformance_entry"]["fields"]["enforcement_level"]["values"]
    for level in ladder_levels(rule["description"], values):
        fields = {"enforcement_level": level}
        if level == "honor-system":
            fields["violation_tests"] = []
        signals = [] if level in {"compile-time", "structural"} else ["review-enforcement"]
        yield level, fields, signals


def exercise(language, work):
    root = unpack(work, "py" if language == "python" else language, "next")
    path = root / FILES[language]
    original = path.read_text()
    report = root / "conformance-report.json"
    baseline = json.loads(report.read_bytes())
    claim = baseline["requirements"][TARGET]
    other = {r["id"]: r for r in baseline.get("feedback", []) if r["id"] != TARGET}
    tests = claim["violation_tests"] or ["crates/cli/tests/entry_boundary.rs"]
    assert claim["checks"] and (claim["violation_tests"] or (root / tests[0]).is_file())
    control = dict(enforcement_level="structural", checks=claim["checks"],
                   violation_tests=tests, violation_evidence=claim["evidence"])
    for name, changes, expected in [
        *level_cases(),
        ("no check", dict(checks=[]), ["missing-check"]),
        ("written proof", dict(violation_tests=[]), ["missing-violation-test"]),
        ("restored", {}, []),
    ]:
        fields = control | changes
        inputs = mapping_fields(language, fields)
        path.write_text(patch(language, original, TARGET, inputs))
        report.unlink()
        run(root, *COMMANDS[language])
        result = json.loads(report.read_bytes())
        observed = result["requirements"][TARGET]
        assert all(observed[key] == value for key, value in fields.items()), "Probe inputs did not round-trip"
        inspect_rows(result.get("feedback"), expected, other)
        print("ENF-007", language, name, "checked", flush=True)


def record(status):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"enf007={status}", file=out)


def check(language, work):
    try:
        exercise(language, work)
    except Violation:
        record("failed")
        raise
    record("verified")
    print("ENF-007", language, "verified")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_feedback(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
