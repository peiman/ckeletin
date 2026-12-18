"""ENF-010. Reproduce pinned declarations and exercise drift and consumer checks."""

from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import pytest

from scripts.aggregate_conformance import MANIFEST, parse_report, validate_publication, validate_sources
from .consumer.project import run, unpack
from .consumer.reports import COMMANDS, FILES, patch, prepare, reference_environment

TARGET = "CKSPEC-ENF-010"
CHECKS = {"go": ("task", "conform"), "rust": ("just", "conform"),
          "python": (sys.executable, "-m", "framework.conform")}


class Violation(AssertionError):
    """The publication, its drift check or its consumer contradicted a control."""


def declarations(impl, report, root):
    spec = json.loads(MANIFEST.read_bytes())

    def validate(doc):
        validate_publication(impl, doc)
        validate_sources(doc, spec, root)

    try:
        validate(report)
    except ValueError as error:
        raise Violation(f"Invalid pinned report: {error}") from error
    for where, claim in [
        ("report", {"execution": {"passed": True}}),
        ("summary", {"passed": True}),
        ("requirement", {"status": "verified"}),
        ("requirement", {"result": "success"}),
    ]:
        changed = deepcopy(report)
        target = {"report": changed, "summary": changed["summary"],
                  "requirement": changed["requirements"][TARGET]}[where]
        target.update(claim)
        try:
            validate(changed)
        except ValueError:
            continue
        raise Violation(f"Accepted execution claim in {where}: {claim}")


def reproduce(root, language, report, published):
    source = root / FILES[language]
    original = source.read_text()

    def generate():
        report.unlink()
        run(root, *COMMANDS[language])
        if not report.is_file():
            raise Violation("Successful generation produced no report")
        return report.read_bytes()

    if generate() != published:
        raise Violation("Fresh output differs from the published bytes")
    expected = parse_report(published)
    row = expected["requirements"][TARGET]
    row["evidence"] = "Controlled change. " + row["evidence"]
    source.write_text(patch(language, original, TARGET, {"evidence": row["evidence"]}))
    try:
        changed = parse_report(generate())
    except ValueError as error:
        raise Violation("Invalid output after the mapping change") from error
    if changed != expected:
        raise Violation("The generator did not project exactly the changed evidence")
    source.write_text(original)
    if generate() != published:
        raise Violation("Restoring the mapping did not reproduce the published bytes")


def drift(root, language, work, report):
    # Only the gate controls substitute fast commands. Reproduction above
    # always uses the unmodified publisher inputs.
    prepare(root, language)
    (work / "live.json").write_bytes(MANIFEST.read_bytes())
    env = reference_environment(root, work)

    def check():
        return subprocess.run(CHECKS[language], cwd=root, env=env, text=True, timeout=300,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    clean = report.read_bytes()
    result = check()
    success = "declaration checks passed" if language == "python" else "PASSED"
    if result.returncode or success not in result.stdout:
        raise RuntimeError(f"Clean control failed: {result.stdout[-800:]}")
    # Preserve serialization and all companion files. Only one evidence
    # string differs, so neither formatting nor a broken JSON parser can trip the gate.
    stale = re.sub(rb'("evidence"\s*:\s*")', rb'\g<1>Stale. ', clean, count=1)
    if stale == clean or parse_report(stale)["requirements"] == parse_report(clean)["requirements"]:
        raise RuntimeError("Could not change the evidence")
    report.write_bytes(stale)
    result = check()
    if not result.returncode or not report.is_file() or report.read_bytes() != stale:
        raise Violation("The native check accepted or rewrote stale evidence")
    message = "conform drift" if language == "python" else "conformance-report.json is out of sync"
    if message not in result.stdout:
        raise RuntimeError(f"Unrelated refusal: {result.stdout[-800:]}")


def exercise(language, work):
    key = "py" if language == "python" else language
    root = unpack(work, key, "next")
    report = root / "conformance-report.json"
    if not report.is_file():
        raise Violation("Missing published report")
    published = report.read_bytes()
    try:
        document = parse_report(published)
    except ValueError as error:
        raise Violation("Invalid publication JSON") from error
    declarations("ckeletin-" + key, document, root)
    print("ENF-010", language, "validated publication and rejected execution claims", flush=True)
    reproduce(root, language, report, published)
    print("ENF-010", language, "reproduced published bytes before and after mapping change", flush=True)
    drift(root, language, work, report)
    print("ENF-010", language, "accepted clean control and rejected stale evidence", flush=True)


def record(status):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"enf010={status}", file=out)


def check(language, work):
    try:
        exercise(language, work)
    except Violation:
        record("failed")
        raise
    record("verified")
    print("ENF-010", language, "verified")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_publication(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
