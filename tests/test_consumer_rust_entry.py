"""An entry verdict requires separate Cargo targets and working negative controls."""
import json
from types import SimpleNamespace

import pytest

from acceptance import cli_isolation, infrastructure

CLI = "crates/cli"
COMMAND = "crates/commands"
CATALOG = ".ckeletin/catalog-clap"
RUNTIME = ".ckeletin/crate"
DOMAIN = "crates/domain"
INFRA = "crates/infrastructure"


def layout():
    declared = {"cli": [COMMAND], "domain": [DOMAIN], "infrastructure": [INFRA]}
    kinds = {path: {"lib"} for path in (COMMAND, DOMAIN, INFRA, RUNTIME, CATALOG)}
    kinds[CLI] = {"bin"}
    kinds[".ckeletin/conform"] = {"bin"}
    edges = {CLI: {COMMAND}, COMMAND: {DOMAIN, INFRA, CATALOG}, INFRA: {RUNTIME},
             DOMAIN: set(), CATALOG: {RUNTIME}, RUNTIME: set(), ".ckeletin/conform": set()}
    return declared, kinds, edges


def test_cargo_targets_and_dispatch_decide_the_rust_scope():
    declared, kinds, edges = layout()
    roles = infrastructure.rust_layers(declared, kinds, edges)
    assert roles["entry"] == {CLI} and roles["command"] == {COMMAND}
    assert RUNTIME in roles["infrastructure"]
    edges[CLI] = edges.pop(COMMAND)
    del kinds[COMMAND]
    declared["cli"] = [CLI]
    legacy = infrastructure.rust_layers(declared, kinds, edges)
    assert "entry" not in legacy and legacy["command"] == {CLI}


@pytest.mark.parametrize("change", ["no_binary", "extra_binary", "no_library", "no_dispatch",
                                    "unclassified", "relabelled", "mixed_targets"])
def test_an_ambiguous_rust_layout_cannot_earn_verification(change):
    declared, kinds, edges = layout()
    if change == "no_binary":
        kinds[CLI] = {"lib"}
    if change == "extra_binary":
        kinds[COMMAND].add("bin")
    if change == "no_library":
        kinds[COMMAND] = {"custom-build"}
    if change == "no_dispatch":
        edges[CLI].clear()
    if change == "unclassified":
        kinds["crates/unknown"] = {"lib"}
    if change == "relabelled":
        declared["cli"] = [CLI]
    if change == "mixed_targets":
        kinds[CLI].add("lib")
    with pytest.raises(ValueError):
        infrastructure.rust_layers(declared, kinds, edges)


def test_cli_probe_requires_a_direct_entry_control(tmp_path):
    edit = tmp_path / "edit"

    def read():
        declared, kinds, graph = layout()
        layers = infrastructure.rust_layers(declared, kinds, graph)
        imports = {COMMAND: {"clap"}, CATALOG: {"clap"}}
        if edit.exists():
            origin, dep = edit.read_text().split()
            if dep == CATALOG:
                graph[origin].add(dep)
            else:
                imports[origin] = {dep}
        return graph, layers, imports

    controls = [(edit, f"{node} {CATALOG}", [node, CATALOG, "clap"]) for node in (DOMAIN, CLI)]
    controls += [(edit, f"{node} clap", [node, "clap"]) for node in (DOMAIN, INFRA, CLI)]
    with pytest.raises(ValueError, match="entry"):
        cli_isolation.probe("rust", read, controls[:-1])
    with pytest.raises(ValueError, match="entry"):
        cli_isolation.probe("rust", read, controls[:1] + controls[2:])
    assert cli_isolation.probe("rust", read, controls) == ("verified", [])


def test_failed_build_is_not_itself_a_parser_rejection(tmp_path, monkeypatch):
    entry = tmp_path / CLI / "src/main.rs"
    entry.parent.mkdir(parents=True)
    entry.write_text("fn main() {}\n")
    error = {"reason": "compiler-message", "message": {
        "code": {"code": "E0432"}, "message": "unresolved import `clap`",
        "spans": [{"file_name": "crates/cli/src/main.rs", "is_primary": True}]}}

    def check(code, events):
        outputs = iter([SimpleNamespace(returncode=0, stdout=""),
                        SimpleNamespace(returncode=code, stdout=json.dumps(events))])
        monkeypatch.setattr(cli_isolation, "run", lambda *args, **kwargs: next(outputs))
        cli_isolation.verify_rust_entry(tmp_path)

    check(101, error)
    for code, event in [(0, error), (101, {"reason": "build-finished"}),
                        (101, json.loads(json.dumps(error).replace("clap", "other"))),
                        (101, json.loads(json.dumps(error).replace("main.rs", "other.rs")))]:
        with pytest.raises(ValueError, match="clap"):
            check(code, event)
        assert entry.read_text() == "fn main() {}\n"
