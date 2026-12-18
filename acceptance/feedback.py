"""Exercise the pinned reference report generators on isolated ENF-007 gaps."""

import json
import os
import sys
import tempfile
import tomllib
from pathlib import Path

import pytest
import yaml

from .consumer.project import run, unpack

TARGET = "CKSPEC-ARCH-001"
COMMANDS = {
    "go": ("task", "generate:conformance-report"),
    "rust": ("just", "conform-report"),
    "python": (sys.executable, "-m", "framework.conform", "--write"),
}
FILES = {"go": "conformance-mapping.yaml", "rust": "conformance-mapping.toml", "python": "framework/mapping.py"}


class Violation(AssertionError):
    """A completed report contradicted the controlled input."""


def patch(language, original, changes):
    if language == "python":
        return original + f"\nCLAIMS[{TARGET!r}].update({changes!r})\n"
    if language == "go":
        mapping = yaml.safe_load(original)
        mapping["requirements"][TARGET].update(changes)
        return yaml.safe_dump(mapping, sort_keys=False)
    # This one TOML table contains only strings and arrays of strings.
    title = f"[requirements.{TARGET}]"
    before, rest = original.split(title)
    _, after = rest.split("\n[", 1)
    fields = tomllib.loads(original)["requirements"][TARGET] | changes
    table = "\n".join(f"{key} = {json.dumps(value)}" for key, value in fields.items())
    return f"{before}{title}\n{table}\n\n[{after}"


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
        ("structural", {}, []),
        ("compile-time", dict(enforcement_level="compile-time"), []),
        ("no check", dict(checks=[]), ["missing-check"]),
        ("weaker", dict(enforcement_level="test"), ["review-enforcement"]),
        ("written proof", dict(violation_tests=[]), ["missing-violation-test"]),
        ("honor", dict(enforcement_level="honor-system", violation_tests=[]), ["review-enforcement"]),
        ("restored", {}, []),
    ]:
        fields = control | changes
        path.write_text(patch(language, original, fields))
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
