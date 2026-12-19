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
    policy = {"name": "Record TEST-003 local policy finding", "conclusion": "skipped"}
    prior = dict(job, run_attempt=1, conclusion="success", steps=[check, marker, policy])
    for steps, conclusion, expected in [
        ([check, marker, policy], "success", "partial"),
        ([check, marker], "success", "unverified"),
        ([check, marker, dict(policy, conclusion="success")], "success", "unverified"),
        ([check, policy], "success", "unverified"),
        ([marker, policy], "success", "unverified"),
        ([check, marker, marker, policy], "success", "unverified"),
        ([check, check, marker, policy], "success", "unverified"),
        ([check, dict(marker, conclusion="skipped"), policy], "success", "unverified"),
        ([dict(check, conclusion="failure"), marker, policy], "failure", "unverified"),
        ([check, marker, policy], "failure", "unverified"),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        result = health.outcome([prior, current], name, 71, 2)
        row = health.assess(lang, tmp_path, spec, result)["requirements"]["CKSPEC-TEST-003"]
        assert row["status"] == expected
        if expected == "partial":
            assert row["url"].endswith("/job/29")
            assert "review" in row["reason"]
            assert {"go": "_test.go", "rust": "Cargo.lock", "py": "tests/"}[lang] in row["reason"]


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


def test_local_policy_finding_needs_review_and_never_earns_credit(tmp_path):
    name = "Consumer (python)"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-TEST-003", "level": "SHOULD"}]}
    check = {"name": "Check dependency injection", "conclusion": "failure"}
    partial = {"name": "Record TEST-003 partial evidence", "conclusion": "skipped"}
    policy = {"name": "Record TEST-003 local policy finding", "conclusion": "success"}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed", "conclusion": "failure"}
    for steps, finding in [
        ([check, partial, policy], True),
        ([check, partial], False),
        ([check, partial, policy, policy], False),
        ([check, dict(partial, conclusion="success"), policy], False),
        ([dict(check, conclusion="success"), partial, policy], False),
    ]:
        result = health.outcome([dict(job, steps=steps)], name, 71, 2)
        row = health.assess("py", tmp_path, spec, result)["requirements"]["CKSPEC-TEST-003"]
        assert row["status"] == "unverified"
        assert ("local policy" in row["reason"]) == finding
        if finding:
            assert row["url"].endswith("/job/29") and "review" in row["reason"]


@pytest.mark.parametrize("name,diagnostic,failed", [
    ("TestMockImports", "cmd/io_test.go:3:8: TEST-003 mock import go.uber.org/mock/gomock",
     "--- FAIL: TestMockImports (0s)"),
    ("workspace_uses_no_known_mock_packages", 'TEST-003 mock packages: ["mockall", "wiremock"]',
     "test workspace_uses_no_known_mock_packages ... FAILED"),
])
def test_only_named_pin_rejections_flag_policy(name, diagnostic, failed):
    result = CompletedProcess([], 1, failed, "\n" + diagnostic)
    with pytest.raises(injection.LocalPolicyFinding):
        injection.native_result(result, name)
    # The same diagnostic in a planted control is expected, never a finding on the pin.
    injection.native_result(result, name, diagnostic)
    with pytest.raises(ValueError):
        injection.native_result(CompletedProcess([], 1, failed, "compilation failed"), name)


@pytest.mark.parametrize("report,error", [
    ('["tests/test_io.py:2: mock framework import"]', injection.LocalPolicyFinding),
    ('["failed to parse tests/test_io.py"]', ValueError),
    ('{"error":"tool missing"}', ValueError),
])
def test_only_a_recognized_pin_finding_emits_policy(tmp_path, monkeypatch, report, error):
    marker = tmp_path / "marker"
    monkeypatch.setenv("GITHUB_OUTPUT", str(marker))
    monkeypatch.setattr(injection, "unpack", lambda *a: tmp_path)
    monkeypatch.setattr(injection, "run", lambda *a: CompletedProcess([], 0, report, ""))
    observed = []
    monkeypatch.setattr(injection, "writers", lambda *a: observed.append(a))
    with pytest.raises(error):
        injection.check("python", tmp_path)
    assert observed == [(tmp_path, "python")]
    if error is injection.LocalPolicyFinding:
        assert marker.read_text() == "test003=policy\n"
    else:
        assert not marker.exists()


def test_writer_must_work_again_after_restoration(tmp_path, monkeypatch):
    relative, before, _ = injection.BYPASS["python"]
    path = tmp_path / relative
    path.parent.mkdir()
    path.write_text(before)
    good = '[{"command":"probe","status":"success","data":"first","error":null},' \
           '{"command":"probe","status":"success","data":"second","error":null}]'
    results = iter([CompletedProcess([], 0, good, ""),
                    CompletedProcess([], 42, "", "TEST-003 writer bypassed\n"),
                    CompletedProcess([], 1, "", "still broken")])
    monkeypatch.setattr(injection, "probe", lambda *a: next(results))
    with pytest.raises(ValueError, match="still broken"):
        injection.writers(tmp_path, "python")
    assert path.read_text() == before
