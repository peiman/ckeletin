"""Publication must require successful current verification."""

import pytest

from acceptance import release_gate
from scripts import family_health as health


@pytest.mark.parametrize("job, change", [
    ("publish", {"needs": "build"}),
    ("publish", {"if": "always()"}),
    ("publish", {"if": "failure()"}),
    ("conform", {"continue-on-error": True}),
    ("conform", {"if": "false"}),
])
def test_fail_open_workflows_are_rejected(job, change):
    jobs = {"publish": {"needs": "conform"}, "conform": {}}
    release_gate.dependency("rust", jobs)
    jobs[job].update(change)
    with pytest.raises(release_gate.Violation):
        release_gate.dependency("rust", jobs)


def test_wrong_or_inconclusive_results_never_earn_credit():
    with pytest.raises(release_gate.Violation):
        release_gate.verdict("drift", 0, "PASSED", "drift")
    with pytest.raises(RuntimeError):
        release_gate.verdict("drift", 2, "tool not installed", "drift")
    with pytest.raises(release_gate.Violation):
        release_gate.verdict("control", 0, "verified nothing", "conform passed", positive=True)


@pytest.mark.parametrize("code, output", [
    (0, "PASSED but verified nothing"),
    (0, "Gate is a no-op. PASSED"),
    (0, "consumer repo — nothing to conform. PASSED"),
])
def test_skip_cannot_prove_a_positive_control(code, output):
    with pytest.raises(release_gate.Violation):
        release_gate.verdict("restored", code, output, "PASSED", positive=True)


def test_signal_exit_cannot_prove_refusal():
    with pytest.raises(RuntimeError):
        release_gate.verdict("drift", -9, "conform drift", "conform drift")


def test_only_a_deliberate_skip_counts_as_a_consumer_control():
    message = "subject: demo, verified nothing"
    release_gate.consumer_skip(0, message, "demo", "verified nothing")
    for code, output in [(0, "PASSED"), (1, message), (0, "subject: other, verified nothing")]:
        with pytest.raises(release_gate.Violation):
            release_gate.consumer_skip(code, output, "demo", "verified nothing")
    for code, output in [(-9, message), (127, "command not found")]:
        with pytest.raises(RuntimeError):
            release_gate.consumer_skip(code, output, "demo", "verified nothing")


@pytest.mark.parametrize("error", [AssertionError("setup failed"), release_gate.Violation("wrong command")])
def test_only_observed_violations_mark_failure(tmp_path, monkeypatch, error):
    def fail(*args):
        raise error

    path = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(release_gate, "exercise", fail)
    with pytest.raises(type(error)):
        release_gate.check("go", tmp_path)
    if isinstance(error, release_gate.Violation):
        assert path.read_text() == "enf009=failed\n"
    else:
        assert not path.exists()


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_release_gate_evidence_requires_the_current_attempt(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-ENF-009", "level": "MUST"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    case = {"name": "Confirm lifecycle and released updater cases", "conclusion": "success"}
    check = {"name": "Check release gate and conformance subject", "conclusion": "success"}
    marker = {"name": "Record ENF-009 verification", "conclusion": "success"}
    violation = {"name": "Record ENF-009 violation", "conclusion": "skipped"}
    owned = [{"name": "Check scaffold artifact ownership", "conclusion": "success"},
             {"name": "Record AGENT-007 verification", "conclusion": "success"},
             {"name": "Record AGENT-007 violation", "conclusion": "skipped"}]
    passed = [case, check, marker, violation] + owned
    failed = [dict(check, conclusion="failure"), dict(marker, conclusion="skipped"),
              dict(violation, conclusion="success")]
    prior = dict(job, run_attempt=1, conclusion="success", steps=passed)
    for steps, conclusion, expected in [
        (passed, "success", "verified"),
        ([case, dict(check, name="Check release conformance gate"), marker, violation] + owned,
         "success", "unverified"),
        (failed, "failure", "failed"),
        (passed, "failure", "unverified"),
        (passed[1:], "success", "unverified"),
        (passed[:4], "success", "unverified"),
        ([case], "success", "unverified"),
        (passed + [marker], "success", "unverified"),
        ([case, check, violation], "success", "unverified"),
        ([case, marker, violation], "success", "unverified"),
        ([case, check, marker, failed[2]], "success", "unverified"),
        (failed[:2], "failure", "unverified"),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        outcome = health.outcome([prior, current], name, 71, 2)
        row = health.assess(lang, tmp_path, spec, outcome)["requirements"]["CKSPEC-ENF-009"]
        assert row["status"] == expected
        if expected != "unverified":
            assert row["url"].endswith("/job/29")
