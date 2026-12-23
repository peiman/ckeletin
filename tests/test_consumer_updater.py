"""UPD-002 needs the default branch probe and the lifecycle baseline control."""

import json
from subprocess import CompletedProcess

import pytest

from acceptance import updater, update_status
from acceptance.consumer import golang, python_cli, rust
from scripts import family_health as health


def result(adapter, before, after, discarded, revision=...):
    data = {"discarded": discarded, "kept": True}
    if revision is not ...:
        data["target_revision"] = revision
    if adapter is python_cli:
        data.update(before=before, after=after, stopped=False)
        text = json.dumps({"data": data})
    else:
        data.update({"from": before, "to": after})
        text = "CKELETIN_UPDATE_RESULT=" + json.dumps(data)
    return CompletedProcess([], 0, text, "")


@pytest.mark.parametrize("adapter", [golang, python_cli, rust])
def test_report_uses_actual_versions_and_discard(adapter):
    def verify(before, after, discarded):
        updater.report(result(adapter, before, after, discarded), adapter, "1.0.0", "1.0.1", True)

    verify("1.0.0", "1.0.1", True)
    with pytest.raises(updater.Violation):
        verify("1.0.1", "1.0.1", True)
    with pytest.raises(updater.Violation):
        verify("1.0.0", "v8.7.6", True)
    with pytest.raises(updater.Violation):
        verify("1.0.0", "1.0.1", False)


@pytest.mark.parametrize("adapter", [golang, python_cli, rust])
@pytest.mark.parametrize("actual", [..., None, "", 42, "b" * 40, "a" * 40])
def test_correct_versions_still_require_the_selected_commit(adapter, actual):
    expected = "a" * 40
    receipt = result(adapter, "1.0.0", "1.0.1", False, actual)

    def verify():
        updater.report(receipt, adapter, "1.0.0", "1.0.1", False, expected)

    if actual is ...:
        with pytest.raises(update_status.MissingRevision):
            verify()
    elif actual == expected:
        verify()
    else:
        with pytest.raises(updater.Violation, match=expected):
            verify()


@pytest.mark.parametrize("adapter", [golang, python_cli, rust])
@pytest.mark.parametrize("raw", ["{", "null", "[]", ""])
def test_unreadable_receipt_cannot_verify_or_prove_an_incorrect_install(adapter, raw):
    text = raw if adapter is python_cli else "CKELETIN_UPDATE_RESULT=" + raw
    with pytest.raises(AssertionError, match="receipt") as error:
        updater.report(CompletedProcess([], 0, text, ""), adapter, "1.0", "1.1", False, "a" * 40)
    assert not isinstance(error.value, updater.Violation)


@pytest.mark.parametrize("error", [AssertionError("build failed"), updater.Violation("wrong version")])
def test_only_confirmed_mismatches_mark_failure(tmp_path, monkeypatch, error):
    def fail(*args):
        raise error

    path = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(updater, "exercise", fail)
    with pytest.raises(type(error)):
        updater.check("go", tmp_path)
    if isinstance(error, updater.Violation):
        assert path.read_text() == "upd002=failed\n"
    else:
        assert not path.exists()


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_update_evidence_needs_both_controls_on_this_attempt(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-UPD-002", "level": "MUST"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    case = {"name": "Confirm lifecycle and released updater cases", "conclusion": "success"}
    check = {"name": "Check framework update contract and consumer gate", "conclusion": "success"}
    marker = {"name": "Record UPD-002 verification", "conclusion": "success"}
    violation = {"name": "Record UPD-002 violation", "conclusion": "skipped"}
    passed = [case, check, marker, violation]
    failed = [dict(check, conclusion="failure"), dict(marker, conclusion="skipped"),
              dict(violation, conclusion="success")]
    prior = dict(job, run_attempt=1, conclusion="success", steps=passed)
    for steps, conclusion, expected in [
        (passed, "success", "verified"),
        ([case, dict(check, name="Check framework update contract"), marker, violation], "success", "unverified"),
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
        row = health.assess(lang, tmp_path, spec, outcome)["requirements"]["CKSPEC-UPD-002"]
        assert row["status"] == expected
        if expected == "verified":
            assert "consumer gate" in row["reason"]
        if expected != "unverified":
            assert row["url"].endswith("/job/29")


@pytest.mark.parametrize("language,path", [
    ("go", "main.go"), ("rust", "crates/cli/src/main.rs"), ("python", "app/__main__.py"),
])
@pytest.mark.parametrize("code,diagnostic", [
    (0, "consumerPreviewProbe"), (1, "build failed"), (-9, "consumerPreviewProbe"),
    (1, "consumerPreviewProbe"),
])
def test_preview_needs_evidence_from_working_copy(tmp_path, monkeypatch, language, path, code, diagnostic):
    entry = tmp_path / path
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_bytes(b"original\r\n")
    monkeypatch.setattr(updater, "snapshot", lambda project: entry.read_bytes())

    def assert_same(project, before):
        assert before == entry.read_bytes() and b"consumerPreviewProbe" in before

    def preview(project, upstream, mode, ref):
        assert mode == "preview" and ref is None
        assert b"consumerPreviewProbe" in entry.read_bytes()
        return CompletedProcess([], code, "", diagnostic)

    monkeypatch.setattr(updater, "preserve", assert_same)
    monkeypatch.setattr(updater.ADAPTERS[language], "update", preview)
    if code == 1 and diagnostic == "consumerPreviewProbe":
        updater.challenge_consumer(language, tmp_path, None)
    else:
        with pytest.raises(AssertionError):
            updater.challenge_consumer(language, tmp_path, None)
    assert entry.read_bytes() == b"original\r\n"


@pytest.mark.parametrize("code,diagnostic", [(0, "policyDeclined"), (1, "build failure"), (-9, "policyDeclined")])
def test_gate_requires_specific_refusal_and_restores_fixture(tmp_path, monkeypatch, code, diagnostic):
    project = tmp_path / "consumer"
    (project / "app").mkdir(parents=True)
    config = project / "ckeletin-project.toml"
    config.write_bytes(b"[defaults]\r\n")
    monkeypatch.setattr(updater, "snapshot", lambda project: None)
    monkeypatch.setattr(updater, "preserve", lambda *args: None)

    def preview(project, upstream, mode, ref):
        assert mode == "preview"
        assert b"compatibility.gates" in config.read_bytes()
        return CompletedProcess([], code, "", diagnostic)

    monkeypatch.setattr(python_cli, "update", preview)
    with pytest.raises(AssertionError):
        updater.challenge_gate("python", project, tmp_path)
    assert config.read_bytes() == b"[defaults]\r\n"
    assert not (project / "app/preview_policy.py").exists()
    assert not (project / "policy.txt").exists()
