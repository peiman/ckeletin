"""ARCH-004. Observe production imports and prove the reader can see a peer edge."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest

from .consumer import python_cli
from .consumer.project import environment, replace, run, unpack
from .infrastructure import go_reader, injected, python_reader, rust_reader, validate_layers


def forbidden(language, snapshot, allowed):
    graph, layers, external = snapshot
    validate_layers(graph, layers, {"business", "infrastructure", "command", "entry"})
    if not layers["business"] <= external.keys():
        raise ValueError("Incomplete external dependency inventory")
    for origin in sorted(layers["business"]):
        permitted = layers["infrastructure"].copy()
        if language == "python":
            # Imports initialize their parent packages. A feature owns its submodules.
            permitted.update({"app", "app.logic"})
            unit = origin.split(".")[:3]
            if len(unit) == 3:
                permitted.update(n for n in layers["business"] if n.split(".")[:3] == unit)
        blocked = graph[origin] - permitted
        blocked.update(dep for dep in external[origin] if not allowed(dep))
        if blocked:
            return origin, min(blocked)
    return None


def challenge(language, read, allowed, controls, native=None):
    original = read()
    violation = forbidden(language, original, allowed)
    if violation:
        return violation
    print("ARCH-004", language, "business:", *sorted(original[1]["business"]))
    if native:
        native(None, None)
    if set(controls) != {"peer", "external"}:
        raise ValueError("Both business dependency controls are required")
    for kind, (file, addition, origin, target) in controls.items():
        with injected(file, addition):
            changed = read()
            if kind == "peer" and (origin == target or target not in changed[1]["business"]):
                raise ValueError("Expected a second business unit")
            if kind == "external" and target not in changed[2][origin]:
                raise ValueError("Expected an external dependency")
            if forbidden(language, changed, allowed) != (origin, target):
                raise ValueError(f"Missed {origin} -> {target}")
            if native:
                native(file, target)
            print("ARCH-004", language, kind, origin, "->", target, "detected")
    if native:
        native(None, None)
    return None


def go(source):
    module, read = go_reader(source)
    standard = set(run(source, "go", "list", "std").stdout.splitlines())
    if not {"fmt", "os", "time"} <= standard:
        raise ValueError("Missing Go standard library inventory")
    path = source / "internal/ping/archprobe.go"
    peer = "internal/dev"
    vendor = "github.com/spf13/viper"

    def native(file, target):
        result = run(source, "task", "validate:layering", check=file is None)
        if file is None:
            return
        lines = (result.stdout + result.stderr).splitlines()
        if result.returncode <= 0 or not any(file.name in line and target in line for line in lines):
            raise ValueError(f"Go layering task did not reject {target}: {result}")

    return challenge("go", read, standard.__contains__, {
        "peer": (path, f'package ping\nimport _ "{module}/{peer}"\n', "internal/ping", peer),
        "external": (path, f'package ping\nimport _ "{vendor}"\n', "internal/ping", vendor),
    }, native)


def python(source):
    read = python_reader(source)
    interpreter = python_cli.build(source)[0]
    standard = set(run(source, interpreter, "-c", "import sys; print(*sys.stdlib_module_names)").stdout.split())
    if "pathlib" not in standard:
        raise ValueError("Missing Python standard library inventory")
    path = source / "app/logic/archprobe.py"

    def native(file, target):
        # Run the real command, skipping only the nested coverage suite.
        result = subprocess.run(
            [*python_cli.build(source), "--output", "json", "check"], cwd=source,
            env=environment(source) | {"CKELETIN_COVERAGE_CHILD": "1"},
            text=True, capture_output=True, timeout=1800,
        )
        report = json.loads(result.stdout)
        if file is None:
            if result.returncode or report["status"] != "success" or report["data"]["failures"]:
                raise ValueError(f"Unexpected Python check failure: {result}")
            return
        expected = f"{file.relative_to(source)}:1: forbidden business import {target}"
        if (result.returncode != 1 or report["status"] != "error"
                or report["error"]["code"] != "check" or report["error"]["message"] != expected):
            raise ValueError(f"Python check did not reject {target}: {result}")

    return challenge("python", read, lambda name: name.split(".")[0] in standard, {
        "peer": (path, "from .greeting import greet as hello\n", "app.logic.archprobe", "app.logic.greeting"),
        "external": (path, "import coverage as vendor\n", "app.logic.archprobe", "coverage"),
    }, native)


@contextmanager
def second_domain(source):
    # Cargo only sees dependencies between crates. Add a real workspace member
    # to challenge the reader without claiming the original had two crates.
    config = source / "ckeletin-project.toml"
    original = config.read_bytes()
    workspace = source / "Cargo.toml"
    manifest = workspace.read_bytes()
    crate = source / "crates/archpeer"
    (crate / "src").mkdir(parents=True)
    try:
        replace(workspace, '"crates/domain"', '"crates/domain", "crates/archpeer"')
        replace(config, 'domain = ["crates/domain"]', 'domain = ["crates/domain", "crates/archpeer"]')
        with injected(crate / "Cargo.toml", '[package]\nname="archpeer"\nversion="0.1.0"\nedition="2024"\n'), \
                injected(crate / "src/lib.rs", "pub struct Peer;\n"):
            yield
    finally:
        workspace.write_bytes(manifest)
        config.write_bytes(original)
        (crate / "src").rmdir()
        crate.rmdir()


def rust(source):
    def read():
        return rust_reader(source, production_only=True)()

    # Serde derives are permitted. Metadata cannot prove derive-only usage.
    snapshot = read()
    if violation := forbidden("rust", snapshot, {"serde"}.__contains__):
        return violation
    if snapshot[1]["business"] != {"crates/domain"} or snapshot[2]["crates/domain"] != {"serde"}:
        raise ValueError("Reassess the Rust domain layout or serialization dependencies")
    print("ARCH-004 rust original: one domain crate, serde dependency")
    path = source / "crates/domain/Cargo.toml"
    target = "\n[target.'cfg(windows)'.dependencies]\n"
    # A module edge inside this single crate does not appear in Cargo metadata.
    with injected(source / "crates/domain/src/lib.rs", "\npub mod probe { pub use crate::ping::execute; }\n"):
        run(source, "cargo", "check", "--locked", "-p", "domain", "--lib")
        if read() != snapshot:
            raise ValueError("Unexpected change to the crate graph for a module import")
        print("ARCH-004 rust intra-crate import compiled without a Cargo edge")
    with second_domain(source):
        violation = challenge("rust", read, {"serde"}.__contains__, {
            "peer": (path, target + 'peer = {package="archpeer", path="../archpeer"}\n',
                     "crates/domain", "crates/archpeer"),
            "external": (path, target + 'vendor = {package="figment", version="0.10"}\n',
                         "crates/domain", "figment"),
        })
        if violation:
            raise ValueError(f"Unexpected dependency in temporary workspace: {violation}")
    return None


def check(language, work):
    source = unpack(work, "py" if language == "python" else language, "next")
    violation = {"python": python, "go": go, "rust": rust}[language](source)
    status = "failed" if violation else "partial"
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"arch004={status}", file=out)
    if violation:
        raise SystemExit("ARCH-004 violation: " + " -> ".join(violation))
    print("ARCH-004", language, "partial")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_business_isolation(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
