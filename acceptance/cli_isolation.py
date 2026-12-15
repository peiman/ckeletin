"""Observe ARCH-003 on the reference sources and inject real framework dependencies."""
import json
import os
from pathlib import Path
import sys
import tempfile

from .consumer.project import run, unpack
from .infrastructure import (
    GO_OUTPUT as OUTPUT, GO_RENDER, RUST_CATALOG as CATALOG, RUST_ENTRY, RUST_RUNTIME,
    go_reader, injected, path_to, python_reader, rust_reader, validate_layers,
)

COBRA = "github.com/spf13/cobra"
PFLAG = "github.com/spf13/pflag"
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
    if lang != "rust" or "entry" in layers:
        required.add("entry")
    split = lang == "go" and (GO_RENDER in graph or bool(layers.get("render")))
    if split:
        required.update({"output", "render", "presentation", "public"})
    validate_layers(graph, layers, required)
    commands = layers["command"]
    core = layers["business"] | layers["infrastructure"]
    if split:
        # Only the entry point and commands may call the command adapter.
        core = graph.keys() - commands - layers["entry"] - {OUTPUT}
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
    if lang == "rust" and "entry" in layers:
        if not path_to(graph, layers["entry"], commands):
            raise ValueError("Missing Rust command dispatch")
        if CATALOG in graph[RUST_ENTRY]:
            return [RUST_ENTRY, CATALOG, "clap"]
    if split:
        for caller in sorted(layers["presentation"] | {OUTPUT}):
            if GO_RENDER not in graph[caller]:
                raise ValueError(f"Missing renderer dependency from {caller}")
    return []


def probe(lang, read, controls):
    graph, layers, imports = read()
    found = inspect(lang, graph, layers, imports)
    if found:
        return "failed", found
    split = lang == "go" and bool(layers.get("render"))
    command_layer = layers["command"].copy()
    if split or (lang == "rust" and "entry" in layers):
        command_layer.add(ADAPTER[lang])
    status = "verified" if "entry" in layers else "partial"
    for node, deps in sorted(imports.items()):
        for library in sorted(d for d in deps if matches(lang, d)):
            print(f"ARCH-003 observed: {node} -> {library}")
            if node not in command_layer:
                status = "partial"
    required = {"business", "infrastructure"}
    if lang != "rust":
        required.update({"entry", "public"})
    elif "entry" in layers:
        required.add("entry")
    if lang == "go":
        required.add("presentation")
    if split:
        required.add("render")
    missing = {(role, parser) for role in required for parser in EXPECTED[lang]}
    if lang in ADAPTER:
        missing.add(("business", ADAPTER[lang]))
    if lang == "rust" and "entry" in layers:
        missing.add(("entry", CATALOG))
    if split:
        missing.update({("presentation", OUTPUT), ("render", OUTPUT)})
    for path, addition, expected in controls:
        with injected(path, addition):
            changed, mapping, external = read()
            actual = inspect(lang, changed, mapping, external)
            if actual != expected:
                raise ValueError(f"Expected {expected}, got {actual}")
            if len(actual) in {2, 3}:
                missing -= {(name, actual[1]) for name, nodes in mapping.items() if actual[0] in nodes}
            print("ARCH-003 detected: " + " -> ".join(actual))
    if missing:
        raise ValueError(f"Missing isolation controls: {sorted(missing)}")
    return status, []


def go(source):
    module, read = go_reader(source)
    controls = []
    packages = ["internal/ping", "internal/xdg", ".ckeletin/pkg/catalog", "internal/ui",
                "pkg/checkmate", ""]
    callers = ["internal/ping"]
    split = (source / GO_RENDER).is_dir()
    if split:
        packages.append(GO_RENDER)
        callers.extend(["internal/ui", GO_RENDER])
    for package in packages:
        for parser in (COBRA, PFLAG):
            code = f'package {Path(package).name or "main"}\nimport _ "{parser}"\n'
            controls.append((source / package / "archprobe.go", code, [package or module, parser]))
    for caller in callers:
        code = f'package {Path(caller).name}\nimport _ "{module}/{OUTPUT}"\n'
        controls.append((source / caller / "archprobe.go", code, [caller, OUTPUT, COBRA]))
    status, path = probe("go", read, controls)
    if status == "verified":
        verify_renderer(source, module)
    return status, path


def verify_renderer(source, module):
    packages = run(source, "go", "list", "-tags=dev", "-deps", "-f",
                   "{{if not .Standard}}{{.ImportPath}}{{end}}", "./" + GO_RENDER)
    if packages.stdout.split() != [f"{module}/{GO_RENDER}"]:
        raise ValueError("Renderer must depend only on the Go standard library")
    fixture = Path(__file__).with_name("renderer_test.go").resolve()
    result = run(source, "go", "test", "-json", "-count=1", str(fixture))
    events = [json.loads(line) for line in result.stdout.splitlines()]
    if sum(e.get("Test") == "TestRenderingCompatibility" and e["Action"] == "pass" for e in events) != 1:
        raise ValueError("Missing renderer compatibility result")
    print("ARCH-003 Go: standard-library renderer, shared command state and compatible output API")


def python(source):
    controls = [(source / "app/__main__.py", "\nimport argparse as parser\n", ["app.__main__", "argparse"])]
    for package in ("app.logic", "framework", "app.public"):
        path = source / package.replace(".", "/") / "archprobe.py"
        controls.append((path, "from argparse import ArgumentParser as Parser\n",
                         [package + ".archprobe", "argparse"]))
    return probe("py", python_reader(source), controls)


def rust(source):
    # Cargo exposes the original package name through aliases and target conditions.
    read = rust_reader(source)
    split = "entry" in read()[1]
    packages = ["crates/domain", "crates/infrastructure", RUST_RUNTIME]
    if split:
        packages.append(RUST_ENTRY)
    section = "\n[target.'cfg(windows)'.dependencies]\n"
    controls = [(source / name / "Cargo.toml", section + 'parser = { package = "clap", version = "4" }\n',
                 [name, "clap"]) for name in packages]
    controls.append((source / "crates/domain/Cargo.toml",
                     section + f'bridge = {{ package = "ckeletin-catalog-clap", path = "../../{CATALOG}" }}\n',
                     ["crates/domain", CATALOG, "clap"]))
    if split:
        controls.append((source / RUST_ENTRY / "Cargo.toml",
                         section + f'bridge = {{ package = "ckeletin-catalog-clap", path = "../../{CATALOG}" }}\n',
                         [RUST_ENTRY, CATALOG, "clap"]))
    status, path = probe("rust", read, controls)
    if status == "verified":
        verify_rust_entry(source)
    return status, path


def verify_rust_entry(source):
    """Prove that the actual binary compiles, then rejects a direct parser import."""
    args = ("cargo", "check", "--locked", "-p", "cli", "--bin", "ckeletin-rust", "--message-format=json")
    entry = Path(RUST_ENTRY) / "src/main.rs"
    run(source, *args)
    with injected(source / entry, "\nuse clap as ckeletin_parser_probe;\n"):
        rejected = run(source, *args, check=False)
    events = [json.loads(line) for line in rejected.stdout.splitlines()]
    errors = [e["message"] for e in events if e["reason"] == "compiler-message"
              and e["message"].get("code") and e["message"]["code"]["code"] == "E0432"]
    if not rejected.returncode or not any(
        "unresolved import `clap`" in error["message"]
        and any(s["is_primary"] and Path(s["file_name"]) == entry for s in error["spans"])
        for error in errors
    ):
        raise ValueError("Expected the Rust entry target to reject a direct clap import")
    print("ARCH-003 Rust: executable compiled and rejected a direct clap import (E0432)")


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
