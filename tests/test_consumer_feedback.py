"""Feedback must distinguish missing, stale and misattributed signals."""

import pytest

from acceptance import feedback
from scripts import family_health as health


def test_independent_signal_checks():
    row = {"id": feedback.TARGET, "signals": ["missing-check"], "reason": "check missing"}
    feedback.inspect_rows([row], ["missing-check"], {})
    for malformed in (None, [], [row, row], [dict(row, id="wrong")], [dict(row, reason=" ")],
                      [dict(row, signals=["review-enforcement"])], [dict(row, signals=["missing-check"] * 2)]):
        with pytest.raises(feedback.Violation):
            feedback.inspect_rows(malformed, ["missing-check"], {})
    with pytest.raises(feedback.Violation):
        feedback.inspect_rows([row], [], {})
    with pytest.raises(feedback.Violation):
        feedback.inspect_rows([], [], {"unrelated": row})


@pytest.mark.parametrize("error", [AssertionError("setup failed"), feedback.Violation("wrong command")])
def test_only_observed_violations_mark_failure(tmp_path, monkeypatch, error):
    def fail(*args):
        raise error

    path = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(feedback, "exercise", fail)
    with pytest.raises(type(error)):
        feedback.check("go", tmp_path)
    if isinstance(error, feedback.Violation):
        assert path.read_text() == "enf007=failed\n"
    else:
        assert not path.exists()


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_feedback_evidence_requires_the_current_attempt(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-ENF-007", "level": "SHOULD"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    case = {"name": "Confirm lifecycle and released updater cases", "conclusion": "success"}
    check = {"name": "Check automatic feedback signals", "conclusion": "success"}
    marker = {"name": "Record ENF-007 verification", "conclusion": "success"}
    violation = {"name": "Record ENF-007 violation", "conclusion": "skipped"}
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
        row = health.assess(lang, tmp_path, spec, outcome)["requirements"]["CKSPEC-ENF-007"]
        assert row["status"] == expected
        if expected != "unverified":
            assert row["url"].endswith("/job/29")


def test_honor_control_sets_local_coverage_without_changing_report_fields():
    fields = {"enforcement_level": "honor-system", "violation_tests": []}
    native = feedback.mapping_fields("python", fields)
    assert native == {**fields, "coverage": "honor-system"}
    assert "coverage" not in fields
    for language in ("rust", "go"):
        assert feedback.mapping_fields(language, fields) == fields
    structural = {"enforcement_level": "structural"}
    assert feedback.mapping_fields("python", structural) == structural


def test_every_schema_level_gets_a_generator_control():
    from scripts.schema import enum_values
    cases = list(feedback.level_cases())
    assert {name for name, _, _ in cases} == enum_values("enforcement_level")
    for level, fields, signals in cases:
        assert fields["enforcement_level"] == level
        assert signals == ([] if level in {"compile-time", "structural"} else ["review-enforcement"])


def test_ladder_and_enum_must_agree_before_probing_generators():
    levels = [name for name, _, _ in feedback.level_cases()]
    text = "; ".join(f"({n}) {name}" for n, name in enumerate(levels, 1))
    assert feedback.ladder_levels(text, levels[::-1]) == levels
    for changed in (levels[:-1], levels + [levels[-1]], [*levels[:-1], "design"]):
        with pytest.raises(ValueError, match="ENF-002"):
            feedback.ladder_levels(text, changed)
    for changed in (text.replace("(2)", "(3)"), text.replace("test", "design"),
                    text.replace("structural", "compile-time"), text + "; (9) extra"):
        with pytest.raises(ValueError, match="ENF-002"):
            feedback.ladder_levels(changed, levels)


def test_ladder_credit_needs_current_prose_check_and_round_trips(tmp_path):
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-ENF-002", "level": "SHOULD"}]}
    job = {"name": "Consumer (go)", "id": 29, "run_id": 71, "run_attempt": 2,
           "status": "completed", "conclusion": "success"}
    steps = [{"name": name, "conclusion": "success"} for name in (
        "Confirm lifecycle and released updater cases", "Check automatic feedback signals",
        "Record ENF-007 verification", "Record ENF-002 partial evidence")]
    steps.append({"name": "Record ENF-007 violation", "conclusion": "skipped"})

    def status(record):
        observation = health.outcome([dict(job, steps=record)], job["name"], 71, 2)
        return health.assess("go", tmp_path, spec, observation)["requirements"]["CKSPEC-ENF-002"]["status"]

    assert status(steps) == "partial"
    for index in range(len(steps)):
        assert status(steps[:index] + steps[index + 1:]) == "unverified"
    assert status(steps + [steps[3]]) == "unverified"
