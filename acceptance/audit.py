"""ENF-004. Challenge one recorded decision in each pinned reference audit."""

from dataclasses import dataclass
import os
from pathlib import Path
import sys
import tempfile

from markdown_it import MarkdownIt
import pytest

from .consumer.project import run, unpack
from .consumer.reports import COMMANDS


@dataclass(frozen=True)
class Probe:
    path: str
    command: tuple[str, ...]
    heading: str
    decision: str
    substitute: str
    passed: str
    missing: str
    unknown: str


# Select independently of the mapping. A row deleted from both sources must
# leave a gap even if the native gate still passes.
DRIFT = "conform drift: conformance-report.json or ENFORCEMENT.md does not match the mapping"
PROBES = {
    "go": Probe(
        ".ckeletin/docs/adr/014-adr-enforcement-policy.md",
        ("go", "test", "-count=1", "-v", "-run", "^TestEnforcementAudit$", "./test/conformance"),
        "Enforcement Audit", "001", "098", "--- PASS: TestEnforcementAudit (",
        "ADR-001 missing from audit table", "audit table lists unknown ADR-098"),
    "rust": Probe(
        "CONFORMANCE.md", COMMANDS["rust"], "Enforcement Audit Table (CKSPEC-ENF-004)",
        "License + advisory scanning", "Unregistered decision", "Wrote conformance-report.json (",
        'FAILED — CONFORMANCE.md enforcement audit: missing audit decisions: {"License + advisory scanning"}',
        "FAILED — CONFORMANCE.md enforcement audit: unregistered audit decision: Unregistered decision"),
    "python": Probe(
        "ENFORCEMENT.md", (sys.executable, "-m", "framework.conform"), "Python decisions",
        "Keep `run*` functions in `app/commands/` within 35 lines.", "Unregistered decision",
        "conform subject: ckeletin-py; declaration checks passed.", DRIFT, DRIFT),
}


class Violation(AssertionError):
    """The native audit contradicted a control."""


def mutations(text, probe):
    lines = text.splitlines(keepends=True)
    tokens = MarkdownIt().enable("table").parse(text)
    section = table = False
    matches = []
    for i, token in enumerate(tokens):
        if token.type == "heading_open" and token.tag in ("h1", "h2"):
            section = token.tag == "h2" and tokens[i + 1].content == probe.heading
        if not section or token.type != "tr_open" or token.level != 2:
            continue
        name = tokens[i + 2].content
        if tokens[i + 1].type == "th_open":
            table = name == ("ADR" if probe == PROBES["go"] else "Decision")
        elif table:
            if name == probe.substitute:
                raise RuntimeError("Substitute decision already present")
            if name == probe.decision:
                matches.append(token.map[0])
    if len(matches) != 1:
        raise RuntimeError(f"Expected one audit row for {probe.decision}, found {len(matches)}")
    index = matches[0]
    missing = "".join(lines[:index] + lines[index + 1:])
    lines[index] = lines[index].replace(probe.decision, probe.substitute, 1)
    return missing, "".join(lines)


def native_result(command, marker, diagnostics, result):
    """Require one success event or an attributable refusal from the real audit."""
    output = result.stdout + "\n" + result.stderr
    lines = [line.strip() for line in output.splitlines()]
    if command[0] == "go":
        events = [line.split()[1] for line in lines
                  if line.startswith("--- ") and " TestEnforcementAudit (" in line]
        if events != (["PASS:"] if result.returncode == 0 else ["FAIL:"]):
            raise RuntimeError(f"Expected one TestEnforcementAudit result: {output[-800:]}")
    passed = sum(line.startswith(marker) for line in lines)
    errors = [line for line in lines if line in diagnostics]
    if result.returncode == 0 and passed == 1 and not errors:
        return None
    if result.returncode == 1 and not passed and len(errors) == 1:
        return errors[0]
    raise RuntimeError(f"Could not attribute audit result: {output[-800:]}")


def validate(probe, result, refusal=None):
    observed = native_result(probe.command, probe.passed, (probe.missing, probe.unknown), result)
    if observed == refusal:
        return
    if observed is None:
        raise Violation(f"Native gate accepted a changed row for {probe.decision}")
    if not refusal and probe.missing != DRIFT and observed == probe.missing:
        raise Violation(f"Missing decision in the published audit: {probe.decision}")
    raise RuntimeError(f"Unexpected audit result for {probe.decision}: {observed}")


def exercise(language, work):
    probe = PROBES[language]
    root = unpack(work, "py" if language == "python" else language, "next")
    path = root / probe.path
    original = path.read_bytes()
    report = root / "conformance-report.json"
    published = report.read_bytes()

    def observe(case, content, refusal=None):
        result = run(root, *probe.command, check=False)
        if path.read_bytes() != content or report.read_bytes() != published:
            raise RuntimeError("Audit or report changed during the check")
        validate(probe, result, refusal)
        print("ENF-004", language, probe.decision, case, flush=True)

    observe("clean", original)
    missing, changed = mutations(original.decode("utf-8"), probe)
    try:
        for case, text, reason in [("omission refused", missing, probe.missing),
                                   ("substitution refused", changed, probe.unknown)]:
            data = text.encode("utf-8")
            path.write_bytes(data)
            observe(case, data, reason)
    finally:
        path.write_bytes(original)
    observe("restored", original)


def record(status, key="enf004"):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"{key}={status}", file=out)


def check(language, work):
    try:
        exercise(language, work)
    except Violation:
        record("failed")
        raise
    record("partial")


@pytest.mark.parametrize("language", PROBES)
def test_audit(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
