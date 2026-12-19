"""AGENT-003. The visible label alone cannot establish a working pointer."""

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
