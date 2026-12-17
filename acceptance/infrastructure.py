"""Observe static dependencies on a clean pin, then exercise each forbidden direction."""
import argparse
from collections import deque
from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
import tomllib

import yaml

from .consumer import python_cli
from .consumer.project import run, unpack


INDEPENDENCE = {("infrastructure", "business"), ("infrastructure", "command")}
CRATE_DIRECTIONS = INDEPENDENCE | {("business", "command")}
DIRECTED = CRATE_DIRECTIONS | {
    ("infrastructure", "entry"), ("business", "entry"), ("command", "entry")}
GO_RENDER = ".ckeletin/pkg/render"
GO_OUTPUT = ".ckeletin/pkg/output"
RUST_ENTRY = "crates/cli"
RUST_COMMANDS = "crates/commands"
RUST_CATALOG = ".ckeletin/catalog-clap"
RUST_RUNTIME = ".ckeletin/crate"


def path_to(graph, sources, targets):
    seen = set(sources)
    pending = deque([node] for node in sorted(sources))
    while pending:
        path = pending.popleft()
        for target in sorted(graph[path[-1]] - seen):
            if target not in graph:
                raise ValueError(f"Unresolved local dependency: {target}")
            if target in targets:
                return path + [target]
            seen.add(target)
            pending.append(path + [target])
    return []


def validate_layers(graph, layers, required):
    assigned = set()
    for name in sorted(required):
        nodes = layers.get(name)
        if not nodes or not nodes <= graph.keys():
            raise ValueError(f"Missing layer or package: {name}")
        if assigned & nodes:
            raise ValueError("Overlapping layer definitions")
        assigned.update(nodes)


def violation(graph, layers, directions=INDEPENDENCE):
    """Prefer a direct witness over an indirect consequence of the same edge."""
    validate_layers(graph, layers, {layer for pair in directions for layer in pair})
    paths = [path_to(graph, layers[a], layers[b]) for a, b in sorted(directions)]
    found = min(filter(bool, paths), key=len, default=[])
    if not found and directions == DIRECTED:
        if not path_to(graph, layers["entry"], layers["command"]):
            raise ValueError("No static path from the entry point to the command layer")
    return found


@contextmanager
def injected(path, addition):
    original = path.read_bytes() if path.exists() else None
    try:
        path.write_bytes((original or b"") + addition.encode())
        yield
    finally:
        if original is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(original)


def probe(read, controls, directions=INDEPENDENCE):
    graph, layers = read()
    found = violation(graph, layers, directions)
    if found:
        return found
    rule = "ARCH-005" if directions == INDEPENDENCE else "ARCH-002"
    print(f"{rule} clean: " + ", ".join(f"{len(nodes)} {key}" for key, nodes in layers.items()))
    covered = set()
    for path, addition, origin, target in controls:
        with injected(path, addition):
            changed, mapping = read()
            detected = violation(changed, mapping, directions)
            if detected != [origin, target]:
                raise ValueError(f"Expected {origin} -> {target}, got {detected}")
            covered.update((a, b) for a, b in directions
                           if origin in mapping[a] and target in mapping[b])
            print(f"{rule} detected: {origin} -> {target} ({addition.strip().splitlines()[-1]})")
    if missing := directions - covered:
        raise ValueError(f"Missing controls for {sorted(missing)}")
    return []


def go_reader(source):
    module = run(source, "go", "list", "-m").stdout.strip()
    components = yaml.safe_load((source / ".go-arch-lint.yml").read_text())["components"]

    def read():
        # -e retains the actual edges of a cycle introduced by a forbidden import.
        fmt = ('{{.ImportPath}}|{{join .Imports " "}}|{{join .IgnoredGoFiles " "}}|'
               '{{if .Error}}{{.Error.Err}}{{end}}{{range .DepsErrors}}|{{.Err}}{{end}}')
        rows = run(source, "go", "list", "-e", "-tags=dev", "-f", fmt, "./...", "./.ckeletin/pkg/...")
        graph, external = {}, {}
        for line in rows.stdout.splitlines():
            name, imports, ignored, *errors = line.split("|")
            # The root is a program. Go still reports the import that caused the error.
            if set(errors) - {"", "import cycle not allowed",
                              f'import "{module}" is a program, not an importable package'} or any(
                    not f.endswith("_test.go") for f in ignored.split()):
                raise ValueError(f"Incomplete Go package: {line}")
            package = name.removeprefix(module + "/")
            local = {dep for dep in imports.split() if dep == module or dep.startswith(module + "/")}
            graph[package] = {dep.removeprefix(module + "/") for dep in local}
            external[package] = set(imports.split()) - local

        def layer(key):
            patterns = components[key]["in"]
            nodes = set()
            for pattern in [patterns] if isinstance(patterns, str) else patterns:
                root = pattern.removesuffix("/**")
                nodes.add(root)
                if root != pattern:
                    nodes.update(name for name in graph if name.startswith(root + "/"))
            return nodes

        infra, output = layer("infrastructure"), layer("output")
        render = layer("render") if "render" in components else set()
        business, commands = layer("business"), layer("commands")
        packages = {p for p in graph if p != module and not p.startswith("test/")}
        presentation, public = layer("presentation"), layer("public") & graph.keys()
        unknown = packages - infra - output - render - business - commands - presentation - public
        if unknown:
            raise ValueError(f"Unclassified Go packages: {sorted(unknown)}")
        layers = {"infrastructure": infra, "business": business, "command": commands,
                  "entry": {module}, "output": output, "presentation": presentation,
                  "render": render, "public": public}
        if render or GO_RENDER in graph:
            validate_layers(graph, layers, layers.keys())
            if render != {GO_RENDER} or output != {GO_OUTPUT} or commands != {"cmd"}:
                raise ValueError("Unexpected Go command or renderer mapping")
        return graph, layers, external

    return module, read


def go(source, directions=INDEPENDENCE):
    module, packages = go_reader(source)

    def read():
        graph, layers, _ = packages()
        # Older pins combine rendering and command wiring. Protect shared rendering
        # against reverse dependencies on either layout.
        if renderer := layers.pop("render"):
            layers["infrastructure"].update(renderer)
            layers["command"].update(layers.pop("output"))
        else:
            layers["infrastructure"].update(layers.pop("output"))
        return graph, layers

    origins = {"infrastructure": ("internal/xdg", ".ckeletin/pkg/catalog"),
               "business": ("internal/ping",), "command": ("cmd",)}
    if (source / GO_RENDER).is_dir():
        origins["infrastructure"] += (GO_RENDER,)
    targets = {"business": "internal/ping", "command": "cmd", "entry": module}
    controls = []
    for lower, upper in sorted(directions):
        target = targets[upper]
        package = module if upper == "entry" else f"{module}/{target}"
        for origin in origins[lower]:
            addition = f'package {Path(origin).name}\nimport _ "{package}"\n'
            controls.append((source / origin / "archprobe.go", addition, origin, target))
    return probe(read, controls, directions)


def rust_layers(declared, kinds, normal):
    """Distinguish the released combined package from the split application."""
    layers = {"infrastructure": set(declared["infrastructure"]) | {RUST_RUNTIME},
              "business": set(declared["domain"]), "command": set(declared["cli"])}
    if layers["command"] == {RUST_COMMANDS}:
        layers["entry"] = {RUST_ENTRY}
        if RUST_COMMANDS not in normal.get(RUST_ENTRY, set()):
            raise ValueError("Missing unconditional Rust entry to command dependency")
    elif layers["command"] != {RUST_ENTRY}:
        raise ValueError("Unrecognized Rust command layout")
    validate_layers(kinds, layers, layers.keys())
    # The upstream conformance generator has its own binary. It is build tooling.
    libraries = set.union(*layers.values(), {RUST_CATALOG}) - {RUST_ENTRY}
    if set(kinds) != libraries | {RUST_ENTRY, ".ckeletin/conform"}:
        raise ValueError("Unclassified Rust workspace layout")
    if "bin" not in kinds[RUST_ENTRY] or "lib" in kinds[RUST_ENTRY]:
        raise ValueError("Expected a binary-only Rust application entry")
    for package in libraries:
        if "lib" not in kinds[package] or "bin" in kinds[package]:
            raise ValueError(f"Expected a Rust library: {package}")
    return layers


def rust_reader(source, *, production_only=False):
    layers = tomllib.loads((source / "ckeletin-project.toml").read_text())["layers"]

    def local(path):
        return Path(path).relative_to(source.resolve()).as_posix()

    def read():
        result = run(source, "cargo", "metadata", "--locked", "--format-version", "1", "--no-deps")
        # Paths survive dependency renames. Include build and target-specific declarations.
        graph, external = {}, {}
        kinds, normal = {}, {}
        for pkg in json.loads(result.stdout)["packages"]:
            name = local(Path(pkg["manifest_path"]).parent)
            kinds[name] = {kind for target in pkg["targets"] for kind in target["kind"]}
            normal[name] = {local(dep["path"]) for dep in pkg["dependencies"] if "path" in dep
                            and not (dep["kind"] or dep["target"] or dep["optional"])}
            deps = [dep for dep in pkg["dependencies"] if not production_only or dep["kind"] != "dev"]
            graph[name] = {local(dep["path"]) for dep in deps if "path" in dep}
            external[name] = {dep["name"] for dep in deps if "path" not in dep}
        return graph, rust_layers(layers, kinds, normal), external

    return read


def rust(source, directions=INDEPENDENCE):
    read = rust_reader(source)

    def dependencies():
        graph, layers, _ = read()
        layers["command"].add(RUST_CATALOG)
        return graph, layers

    split = "entry" in read()[1]
    names = {"infrastructure": "infrastructure", "business": "domain",
             "command": "commands" if split else "cli", "entry": "cli"}
    controls = []
    for lower, upper in sorted(directions):
        origin, name = f"crates/{names[lower]}", names[upper]
        addition = ("\n[target.'cfg(unix)'.dependencies]\n"
                    f'upper = {{ path = "../{name}", package = "{name}" }}\n')
        controls.append((source / origin / "Cargo.toml", addition, origin, f"crates/{name}"))
    return probe(dependencies, controls, directions)


def python_reader(source):
    run(source, python_cli.python(), "-m", "venv", ".venv")
    interpreter = python_cli.build(source)[0]
    run(source, interpreter, "-m", "pip", "install", "-q", "-r", "requirements.txt")

    def read():
        # Use the graph behind import-linter without applying the publisher's exclusions.
        result = run(source, interpreter, "-c", """
import grimp, json
g = grimp.build_graph("app", "framework", cache_dir=None, include_external_packages=True)
print(json.dumps({m: sorted(g.find_modules_directly_imported_by(m)) for m in g.modules}))
""")
        # With python -m app the bare __main__ alias also names the application entry.
        modules = json.loads(result.stdout)
        local = {m for m in modules if m.split(".")[0] in ("app", "framework")}
        graph, external = {}, {}
        for name in local:
            edges = {"app.__main__" if dep == "__main__" else dep for dep in modules[name]}
            graph[name] = edges & local
            external[name] = edges - local
            if "." in name:
                graph[name].add(name.rsplit(".", 1)[0])  # package initialization

        def layer(root):
            return {name for name in graph if name == root or name.startswith(root + ".")}

        return graph, {"infrastructure": layer("framework"), "business": layer("app.logic"),
                       "command": layer("app.commands"), "entry": {"app.__main__"},
                       "public": layer("app.public")}, external

    return read


def python(source, directions=INDEPENDENCE):
    read = python_reader(source)

    names = {"infrastructure": "framework", "business": "app.logic",
             "command": "app.commands", "entry": "app.__main__"}
    controls = []
    for lower, upper in sorted(directions):
        origin, target = names[lower], names[upper]
        path = source / origin.replace(".", "/") / "archprobe.py"
        controls.append((path, f"import {target}\n", f"{origin}.archprobe", target))
        if upper == "entry":
            controls.append((path, "from __main__ import entry\n", f"{origin}.archprobe", target))
    return probe(lambda: read()[:2], controls, directions)


def check(language, work, directed=False):
    key = "py" if language == "python" else language
    inspect = {"py": python, "go": go, "rust": rust}[key]
    rule = "ARCH-002" if directed else "ARCH-005"
    source = unpack(work, key, "next")
    directions = DIRECTED if directed else INDEPENDENCE
    if directed and key == "rust" and "entry" not in rust_reader(source)()[1]:
        directions = CRATE_DIRECTIONS
    path = inspect(source, directions)
    scope = "partial" if directions == CRATE_DIRECTIONS else "verified"
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as stream:
            if directed:
                print("arch002=" + ("failed" if path else scope), file=stream)
            elif path:
                print("violation=true", file=stream)
    if path:
        raise SystemExit(f"{rule} violation: " + " -> ".join(path))
    if scope == "partial":
        print("ARCH-002 partial: Cargo cannot separate entry and command in the CLI crate")
    else:
        print(f"{rule} verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=("go", "rust", "python"))
    parser.add_argument("--directed", action="store_true", help="check ARCH-002 instead of ARCH-005")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(args.language, Path(work), args.directed)
