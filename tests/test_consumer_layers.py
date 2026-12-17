"""Structural and runtime evidence must agree before ARCH-001 earns credit."""
from subprocess import CompletedProcess

import pytest

from acceptance import layers
from scripts import family_health as health


def fixture_graph():
    graph = {"app": set(), "entry": {"command"}, "command": {"business", "infrastructure"},
             "business": set(), "infrastructure": set(), "public": set()}
    groups = {name: {name} for name in graph if name != "app"}
    sites = {name: layers.Site(name, name + ".py", "witness()") for name in layers.ROLES}
    return graph, groups, sites


@pytest.mark.parametrize("defect", ["overlap", "unknown", "extra", "disconnected", "public", "absent", "swapped"])
def test_unproven_layout_blocks_credit(defect):
    graph, groups, sites = fixture_graph()
    assert layers.inspect("python", (graph, groups, {}), sites) == dict.fromkeys(layers.ROLES, 1)
    if defect == "overlap":
        groups["command"].add("entry")
    elif defect == "unknown":
        graph["other"] = set()
    elif defect == "extra":
        groups["other"] = {"other"}
        graph["other"] = set()
    elif defect == "disconnected":
        graph["command"].remove("business")
    elif defect == "public":
        graph["public"].add("app")
        graph["app"].add("command")
    elif defect == "absent":
        groups.pop("business")
    else:
        sites["business"], sites["command"] = sites["command"], sites["business"]
    with pytest.raises(ValueError):
        layers.inspect("python", (graph, groups, {}), sites)


@pytest.mark.parametrize("roles", [
    ("entry", "command", "infrastructure"),
    ("entry", "business", "command", "infrastructure"),
    ("entry", "command", "business", "business", "infrastructure"),
])
def test_success_without_exact_trace_is_inconclusive(monkeypatch, roles):
    log = "".join(f"ARCH-001/{role}\n" for role in roles)
    monkeypatch.setattr(layers, "run", lambda *a: CompletedProcess([], 0, "{}", log))
    with pytest.raises(ValueError, match="Unexpected hello trace"):
        layers.trace(None, [], "hello", layers.ROLES)


@pytest.mark.parametrize("failure", ["missed", "build", "graph"])
def test_failed_bypass_restores_sources_and_withholds_marker(tmp_path, monkeypatch, failure):
    graph, groups, sites = fixture_graph()
    for site in sites.values():
        (tmp_path / site.file).write_bytes(b"witness()\r\n")
    marker = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(marker))
    monkeypatch.setattr(layers, "unpack", lambda *a: tmp_path)

    def bypassed():
        return "skip()" in (tmp_path / sites["command"].file).read_text()

    def read():
        edges = {} if failure != "graph" or not bypassed() else {"command": {"other"}}
        return graph, groups, edges

    def build(*args):
        if failure == "build" and bypassed():
            raise AssertionError("compile failed")
        return []

    monkeypatch.setattr(layers, "layout", lambda *a: (read, sites, ("witness()", "skip()")))
    monkeypatch.setattr(layers, "build", build)
    results = {"hello": {"command": "hello", "data": {"message": "Hello"}},
               "catalog": {"command": "catalog", "data": {"commands": [{"name": "hello", "commands": []}]}}}
    monkeypatch.setattr(layers, "cli", lambda *args: results[args[-1]])
    monkeypatch.setattr(layers, "trace", lambda source, program, cmd, roles: results[cmd])
    expected = {"missed": "Expected the command to bypass", "build": "compile failed",
                "graph": "Bypass changed the static dependencies"}
    with pytest.raises(AssertionError if failure == "build" else ValueError, match=expected[failure]):
        layers.check("python", tmp_path)
    assert not marker.exists()
    for site in sites.values():
        assert (tmp_path / site.file).read_bytes() == b"witness()\r\n"


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_current_job_needs_unique_probe_and_marker(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-ARCH-001", "level": "MUST"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    check = {"name": "Check four-layer architecture", "conclusion": "success"}
    marker = {"name": "Record ARCH-001 verification", "conclusion": "success"}
    prior = dict(job, run_attempt=1, conclusion="success", steps=[check, marker])
    for steps, conclusion, expected in [
        ([check, marker], "success", "verified"),
        ([check], "success", "unverified"),
        ([marker], "success", "unverified"),
        ([check, marker, marker], "success", "unverified"),
        ([check, check, marker], "success", "unverified"),
        ([check, dict(marker, conclusion="skipped")], "success", "unverified"),
        ([check, marker], "failure", "unverified"),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        result = health.outcome([prior, current], name, 71, 2)
        row = health.assess(lang, tmp_path, spec, result)["requirements"]["CKSPEC-ARCH-001"]
        assert row["status"] == expected
        if expected == "verified":
            assert row["url"].endswith("/job/29")
