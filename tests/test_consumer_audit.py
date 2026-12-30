"""ENF-004 needs evidence of the actual decision row and its checker."""

from subprocess import CompletedProcess

import pytest

from acceptance import audit


TABLE = "## Enforcement Audit\r\n\r\n| ADR | Notes |\r\n| --- | --- |\r\n"
ROW = "| 001 | ADR-001 |\r\n"


def test_change_only_one_real_decision_preserving_the_other_cells():
    decoy = "\n```md\n" + TABLE + ROW + "```\n"
    rest = "| 002 | Keep |\r\n" + decoy
    missing, replaced = audit.mutations(TABLE + ROW + rest, audit.PROBES["go"])
    assert missing == TABLE + rest
    assert replaced == TABLE + ROW.replace("| 001 |", "| 098 |") + rest


def test_native_success_cannot_cover_a_decision_lost_from_both_records():
    probe = audit.PROBES["go"]
    audit.validate(probe, CompletedProcess([], 0, "--- PASS: TestEnforcementAudit (0.01s)", ""))
    for text in (TABLE, TABLE + ROW * 2, TABLE + ROW + ROW.replace("001", "098"),
                 "## Example\n" + TABLE.split("\n", 1)[1] + ROW, "```md\n" + TABLE + ROW + "```"):
        with pytest.raises(RuntimeError):
            audit.mutations(text, probe)


def test_wrong_table_in_same_section_is_no_evidence():
    with pytest.raises(RuntimeError):
        audit.mutations(TABLE.replace("ADR", "Example") + ROW, audit.PROBES["go"])


@pytest.mark.parametrize("language,passed,refused", [
    ("go", "--- PASS: TestEnforcementAudit (0.01s)",
     "ADR-001 missing from audit table\n--- FAIL: TestEnforcementAudit (0.01s)"),
    ("python", "conform subject: ckeletin-py; declaration checks passed.",
     "conform drift: conformance-report.json or ENFORCEMENT.md does not match the mapping"),
    ("rust", "Wrote conformance-report.json (48 requirements).",
     'FAILED — CONFORMANCE.md enforcement audit: missing audit decisions: {"License + advisory scanning"}'),
])
def test_attribution(language, passed, refused):
    def result(code, output):
        return CompletedProcess([], code, output, "")

    probe = audit.PROBES[language]
    audit.validate(probe, result(0, passed))
    audit.validate(probe, result(1, refused), probe.missing)
    with pytest.raises(audit.Violation):
        audit.validate(probe, result(0, passed), probe.missing)
    for code, output in [(1, "compiler error"), (0, "skipped"), (0, "--- SKIP: TestEnforcementAudit (0.02s)"),
                         (2, refused), (1, passed), (0, refused)]:
        with pytest.raises(RuntimeError):
            audit.validate(probe, result(code, output), probe.missing)
    with pytest.raises(RuntimeError):
        audit.validate(probe, result(0, "skipped"))


@pytest.mark.parametrize("error,expected", [
    (RuntimeError("setup"), None),
    (audit.Violation("accepted omission"), "failed"),
    (None, "partial"),
])
def test_record_only_observed_outcomes(tmp_path, monkeypatch, error, expected):
    def exercise(language, work):
        if error:
            raise error

    path = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(audit, "exercise", exercise)
    if error:
        with pytest.raises(type(error)):
            audit.check("go", tmp_path)
    else:
        audit.check("go", tmp_path)
    if expected:
        assert path.read_text() == f"enf004={expected}\n"
    else:
        assert not path.exists()


def test_skip_or_inconsistent_results_cannot_receive_credit():
    probe = audit.PROBES["go"]
    for output in ("--- PASS: TestEnforcementAudit (0.01s)\n--- SKIP: TestEnforcementAudit (0.01s)",
                   "ADR-001 missing from audit table\n--- PASS: TestEnforcementAudit (0.01s)"):
        with pytest.raises(RuntimeError):
            audit.validate(probe, CompletedProcess([], 0, output, ""))
    for output in ("ADR-001 missing from audit table",
                   "ADR-001 missing from audit table\n--- FAIL: TestSomethingElse (0.01s)"):
        with pytest.raises(RuntimeError):
            audit.validate(probe, CompletedProcess([], 1, output, ""), probe.missing)


def test_audit_review_cannot_replace_the_native_control(tmp_path):
    import hashlib
    from scripts.evidence import assess

    rid = "CKSPEC-ENF-004"
    spec = {"requirements": [{"id": rid, "level": "MUST"}], "content_sha256": "a" * 64}
    pin = "f" * 40
    table = tmp_path / "CONFORMANCE.md"
    table.write_bytes(b"reviewed text")
    live = dict(status="success", url="job", cases_confirmed=True, audit="partial")
    record = dict(reviewer="Example maintainer", kind="human", reviewed_on="2025-01-01",
                  reference="Independent decision list and control traces", pin=pin,
                  sha256=hashlib.sha256(table.read_bytes()).hexdigest(), complete=True)

    def grade(review, job=live):
        return assess("rust", tmp_path, spec, job, pin=pin, audit_review=review)["requirements"][rid]["status"]

    assert grade(record) == "reviewed"
    assert grade(dict(record, complete=False)) == "failed"
    for patch in ({"complete": "yes"}, {"kind": "agent"}, {"reference": " "},
                  {"reviewed_on": "2000-02-31"}, {"pin": "0"*40}, {"sha256": "0"*64}):
        assert grade(dict(record, **patch)) == "partial"
    assert grade(record, dict(live, audit="failed")) == "failed"
    for patch in ({"audit": "unverified"}, {"cases_confirmed": False}, {"status": "failure"}):
        assert grade(record, dict(live, **patch)) != "reviewed"
    table.write_bytes(b"changed")
    assert grade(record) == "partial"
    table.unlink()
    assert grade(record) == "partial"
