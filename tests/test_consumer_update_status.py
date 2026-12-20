"""Credit UPD-003 only for machine output matched to observed state."""

import json
from subprocess import CompletedProcess

import pytest

from acceptance import update_status as status
from acceptance.consumer import golang, python_cli, rust
from scripts import family_health as health


def result(data, code=0):
    return CompletedProcess([], code, json.dumps(data), "")


@pytest.mark.parametrize("adapter", [golang, python_cli, rust])
def test_comparison_requires_both_versions_and_a_boolean(adapter):
    def compare(**changes):
        data = dict(current="1.0.0", latest="1.0.1", update_available=True)
        data.update(changes)
        if adapter is python_cli:
            data = dict(command="check", status="success", data={"framework_update": data}, error=None)
        status.compare(result(data), adapter, "1.0.0", "1.0.1", True)

    compare()
    empty = {} if adapter is not python_cli else dict(command="check", status="success", data={}, error=None)
    with pytest.raises(status.Violation):
        status.compare(result(empty), adapter, "1.0.0", "1.0.1", True)
    for change in ({"current": "0.9.9"}, {"latest": "1.0.0"}, {"update_available": 1}):
        with pytest.raises(status.Violation):
            compare(**change)


@pytest.mark.parametrize("field", ["upstream_revision", "target_revision"])
def test_revision_must_name_the_observed_commit(field):
    expected = "a" * 40
    status.require_revision({field: expected}, field, expected)
    for wrong in ("main", expected[:8], "b" * 40, None):
        with pytest.raises(status.Violation):
            status.require_revision({field: wrong}, field, expected)
    # This family extension is not a mandatory field in spec 0.17.1.
    with pytest.raises(status.MissingRevision):
        status.require_revision({}, field, expected)


@pytest.mark.parametrize("adapter", [golang, rust])
def test_stop_requires_explicit_fields_even_when_their_values_are_false_or_null(adapter):
    report = {"status": "stopped", "reason": "uncommitted", "from": "1.0.0", "to": None,
              "committed": False, "kept": False, "discarded": False}

    def check(data):
        proc = CompletedProcess([], 1, "CKELETIN_UPDATE_RESULT=" + json.dumps(data), "")
        status.outcome(proc, adapter, "stopped", "1.0.0", "1.0.0", reason="uncommitted")

    check(report)
    missing = CompletedProcess([], 0, "updated", "")
    with pytest.raises(status.Violation):
        status.outcome(missing, adapter, "updated", "1.0.0", "1.0.1")
    with pytest.raises(status.Violation):
        check(dict(report, reason="unknown_ref"))
    for field in report:
        with pytest.raises(status.Violation):
            check({key: value for key, value in report.items() if key != field})


def test_stop_cannot_be_inferred_from_prose():
    error = {"code": "update_stopped", "message": "stopped: committed local framework difference"}
    body = dict(command="update", status="error", data=None, error=error)
    with pytest.raises(status.Violation):
        status.outcome(result(body, 1), python_cli, "stopped", "1.0.0", "1.0.0")


def test_replay_did_not_keep_a_new_replacement():
    data = dict(before="1.0.0", after="1.0.0", kept=True, discarded=False, stopped=False)
    body = dict(command="update", status="success", data=data, error=None)
    with pytest.raises(status.Violation):
        status.outcome(result(body), python_cli, "up_to_date", "1.0.0", "1.0.0")


@pytest.mark.parametrize("error", [AssertionError("build failed"), status.Violation("wrong version")])
def test_only_confirmed_mismatches_mark_failure(tmp_path, monkeypatch, error):
    def fail(*args):
        raise error

    path = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(status, "exercise", fail)
    with pytest.raises(type(error)):
        status.check("go", tmp_path)
    if isinstance(error, status.Violation):
        assert path.read_text() == "upd003=failed\n"
    else:
        assert not path.exists()


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_status_evidence_requires_the_current_attempt(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-UPD-003", "level": "SHOULD"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    case = {"name": "Confirm lifecycle and released updater cases", "conclusion": "success"}
    check = {"name": "Check update status and resolved revisions", "conclusion": "success"}
    marker = {"name": "Record UPD-003 verification", "conclusion": "success"}
    violation = {"name": "Record UPD-003 violation", "conclusion": "skipped"}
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
        ([case, dict(check, name="Check machine-readable update status"), marker, violation], "success", "unverified"),
        ([case, check, marker, failed[2]], "success", "unverified"),
        (failed[:2], "failure", "unverified"),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        outcome = health.outcome([prior, current], name, 71, 2)
        row = health.assess(lang, tmp_path, spec, outcome)["requirements"]["CKSPEC-UPD-003"]
        assert row["status"] == expected
        if expected != "unverified":
            assert row["url"].endswith("/job/29")
