"""Probe native report generation with one defective claim at a time."""

import json
import os
from pathlib import Path
import sys
import tempfile

import pytest

from .consumer.project import run, unpack
from .consumer.reports import COMMANDS, FILES, patch

TARGET = "CKSPEC-ARCH-001"
EXISTING = {
    "go": "test/conformance/violation_test.go",
    "python": "tests/test_layers.py",
    "rust": "crates/cli/tests/entry_boundary.rs",
}


class Violation(AssertionError):
    """The generator published invalid proof or changed files on refusal."""


def cases(language, rule):
    if rule == "ENF-006":
        for proof in ("", "   "):
            yield {"violation_tests": [], "violation_evidence": proof}, ("no violation",)
    elif rule == "ENF-008":
        existing = Path(EXISTING[language])
        for path, symbol in [(existing.with_name("missing" + existing.suffix), "AbsentFile"),
                             (existing, "AbsentProof")]:
            yield {"violation_tests": [f"{path}::{symbol}"]}, (
                str(path), symbol if path == existing else "missing")
    else:
        raise ValueError(rule)


def refused(result, expected, before, after):
    if result.returncode == 0:
        raise Violation(f"Generator accepted invalid proof for {TARGET}")
    if before != after:
        raise Violation("Failed generation changed published evidence")
    diagnostic = result.stdout + result.stderr
    if not any(TARGET in line and all(token in line for token in expected)
               for line in diagnostic.splitlines()):
        raise RuntimeError(f"Unattributed failure for {expected}: {diagnostic[-800:]}")


def exercise(language, rule, work):
    root = unpack(work, "py" if language == "python" else language, "next")
    source = root / FILES[language]
    original = source.read_text()
    report = root / "conformance-report.json"
    files = [report, root / "ENFORCEMENT.md"] if language == "python" else [report]

    def snapshot():
        return {p.name: p.read_bytes() for p in files if p.is_file()}

    for path in files:
        path.unlink()
    run(root, *COMMANDS[language])
    clean = snapshot()
    row = json.loads(report.read_bytes())["requirements"][TARGET]
    if len(clean) != len(files) or not row["checks"] or row["enforcement_level"] == "honor-system":
        raise RuntimeError("Need a clean enforced declaration with checks")
    for changes, expected in cases(language, rule):
        source.write_text(patch(language, original, TARGET, changes))
        result = run(root, *COMMANDS[language], check=False)
        refused(result, expected, clean, snapshot())
        print(rule, language, changes, "refused", flush=True)
    source.write_text(original)
    run(root, *COMMANDS[language])
    if snapshot() != clean:
        raise Violation("Restoring proof did not reproduce the original output")


def check(language, rule, work):
    def record(status):
        if output := os.environ.get("GITHUB_OUTPUT"):
            with open(output, "a") as out:
                print(f"{rule.lower().replace('-', '')}={status}", file=out)

    try:
        exercise(language, rule, work)
    except Violation:
        record("failed")
        raise
    record("partial")
    print(rule, language, "restored control checked")


@pytest.mark.parametrize("language", EXISTING)
@pytest.mark.parametrize("rule", ["ENF-006", "ENF-008"])
def test_proof(tmp_path, language, rule):
    check(language, rule, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], sys.argv[2], Path(work))
