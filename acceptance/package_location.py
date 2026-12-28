"""ARCH-007. Inspect the pinned source before challenging the native checks."""
import json
import os
import shutil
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
           ("cmd", "internal", "pkg", "scripts", "test", "testdata", ".ckeletin/pkg", ".ckeletin/scripts",
            ".ckeletin/test/upgradecheck")),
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


def go_surface(source, module):
    """Use the real public printer with a caller-owned writer and no CLI sources."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ("go.mod", "go.sum"):
            shutil.copyfile(source / name, root / name)
        shutil.copytree(source / "pkg", root / "pkg")
        (root / "main.go").write_text(f"""package main
import ("bytes"; "{module}/pkg/checkmate")
func main() {{
    var out bytes.Buffer
    checkmate.New(checkmate.WithWriter(&out)).CheckSuccess("standalone")
    if !bytes.Contains(out.Bytes(), []byte("standalone")) {{ panic("missing public output") }}
}}
""")
        run(root, "go", "run", "-mod=readonly", ".")
    print("ARCH-007 go public printer worked without the CLI")


def python_surface(source):
    """Run the same example with and without the private modules, ignoring ambient paths."""
    script = """
import sys
sys.path.insert(0, ".")
try:
    from app.public.api import surface
    print(surface())
except ModuleNotFoundError as error:
    print(error.name)
    sys.exit(3)
"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        shutil.copytree(source / "app/public", root / "app/public")
        shutil.copyfile(source / "app/__init__.py", root / "app/__init__.py")
        for cwd in (source, root):
            result = run(cwd, python_cli.python(), "-ISB", "-c", script, check=False)
            missing = result.stdout.strip()
            if (cwd == root and result.returncode == 3
                    and missing in {"app.commands", "app.logic", "app.__main__"}):
                return ["app.public.api.surface", missing]
            if result.returncode or result.stdout != "ckeletin-py\n":
                raise ValueError(f"Inconclusive public call in {cwd}: {result}")
    print("ARCH-007 python example worked without the CLI")
    return []


def go(source):
    module, read = go_reader(source)
    graph, layers, _ = read()
    validate_layers(graph, layers, {"public"})
    private = {name for name in graph if name.startswith("internal/")}
    if not private or layers["public"] != {name for name in graph if name.startswith("pkg/")}:
        raise ValueError("Incomplete Go package inventory")
    if found := path_to(graph, layers["public"], private):
        return found

    go_surface(source, module)
    public = "pkg/checkmate/archprobe.go"

    def native(*expected):
        if expected and expected[0] == public:
            changed, mapping, _ = read()
            if path_to(changed, mapping["public"], private) != ["pkg/checkmate", "internal/ping"]:
                raise ValueError("Go graph missed the planted private import")
        result = run(source, "bash", ".ckeletin/scripts/validate-package-organization.sh", check=False)
        assert_native(result, *expected)

    # A helper alone is allowed. Only its new private edge should trigger a refusal.
    bridge = ".ckeletin/pkg/progress"
    route = ["pkg/checkmate", bridge, "internal/xdg"]
    with injected(source / public, f'package checkmate\nimport _ "{module}/{bridge}"\n'):
        native()
        with injected(source / bridge / "archprobe.go",
                      f'package progress\nimport _ "{module}/internal/xdg"\n'):
            changed, mapping, _ = read()
            if path_to(changed, mapping["public"], private) != route:
                raise ValueError("Go graph missed the two-hop private import")
            native(" -> ".join(route))
        native()
    print("ARCH-007 go native check and graph detected the private path through progress")

    outside = "outside designated Go directories"
    challenge(source, "go", native, {
        "root": ("archprobe.go", "package main\n", outside),
        "directory": ("pkgextra/archprobe.go", "package pkgextra\n", outside),
        "private": (public,
                    f'package checkmate\nimport (_ `{module}/internal/ping`)\n', "imports private"),
    })


def python(source):
    read = python_reader(source)
    graph, layers, _ = read()
    validate_layers(graph, layers, {"public", "command", "business", "entry"})
    private = layers["business"] | layers["command"] | layers["entry"]
    if found := path_to(graph, layers["public"], private):
        return found
    if found := python_surface(source):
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


def rust_helper(source, native, allowlist):
    """An allowed workspace helper can still tie a public crate to private code."""
    surface = source / "crates/archsurface"
    helper = source / "crates/archhelper"
    config = source / "ckeletin-project.toml"
    workspace = source / "Cargo.toml"
    if surface.exists() or helper.exists():
        raise ValueError("Rust helper controls would overwrite existing crates")

    def crate(member, dependencies, body):
        (member / "src").mkdir(parents=True, exist_ok=True)
        (member / "Cargo.toml").write_text(
            f'[package]\nname="{member.name}"\nversion="0.1.0"\nedition="2024"\n'
            f'[dependencies]\n{dependencies}\n')
        (member / "src/lib.rs").write_text(f'pub fn call(_f: fn() -> String) -> String {{ {body} }}\n')

    with injected(workspace, ""), injected(config, ""), injected(source / "Cargo.lock", ""):
        replace(workspace, 'members = [', 'members = ["crates/archsurface", "crates/archhelper", ')
        replace(config, '\n[layers]\n', '\n[layers]\npublic = ["crates/archsurface"]\n')
        replace(config, '\n[allowlists]\n', '\n[allowlists]\npublic = ["archhelper"]\n')
        try:
            crate(surface, 'archhelper={path="../archhelper"}', "archhelper::call(_f)")
            (surface / "src/main.rs").write_text(
                'fn main() { assert!(!archsurface::call(|| "caller".into()).is_empty()); }\n')
            for broken in (False, True, False):
                if broken:
                    crate(helper, 'engine={package="domain", path="../domain"}', "engine::ping::execute().message")
                else:
                    crate(helper, "", "_f()")
                # Only this disposable workspace needs new lock entries.
                run(source, "cargo", "run", "--offline", "--quiet", "-p", "archsurface")
                if broken:
                    native("archsurface -> archhelper -> domain")
                else:
                    allowlist()
                    native()
            print("ARCH-007 rust allowed helper passed, private path detected and restored")
        finally:
            for member in (surface, helper):
                if member.exists():
                    shutil.rmtree(member)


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

    # Build the manifest reader once against the locked pin, before adding any crates.
    build = run(source, "cargo", "test", "--locked", "-p", "ckeletin", "--test", "arch_allowlist",
                "--no-run", "--message-format=json")
    artifacts = [json.loads(line) for line in build.stdout.splitlines()]
    binary, = [item["executable"] for item in artifacts if item.get("executable")
               and item["target"]["name"] == "arch_allowlist"]

    def allowlist(*expected):
        result = run(source, binary, "public_dependencies_are_exactly_the_allowlist_and_do_not_reach_private_layers",
                     "--exact", "--nocapture", check=False)
        assert_native(result, *expected)
        if "running 1 test" not in result.stdout or "SKIP" in result.stderr:
            raise ValueError(f"Temporary public crate was not checked: {result}")

    rust_helper(source, native, allowlist)
    config = source / "ckeletin-project.toml"
    original = config.read_bytes()
    crate = source / "crates/archpublic"
    peer = source / "crates/archpeer"
    (crate / "src").mkdir(parents=True)
    (peer / "src").mkdir(parents=True)
    try:
        replace(config, 'domain = ["crates/domain"]',
                'domain = ["crates/domain"]\npublic = ["crates/archpeer", "crates/archpublic"]')
        manifest = crate / "Cargo.toml"
        with injected(manifest, '[package]\nname="archpublic"\nversion="0.1.0"\nedition="2024"\n'), \
                injected(crate / "src/lib.rs", "pub fn call(f: fn() -> u8) -> u8 { f() }\n"), \
                injected(peer / "Cargo.toml", '[package]\nname="archpeer"\nversion="0.1.0"\nedition="2024"\n'
                         '[dependencies]\narchpublic={path="../archpublic"}\n'), \
                injected(peer / "src/main.rs", "fn main() { assert_eq!(archpublic::call(|| 42), 42); }\n"):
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
                        if broken:
                            allowlist("archpublic/Cargo.toml", "depends on private layer", '"domain"')
                        else:
                            allowlist()
                    assert copy.read_text() == bad
                print("ARCH-007 rust private detected and restored with foreign copy present")
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                for member in (peer, crate):
                    shutil.copytree(member, root / member.name)
                run(root / peer.name, "cargo", "run", "--offline", "--quiet")
                print("ARCH-007 rust temporary public peer called the restored crate without the CLI")
    finally:
        config.write_bytes(original)
        (peer / "src").rmdir()
        peer.rmdir()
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
