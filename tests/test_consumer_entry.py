"""A template match and successful commands cannot establish design intent."""
import json
from subprocess import CompletedProcess

import pytest

from acceptance import entry
from scripts import family_health as health


@pytest.mark.parametrize("language,output,code", [
    ("go", "testing: warning: no tests to run", 0),
    ("go", "log: --- PASS: TestEntryOnlyBootstraps (0.03s)\ntesting: warning: no tests to run", 0),
    ("rust", "warning: test entry_only_bootstraps ... ok\nrunning 0 tests", 0),
    ("python", '["app/__main__.py: ARCH-006 failed to inspect file"]', 0),
    ("python", '["app/__main__.py: ARCH-0060"]', 0),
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
        entry.challenge(tmp_path, "go", path, controls, None, None)
    assert path.read_bytes() == original
    with pytest.raises(ValueError, match="Missing"):
        entry.challenge(tmp_path, "go", path, {}, None, None)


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
    controls = {"status": ("os.Exit(run())", "os.Exit(run() + 1)"), "business": None, "config": None, "discard": None}
    monkeypatch.setattr(entry, "rejected", lambda *a: False)

    def wrong_exit(project, program, *args, code):
        assert code == 43
        assert path.read_text() == "os.Exit(run() + 1)"
        raise AssertionError("program still returned 42")

    monkeypatch.setattr(entry, "cli", wrong_exit)
    with pytest.raises(AssertionError, match="still returned 42"):
        entry.challenge(tmp_path, "go", path, controls, lambda project: ["demo"], None)
    assert path.read_text() == "os.Exit(run())"


def test_python_uses_the_static_gate(tmp_path, monkeypatch):
    def run(project, python, flag, script):
        assert "static_failures" in script and "entry_is_bootstrap" not in script
        return CompletedProcess([], 0, '["app/__main__.py: ARCH-006 expects entry() to return dispatch.main() '
                                'and the __main__ guard to raise SystemExit(entry())"]', "")

    monkeypatch.setattr(entry, "run", run)
    assert entry.rejected(tmp_path, "python")


@pytest.mark.parametrize("language,output,code", [
    ("go", "--- PASS: TestEntryOnlyBootstraps (0.01s)\n--- SKIP: TestEntryOnlyBootstraps (0.01s)", 0),
    ("go", "--- PASS: TestEntryOnlyBootstraps (0.01s)\nARCH-006: failed", 0),
    ("rust", "test entry_only_bootstraps ... ok\ntest entry_only_bootstraps ... ignored", 0),
    ("go", "--- FAIL: TestEntryOnlyBootstraps (0.01s)\nARCH-006: failed", 2),
    ("rust", "test entry_only_bootstraps ... FAILED\nARCH-006: failed", 1),
    ("rust", "test entry_only_bootstraps ... FAILED\nARCH-006: expected a single binary", 101),
    ("go", "--- FAIL: TestEntryOnlyBootstraps (0.01s)\nARCH-006: missing file", 1),
])
def test_ambiguous_or_unexpected_results_are_inconclusive(tmp_path, monkeypatch, language, output, code):
    monkeypatch.setattr(entry, "run", lambda *a, **kw: CompletedProcess([], code, output, ""))
    with pytest.raises(ValueError):
        entry.rejected(tmp_path, language)


def test_native_guard_must_accept_a_comment_and_recover(tmp_path, monkeypatch):
    path = tmp_path / "main.go"
    original = b"func main() { os.Exit(run()) }\r\n"
    path.write_bytes(original)
    monkeypatch.setattr(entry, "rejected", lambda *a: b"//" in path.read_bytes())
    with pytest.raises(ValueError, match="comment"):
        entry.enforcement(tmp_path, "go", path, lambda p: None)
    assert path.read_bytes() == original
    results = iter([False, True])
    monkeypatch.setattr(entry, "rejected", lambda *a: next(results))
    with pytest.raises(ValueError, match="restored"):
        entry.enforcement(tmp_path, "go", path, lambda p: None)
    assert path.read_bytes() == original


def test_rust_cannot_pass_by_reading_an_unused_main(tmp_path, monkeypatch):
    manifest = tmp_path / "Cargo.toml"
    before = b'[package]\nname = "cli"\n[[bin]]\npath = "src/main.rs"\n'
    manifest.write_bytes(before)
    path = tmp_path / "src/main.rs"
    path.parent.mkdir()
    original = b'fn main() { std::process::exit(commands::run()); }\n'
    path.write_bytes(original)
    alternate = path.with_name("application.rs")

    def only_old_main(*args):
        assert path.read_bytes() == original
        return False

    def cli(project, program, *args, code):
        assert code in (42, 43)
        assert alternate.read_bytes() == original.replace(b"));", b"))" if code == 42 else b") + 1)")
        assert 'path = "src/application.rs"' in manifest.read_text()
        return {"command": "customer validate"}

    monkeypatch.setattr(entry, "rejected", only_old_main)
    monkeypatch.setattr(entry, "cli", cli)
    with pytest.raises(ValueError, match="relocated"):
        entry.relocated_rust(tmp_path, path, lambda p: None)
    assert path.read_bytes() == original and manifest.read_bytes() == before and not alternate.exists()


@pytest.mark.parametrize("lang", ["go", "rust", "py"])
def test_enforcement_requires_its_own_current_observation(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-ENF-001", "level": "MUST"}]}
    job = dict(name=name, id=1, run_id=7, run_attempt=2, status="completed", conclusion="success")
    steps = [dict(name=label, conclusion="success") for label in (
        "Confirm lifecycle and released updater cases", "Check entry bootstrap", "Record ARCH-006 partial evidence",
        "Record ENF-001 partial evidence")]

    def grade(steps, **changes):
        live = health.outcome([dict(job, steps=steps, **changes)], name, 7, 2)
        return health.assess(lang, tmp_path, spec, live)["requirements"]["CKSPEC-ENF-001"]

    row = grade(steps)
    assert row["status"] == "partial" and "review" in row["reason"].lower()
    legacy = dict(steps[0], name="Confirm lifecycle cases")
    assert grade([legacy] + steps[1:])["status"] == "unverified"
    assert grade([legacy] + steps + [steps[0]])["status"] == "unverified"
    assert grade(steps, run_attempt=1)["status"] == "unverified"
    assert grade(steps, conclusion="failure")["status"] == "unverified"
    for i, step in enumerate(steps):
        assert grade(steps[:i] + steps[i+1:])["status"] == "unverified"
        assert grade(steps + [step])["status"] == "unverified"
        assert grade(steps[:i] + [dict(step, conclusion="skipped")] + steps[i+1:])["status"] == "unverified"


@pytest.mark.parametrize("code,status,stderr,message", [
    (42, "error", "", "invalid ID"),
    (0, "success", "", "invalid ID"),
    (0, "error", "unexpected diagnostic", "invalid ID"),
    (0, "error", "", ""),
    (0, "error", "", "audit disk unavailable"),
])
def test_discard_requires_a_real_error_with_success_exit(tmp_path, monkeypatch, code, status, stderr, message):
    response = {"command": "customer validate", "data": None, "status": status, "error": {"message": message}}
    monkeypatch.setattr(entry, "run", lambda *a, **kw: CompletedProcess([], code, json.dumps(response), stderr))
    baseline = dict(response, status="error", error={"message": "invalid ID"})
    with pytest.raises(ValueError, match="discard"):
        entry.expect_discarded(tmp_path, lambda project: ["demo"], baseline)


def test_native_guard_must_reject_discard_even_after_detecting_arithmetic(tmp_path, monkeypatch):
    path = tmp_path / "main.go"
    original = b"os.Exit(run())\r\n"
    path.write_bytes(original)
    controls = entry.ENTRIES["go"][2]
    monkeypatch.setattr(entry, "rejected", lambda *a: b"+ 1" in path.read_bytes())
    monkeypatch.setattr(entry, "expect_status", lambda *a: None)
    monkeypatch.setattr(entry, "expect_discarded", lambda *a: None)
    with pytest.raises(ValueError, match="missed discard"):
        ordered = {k: controls[k] for k in ("status", "discard", "business", "config")}
        entry.challenge(tmp_path, "go", path, ordered, None, None)
    assert path.read_bytes() == original
