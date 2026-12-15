"""An unrelated failure or green job must never be evidence for ARCH-005."""
import pytest

from scripts import family_health as health

RULE = "CKSPEC-ARCH-005"
BROADER = "CKSPEC-ARCH-002"
SPEC = {"content_sha256": "a" * 64, "requirements": [
    {"id": key, "level": "MUST"} for key in (RULE, BROADER)]}
CHECK = {"name": "Check infrastructure independence", "conclusion": "success"}
VIOLATION = {"name": "Record ARCH-005 violation", "conclusion": "success"}
LAYERS = {"infrastructure": {"infra"}, "business": {"logic"}, "command": {"cmd"}}


@pytest.mark.parametrize("language", ["go", "py", "rust"])
def test_only_the_observed_boundary_earns_credit(tmp_path, language):
    name = "Consumer (" + ("python" if language == "py" else language) + ")"
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    failed = dict(CHECK, conclusion="failure")
    for steps, conclusion, expected in [
        ([], "success", "unverified"),
        ([dict(CHECK, conclusion="skipped")], "success", "unverified"),
        ([CHECK, CHECK], "success", "unverified"),
        ([CHECK, VIOLATION], "success", "unverified"),
        ([CHECK], "failure", "unverified"),
        ([failed], "failure", "unverified"),
        ([failed, VIOLATION, VIOLATION], "failure", "unverified"),
        ([failed, VIOLATION], "failure", "failed"),
        ([CHECK, dict(VIOLATION, conclusion="skipped")], "success", "verified"),
    ]:
        result = health.outcome([dict(job, steps=steps, conclusion=conclusion)], name, 71, 2)
        rows = health.assess(language, tmp_path, SPEC, result)["requirements"]
        assert rows[RULE]["status"] == expected
        assert rows[BROADER]["status"] == "unverified"
        if expected != "unverified":
            assert rows[RULE]["url"].endswith("/job/29")


def test_local_edges_include_indirect_dependencies_and_terminate_on_cycles():
    from acceptance.infrastructure import violation

    graph = {"infra": {"lib"}, "lib": {"infra"}, "logic": set(), "cmd": {"infra"}}
    assert not violation(graph, LAYERS)
    graph["lib"].add("cmd")
    assert violation(graph, LAYERS) == ["infra", "lib", "cmd"]


@pytest.mark.parametrize("missing", [set(), {"unmapped"}])
def test_an_absent_layer_or_unresolved_local_edge_cannot_pass(missing):
    from acceptance.infrastructure import violation

    graph = {"infra": set(), "logic": set(), "cmd": set()}
    with pytest.raises(ValueError):
        violation(graph, dict(LAYERS, infrastructure=missing))
    graph["infra"].add("unknown")
    with pytest.raises(ValueError):
        violation(graph, LAYERS)


def test_both_negative_controls_must_hit_the_exact_edge(tmp_path):
    from acceptance.infrastructure import probe

    path = tmp_path / "source"
    path.write_text("original")
    controls = [(path, target, "infra", target) for target in ("logic", "cmd")]

    def read():
        value = path.read_text().removeprefix("original")
        graph = {"infra": {value} if value else set(), "cmd": set(), "logic": set()}
        return graph, LAYERS

    assert not probe(read, controls)
    with pytest.raises(ValueError, match="Missing controls"):
        probe(read, controls[:1])
    for wrong in ("", "logic"):
        with pytest.raises(ValueError):
            probe(read, [controls[0], (path, wrong, "infra", "cmd")])
        assert path.read_text() == "original"
    path.write_text("originalcmd")
    assert probe(read, controls) == ["infra", "cmd"]


def test_only_a_real_path_marks_a_violation(tmp_path, monkeypatch):
    from acceptance import infrastructure

    receipt = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(receipt))
    monkeypatch.setattr(infrastructure, "unpack", lambda work, lang, revision: tmp_path)

    def broken_tool(source, directions):
        raise ValueError("metadata unavailable")

    monkeypatch.setattr(infrastructure, "rust", broken_tool)
    with pytest.raises(ValueError, match="metadata unavailable"):
        infrastructure.check("rust", tmp_path)
    assert not receipt.exists()
    monkeypatch.setattr(infrastructure, "rust", lambda source, directions: ["infra", "lib", "logic"])
    with pytest.raises(SystemExit, match="infra -> lib -> logic"):
        infrastructure.check("rust", tmp_path)
    assert receipt.read_text() == "violation=true\n"


def test_unclassified_go_package_is_a_gap(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from acceptance import infrastructure

    (tmp_path / ".go-arch-lint.yml").write_text("""
components:
  infrastructure: {in: internal/xdg/**}
  output: {in: out}
  business: {in: logic}
  commands: {in: cmd}
  presentation: {in: ui}
  public: {in: pkg/**}
""")
    packages = ("internal/xdg", "out", "logic", "cmd", "ui", "pkg/demo", "internal/unknown")
    results = iter(["example.org", "\n".join(f"example.org/{p}|||" for p in packages)])
    monkeypatch.setattr(infrastructure, "run", lambda *args: SimpleNamespace(stdout=next(results)))
    with pytest.raises(ValueError, match="internal/unknown"):
        infrastructure.go(tmp_path)
