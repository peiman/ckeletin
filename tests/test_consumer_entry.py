"""A template match and successful commands cannot establish design intent."""
from subprocess import CompletedProcess

import pytest

from acceptance import entry
from scripts import family_health as health


@pytest.mark.parametrize("language,output,code", [
    ("go", "testing: warning: no tests to run", 0),
    ("go", "--- FAIL: TestEntryOnlyBootstraps (0.01s)\ncompile failed", 1),
    ("go", "--- FAIL: Other (0.01s)\nARCH-006:", 1),
    ("rust", "running 0 tests", 0),
    ("rust", "test entry_only_bootstraps ... FAILED\nother error", 101),
    ("rust", "test other ... FAILED\nARCH-006:", 101),
    ("python", "null", 0),
    ("python", '["app/__main__.py: entry is missing"]', 0),
])
def test_unrelated_results_are_inconclusive(tmp_path, monkeypatch, language, output, code):
    monkeypatch.setattr(entry, "run", lambda *a, **kw: CompletedProcess([], code, output, ""))
    with pytest.raises(ValueError):
        entry.rejected(tmp_path, language)


def test_control_restores_source_after_a_miss(tmp_path, monkeypatch):
    path = tmp_path / "main.go"
    original = b"return output.Execute(cmd.RootCmd)\r\n"
    path.write_bytes(original)
    monkeypatch.setattr(entry, "rejected", lambda *a: False)
    controls = entry.ENTRIES["go"][2]
    with pytest.raises(ValueError, match="missed business"):
        entry.challenge(tmp_path, "go", path, controls, None)
    assert path.read_bytes() == original
    with pytest.raises(ValueError, match="Missing"):
        entry.challenge(tmp_path, "go", path, {}, None)


def test_customization_cannot_change_entry_or_earn_credit(tmp_path, monkeypatch):
    path = tmp_path / "main.go"
    path.write_text("original")
    marker = tmp_path / "marker"
    monkeypatch.setenv("GITHUB_OUTPUT", str(marker))
    monkeypatch.setattr(entry, "initialize", lambda *a: (tmp_path, None))
    monkeypatch.setattr(entry.golang, "customize", lambda project: path.write_text("changed"))
    with pytest.raises(ValueError, match="changed"):
        entry.check("go", tmp_path)
    assert not marker.exists()


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_entry_evidence_is_partial_and_attempt_bound(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-ARCH-006", "level": "MUST"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    check = {"name": "Check entry bootstrap", "conclusion": "success"}
    marker = {"name": "Record ARCH-006 partial evidence", "conclusion": "success"}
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
        row = health.assess(lang, tmp_path, spec, result)["requirements"]["CKSPEC-ARCH-006"]
        assert row["status"] == expected
        if expected == "partial":
            assert row["url"].endswith("/job/29")
            assert "review" in row["reason"]


def test_exit_edit_must_reach_the_running_program(tmp_path, monkeypatch):
    path = tmp_path / "main.go"
    path.write_text("os.Exit(run())")
    controls = {"status": ("os.Exit(run())", "os.Exit(run() + 1)"), "business": None, "config": None}
    monkeypatch.setattr(entry, "rejected", lambda *a: False)

    def wrong_exit(project, program, *args, code):
        assert code == 43
        assert path.read_text() == "os.Exit(run() + 1)"
        raise AssertionError("program still returned 42")

    monkeypatch.setattr(entry, "cli", wrong_exit)
    with pytest.raises(AssertionError, match="still returned 42"):
        entry.challenge(tmp_path, "go", path, controls, lambda project: ["demo"])
    assert path.read_text() == "os.Exit(run())"
