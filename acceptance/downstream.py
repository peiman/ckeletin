"""Compile isolated consumer workspaces before and after explicit migrations."""

import json
import shutil

import pytest

from .consumer.project import PINS, assert_preserved, files, replace, run, seed, snapshot, unpack
from .released import migrate_catalog


def test_rust_pre_framework_boundary(tmp_path):
    first = unpack(tmp_path, "rust", "pre_framework")
    assert (first / "Cargo.toml").is_file()
    assert not (first / ".ckeletin").exists()


def migrate_source(project, source):
    main = project / "crates/cli/src/main.rs"
    if source in {"rust", "ioguard"}:
        # These versions predate the embedded project defaults file.
        with (project / "ckeletin-project.toml").open("x") as settings:
            settings.write("[defaults]\n")
    if source == "rust":
        replace(
            main,
            "Config::load(cli.config.as_deref())",
            'Config::load(cli.config.as_deref(), "DEMO_")',
        )
        replace(
            main,
            "file_enabled: config.log_file_enabled,",
            "file_enabled: config.log_file_enabled,\n        file_best_effort: false,",
        )
    if source == "muster":
        migrate_catalog(project)


def qualify(project, candidate):
    seed(project)
    run(project, "cargo", "check", "--workspace", "--locked")
    print("locked baseline passed", flush=True)
    migrate_source(project, project.name)
    before = snapshot(project, (".ckeletin", "Cargo.lock"))
    shutil.rmtree(project / ".ckeletin")
    shutil.copytree(candidate / ".ckeletin", project / ".ckeletin")
    run(project, "cargo", "check", "--workspace")
    run(project, "cargo", "check", "--workspace", "--locked")
    assert_preserved(project, before, (".ckeletin", "Cargo.lock"))
    print("migrated workspace compiles with candidate", flush=True)


@pytest.mark.parametrize("source", ["muster", "ioguard", "rust"])
def test_rust_downstream(tmp_path, source):
    original = unpack(tmp_path, source, "older" if source == "rust" else "start")
    project = original.rename(tmp_path / source)
    qualify(project, unpack(tmp_path, "rust", "next"))


@pytest.mark.parametrize("source", ["muster", "ioguard"])
def test_rust_adopted_contract(tmp_path, source):
    """Test the consumer's own integration at the exact recorded import."""
    project = unpack(tmp_path, source, "adoption")
    imported = unpack(tmp_path, "rust", "adopted")
    assert (project / ".ckeletin-imported").read_text().strip() == PINS["rust"]["adopted"]
    assert files(project / ".ckeletin") == files(imported / ".ckeletin")
    seed(project)
    run(project, "cargo", "build", "--locked", "--bin", source)
    binary = project / "target/debug" / source
    if source == "muster":
        result = run(project, binary, "--no-audit", "--output", "json", "catalog")
        catalog = json.loads(result.stdout)["data"]
        assert catalog["name"] == source
        assert {"control", "process", "readiness"} <= {c["name"] for c in catalog["commands"]}
        failure = run(project, binary, "--no-audit", "--output", "json", "--config",
                      tmp_path / "missing.toml", "ping", check=False)
        assert failure.returncode != 0 and not failure.stderr
        error = json.loads(failure.stdout)
        assert error["status"] == "error"
        assert isinstance(error["error"], str) and error["error"]
    else:
        result = run(project, binary, "scan", stdin="hello world")
        assert json.loads(result.stdout)["verdict"] == "allow"
    assert not result.stderr
