"""AGENT-001 and AGENT-003. Check the project guide and pointers to it."""

import pytest

from scripts.evidence import assess


def verdict(root):
    rule = {"id": "CKSPEC-AGENT-003", "level": "SHOULD"}
    result = assess("go", root, {"requirements": [rule], "content_sha256": "a" * 64}, None)
    return result["requirements"][rule["id"]]


def test_optional_or_unrecognized_references_do_not_earn_credit(tmp_path):
    (tmp_path / "AGENTS.md").write_text("Project knowledge")
    assert verdict(tmp_path)["status"] == "unverified"
    (tmp_path / "CLAUDE.md").write_text("See the guide named AGENTS.md")
    assert verdict(tmp_path)["status"] == "unverified"


@pytest.mark.parametrize("name,link", [
    ("CLAUDE.md", "@AGENTS.md"),
    (".cursorrules", "[Guide](./AGENTS.md)"),
    (".github/copilot-instructions.md", "[AGENTS.md](../AGENTS.md)"),
    ("GEMINI.md", "[Project](AGENTS.md#commands)"),
])
def test_each_present_provider_needs_a_working_pointer(tmp_path, name, link):
    guide = tmp_path / "AGENTS.md"
    guide.write_text("# Commands")
    path = tmp_path / name
    path.parent.mkdir(exist_ok=True)
    (tmp_path / "CLAUDE.md").write_text("@AGENTS.md")
    path.write_text(link)
    assert verdict(tmp_path)["status"] == "partial"
    for broken in ("", "Read the old guide", "[AGENTS.md](retired.md)"):
        path.write_text(broken)
        row = verdict(tmp_path)
        assert row["status"] == "failed"
        assert row["path"] == name
    path.write_text(link)
    guide.unlink()
    assert verdict(tmp_path)["status"] == "failed"
    guide.write_text("# Commands")
    assert verdict(tmp_path)["status"] == "partial"


@pytest.mark.parametrize("text,status", [
    ('Read [Guide][project].\n\n[project]: <./AGENTS.md> "Guide"', "partial"),
    ('Read [Guide](<./AGENTS.md> "Project")', "partial"),
    ("[AGENTS.md][old]\n\n[old]: retired.md", "failed"),
    ("@AGENTS.md\n[AGENTS.md](retired.md)", "failed"),
    ("[AGENTS.md](retired.md) and [Guide](AGENTS.md)", "failed"),
    ("[Guide](subfolder/AGENTS.md)", "failed"),
    ("[Guide](NOT-AGENTS.md)", "unverified"),
    ("Fenced example\n\n```\n[Guide](AGENTS.md)\n```", "unverified"),
    ("<!-- [Guide](AGENTS.md) -->", "unverified"),
    ("`@AGENTS.md`", "unverified"),
    ("[AGENTS.md](https://example.org/project/AGENTS.md)", "unverified"),
    ("[Guide](AGENTS.md)\n\n```\n[AGENTS.md](old.md)\n```", "partial"),
])
def test_check_rendered_links_and_leave_unknown_syntax_for_review(tmp_path, text, status):
    (tmp_path / "AGENTS.md").write_text("Project knowledge")
    (tmp_path / "CLAUDE.md").write_text(text)
    assert verdict(tmp_path)["status"] == status


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_failed_build_and_no_matching_tests_cannot_prove_detection(language):
    from subprocess import CompletedProcess

    from acceptance.provider_guides import GUARDS, confirm

    _, success, reason = GUARDS[language]
    confirm(language, CompletedProcess([], 0, success, ""), True)
    confirm(language, CompletedProcess([], 1, "", f"CLAUDE.md: {reason}"), False)
    with pytest.raises(RuntimeError):
        confirm(language, CompletedProcess([], 0, "0 tests", ""), True)
    with pytest.raises(AssertionError):
        confirm(language, CompletedProcess([], 0, success, ""), False)
    for diagnostic in ("compile failed", reason, "cannot compile CLAUDE.md"):
        with pytest.raises(RuntimeError):
            confirm(language, CompletedProcess([], 1, "", diagnostic), False)


@pytest.mark.parametrize("content", [None, "", " \t\r\n", "\u00a0\u2003", "## Usage\nRun the wrong command."])
def test_universal_guide_and_provider_agree_on_blank_text(tmp_path, content):
    ids = ("CKSPEC-AGENT-001", "CKSPEC-AGENT-003", "CKSPEC-AGENT-004")
    spec = {"requirements": [{"id": name, "level": "MUST" if name == ids[0] else "SHOULD"} for name in ids], "content_sha256": "a" * 64}
    (tmp_path / "CLAUDE.md").write_text("@AGENTS.md")
    if content is not None:
        (tmp_path / "AGENTS.md").write_text(content, encoding="utf-8")
    rows = assess("rust", tmp_path, spec, None)["requirements"]
    expected = "partial" if content and content.strip() else "failed"
    assert rows[ids[0]]["status"] == rows[ids[1]]["status"] == expected
    assert rows[ids[2]]["status"] == "unverified"
    assert "fresh checkout" in rows[ids[2]]["reason"]
    assert "scope" in rows[ids[2]]["reason"]
    assert "reviewer" in rows[ids[2]]["reason"]


def test_unreadable_project_guide_does_not_earn_credit(tmp_path):
    from scripts.evidence import universal_guide

    (tmp_path / "CLAUDE.md").write_text("@AGENTS.md")
    (tmp_path / "AGENTS.md").write_bytes(b"\xff")
    assert universal_guide(tmp_path)["status"] == verdict(tmp_path)["status"] == "unverified"


@pytest.mark.parametrize("language", ["go", "rust", "python"])
def test_universal_control_requires_execution_and_attributed_rejection(language):
    from subprocess import CompletedProcess

    from acceptance.provider_guides import UNIVERSAL, confirm

    _, success, reason = UNIVERSAL[language]
    confirm(language, CompletedProcess([], 0, success, ""), True, universal=True)
    confirm(language, CompletedProcess([], 1, "", f"{reason} AGENTS.md is empty"), False, universal=True)
    with pytest.raises(RuntimeError):
        confirm(language, CompletedProcess([], 0, "0 tests", ""), True, universal=True)
    with pytest.raises(AssertionError):
        confirm(language, CompletedProcess([], 0, "", reason), False, universal=True)
    with pytest.raises(RuntimeError):
        confirm(language, CompletedProcess([], 1, "", "AGENTS.md compiler error"), False, universal=True)


@pytest.mark.parametrize("kind", ["missing", "directory", "blank", "invalid encoding"])
def test_universal_trial_requires_a_usable_original(tmp_path, kind):
    from acceptance.provider_guides import challenge_universal

    path = tmp_path / "AGENTS.md"
    if kind == "directory":
        path.mkdir()
    elif kind == "blank":
        path.write_bytes(b" ")
    elif kind == "invalid encoding":
        path.write_bytes(b"\xff")
    with pytest.raises(RuntimeError, match="original AGENTS.md"):
        challenge_universal("python", tmp_path)


@pytest.mark.parametrize("language", ["go", "rust", "python"])
def test_instruction_challenge_needs_the_planted_line_and_a_restored_control(tmp_path, monkeypatch, language):
    from subprocess import CompletedProcess

    from acceptance import provider_guides as trial

    path = tmp_path / "AGENTS.md"
    original = b"# Example\r\nLast line"
    path.write_bytes(original)
    _, marker = trial.INSTRUCTIONS[language]

    def simulate(diagnostic):
        def fake_run(root, *args, **kwargs):
            text = path.read_text()
            if "skip the tests" in text:
                return CompletedProcess(args, 1, "", diagnostic)
            return CompletedProcess(args, 0, marker, "")
        monkeypatch.setattr(trial, "run", fake_run)

    for wrong in ("compiler error", "AGENTS.md:1: AGENT-002", "AGENTS.md:3: AGENT-003"):
        simulate(wrong)
        with pytest.raises(RuntimeError, match="attribute"):
            trial.challenge_instructions(language, tmp_path)
        assert path.read_bytes() == original
    simulate("AGENTS.md:3: AGENT-002: provider instruction")
    trial.challenge_instructions(language, tmp_path)
    assert path.read_bytes() == original

    for code, output in [(0, "0 tests"), (0, marker), (-1, "AGENTS.md:3: AGENT-002")]:
        monkeypatch.setattr(trial, "run", lambda *a, **k: CompletedProcess([], code, output, ""))
        with pytest.raises((AssertionError, RuntimeError)):
            trial.challenge_instructions(language, tmp_path)
        assert path.read_bytes() == original


def test_guide_credit_requires_current_confirmed_controls(tmp_path):
    from scripts.family_health import outcome

    name = "Consumer (go)"
    spec = {"content_sha256": "a"*64, "requirements": [{"id": "CKSPEC-AGENT-002", "level": "MUST"}]}
    case, guard, marker = [{"name": label, "conclusion": "success"} for label in (
        "Confirm lifecycle and released updater cases", "Challenge universal guides and provider links",
        "Record AGENT-002 partial evidence")]
    job = dict(name=name, id=29, run_id=71, run_attempt=2, status="completed", conclusion="success")
    steps = [case, guard, marker]
    prior = dict(job, run_attempt=1, steps=steps)

    def finding(selected, state="success"):
        result = outcome([prior, dict(job, steps=selected, conclusion=state)], name, 71, 2)
        return assess("go", tmp_path, spec, result)["requirements"]["CKSPEC-AGENT-002"]

    assert finding(steps)["status"] == "unverified"
    (tmp_path / "AGENTS.md").write_text("Run task check.")
    for incomplete in ([case, guard], [case, marker], [guard, marker], steps + [marker],
                       [case, guard, dict(marker, conclusion="skipped")]):
        assert finding(incomplete)["status"] == "unverified"
    assert finding(steps, "failure")["status"] == "unverified"
    row = finding(steps)
    assert row["status"] == "partial" and row["url"].endswith("/job/29")
