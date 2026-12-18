"""Credit UPD-001 only when the ordinary gate reports the right update and stays offline on request."""

from subprocess import CompletedProcess

import pytest

from acceptance import update_notice as notice
from scripts import family_health as health


@pytest.mark.parametrize("language,text", [
    ("go", "Framework update available: v1.9.9 → v1.10.0.\nRun: task ckeletin:update"),
    ("rust", "Update available: v1.9.9 → v1.10.0\nRun: just ckeletin-update"),
    ("python", "framework 1.10.0 is available (you have 1.9.9). Run: python -m app update --upstream PATH"),
])
def test_check_requires_correct_versions_and_apply_command(language, text):
    def observe(output, *, expected=True, contacted=True, allowed=True):
        result = CompletedProcess([], 0, output, "")
        notice.observe(language, result, "1.9.9", "1.10.0", expected, contacted, allowed)

    observe(text)
    for wrong in ("", text.replace("1.10.0", "1.10.01"), text.replace("1.9.9", "11.9.9"),
                  text.replace(notice.COMMANDS[language], notice.COMMANDS[language] + "-dry-run"), text.split("Run:")[0]):
        with pytest.raises(notice.Violation):
            observe(wrong)
    with pytest.raises(notice.Violation):
        observe(text, expected=False)
    with pytest.raises(notice.Violation):
        observe("", expected=False, allowed=False)
    observe("", expected=False, contacted=False, allowed=False)
    with pytest.raises(AssertionError, match="Quality gate failed"):
        notice.observe(language, CompletedProcess([], 1, text, ""), "1.9.9", "1.10.0", True, True, True)


def test_no_comparison_does_not_prove_a_negative_case():
    with pytest.raises(AssertionError, match="contact"):
        notice.observe("go", CompletedProcess([], 0, "", ""), "1.0.0", "1.0.0", False, False, True)


@pytest.mark.parametrize("error", [AssertionError("setup failed"), notice.Violation("wrong command")])
def test_only_observed_violations_mark_failure(tmp_path, monkeypatch, error):
    def fail(*args):
        raise error

    path = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(notice, "exercise", fail)
    with pytest.raises(type(error)):
        notice.check("go", tmp_path)
    if isinstance(error, notice.Violation):
        assert path.read_text() == "upd001=failed\n"
    else:
        assert not path.exists()


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_notice_evidence_requires_the_current_attempt(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-UPD-001", "level": "MUST"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    case = {"name": "Confirm lifecycle and released updater cases", "conclusion": "success"}
    check = {"name": "Check framework update notice", "conclusion": "success"}
    marker = {"name": "Record UPD-001 verification", "conclusion": "success"}
    violation = {"name": "Record UPD-001 violation", "conclusion": "skipped"}
    passed = [case, check, marker, violation]
    failed = [dict(check, conclusion="failure"), dict(marker, conclusion="skipped"),
              dict(violation, conclusion="success")]
    prior = dict(job, run_attempt=1, conclusion="success", steps=passed)
    for steps, conclusion, expected in [
        (passed, "success", "verified"),
        (failed, "failure", "failed"),
        (passed, "failure", "unverified"),
        (passed[1:], "success", "unverified"),
        ([case], "success", "unverified"),
        (passed + [marker], "success", "unverified"),
        ([case, check, violation], "success", "unverified"),
        ([case, marker, violation], "success", "unverified"),
        ([case, check, marker, failed[2]], "success", "unverified"),
        (failed[:2], "failure", "unverified"),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        outcome = health.outcome([prior, current], name, 71, 2)
        row = health.assess(lang, tmp_path, spec, outcome)["requirements"]["CKSPEC-UPD-001"]
        assert row["status"] == expected
        if expected != "unverified":
            assert row["url"].endswith("/job/29")
