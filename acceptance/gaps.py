"""ENF-003. Inspect the published fields and exercise one real guard per reference."""

from dataclasses import dataclass
from pathlib import Path
import sys
import tempfile
import unicodedata

from markdown_it import MarkdownIt
import pytest

from . import audit
from .consumer.project import run, unpack
from .consumer.reports import COMMANDS, FILES, patch


@dataclass(frozen=True)
class Sample:
    decision: str
    mechanism: str
    gap: str


SAMPLES = {
    "go": Sample("005", "ADR-005: missing enforcement mechanism", "ADR-005: missing enforcement gap"),
    "rust": Sample(
        "Entry point minimality",
        "FAILED — CONFORMANCE.md enforcement audit: Entry point minimality: missing mechanism",
        "FAILED — CONFORMANCE.md enforcement audit: Entry point minimality: missing gap"),
    "python": Sample(
        "CKSPEC-ARCH-005 Infrastructure independence",
        "conform refused: CKSPEC-ARCH-005: evidence names no file",
        "conform refused: CKSPEC-ARCH-005: enforcement gap is not documented"),
}
HEADERS = {
    "go": ("ADR", "Title", "Enforcement", "Status", "Gap"),
    "rust": ("Decision", "Mechanism", "Level", "Status", "Violation Test", "Gap"),
    "python": ("Decision", "Mechanism", "Coverage", "Gap"),
}


class Missing(AssertionError):
    """A published decision lacks documentation."""


def visible(cell):
    text = "".join(c.content for c in cell.children if c.type in ("text", "code_inline"))
    return "".join(c for c in text if unicodedata.category(c) != "Cf").strip()


def inspect_table(language, text):
    probe = SAMPLES[language]
    headings = {audit.PROBES[language].heading}
    if language == "python":
        headings.add("Spec decisions")
    header = HEADERS[language]
    mechanism = header.index("Enforcement" if language == "go" else "Mechanism")
    status = header.index("Coverage" if language == "python" else "Status")
    tokens = MarkdownIt().enable("table").parse(text)
    counts, matches, missing = {}, [], []
    section = active = None
    for i, token in enumerate(tokens):
        if token.type == "heading_open" and token.level == 0 and token.tag in ("h1", "h2"):
            section = tokens[i + 1].content if token.tag == "h2" else None
        if section not in headings or token.type != "tr_open" or token.level != 2:
            continue
        cells = []
        j = i + 1
        while tokens[j].type != "tr_close":
            if tokens[j].type == "inline":
                cells.append(visible(tokens[j]))
            j += 1
        if tokens[i + 1].type == "th_open":
            active = tuple(cells) == header
            if active:
                if section in counts:
                    raise RuntimeError(f"Ambiguous table in {section}")
                counts[section] = 0
            continue
        if not active:
            continue
        level = cells[status].casefold()
        if cells[0] == probe.decision:
            if level != "partial" or (language == "python" and section != "Spec decisions"):
                raise RuntimeError(f"Reassess scope for {probe.decision}")
            matches.append(token.map[0])
        if level == "full":
            continue
        if level not in ("partial", "honor system", "honor-system") or not cells[0]:
            raise RuntimeError(f"Unrecognized decision or coverage at line {token.map[0] + 1}")
        counts[section] += 1
        for field in (mechanism, len(header) - 1):
            value = cells[field].casefold()
            if value in ("", "-", "–", "—", "tbd", "todo", "n/a") or (
                    value == "none" and (field != mechanism or level == "partial")):
                missing.append(f"{cells[0]}: missing {header[field]}")
    if counts.keys() != headings or not all(counts.values()) or len(matches) != 1:
        raise RuntimeError(f"Reassess audit layout or sample for {probe.decision}: {counts}, {matches}")
    if missing:
        raise Missing("\n".join(missing))
    return matches[0], sum(counts.values())


def change(language, original, index, field, value):
    if language == "python":
        return patch(language, original, SAMPLES[language].decision.split()[0], {field: value})
    lines = original.splitlines(keepends=True)
    cells = lines[index].split("|")
    if len(cells) != len(HEADERS[language]) + 2:
        raise RuntimeError("Cannot isolate the sample field")
    column = -2 if field == "gap" else (3 if language == "go" else 2)
    cells[column] = f" {value} "
    lines[index] = "|".join(cells)
    return "".join(lines)


def exercise(language, work):
    probe = SAMPLES[language]
    root = unpack(work, "py" if language == "python" else language, "next")
    native = audit.PROBES[language]
    command, marker = native.command, native.passed
    if language == "python":
        command, marker = COMMANDS[language], "wrote conformance-report.json and ENFORCEMENT.md"
    table = root / native.path
    report = root / "conformance-report.json"
    source = root / FILES["python"] if language == "python" else table
    original = source.read_bytes()
    published = table.read_bytes()
    declaration = report.read_bytes()
    index, count = inspect_table(language, published.decode())
    print("ENF-003", language, count, "partial or honor-system rows", flush=True)

    def observe(data, case, refusal=None):
        result = run(root, *command, check=False)
        if (source.read_bytes() != data or report.read_bytes() != declaration
                or (source != table and table.read_bytes() != published)):
            raise RuntimeError(f"{case}: input or publication changed")
        # An ineffective control alone cannot establish a missing published field.
        observed = audit.native_result(command, marker, (probe.mechanism, probe.gap), result)
        if observed != refusal:
            raise RuntimeError(f"{case}: expected {refusal!r}, observed {observed!r}")
        print("ENF-003", language, probe.decision, case, flush=True)

    try:
        observe(original, "clean")
        for field, reason in (("evidence", probe.mechanism), ("gap", probe.gap)):
            for value in ("", "TBD"):
                data = change(language, original.decode(), index, field, value).encode()
                source.write_bytes(data)
                observe(data, f"{field} {value or 'blank'} refused", reason)
    finally:
        source.write_bytes(original)
        if source != table:
            table.write_bytes(published)
        report.write_bytes(declaration)
    observe(original, "restored")


def check(language, work):
    try:
        exercise(language, work)
    except Missing:
        audit.record("failed", "enf003")
        raise
    audit.record("partial", "enf003")


@pytest.mark.parametrize("language", SAMPLES)
def test_gaps(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
