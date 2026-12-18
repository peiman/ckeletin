"""ENF-005. A native generator must never publish an incomplete mapping."""

import json
import os
from pathlib import Path
import re
import sys
import tempfile

import pytest
import yaml

from .consumer.project import run, unpack
from .consumer.reports import COMMANDS, FILES


class Violation(AssertionError):
    """The generator accepted an incomplete mapping or damaged its output."""


def change(language, original, removed, substitute=False):
    """Change declarations only. Leave the spec and all other inputs intact."""
    if language == "python":
        lines = [f"CLAIMS.pop({key!r})" for key in removed]
        if substitute:
            lines[0] = f"CLAIMS['CKSPEC-EXTRA-001'] = {lines[0]}"
        return original + "\n" + "\n".join(lines) + "\n"
    if language == "go":
        mapping = yaml.safe_load(original)
        rows = mapping["requirements"]
        for key in removed:
            row = rows.pop(key)
            if substitute:
                rows["CKSPEC-EXTRA-001"] = row
        return yaml.safe_dump(mapping, sort_keys=False)
    for key in removed:
        heading = f"[requirements.{key}]"
        before, rest = original.split(heading)
        if substitute:
            original = before + "[requirements.CKSPEC-EXTRA-001]" + rest
        else:
            original = before + re.sub(r"\A.*?(?=^\[|\Z)", "", rest, count=1, flags=re.M | re.S)
    return original


def refused(result, removed, before, after):
    if result.returncode == 0:
        raise Violation(f"Generator accepted omission of {removed}")
    if before != after:
        raise Violation(f"Failed generation changed published files after removing {removed}")
    diagnostic = result.stdout + result.stderr
    explanations = [line for line in diagnostic.splitlines() if "unmapped requirements" in line.lower()]
    if not all(any(key in line for line in explanations) for key in removed):
        raise RuntimeError(f"Cannot attribute refusal to {removed}: {diagnostic[-800:]}")


def exercise(language, work):
    root = unpack(work, "py" if language == "python" else language, "next")
    manifest = json.loads((Path(__file__).parents[1] / "spec/requirements.json").read_bytes())
    ids = {row["id"] for row in manifest["requirements"]}
    source = root / FILES[language]
    original = source.read_text()
    report = root / "conformance-report.json"
    files = [report, root / "ENFORCEMENT.md"] if language == "python" else [report]

    def snapshot():
        return {p.name: p.read_bytes() for p in files if p.exists()}

    def generate():
        run(root, *COMMANDS[language])
        data = json.loads(report.read_bytes())
        if (set(data["requirements"]) != ids or data["spec_version"] != manifest["spec_version"]
                or data["spec_sha256"] != manifest["content_sha256"]):
            raise Violation("Generated report does not cover the target manifest")

    for path in files:
        path.unlink()
    generate()
    clean = snapshot()
    print("ENF-005", language, "complete control checked", flush=True)
    for case, removed, substitute in [
        ("omission", ["CKSPEC-AGENT-001"], False),
        ("same count", ["CKSPEC-AGENT-003"], True),
        ("multiple omissions", ["CKSPEC-ARCH-001", "CKSPEC-UPD-005"], False),
    ]:
        assert set(removed) <= ids and "CKSPEC-EXTRA-001" not in ids
        source.write_text(change(language, original, removed, substitute))
        if case == "multiple omissions":
            for path in files:
                path.unlink()
        before = snapshot()
        result = run(root, *COMMANDS[language], check=False)
        refused(result, removed, before, snapshot())
        print("ENF-005", language, case, "refused", flush=True)
    source.write_text(original)
    generate()
    if snapshot() != clean:
        raise Violation("Restoring the mapping did not reproduce the original output")
    print("ENF-005", language, "restored control checked", flush=True)


def record(status):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"enf005={status}", file=out)


def check(language, work):
    try:
        exercise(language, work)
    except Violation:
        record("failed")
        raise
    record("verified")
    print("ENF-005", language, "verified")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_completeness(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
