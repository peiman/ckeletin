"""Only a witnessed writer bypass and a challenged native check earn partial evidence."""
from subprocess import CompletedProcess

import pytest

from acceptance import injection
from scripts import family_health as health


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_injection_evidence_is_partial_and_attempt_bound(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-TEST-003", "level": "SHOULD"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    check = {"name": "Check dependency injection", "conclusion": "success"}
    marker = {"name": "Record TEST-003 partial evidence", "conclusion": "success"}
    prior = dict(job, run_attempt=1, conclusion="success", steps=[check, marker])
    for steps, conclusion, expected in [
        ([check, marker], "success", "partial"),
        ([check], "success", "unverified"),
        ([marker], "success", "unverified"),
        ([check, marker, marker], "success", "unverified"),
        ([check, check, marker], "success", "unverified"),
        ([check, dict(marker, conclusion="skipped")], "success", "unverified"),
        ([dict(check, conclusion="failure"), marker], "failure", "unverified"),
        ([check, marker], "failure", "unverified"),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        result = health.outcome([prior, current], name, 71, 2)
        row = health.assess(lang, tmp_path, spec, result)["requirements"]["CKSPEC-TEST-003"]
        assert row["status"] == expected
        if expected == "partial":
            assert row["url"].endswith("/job/29")
            assert "review" in row["reason"]


@pytest.mark.parametrize("code,log", [
    (0, "testing: warning: no tests to run"),
    (1, "--- FAIL: TestMockImports (0s)\ncompile failed"),
    (1, "--- FAIL: TestOther (0s)\nplanted"),
    (1, "--- FAIL: TestMockImports (0s)\nplanted\nplanted"),
    (0, "--- PASS: TestMockImports (0s)\nplanted"),
])
def test_unrelated_results_do_not_confirm_the_control(code, log):
    with pytest.raises(ValueError):
        injection.native_result(CompletedProcess([], code, log, ""), "TestMockImports", "planted")


@pytest.mark.parametrize("code,out,err", [
    (0, "", ""),
    (1, "", "compile failed"),
    (42, "", "unrelated error"),
    (42, "leaked", "TEST-003 writer bypassed\n"),
])
def test_bad_bypass_restores_source_without_credit(tmp_path, monkeypatch, code, out, err):
    relative, before, after = injection.BYPASS["go"]
    path = tmp_path / relative
    path.parent.mkdir(parents=True)
    path.write_text(before)
    marker = tmp_path / "marker"
    monkeypatch.setenv("GITHUB_OUTPUT", str(marker))
    monkeypatch.setattr(injection, "unpack", lambda *a: tmp_path)
    monkeypatch.setattr(injection, "go_imports", lambda project: None)

    def simulate(project, language):
        if path.read_text() == before:
            return CompletedProcess([], 0, '[{"command":"probe","status":"success","data":"first","error":null},'
                                           '{"command":"probe","status":"success","data":"second","error":null}]', "")
        assert path.read_text() == after
        return CompletedProcess([], code, out, err)

    monkeypatch.setattr(injection, "probe", simulate)
    with pytest.raises(ValueError, match="bypass"):
        injection.check("go", tmp_path)
    assert path.read_text() == before
    assert not marker.exists()
