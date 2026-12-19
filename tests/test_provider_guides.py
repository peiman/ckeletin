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
