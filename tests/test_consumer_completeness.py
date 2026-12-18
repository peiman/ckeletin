"""Omission evidence requires a specific, non-destructive refusal."""

from subprocess import CompletedProcess

import pytest

from acceptance import completeness
from scripts import family_health as health


def test_a_failure_alone_does_not_prove_detection():
    ids = ["CKSPEC-AGENT-001", "CKSPEC-UPD-005"]
    before = {"report": b"previous"}
    refusal = CompletedProcess([], 1, "", "Unmapped requirements: " + ", ".join(ids))
    completeness.refused(refusal, ids, before, before)
    for reason in ("tool not installed", "unmapped requirements: " + ids[0], "parse error near " + str(ids)):
        with pytest.raises(RuntimeError):
            completeness.refused(CompletedProcess([], 1, "", reason), ids, before, before)
    with pytest.raises(completeness.Violation):
        completeness.refused(CompletedProcess([], 0, "", ""), ids, before, before)
    for previous, changed in [(before, {}), ({}, before), (before, {"report": b"partial"})]:
        with pytest.raises(completeness.Violation):
            completeness.refused(refusal, ids, previous, changed)


@pytest.mark.parametrize("error", [AssertionError("setup failed"), completeness.Violation("wrong command")])
def test_only_observed_violations_mark_failure(tmp_path, monkeypatch, error):
    def fail(*args):
        raise error

    path = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(completeness, "exercise", fail)
    with pytest.raises(type(error)):
        completeness.check("go", tmp_path)
    if isinstance(error, completeness.Violation):
        assert path.read_text() == "enf005=failed\n"
    else:
        assert not path.exists()


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_completeness_evidence_requires_the_current_attempt(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-ENF-005", "level": "MUST"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    case = {"name": "Confirm lifecycle and released updater cases", "conclusion": "success"}
    check = {"name": "Check generator completeness", "conclusion": "success"}
    marker = {"name": "Record ENF-005 verification", "conclusion": "success"}
    violation = {"name": "Record ENF-005 violation", "conclusion": "skipped"}
    passed = [case, check, marker, violation]
    failed = [dict(check, conclusion="failure"), dict(marker, conclusion="skipped"),
              dict(violation, conclusion="success")]
    prior = dict(job, run_attempt=1, conclusion="success", steps=passed)
    for steps, conclusion, expected in [
        (passed, "success", "verified"),
        (failed, "failure", "failed"),
        (passed, "failure", "partial"),
        (passed[1:], "success", "partial"),
        ([case], "success", "partial"),
        (passed + [marker], "success", "partial"),
        ([case, check, violation], "success", "partial"),
        ([case, marker, violation], "success", "partial"),
        ([case, check, marker, failed[2]], "success", "partial"),
        (failed[:2], "failure", "partial"),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        outcome = health.outcome([prior, current], name, 71, 2)
        row = health.assess(lang, tmp_path, spec, outcome)["requirements"]["CKSPEC-ENF-005"]
        assert row["status"] == expected
        if expected != "partial":
            assert row["url"].endswith("/job/29")
