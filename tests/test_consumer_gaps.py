"""ENF-003 distinguishes a documented field from a convincing explanation."""

from subprocess import CompletedProcess

import pytest

from acceptance import audit, gaps
from scripts.evidence import assess
from scripts.family_health import outcome


HEADER = "## Enforcement Audit\n\n| ADR | Title | Enforcement | Status | Gap |\n|---|---|---|---|---|\n"
ROW = "| 005 | Keys | `tool` | Partial | Review is needed because it needs review. |\n"


def test_structure_cannot_establish_adequacy():
    other = "| 009 | Choice | *None* | Honor system | زبان |\n"
    text = HEADER + ROW + other + "\n```md\n" + HEADER + ROW + "```\n"
    assert gaps.inspect_table("go", text) == (4, 2)
    for broken in (HEADER, HEADER + ROW * 2, HEADER + ROW.replace("Partial", "Full"),
                   HEADER + ROW + ROW.replace("Partial", "Full"),
                   HEADER + ROW.replace("Partial", "Unknown"), "```md\n" + HEADER + ROW + "```\n"):
        with pytest.raises(RuntimeError):
            gaps.inspect_table("go", broken)


def test_only_honor_mechanism_can_say_none():
    row = "| 009 | Choice | *None* | Honor system | None |\n"
    with pytest.raises(gaps.Missing, match="009: missing Gap"):
        gaps.inspect_table("go", HEADER + ROW + row)


def test_an_ambiguous_table_never_establishes_a_violation():
    valid = HEADER + ROW
    blank = valid.replace("`tool`", "")
    for text in (valid + "\n" + blank, blank + "\n" + valid, blank + ROW):
        with pytest.raises(RuntimeError):
            gaps.inspect_table("go", text)


@pytest.mark.parametrize("value", ["", " *tBd* ", "<!-- explain -->", "&#x200B;", "`TODO`", "-", "–", "—", " n/A "])
def test_both_columns_including_unsampled_rows(value):
    for field in ("`tool`", "Review is needed because it needs review."):
        text = HEADER + ROW + ROW.replace("005", "006").replace(field, value)
        with pytest.raises(gaps.Missing, match="006"):
            gaps.inspect_table("go", text)


def test_refusal_must_come_from_the_intended_guard(tmp_path, monkeypatch):
    probe = gaps.SAMPLES["go"]
    path = tmp_path / audit.PROBES["go"].path
    path.parent.mkdir(parents=True)
    path.write_text(HEADER + ROW)
    report = tmp_path / "conformance-report.json"
    report.write_text("original")
    out = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setattr(gaps, "unpack", lambda *args: tmp_path)
    passed = CompletedProcess([], 0, audit.PROBES["go"].passed, "")
    failed = "--- FAIL: TestEnforcementAudit (0.01s)"
    for result in (passed, CompletedProcess([], 1, failed, probe.gap),
                   CompletedProcess([], 1, "", probe.mechanism)):
        replies = iter([passed, result])
        monkeypatch.setattr(gaps, "run", lambda *a, **kw: next(replies))
        with pytest.raises(RuntimeError):
            gaps.check("go", tmp_path)
        assert not out.exists() and path.read_text() == HEADER + ROW
    path.write_text(HEADER + ROW.replace("`tool`", ""))
    with pytest.raises(gaps.Missing):
        gaps.check("go", tmp_path)
    assert out.read_text() == "enf003=failed\n"


def test_only_confirmed_current_job_counts(tmp_path):
    rid = "CKSPEC-ENF-003"
    spec = {"requirements": [{"id": rid, "level": "MUST"}], "content_sha256": "a" * 64}

    def grade(steps, state="success", confirmed=True, attempt=1):
        job = dict(id=1, name="go", status="completed", conclusion=state, steps=steps,
                   run_id=123, run_attempt=attempt)
        live = outcome([job], "go", 123, 1)
        live.update(cases_confirmed=confirmed, audit="partial")
        return assess("go", tmp_path, spec, live)["requirements"][rid]["status"]

    steps = [dict(name="Check enforcement gaps", conclusion="success"),
             dict(name="Record ENF-003 partial evidence", conclusion="success"),
             dict(name="Record ENF-003 violation", conclusion="skipped")]
    assert grade(steps) == "partial"
    assert grade(steps, confirmed=False) == grade(steps, attempt=2) == "unverified"
    for i in range(len(steps)):
        assert grade(steps[:i] + steps[i+1:]) == grade(steps + [steps[i]]) == "unverified"
    failed = [dict(step, conclusion=status) for step, status in zip(steps, ("failure", "skipped", "success"))]
    assert grade(failed, "failure") == "failed"
    assert grade(failed[:-1], "failure") == "unverified"


def test_python_challenges_mapping_and_requires_unchanged_publications(tmp_path, monkeypatch):
    header = "| Decision | Mechanism | Coverage | Gap |\n|---|---|---|---|\n"
    sample = gaps.SAMPLES["python"]
    text = ("## Python decisions\n\n" + header + "| Local | Tool | partial | Reason |\n"
            "## Spec decisions\n\n" + header + f"| {sample.decision} | Tool | partial | Reason |\n")
    table = tmp_path / "ENFORCEMENT.md"
    table.write_text(text)
    report = tmp_path / "conformance-report.json"
    report.write_text("original")
    source = tmp_path / "framework/mapping.py"
    source.parent.mkdir()
    source.write_text("CLAIMS = {}")
    monkeypatch.setattr(gaps, "unpack", lambda *args: tmp_path)

    def generator(root, *command, **kwargs):
        assert command == gaps.COMMANDS["python"] and table.read_text() == text
        if source.read_text() == "CLAIMS = {}":
            return CompletedProcess([], 0, "wrote conformance-report.json and ENFORCEMENT.md", "")
        assert "CLAIMS['CKSPEC-ARCH-005'].update({'evidence': ''})" in source.read_text()
        report.write_text("overwritten despite refusal")
        return CompletedProcess([], 1, "", sample.mechanism)

    monkeypatch.setattr(gaps, "run", generator)
    with pytest.raises(RuntimeError, match="publication changed"):
        gaps.exercise("python", tmp_path)
    assert source.read_text() == "CLAIMS = {}"
    assert report.read_text() == "original" and table.read_text() == text
