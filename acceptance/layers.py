"""ARCH-001. Connect the declared package boundaries to running commands."""
from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
import tempfile

import pytest

from .consumer import golang, python_cli
from .consumer.project import catalog_paths, cli, replace, run, unpack
from .infrastructure import (GO_RENDER, RUST_CATALOG, RUST_COMMANDS, RUST_ENTRY, RUST_RUNTIME,
                             go_reader, path_to, python_reader, rust_reader, validate_layers)

ROLES = ("entry", "command", "business", "infrastructure")


@dataclass(frozen=True)
class Site:
    package: str
    file: str
    before: str


# Each site names a production statement in a separate package or crate.
# Only the disposable copy is instrumented. Keep the imports in the bypass
# so the static graph alone cannot distinguish the two paths.
def layout(language, source):
    if language == "go":
        module, read = go_reader(source)
        sites = (
            Site(module, "main.go", "\tos.Exit(run())"),
            Site("cmd", "cmd/ping.go", "\treturn runPingWithUIRunner("),
            Site("internal/ping", "internal/ping/ping.go", "\tresponse := &PingResponse{"),
            Site(GO_RENDER, ".ckeletin/pkg/render/json.go", "\tencoded, err := json.MarshalIndent("),
        )
        bypass = ("response, err := ping.NewExecutor(cfg, uiRunner).Execute(output.NewReporter(cmd))",
                  '_ = output.NewReporter(cmd)\n\tresponse, err := &ping.PingResponse{Message: "bypass"}, error(nil)')
    elif language == "rust":
        read = rust_reader(source, production_only=True)
        sites = (
            Site(RUST_ENTRY, "crates/cli/src/main.rs", "    std::process::exit("),
            Site(RUST_COMMANDS, "crates/commands/src/ping.rs", "    let result = ping::execute();"),
            Site("crates/domain", "crates/domain/src/ping.rs", "    PingResult {\n"),
            Site(RUST_RUNTIME, ".ckeletin/crate/src/output.rs", "        match self.style {"),
        )
        bypass = ("let result = ping::execute();", 'let result = ping::PingResult { message: "bypass".into() };')
    else:
        read = python_reader(source)
        sites = (
            Site("app.__main__", "app/__main__.py", "    return main()"),
            Site("app.commands.hello", "app/commands/hello.py", "    message = greet("),
            Site("app.logic.greeting", "app/logic/greeting.py", "    return message"),
            Site("framework.output", "framework/output.py", "        text = json.dumps(blob, sort_keys=True)"),
        )
        bypass = ("message = greet(settings.value(KEY_APP_MESSAGE))", 'message = "bypass"')
    return read, dict(zip(ROLES, sites, strict=True)), bypass


def inspect(language, snapshot, sites):
    graph, groups, _ = snapshot
    groups = {name: set(nodes) for name, nodes in groups.items() if nodes}
    excluded = set()
    if language == "go":
        excluded = {name for name in graph if name.startswith("test/")}
        validate_layers(graph, groups, groups.keys())
        groups["command"].update(groups.pop("output"), groups.pop("presentation"))
        groups["infrastructure"].update(groups.pop("render"))
    elif language == "rust":
        excluded = {".ckeletin/conform"}
        groups["command"].add(RUST_CATALOG)
    else:
        excluded = {"app"}  # Parent package initialized by every app import.

    # These three pins ship features and shared services. An unfamiliar or
    # projected layout needs its own witnesses, not a nonconformance verdict.
    if groups.keys() - set(ROLES) - {"public"}:
        raise ValueError("Unexpected layer outside the four roles and public libraries")
    validate_layers(graph, groups, set(ROLES) | groups.keys())
    if set.union(*groups.values()) != graph.keys() - excluded:
        raise ValueError("Unclassified application packages")
    if len({s.file for s in sites.values()}) != len(ROLES):
        raise ValueError("Entry, command, business and service sites must be distinct")
    for role in ROLES:
        if sites[role].package not in groups[role]:
            raise ValueError(f"Reassess the {role} site")
    for start, end in (("entry", "command"), ("command", "business"), ("command", "infrastructure")):
        if not path_to(graph, {sites[start].package}, {sites[end].package}):
            raise ValueError(f"No path from {start} to {end}")
    if public := groups.get("public"):
        if path_to(graph, public, set.union(*(groups[r] for r in ROLES))):
            raise ValueError("Public packages reach application layers")
    return {role: len(groups[role]) for role in ROLES}


@contextmanager
def instrument(source, language, sites):
    originals = {}
    try:
        for role, site in sites.items():
            path = source / site.file
            originals[path] = path.read_bytes()
            indent = site.before[:len(site.before) - len(site.before.lstrip())]
            marker = f"ARCH-001/{role}"
            statement = {"go": f'println("{marker}")', "rust": f'eprintln!("{marker}");',
                         "python": f'print("{marker}", file=__import__("sys").stderr)'}[language]
            replace(path, site.before, indent + statement + "\n" + site.before)
        yield
    finally:
        for path, content in originals.items():
            path.write_bytes(content)


def build(source, language):
    if language == "go":
        return golang.build(source)
    if language == "python":
        return python_cli.build(source)
    run(source, "cargo", "build", "--locked", "-p", "cli")
    return [source / "target/debug/ckeletin-rust", "--no-audit"]


def trace(source, program, command, expected):
    result = run(source, *program, "--output", "json", command)
    if result.stderr.splitlines() != [f"ARCH-001/{role}" for role in expected]:
        raise ValueError(f"Unexpected {command} trace: {result.stderr[:500]}")
    return json.loads(result.stdout)


def check(language, work):
    source = unpack(work, "py" if language == "python" else language, "next")
    read, sites, bypass = layout(language, source)
    snapshot = read()
    counts = inspect(language, snapshot, sites)
    print("ARCH-001", language, "packages", counts)
    feature = "hello" if language == "python" else "ping"
    program = build(source, language)
    baseline = {cmd: cli(source, program, "--output", "json", cmd) for cmd in (feature, "catalog")}
    if any(value["command"] != cmd for cmd, value in baseline.items()):
        raise ValueError("Unexpected baseline command")
    if not baseline[feature]["data"]["message"] or feature not in catalog_paths(baseline["catalog"]["data"]):
        raise ValueError("Expected a working feature in the catalog")
    with instrument(source, language, sites):
        program = build(source, language)
        for command, roles in ((feature, ROLES), ("catalog", ("entry", "infrastructure"))):
            if trace(source, program, command, roles) != baseline[command]:
                raise ValueError(f"Instrumentation changed the {command} result")
            print("ARCH-001", language, command, *roles)
        replace(source / sites["command"].file, *bypass)
        if read() != snapshot:
            raise ValueError("Bypass changed the static dependencies")
        changed = trace(source, build(source, language), feature, ("entry", "command", "infrastructure"))
        if (changed["command"] != feature or changed["data"]["message"] != "bypass"
                or changed == baseline[feature]):
            raise ValueError("Expected the command to bypass business logic")
        print("ARCH-001", language, "business bypass detected with unchanged dependencies")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print("arch001=verified", file=out)
    print("ARCH-001", language, "verified")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_layer_roles(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
