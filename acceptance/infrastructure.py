"""Check ARCH-005 on an untouched pin, then require both forbidden edges to be detected."""
from collections import deque
import json
import os
from pathlib import Path
import sys
import tempfile
import tomllib

import yaml

from .consumer import python_cli
from .consumer.project import run, unpack


def violation(graph, infra, business, commands):
    """Return a shortest local path to an upper layer. Missing evidence is an error."""
    for layer in (infra, business, commands):
        if not layer or not layer <= graph.keys():
            raise ValueError(f"Missing layer or package: {layer}")
    if infra & (business | commands) or business & commands:
        raise ValueError("Overlapping layer definitions")
    seen = set(infra)
    pending = deque([node] for node in sorted(infra))
    while pending:
        path = pending.popleft()
        for target in sorted(graph[path[-1]] - seen):
            if target not in graph:
                raise ValueError(f"Unresolved local dependency: {target}")
            if target in business or target in commands:
                return path + [target]
            seen.add(target)
            pending.append(path + [target])
    return []


def probe(read, controls):
    graph, infra, business, commands = read()
    found = violation(graph, infra, business, commands)
    if found:
        return found
    print(f"ARCH-005 clean: {len(infra)} infrastructure, {len(business)} business, "
          f"{len(commands)} command nodes")
    covered = set()
    for path, addition, origin, target in controls:
        original = path.read_bytes() if path.exists() else None
        try:
            path.write_bytes((original or b"") + addition.encode())
            detected = violation(*read())
            if detected != [origin, target]:
                raise ValueError(f"Expected {origin} -> {target}, got {detected}")
            covered.add(target)
            print(f"ARCH-005 detected: {origin} -> {target}")
        finally:
            if original is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(original)
    if not covered & business or not covered & commands:
        raise ValueError("Both forbidden directions need controls")
    return []


def go(source):
    module = run(source, "go", "list", "-m").stdout.strip()
    components = yaml.safe_load((source / ".go-arch-lint.yml").read_text())["components"]

    def read():
        # -e retains the actual edges of a cycle introduced by a forbidden import.
        fmt = ('{{.ImportPath}}|{{join .Imports " "}}|{{join .IgnoredGoFiles " "}}|'
               '{{if .Error}}{{.Error.Err}}{{end}}{{range .DepsErrors}}|{{.Err}}{{end}}')
        rows = run(source, "go", "list", "-e", "-tags=dev", "-f", fmt, "./...", "./.ckeletin/pkg/...")
        graph = {}
        for line in rows.stdout.splitlines():
            name, imports, ignored, *errors = line.split("|")
            if set(errors) - {"", "import cycle not allowed"} or any(
                    not f.endswith("_test.go") for f in ignored.split()):
                raise ValueError(f"Incomplete Go package: {line}")
            graph[name.removeprefix(module + "/")] = {
                dep.removeprefix(module + "/") for dep in imports.split() if dep.startswith(module + "/")}

        def layer(key):
            patterns = components[key]["in"]
            nodes = set()
            for pattern in [patterns] if isinstance(patterns, str) else patterns:
                root = pattern.removesuffix("/**")
                nodes.add(root)
                if root != pattern:
                    nodes.update(name for name in graph if name.startswith(root + "/"))
            return nodes

        infra = layer("infrastructure") | layer("output")
        business, commands = layer("business"), layer("commands")
        packages = {p for p in graph if p != module and not p.startswith("test/")}
        unknown = packages - infra - business - commands - layer("presentation") - layer("public")
        if unknown:
            raise ValueError(f"Unclassified Go packages: {sorted(unknown)}")
        return graph, infra, business, commands

    return probe(read, [
        (source / origin / "archprobe.go", f'package {Path(origin).name}\nimport _ "{module}/{target}"\n',
         origin, target)
        for origin in ("internal/xdg", ".ckeletin/pkg/catalog")
        for target in ("internal/ping", "cmd")])


def rust(source):
    layers = tomllib.loads((source / "ckeletin-project.toml").read_text())["layers"]

    def local(path):
        return Path(path).relative_to(source.resolve()).as_posix()

    def read():
        result = run(source, "cargo", "metadata", "--locked", "--format-version", "1", "--no-deps")
        # Paths survive dependency renames. Include build and target-specific declarations.
        graph = {local(Path(pkg["manifest_path"]).parent): {
            local(dep["path"]) for dep in pkg["dependencies"] if "path" in dep}
            for pkg in json.loads(result.stdout)["packages"]}
        return graph, set(layers["infrastructure"]), set(layers["domain"]), set(layers["cli"])

    return probe(read, [
        (source / "crates/infrastructure/Cargo.toml",
         f"""\n[target.'cfg(unix)'.dependencies]\nupper = {{ path = "../{name}", package = "{name}" }}\n""",
         "crates/infrastructure", f"crates/{name}")
        for name in ("domain", "cli")])


def python(source):
    run(source, python_cli.python(), "-m", "venv", ".venv")
    interpreter = python_cli.build(source)[0]
    run(source, interpreter, "-m", "pip", "install", "-q", "-r", "requirements.txt")

    def read():
        # Use the graph behind import-linter without applying the publisher's exclusions.
        result = run(source, interpreter, "-c", """
import grimp, json
g = grimp.build_graph("app", "framework", cache_dir=None)
print(json.dumps({m: sorted(g.find_modules_directly_imported_by(m)) for m in g.modules}))
""")
        graph = {name: set(edges) for name, edges in json.loads(result.stdout).items()}

        def layer(root):
            return {name for name in graph if name == root or name.startswith(root + ".")}

        return graph, layer("framework"), layer("app.logic"), layer("app.commands")

    return probe(read, [
        (source / "framework/archprobe.py", f"import {target}\n", "framework.archprobe", target)
        for target in ("app.logic", "app.commands")])


def check(language, work):
    key = "py" if language == "python" else language
    inspect = {"py": python, "go": go, "rust": rust}[key]
    path = inspect(unpack(work, key, "next"))
    if path:
        if output := os.environ.get("GITHUB_OUTPUT"):
            with open(output, "a") as stream:
                print("violation=true", file=stream)
        raise SystemExit("ARCH-005 violation: " + " -> ".join(path))
    print("ARCH-005 verified")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
