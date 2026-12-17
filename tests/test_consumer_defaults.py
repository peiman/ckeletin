"""Credit UPD-004 only for the completed project defaults observation."""

import json
from subprocess import CompletedProcess

import pytest

from acceptance import defaults
from scripts import family_health as health


def result(message=None):
    data = {"customers": ["123"]}
    error = {"code": "config", "message": message} if message else None
    body = {"command": "customer list", "status": "error" if error else "success",
            "data": None if error else data, "error": error}
    return CompletedProcess([], 1 if error else 0, json.dumps(body), "")


@pytest.mark.parametrize("response,expected,marker", [
    (result(), "reject", "failed"),
    (result(), "text", "failed"),
    (CompletedProcess([], 0, "OK\n", ""), "json", "failed"),
    (result("cannot open upd004_unknown"), "reject", None),
    (CompletedProcess([], 2, "", "panic: unknown option upd004_unknown"), "reject", None),
    (CompletedProcess([], -9, "", ""), "reject", None),
    (CompletedProcess([], 0, "unrelated", ""), "text", None),
    (result("unknown option upd004_unknown"), "reject", "verified"),
])
def test_distinguish_mismatch_from_inconclusive(tmp_path, monkeypatch, response, expected, marker):
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(defaults, "exercise", lambda *_: defaults.observe(response, expected))
    if marker == "verified":
        defaults.check("go", tmp_path)
    else:
        with pytest.raises(AssertionError):
            defaults.check("go", tmp_path)
    if marker:
        assert output.read_text() == f"upd004={marker}\n"
    else:
        assert not output.exists()


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_defaults_evidence_is_attempt_bound(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-UPD-004", "level": "MUST"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    check = {"name": "Check project defaults", "conclusion": "success"}
    marker = {"name": "Record UPD-004 verification", "conclusion": "success"}
    violation = {"name": "Record UPD-004 violation", "conclusion": "skipped"}
    passed = [check, marker, violation]
    failed = [dict(check, conclusion="failure"), dict(marker, conclusion="skipped"),
              dict(violation, conclusion="success")]
    prior = dict(job, run_attempt=1, conclusion="success", steps=passed)
    for steps, conclusion, expected in [
        (passed, "success", "verified"),
        (failed, "failure", "failed"),
        (passed, "failure", "unverified"),
        (passed + [marker], "success", "unverified"),
        ([check, violation], "success", "unverified"),
        ([marker, violation], "success", "unverified"),
        ([check, marker, failed[2]], "success", "unverified"),
        (failed[:2], "failure", "unverified"),
        ([], "success", "unverified"),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        outcome = health.outcome([prior, current], name, 71, 2)
        row = health.assess(lang, tmp_path, spec, outcome)["requirements"]["CKSPEC-UPD-004"]
        assert row["status"] == expected
        if expected != "unverified":
            assert row["url"].endswith("/job/29")
