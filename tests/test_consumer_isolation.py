"""An import observation must be specific to ARCH-003 and its observed scope."""
import pytest

from scripts import family_health as health

GO = "github.com/spf13/cobra"
FLAGS = "github.com/spf13/pflag"
OUTPUT = ".ckeletin/pkg/output"
RENDER = ".ckeletin/pkg/render"
CATALOG = ".ckeletin/catalog-clap"
LAYERS = {"entry": {"main"}, "command": {"cmd"}, "business": {"logic"},
          "infrastructure": {"lib"}}


def project():
    return {"main": {"cmd"}, "cmd": {"logic"}, "logic": {"lib"}, "lib": set(), "public": set()}


@pytest.mark.parametrize("origin", ["main", "logic", "lib", "public"])
@pytest.mark.parametrize("parser", ["argparse", "click", "typer"])
def test_python_recognizes_direct_imports_outside_commands(origin, parser):
    from acceptance.cli_isolation import inspect

    imports = {"cmd": {"argparse"}, "lib": {"configparser"}, "logic": {"argparse_helpers"}}
    assert not inspect("py", project(), LAYERS, imports)
    imports[origin] = {parser}
    assert inspect("py", project(), LAYERS, imports) == [origin, parser]


@pytest.mark.parametrize("origin", ["logic", "lib"])
def test_go_output_is_a_mixed_boundary_and_must_not_leak(origin):
    from acceptance.cli_isolation import inspect

    graph = {**project(), OUTPUT: set(), "ui": {OUTPUT}}
    graph["cmd"].add(OUTPUT)
    layers = dict(LAYERS, output={OUTPUT})
    imports = {"cmd": {GO, FLAGS}, OUTPUT: {GO, FLAGS}, "lib": {"github.com/spf13/viper"}}
    assert not inspect("go", graph, layers, imports)
    promoted = dict(layers, infrastructure={"lib", OUTPUT}, output=set())
    assert inspect("go", graph, promoted, imports) == [OUTPUT, GO]
    graph[origin].add("ui")
    assert inspect("go", graph, layers, imports) == [origin, "ui", OUTPUT, GO]
    graph[origin].remove("ui")
    for library in (GO, FLAGS, GO + "/doc"):
        imports[origin] = {library}
        assert inspect("go", graph, layers, imports) == [origin, library]


def split_go():
    graph = {**project(), OUTPUT: {RENDER}, "ui": {RENDER}, RENDER: set()}
    graph["cmd"].update({OUTPUT, "ui"})
    graph["main"].add(OUTPUT)
    layers = dict(LAYERS, output={OUTPUT}, render={RENDER}, presentation={"ui"}, public={"public"})
    imports = {"cmd": {GO, FLAGS}, OUTPUT: {GO, FLAGS}, RENDER: {"encoding/json", "io"}}
    return graph, layers, imports


@pytest.mark.parametrize("origin", ["logic", "lib", "public", "ui", RENDER])
def test_split_go_only_allows_command_and_entry_to_use_adapter(origin):
    from acceptance.cli_isolation import inspect

    graph, layers, imports = split_go()
    assert not inspect("go", graph, layers, imports)
    graph[origin].add(OUTPUT)
    assert inspect("go", graph, layers, imports) == [origin, OUTPUT, GO]
    graph[origin].remove(OUTPUT)
    imports[origin] = {FLAGS}
    assert inspect("go", graph, layers, imports) == [origin, FLAGS]


@pytest.mark.parametrize("caller", [OUTPUT, "ui"])
def test_renderer_label_cannot_qualify_an_unused_package(caller):
    from acceptance.cli_isolation import inspect

    graph, layers, imports = split_go()
    graph[caller].remove(RENDER)
    with pytest.raises(ValueError, match="render"):
        inspect("go", graph, layers, imports)


def test_renderer_cannot_be_relabelled_as_command_code():
    from acceptance.cli_isolation import inspect

    graph, layers, imports = split_go()
    layers["command"] = {"cmd", RENDER}
    with pytest.raises(ValueError, match="Overlapping"):
        inspect("go", graph, layers, imports)


def test_missing_renderer_mapping_blocks_assessment():
    from acceptance.cli_isolation import inspect

    graph, layers, imports = split_go()
    layers.pop("render")
    with pytest.raises(ValueError, match="render"):
        inspect("go", graph, layers, imports)


def test_go_renderer_requires_direct_and_indirect_controls(tmp_path):
    from acceptance.cli_isolation import probe

    edit = tmp_path / "edit"

    def read():
        graph, layers, imports = split_go()
        if edit.exists():
            node, target = edit.read_text().split()
            if target == OUTPUT:
                graph[node].add(target)
            else:
                imports[node] = {target}
        return graph, layers, imports

    controls = [(edit, f"{node} {parser}", [node, parser])
                for node in ("logic", "lib", "public", "ui", "main", RENDER) for parser in (GO, FLAGS)]
    controls += [(edit, f"{node} {OUTPUT}", [node, OUTPUT, GO]) for node in ("logic", "ui", RENDER)]
    assert probe("go", read, controls) == ("verified", [])
    for index in (-1, -2, -4):
        incomplete = controls.copy()
        incomplete.pop(index)
        with pytest.raises(ValueError, match="Missing isolation controls"):
            probe("go", read, incomplete)


def test_renderer_requires_a_real_compatibility_result(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from acceptance import cli_isolation

    def result(packages, events):
        rows = iter([packages, events])
        monkeypatch.setattr(cli_isolation, "run", lambda *args: SimpleNamespace(stdout=next(rows)))
        cli_isolation.verify_renderer(tmp_path, "app")

    good = '{"Test":"TestRenderingCompatibility","Action":"pass"}\n'
    result("app/" + RENDER, good)
    with pytest.raises(ValueError, match="standard library"):
        result("extra/dependency\napp/" + RENDER, good)
    for missing in ("", good.replace("pass", "skip"), good.replace("Compatibility", "Other"), good * 2):
        with pytest.raises(ValueError, match="compatibility"):
            result("app/" + RENDER, missing)


def test_clap_adapter_cannot_carry_the_parser_into_the_runtime():
    from acceptance.cli_isolation import inspect

    layers = {k: v for k, v in LAYERS.items() if k != "entry"}
    graph = {**project(), CATALOG: set(), ".ckeletin/crate": set()}
    graph["cmd"].add(CATALOG)
    graph["lib"].add(".ckeletin/crate")
    imports = {"cmd": {"clap"}, CATALOG: {"clap"}, "lib": {"figment"}}
    assert not inspect("rust", graph, layers, imports)
    graph[".ckeletin/crate"].add(CATALOG)
    assert inspect("rust", graph, layers, imports) == ["lib", ".ckeletin/crate", CATALOG, "clap"]
    imports[".ckeletin/crate"] = {"clap"}
    assert inspect("rust", graph, layers, imports) == [".ckeletin/crate", "clap"]


def test_absent_parser_or_layer_is_inconclusive():
    from acceptance.cli_isolation import inspect

    with pytest.raises(ValueError, match="argparse"):
        inspect("py", project(), LAYERS, {"cmd": {"unrecognized"}})
    with pytest.raises(ValueError, match="entry"):
        inspect("py", project(), dict(LAYERS, entry=set()), {"cmd": {"argparse"}})


def test_missing_or_changed_adapter_is_not_silently_exempt():
    from acceptance.cli_isolation import inspect

    graph = {**project(), OUTPUT: set(), OUTPUT + "/more": set()}
    layers = dict(LAYERS, output={OUTPUT, OUTPUT + "/more"})
    imports = {"cmd": {GO, FLAGS}, OUTPUT: {GO, FLAGS}, OUTPUT + "/more": {FLAGS}}
    assert inspect("go", graph, layers, imports) == [OUTPUT + "/more", FLAGS]
    del imports[OUTPUT + "/more"]
    with pytest.raises(ValueError, match="adapter"):
        inspect("go", graph, layers, imports)


def test_wrong_edge_or_missing_control_cannot_pass(tmp_path):
    from acceptance.cli_isolation import probe

    path = tmp_path / "source"
    path.write_text("original")

    def read():
        value = path.read_text().removeprefix("original")
        return project(), LAYERS, {"cmd": {"argparse"}, "lib": {value}}

    with pytest.raises(ValueError, match="Expected"):
        probe("py", read, [(path, "click", ["lib", "argparse"])])
    assert path.read_text() == "original"
    with pytest.raises(ValueError, match="Missing"):
        probe("py", read, [(path, "argparse", ["lib", "argparse"])])


def test_missing_public_control_cannot_award_verification(tmp_path):
    from acceptance.cli_isolation import probe

    path = tmp_path / "edit"

    def read():
        imports = {"cmd": {"argparse"}}
        if path.exists():
            imports[path.read_text()] = {"argparse"}
        return project(), dict(LAYERS, public={"public"}), imports

    controls = [(path, node, [node, "argparse"]) for node in ("logic", "lib", "main", "public")]
    assert probe("py", read, controls) == ("verified", [])
    with pytest.raises(ValueError, match="public"):
        probe("py", read, controls[:-1])


def test_inconclusive_probe_does_not_report_a_violation(tmp_path, monkeypatch):
    from acceptance import cli_isolation

    receipt = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(receipt))
    monkeypatch.setattr(cli_isolation, "unpack", lambda *args: tmp_path)

    def unavailable(source):
        raise ValueError("metadata unavailable")

    monkeypatch.setattr(cli_isolation, "rust", unavailable)
    with pytest.raises(ValueError, match="unavailable"):
        cli_isolation.check("rust", tmp_path)
    assert not receipt.exists()
    monkeypatch.setattr(cli_isolation, "rust", lambda source: ("failed", ["logic", "clap"]))
    with pytest.raises(SystemExit, match="logic -> clap"):
        cli_isolation.check("rust", tmp_path)
    assert receipt.read_text() == "arch003=failed\n"


@pytest.mark.parametrize("lang,expected", [
    ("go", "partial"), ("go", "verified"), ("py", "verified"), ("rust", "partial"), ("rust", "verified")])
def test_health_needs_an_independent_isolation_result(tmp_path, lang, expected):
    rule = "CKSPEC-ARCH-003"
    spec = {"content_sha256": "a" * 64, "requirements": [
        {"id": key, "level": "MUST"} for key in (rule, "CKSPEC-ARCH-002", "CKSPEC-ARCH-005")]}
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    check = {"name": "Check CLI framework isolation", "conclusion": "success"}
    marker = {"name": "Record ARCH-003 violation", "conclusion": "skipped"}
    full = {"name": "Record ARCH-003 verification", "conclusion": "skipped"}
    partial = {"name": "Record ARCH-003 partial evidence", "conclusion": "skipped"}
    passed = dict(full, conclusion="success")
    limited = dict(partial, conclusion="success")
    scope = [passed, partial] if expected == "verified" else [full, limited]
    broken = dict(check, conclusion="failure")
    found = dict(marker, conclusion="success")
    for steps, conclusion, status in [
        ([check, marker, *scope], "success", expected),
        ([check, marker], "success", "unverified"),
        ([check, marker, passed, limited], "success", "unverified"),
        ([check, marker, full, partial], "success", "unverified"),
        ([check], "success", "unverified"),
        ([check, check, marker, *scope], "success", "unverified"),
        ([dict(check, conclusion="skipped"), marker, *scope], "success", "unverified"),
        ([check, found], "success", "unverified"),
        ([broken, marker], "failure", "unverified"),
        ([broken, found, full, partial], "failure", "failed"),
    ]:
        result = health.outcome([dict(job, steps=steps, conclusion=conclusion)], name, 71, 2)
        assert result["isolation"] == status
        rows = health.assess(lang, tmp_path, spec, result)["requirements"]
        assert rows[rule]["status"] == status
        assert all(r["status"] == "unverified" for key, r in rows.items() if key != rule)
        if status != "unverified":
            assert rows[rule]["url"].endswith("/job/29")
        if status == "partial":
            assert ("output" if lang == "go" else "entry") in rows[rule]["reason"].lower()
