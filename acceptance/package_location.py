"""ARCH-007. Inspect the pinned source before challenging the native checks."""
import json
import os
from pathlib import Path
import sys
import tempfile
import tomllib

import pytest

from .consumer import python_cli
from .consumer.project import git, replace, run, unpack
from .infrastructure import go_reader, injected, path_to, python_reader, validate_layers

# Scan the archive before installing dependencies or compiling any target.
# Cargo and Go package graphs alone cannot see loose files.
LAYOUT = {
    "go": ("go", {"main.go", "main_test.go"},
           ("cmd", "internal", "pkg", "scripts", "test", "testdata", ".ckeletin/pkg", ".ckeletin/scripts")),
    "python": ("py", {"app/__init__.py", "app/__main__.py"},
               ("app/commands", "app/logic", "app/public", "framework", "tests")),
}
RUST_MEMBERS = {"crates/cli", "crates/commands", "crates/domain", "crates/infrastructure",
                ".ckeletin/crate", ".ckeletin/catalog-clap", ".ckeletin/conform"}


def misplaced(source, language):
    if language == "rust":
        suffix = "rs"
        files = {f"{crate}/build.rs" for crate in RUST_MEMBERS}
        roots = [".ckeletin/tests/violations"] + [
            f"{crate}/{directory}" for crate in RUST_MEMBERS
            for directory in ("src", "tests", "benches", "examples")]
    else:
        suffix, files, roots = LAYOUT[language]
    paths = sorted(path.relative_to(source) for path in source.rglob(f"*.{suffix}") if path.is_file())
    if not paths:
        raise ValueError(f"No {language} sources")
    print("ARCH-007", language, len(paths), "source files")
    return [p.as_posix() for p in paths if p.as_posix() not in files and not any(
        Path(root) in p.parents for root in roots)]


def challenge(source, language, native, controls):
    """Require a clean pass and a specific diagnosis for every isolated mutation."""
    if not {"root", "directory"} <= controls.keys():
        raise ValueError("Both placement controls are required")
    native()
    for name, (relative, text, witness) in controls.items():
        path = source / relative
        if path.exists():
            raise ValueError(f"Control would overwrite {relative}")
        created = not path.parent.exists()
        if created:
            path.parent.mkdir()
        try:
            with injected(path, text):
                native(relative, witness)
                print("ARCH-007", language, name, "detected")
        finally:
            if created:
                path.parent.rmdir()
    native()
    print("ARCH-007", language, "restored layout passed")


def assert_native(result, *expected):
    output = result.stdout + result.stderr
    if not expected and result.returncode == 0:
        return
    if expected and result.returncode > 0 and all(token in output for token in expected):
        return
    raise ValueError(f"Expected {expected or 'success'}, got {result.returncode}: {output[-1800:]}")


def go(source):
    module, read = go_reader(source)
    graph, layers, _ = read()
    validate_layers(graph, layers, {"public"})
    private = {name for name in graph if name.startswith("internal/")}
    if not private or layers["public"] != {name for name in graph if name.startswith("pkg/")}:
        raise ValueError("Incomplete Go package inventory")
    if found := path_to(graph, layers["public"], private):
        return found

    def native(*expected):
        if expected and expected[0].startswith("pkg/"):
            changed, mapping, _ = read()
            if path_to(changed, mapping["public"], private) != ["pkg/checkmate", "internal/ping"]:
                raise ValueError("Go graph missed the planted private import")
        result = run(source, "bash", ".ckeletin/scripts/validate-package-organization.sh", check=False)
        assert_native(result, *expected)

    outside = "outside designated Go directories"
    challenge(source, "go", native, {
        "root": ("archprobe.go", "package main\n", outside),
        "directory": ("pkgextra/archprobe.go", "package pkgextra\n", outside),
        "private": ("pkg/checkmate/archprobe.go",
                    f'package checkmate\nimport (_ `{module}/internal/ping`)\n', "imports private"),
    })


def python(source):
    read = python_reader(source)
    graph, layers, _ = read()
    validate_layers(graph, layers, {"public", "command", "business", "entry"})
    private = layers["business"] | layers["command"] | layers["entry"]
    if found := path_to(graph, layers["public"], private):
        return found
    interpreter = python_cli.build(source)[0]

    def native(relative=None, witness=None):
        if relative == public:
            changed, mapping, _ = read()
            if path_to(changed, mapping["public"], private) != ["app.public.archprobe", witness]:
                raise ValueError(f"Python graph missed the planted import of {witness}")
        script = ("from framework.checks.layers import find_layer_violations\n"
                  "from pathlib import Path\nimport json\n"
                  "print(json.dumps(find_layer_violations(Path.cwd())))")
        errors = json.loads(run(source, interpreter, "-c", script).stdout)
        if relative is None:
            if not errors:
                return
        elif any(witness in error and (relative in error or
                 ("app.public.archprobe" in error and "BROKEN" in error)) for error in errors):
            return
        raise ValueError(f"Unexpected Python inspection for {relative}: {errors}")

    outside = "outside a layer directory"
    public = "app/public/archprobe.py"
    challenge(source, "python", native, {
        "root": ("archprobe.py", "x = 1\n", outside),
        "directory": ("tests_extra/archprobe.py", "x = 1\n", outside),
        "loose": ("app/archprobe.py", "x = 1\n", outside),
        "private": (public, "import app.logic.greeting\n", "app.logic.greeting"),
        "commands": (public, "from .. import commands\n", "app.commands"),
        "entry": (public, "import app.__main__\n", "app.__main__"),
    })


def validate_rust_layout(source):
    metadata = json.loads(run(source, "cargo", "metadata", "--locked", "--no-deps",
                              "--format-version=1").stdout)
    members = {Path(p["manifest_path"]).parent.relative_to(metadata["workspace_root"]).as_posix()
               for p in metadata["packages"]}
    config = source / "ckeletin-project.toml"
    if members != RUST_MEMBERS or tomllib.loads(config.read_text())["layers"].get("public"):
        raise ValueError("Reassess Rust member roots and the public layer")


def rust(source):
    def native(*expected):
        result = run(source, "cargo", "test", "--locked", "-p", "cli", "--test",
                     "package_location", "sources_belong_to_workspace_members", check=False)
        assert_native(result, *expected)
        if "running 1 test" not in result.stdout:
            raise ValueError("Rust placement test did not run")

    outside = "outside designated Rust directories"
    challenge(source, "rust", native, {
        "root": ("archprobe.rs", "pub struct Probe;\n", outside),
        "directory": ("crates/domain/src_extra/archprobe.rs", "pub struct Probe;\n", outside),
    })

    # Build once against the locked pin. Run the same manifest reader against
    # a temporary public crate, without resolving dependencies or changing Cargo.lock.
    build = run(source, "cargo", "test", "--locked", "-p", "ckeletin", "--test", "arch_allowlist",
                "--no-run", "--message-format=json")
    artifacts = [json.loads(line) for line in build.stdout.splitlines()]
    binary, = [item["executable"] for item in artifacts if item.get("executable")
               and item["target"]["name"] == "arch_allowlist"]
    config = source / "ckeletin-project.toml"
    original = config.read_bytes()
    crate = source / "crates/archpublic"
    (crate / "src").mkdir(parents=True)
    try:
        replace(config, 'domain = ["crates/domain"]',
                'domain = ["crates/domain"]\npublic = ["crates/archpublic"]')
        manifest = crate / "Cargo.toml"
        with injected(manifest, '[package]\nname="archpublic"\nversion="0.1.0"\nedition="2024"\n'), \
                injected(crate / "src/lib.rs", "pub struct Probe;\n"):
            args = (binary, "public_dependencies_are_exactly_the_allowlist_and_do_not_reach_private_layers",
                    "--exact", "--nocapture")
            dependency = "\n[target.'cfg(windows)'.dependencies]\n" + (
                'peer = {package="domain", path="../domain"}\n')
            with tempfile.TemporaryDirectory(dir=crate.parent) as tmp:
                sibling = Path(tmp)
                git(sibling, "init", "-b", "main")
                (sibling / "src").mkdir()
                (sibling / "src/lib.rs").touch()
                copy = sibling / "Cargo.toml"
                bad = manifest.read_text() + dependency
                copy.write_text(bad)
                for broken in (False, True, False):
                    with injected(manifest, dependency if broken else ""):
                        result = run(source, *args, check=False)
                        if broken:
                            assert_native(result, "archpublic/Cargo.toml",
                                          "depends on private layer", '"domain"')
                        elif result.returncode or "1 passed" not in result.stdout or "SKIP" in result.stderr:
                            raise ValueError(f"Temporary public crate did not pass: {result}")
                    assert copy.read_text() == bad
                print("ARCH-007 rust private detected and restored with foreign copy present")
    finally:
        config.write_bytes(original)
        (crate / "src").rmdir()
        crate.rmdir()


def check(language, work):
    source = unpack(work, "py" if language == "python" else language, "next")
    if language == "rust":
        validate_rust_layout(source)
    violation = misplaced(source, language) or {"go": go, "python": python, "rust": rust}[language](source)
    status = "failed" if violation else "verified"
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"arch007={status}", file=out)
    if violation:
        raise SystemExit("ARCH-007 violation: " + " -> ".join(violation))
    print("ARCH-007", language, status)


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_package_location(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
