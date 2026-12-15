"""Observe ARCH-003 on the reference sources and inject real framework dependencies."""
import os
from pathlib import Path
import sys
import tempfile

from .consumer.project import unpack
from .infrastructure import go_reader, injected, path_to, python_reader, rust_reader, validate_layers

COBRA = "github.com/spf13/cobra"
PFLAG = "github.com/spf13/pflag"
OUTPUT = ".ckeletin/pkg/output"
CATALOG = ".ckeletin/catalog-clap"
PARSERS = {
    "go": {COBRA, PFLAG, "flag", "github.com/urfave/cli"},
    "py": {"argparse", "click", "typer"},
    "rust": {"clap", "clap_builder", "clap_derive", "structopt", "argh", "pico-args"},
}
EXPECTED = {"go": {COBRA, PFLAG}, "py": {"argparse"}, "rust": {"clap"}}
ADAPTER = {"go": OUTPUT, "rust": CATALOG}


def matches(lang, dep):
    if lang == "go":
        return any(dep == root or dep.startswith(root + "/") for root in PARSERS[lang])
    return dep.split(".")[0] in PARSERS[lang]


def inspect(lang, graph, layers, external):
    """Return a forbidden path. Missing or changed attribution blocks the assessment."""
    required = {"business", "infrastructure", "command"}
    if lang != "rust":
        required.add("entry")
    validate_layers(graph, layers, required)
    commands = layers["command"]
    core = layers["business"] | layers["infrastructure"]
    users = {node: sorted(d for d in deps if matches(lang, d)) for node, deps in external.items()}
    users = {node: deps for node, deps in users.items() if deps}
    adapter = ADAPTER.get(lang)
    for node in sorted(users.keys() - commands):
        if node != adapter or node in core or (lang == "go" and node not in layers["output"]):
            return [node, users[node][0]]
        unexpected = set(users[node]) - EXPECTED[lang]
        if unexpected:
            return [node, min(unexpected)]

    # Entry may import commands. Business and shared services may not reach a
    # parser via a local helper, including either of the command adapters.
    path = path_to(graph, core, users.keys())
    if path:
        return path + [users[path[-1]][0]]
    observed = {dep for node in commands for dep in users.get(node, [])}
    if missing := EXPECTED[lang] - observed:
        raise ValueError(f"Missing command imports: {sorted(missing)}")
    if adapter and (set(users.get(adapter, [])) != EXPECTED[lang]
                    or not path_to(graph, commands, {adapter})):
        raise ValueError(f"Reassess the changed command adapter: {adapter}")
    return []


def probe(lang, read, controls):
    graph, layers, imports = read()
    found = inspect(lang, graph, layers, imports)
    if found:
        return "failed", found
    status = "verified" if "entry" in layers else "partial"
    for node, deps in sorted(imports.items()):
        for library in sorted(d for d in deps if matches(lang, d)):
            print(f"ARCH-003 observed: {node} -> {library}")
            if node not in layers["command"]:
                status = "partial"
    required = {"business", "infrastructure"}
    if lang != "rust":
        required.update({"entry", "public"})
    if lang == "go":
        required.add("presentation")
    missing = {(role, parser) for role in required for parser in EXPECTED[lang]}
    if lang in ADAPTER:
        missing.add(("via adapter", ADAPTER[lang]))
    for path, addition, expected in controls:
        with injected(path, addition):
            changed, mapping, external = read()
            actual = inspect(lang, changed, mapping, external)
            if actual != expected:
                raise ValueError(f"Expected {expected}, got {actual}")
            if len(actual) == 2:
                missing -= {(name, actual[1]) for name, nodes in mapping.items() if actual[0] in nodes}
            elif actual[0] in mapping["business"]:
                missing.discard(("via adapter", actual[-2]))
            print("ARCH-003 detected: " + " -> ".join(actual))
    if missing:
        raise ValueError(f"Missing isolation controls: {sorted(missing)}")
    return status, []


def go(source):
    module, read = go_reader(source)
    controls = []
    for package in ("internal/ping", "internal/xdg", ".ckeletin/pkg/catalog", "internal/ui",
                    "pkg/checkmate", ""):
        for parser in (COBRA, PFLAG):
            code = f'package {Path(package).name or "main"}\nimport _ "{parser}"\n'
            controls.append((source / package / "archprobe.go", code, [package or module, parser]))
    controls.append((source / "internal/ping/archprobe.go",
                     f'package ping\nimport _ "{module}/{OUTPUT}"\n', ["internal/ping", OUTPUT, COBRA]))
    return probe("go", read, controls)


def python(source):
    controls = [(source / "app/__main__.py", "\nimport argparse as parser\n", ["app.__main__", "argparse"])]
    for package in ("app.logic", "framework", "app.public"):
        path = source / package.replace(".", "/") / "archprobe.py"
        controls.append((path, "from argparse import ArgumentParser as Parser\n",
                         [package + ".archprobe", "argparse"]))
    return probe("py", python_reader(source), controls)


def rust(source):
    # Cargo exposes the original package name through aliases and target conditions.
    section = "\n[target.'cfg(windows)'.dependencies]\n"
    controls = [(source / name / "Cargo.toml", section + 'parser = { package = "clap", version = "4" }\n',
                 [name, "clap"]) for name in ("crates/domain", "crates/infrastructure", ".ckeletin/crate")]
    controls.append((source / "crates/domain/Cargo.toml",
                     section + f'bridge = {{ package = "ckeletin-catalog-clap", path = "../../{CATALOG}" }}\n',
                     ["crates/domain", CATALOG, "clap"]))
    return probe("rust", rust_reader(source), controls)


def check(language, work):
    key = "py" if language == "python" else language
    run = {"go": go, "py": python, "rust": rust}[key]
    status, path = run(unpack(work, key, "next"))
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as stream:
            print(f"arch003={status}", file=stream)
    if path:
        raise SystemExit("ARCH-003 violation: " + " -> ".join(path))
    print(f"ARCH-003 {status}")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
