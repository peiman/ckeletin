"""ENF-011. Challenge the same consumer with foreign and owned violations."""

import json
import os
from pathlib import Path
import sys
import tempfile

import pytest

from .consumer import golang, python_cli, rust
from .consumer.project import git, run, seed
from .lifecycle import initialize


class Violation(AssertionError):
    """The tool named or changed nested code, or missed the owned violation."""


NAMES = ("enf011-repo", "enf011-linked", "enf011-module")


def observe(result, expected=None):
    text = (result.stdout + result.stderr).replace("\\", "/")
    assert result.returncode >= 0, text[-2000:]
    if any(name in text for name in NAMES):
        raise Violation(text[-3000:])
    if expected and result.returncode == 0:
        raise Violation(f"accepted owned violation: {expected}")
    if expected:
        assert expected in text, text[-3000:]
    else:
        assert result.returncode == 0, text[-3000:]


def unchanged(snapshot):
    for path, content in snapshot.items():
        if not path.is_file() or path.read_bytes() != content:
            raise Violation(f"nested file modified: {path}")


def fixtures(work, base, language):
    repo, linked, module = (base / name for name in NAMES)
    repo.mkdir(parents=True)
    git(repo, "init", "-b", "main")
    origin = work / "foreign"
    origin.mkdir()
    (origin / "README").write_text("Independent checkout\n")
    seed(origin)
    git(origin, "worktree", "add", "--detach", str(linked), "HEAD")
    assert (repo / ".git").is_dir() and (linked / ".git").is_file()
    module.mkdir()
    files = {}
    for folder in (repo, linked, module):
        if language == "go":
            if folder == module:
                files[folder / "go.mod"] = "module example.org/foreign\n"
            files[folder / "leak.go"] = 'package foreign\nimport _ "example.org/demo/internal/private"\n'
            files[folder / "broken.go"] = "package foreign\nfunc (\n"
        elif language == "rust":
            prefix = "[workspace]\n" if folder == module else ""
            files[folder / "Cargo.toml"] = prefix + '[package]\nname = "ckeletin-rust"\nversion = "1.0.0"\n'
            (folder / "src").mkdir()
            files[folder / "src/lib.rs"] = "fn broken(\n"
        else:
            if folder == module:
                files[folder / "pyproject.toml"] = '[project]\nname = "foreign"\nversion = "1.0.0"\n'
            files[folder / "__init__.py"] = 'get("app.message")\n'
            files[folder / "test_broken.py"] = "def broken(\n"
    for path, text in files.items():
        path.write_text(text)
    return {path: path.read_bytes() for path in files}


def observe_package(result, expected):
    """Distinguish a wrong finding from a tool that could not check the package."""
    assert result.returncode in (0, 1), result
    try:
        data = json.loads(result.stdout)
    except ValueError as error:
        raise AssertionError("Missing package report") from error
    assert isinstance(data, dict) and {"modules", "forbidden_chain"} <= data.keys(), data
    owned = ["toolbox", "toolbox.api", "toolbox.bridge", "toolbox.engine"]
    if data["modules"] != owned:
        raise Violation(f"Wrong package inventory: {data}")
    if data["forbidden_chain"] != expected or result.returncode != int(bool(expected)):
        raise Violation(f"Expected {expected}, got {data}")


def named_package(project, work):
    # A project manifest is a default discovery boundary. Select this package
    # explicitly from its parent without opening any of its nested checkouts.
    package = project / "tools/src/toolbox"
    package.mkdir(parents=True)
    (project / "tools/pyproject.toml").write_text('[project]\nname = "toolbox"\n')
    (package / "__init__.py").write_text("raise RuntimeError('do not import the application')\n")
    (package / "api.py").write_text("from . import bridge\n")
    (package / "engine.py").write_text("from . import api\n")
    bridge = package / "bridge.py"
    bridge.touch()
    isolated = work / "named"
    isolated.mkdir()
    foreign = fixtures(isolated, package, "python")
    for folder in NAMES:
        path = package / folder / "bridge.py"
        path.write_text("from . import engine\n")
        foreign[path] = path.read_bytes()
    chain = ["toolbox.api", "toolbox.bridge", "toolbox.engine"]
    for expected in (None, chain, None):
        bridge.write_text("from . import engine\n" if expected else "")
        result = run(project, python_cli.build(project)[0], "-m", "framework.checks.package",
                     "tools/src/toolbox", "toolbox.api", "toolbox.engine", check=False)
        unchanged(foreign)
        observe_package(result, expected)
    print("ENF-011 python named package inventoried, indirect import detected and restored", flush=True)


def rust_placement(project):
    command = ["cargo", "test", "--locked", "-p", "cli", "--test", "package_location",
               "sources_belong_to_workspace_members", "--", "--exact", "--nocapture"]
    misplaced = "crates/cli/enf011.rs"
    path = project / misplaced
    assert not path.exists()
    for expected in (None, misplaced, None):
        if expected:
            path.write_text("fn broken(\n")
        result = run(project, *command, check=False)
        observe(result, expected)
        assert "running 1 test" in result.stdout, result
        if expected:
            path.unlink()
    print("ENF-011 rust placement ignored nested projects and found owned loose source", flush=True)


def exercise(language, work):
    key, adapter, directory = {
        "go": ("go", golang, "pkg"),
        "rust": ("rust", rust, "crates"),
        "python": ("py", python_cli, "app/logic"),
    }[language]
    project, _ = initialize(work, key, adapter, "next")
    base = project / directory
    if language == "go":
        command = ["bash", ".ckeletin/scripts/validate-package-organization.sh"]
        owned = base / "owned/leak.go"
        extra = 'package owned\n\nimport _ "example.org/demo/internal/private"\n'
        expected = "pkg/owned/leak.go: public package imports private example.org/demo/internal/private"
    elif language == "rust":
        command = ["cargo", "test", "--locked", "-p", "ckeletin", "--test", "scaffold_leftover_guard",
                   "this_repos_real_tree_has_no_scaffold_leftovers", "--", "--exact", "--nocapture"]
        owned = base / "cli/Cargo.toml"
        extra = '\n[package.metadata.enf011]\nname = "ckeletin-rust"\n'
        expected = "crates/cli/Cargo.toml:"
    else:
        command = [*python_cli.build(project), "check"]
        owned = base / "owned.py"
        extra = 'get("app.message")\n'
        expected = "app/logic/owned.py:1: config get uses a raw string"

    def gate(expected=None):
        result = run(project, *command, check=False)
        observe(result, expected)
        if language == "rust":
            assert "running 1 test" in result.stdout and "SKIP" not in result.stderr, result

    gate()
    snapshot = fixtures(work, base, language)
    gate()
    if language == "go":
        for mode in ("check", "fix"):
            observe(run(project, "bash", ".ckeletin/scripts/format-go.sh", mode, check=False))
    unchanged(snapshot)
    print("ENF-011", language, "repository, linked worktree and independent project ignored", flush=True)

    original = owned.read_bytes() if owned.exists() else None
    owned.parent.mkdir(exist_ok=True)
    owned.write_bytes((original or b"") + extra.encode())
    gate(expected)
    if original is None:
        owned.unlink()
    else:
        owned.write_bytes(original)
    gate()
    if language == "rust":
        rust_placement(project)
    elif language == "python":
        named_package(project, work)
    unchanged(snapshot)
    print("ENF-011", language, "owned violation detected and clean result restored", flush=True)


def record(status):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"enf011={status}", file=out)


def check(language, work):
    try:
        exercise(language, work)
    except Violation:
        record("failed")
        raise
    record("partial")
    print("ENF-011", language, "partial")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_nested_checkouts(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
