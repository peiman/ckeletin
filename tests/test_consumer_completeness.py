"""Generator evidence requires a specific observation in the current attempt."""

from subprocess import CompletedProcess

import pytest

from acceptance import completeness, proof, publication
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


@pytest.mark.parametrize("probe,key", [(completeness, "enf005"), (publication, "enf010"),
                                      (proof, "enf006"), (proof, "enf008")])
@pytest.mark.parametrize("violation", [False, True])
def test_only_observed_violations_mark_failure(tmp_path, monkeypatch, probe, key, violation):
    error = probe.Violation("wrong result") if violation else RuntimeError("setup failed")

    def fail(*args):
        raise error

    path = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(probe, "exercise", fail)
    with pytest.raises(type(error)):
        if probe is proof:
            probe.check("go", "ENF-" + key[-3:], tmp_path)
        else:
            probe.check("go", tmp_path)
    if violation:
        assert path.read_text() == f"{key}=failed\n"
    else:
        assert not path.exists()


@pytest.mark.parametrize("rule,step", [("ENF-004", "Check enforcement audit"),
                                       ("ENF-005", "Check generator completeness"),
                                       ("ENF-006", "Check violation proof"),
                                       ("ENF-008", "Check dangling anchors"),
                                       ("ENF-010", "Check published reports")])
@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_generator_evidence_requires_the_current_attempt(tmp_path, lang, rule, step):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": f"CKSPEC-{rule}", "level": "MUST"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    case = {"name": "Confirm lifecycle and released updater cases", "conclusion": "success"}
    check = {"name": step, "conclusion": "success"}
    partial = rule in {"ENF-004", "ENF-006", "ENF-008"}
    # Other rules also have static evidence from inspecting the published report.
    fallback = "unverified" if rule == "ENF-004" else "partial"
    label = "partial evidence" if partial else "verification"
    marker = {"name": f"Record {rule} {label}", "conclusion": "success"}
    violation = {"name": f"Record {rule} violation", "conclusion": "skipped"}
    passed = [case, check, marker, violation]
    failed = [dict(check, conclusion="failure"), dict(marker, conclusion="skipped"),
              dict(violation, conclusion="success")]
    prior = dict(job, run_attempt=1, conclusion="success", steps=passed)
    for steps, conclusion, expected in [
        (passed, "success", "partial" if partial else "verified"),
        (failed, "failure", "failed"),
        (passed, "failure", fallback),
        (passed[1:], "success", fallback),
        ([case], "success", fallback),
        (passed + [marker], "success", fallback),
        ([case, check, violation], "success", fallback),
        ([case, marker, violation], "success", fallback),
        ([case, check, marker, failed[2]], "success", fallback),
        (failed[:2], "failure", fallback),
        (passed + [check], "success", fallback),
        ([case, dict(check, conclusion="skipped"), marker, violation], "success", fallback),
        ([case, check, dict(marker, conclusion="skipped"), violation], "success", fallback),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        outcome = health.outcome([prior, current], name, 71, 2)
        row = health.assess(lang, tmp_path, spec, outcome)["requirements"][f"CKSPEC-{rule}"]
        assert row["status"] == expected
        if expected == "failed" or (steps == passed and conclusion == "success"):
            assert row["url"].endswith("/job/29")
        else:
            assert not row.get("url")


def test_proof_refusal_is_specific_and_preserves_every_output():
    before = {"json": b"old", "markdown": b"old"}
    refusal = CompletedProcess([], 1, "", f"{proof.TARGET}: missing symbol real.py::AbsentProof")
    expected = ("real.py", "AbsentProof")
    proof.refused(refusal, expected, before, before)
    for reason in ("compile error", f"{proof.TARGET}: missing file real.py", "other: real.py::AbsentProof"):
        with pytest.raises(RuntimeError):
            proof.refused(CompletedProcess([], 1, "", reason), expected, before, before)
    with pytest.raises(proof.Violation):
        proof.refused(CompletedProcess([], 0, "", ""), expected, before, before)
    with pytest.raises(proof.Violation):
        proof.refused(refusal, expected, before, {"json": b"old"})
