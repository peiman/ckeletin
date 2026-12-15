"""ARCH-002 needs evidence beyond a clean infrastructure graph."""
from itertools import combinations

import pytest

from scripts import family_health as health

RULE = "CKSPEC-ARCH-002"
OTHER = "CKSPEC-ARCH-005"
SPEC = {"content_sha256": "a" * 64, "requirements": [
    {"id": key, "level": "MUST"} for key in (RULE, OTHER)]}
LAYERS = {name: {name} for name in ("infrastructure", "business", "command", "entry")}


def test_inward_edges_pass_and_every_reverse_edge_is_detected():
    from acceptance.infrastructure import DIRECTED, violation

    graph = {"entry": {"command", "infrastructure"}, "command": {"business", "infrastructure"},
             "business": {"infrastructure", "public"}, "infrastructure": {"public"}, "public": set()}
    assert not violation(graph, LAYERS, DIRECTED)
    for lower, upper in combinations(LAYERS, 2):
        changed = {**graph, lower: graph[lower] | {upper}}
        assert violation(changed, LAYERS, DIRECTED) == [lower, upper]
    graph["public"].add("entry")
    assert violation(graph, LAYERS, DIRECTED)[-2:] == ["public", "entry"]


def test_a_crate_graph_cannot_stand_in_for_an_entry_module():
    from acceptance.infrastructure import CRATE_DIRECTIONS, DIRECTED, violation

    layers = {k: v for k, v in LAYERS.items() if k != "entry"}
    graph = {"command": {"business"}, "business": {"infrastructure"}, "infrastructure": set()}
    with pytest.raises(ValueError, match="entry"):
        violation(graph, layers, DIRECTED)
    assert not violation(graph, layers, CRATE_DIRECTIONS)
    graph["business"].add("command")
    assert violation(graph, layers, CRATE_DIRECTIONS) == ["business", "command"]


def test_the_entry_must_reach_a_distinct_command_layer():
    from acceptance.infrastructure import DIRECTED, violation

    graph = {name: set() for name in LAYERS}
    with pytest.raises(ValueError, match="entry"):
        violation(graph, LAYERS, DIRECTED)
    with pytest.raises(ValueError, match="Overlapping"):
        violation(graph, dict(LAYERS, entry={"command"}), DIRECTED)


def test_control_coverage_requires_every_pair_even_when_targets_repeat(tmp_path):
    from acceptance.infrastructure import DIRECTED, probe

    path = tmp_path / "edit"

    def read():
        graph = {name: set() for name in LAYERS}
        graph["entry"].add("command")
        if path.exists():
            origin, target = path.read_text().split()
            graph[origin].add(target)
        return graph, LAYERS

    controls = [(path, f"{a} {b}", a, b) for a, b in combinations(LAYERS, 2)]
    assert not probe(read, controls, DIRECTED)
    with pytest.raises(ValueError, match="command.*entry"):
        probe(read, controls[:-1] + controls[:1], DIRECTED)
    assert not path.exists()


@pytest.mark.parametrize("language,status", [
    ("go", "verified"), ("python", "verified"), ("rust", "partial"), ("rust", "verified")])
def test_directed_receipt_identifies_the_actual_scope(tmp_path, monkeypatch, language, status):
    from acceptance import infrastructure

    receipt = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(receipt))
    monkeypatch.setattr(infrastructure, "unpack", lambda work, lang, revision: tmp_path)
    layers = LAYERS if status == "verified" else {"command": {"crates/cli"}}
    monkeypatch.setattr(infrastructure, "rust_reader", lambda source: lambda: ({}, layers, {}))
    observed = []
    monkeypatch.setattr(infrastructure, language, lambda source, pairs: observed.append(pairs) or [])
    infrastructure.check(language, tmp_path, directed=True)
    assert observed == [infrastructure.CRATE_DIRECTIONS if status == "partial" else infrastructure.DIRECTED]
    assert receipt.read_text() == f"arch002={status}\n"
    monkeypatch.setattr(infrastructure, language, lambda source, pairs: ["logic", "command"])
    receipt.write_text("")
    with pytest.raises(SystemExit, match="ARCH-002 violation"):
        infrastructure.check(language, tmp_path, directed=True)
    assert receipt.read_text() == "arch002=failed\n"


@pytest.mark.parametrize("language,status", [
    ("go", "verified"), ("py", "verified"), ("rust", "partial"), ("rust", "verified")])
def test_directed_evidence_requires_its_own_result(tmp_path, language, status):
    name = "Consumer (" + ("python" if language == "py" else language) + ")"
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    check = {"name": "Check directed dependencies", "conclusion": "success"}
    marker = {"name": "Record ARCH-002 violation", "conclusion": "skipped"}
    failed = dict(check, conclusion="failure")
    found = dict(marker, conclusion="success")
    full = {"name": "Record ARCH-002 verification", "conclusion": "skipped"}
    partial = {"name": "Record ARCH-002 partial evidence", "conclusion": "skipped"}
    passed = dict(full, conclusion="success")
    limited = dict(partial, conclusion="success")
    scope = [passed, partial] if status == "verified" else [full, limited]
    for steps, conclusion, expected in [
        ([check, marker, *scope], "success", status),
        ([check, marker], "success", "unverified"),
        ([check, marker, passed, limited], "success", "unverified"),
        ([check, marker, full, partial], "success", "unverified"),
        ([check, *scope], "success", "unverified"),
        ([check, check, marker, *scope], "success", "unverified"),
        ([dict(check, conclusion="skipped"), marker, *scope], "success", "unverified"),
        ([check, found, *scope], "success", "unverified"),
        ([failed, marker, full, partial], "failure", "unverified"),
        ([failed, found, *scope], "failure", "unverified"),
        ([failed, found, full, partial], "failure", "failed"),
    ]:
        result = health.outcome([dict(job, steps=steps, conclusion=conclusion)], name, 71, 2)
        assert result["directed"] == expected
        rows = health.assess(language, tmp_path, SPEC, result)["requirements"]
        assert rows[RULE]["status"] == expected
        assert rows[OTHER]["status"] == "unverified"
        if expected != "unverified":
            assert rows[RULE]["url"].endswith("/job/29")
        if expected == "partial":
            assert "entry" in rows[RULE]["reason"].lower()
