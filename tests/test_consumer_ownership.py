"""Credit ownership only for current, complete, diagnostic checks."""

from subprocess import CompletedProcess

import pytest

from acceptance import ownership
from scripts import family_health as health


def test_upstream_only_and_generated_artifacts_cannot_survive():
    for language, name in (("go", "docs/benchmarks.md"), ("rust", "docs/plans/feature.md"),
                           ("python", "RESULTS.md"), ("python", "conformance-report.json")):
        with pytest.raises(ownership.Violation, match=name):
            ownership.inventory(language, {name}, {name})


def test_unknown_artifact_is_inconclusive_and_owned_files_survive():
    with pytest.raises(ValueError, match="DECISIONS.md"):
        ownership.inventory("go", {"DECISIONS.md"}, {"DECISIONS.md"})
    with pytest.raises(ownership.Violation, match="AGENTS.md"):
        ownership.inventory("rust", {"AGENTS.md"}, set())
    with pytest.raises(ownership.Violation, match="framework/conform.py"):
        ownership.inventory("python", {"framework/conform.py"}, set())


def test_noop_must_identify_the_subject_and_cannot_claim_verification():
    for text in ("", "verified nothing", "conform subject: ckeletin-py", "conform subject: demo; verified"):
        with pytest.raises(ownership.Violation):
            ownership.announce(CompletedProcess([], 0, text, ""), "conform subject: demo", "verified nothing")
    with pytest.raises(AssertionError) as error:
        ownership.announce(CompletedProcess([], -9, "", ""), "demo", "verified nothing")
    assert not isinstance(error.value, ownership.Violation)


@pytest.mark.parametrize("error", [AssertionError("setup failed"), ownership.Violation("wrong command")])
def test_only_observed_violations_mark_failure(tmp_path, monkeypatch, error):
    def fail(*args):
        raise error

    path = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(ownership, "exercise", fail)
    with pytest.raises(type(error)):
        ownership.check("go", tmp_path)
    if isinstance(error, ownership.Violation):
        assert path.read_text() == "agent007=failed\n"
    else:
        assert not path.exists()


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_ownership_evidence_requires_the_current_attempt(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-AGENT-007", "level": "MUST"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    case = {"name": "Confirm lifecycle and released updater cases", "conclusion": "success"}
    check = {"name": "Check scaffold artifact ownership", "conclusion": "success"}
    marker = {"name": "Record AGENT-007 verification", "conclusion": "success"}
    violation = {"name": "Record AGENT-007 violation", "conclusion": "skipped"}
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
        row = health.assess(lang, tmp_path, spec, outcome)["requirements"]["CKSPEC-AGENT-007"]
        assert row["status"] == expected
        if expected != "unverified":
            assert row["url"].endswith("/job/29")
