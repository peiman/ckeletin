"""Check whether an existing released Rust application accepts the framework alone."""

import json
import shutil

from .consumer.project import (
    assert_preserved,
    commit,
    files,
    git,
    replace,
    run,
    seed,
    snapshot,
    unpack,
    update_result,
)


def test_released_rust(tmp_path):
    original = unpack(tmp_path, "rust", "start")
    project = shutil.copytree(original, tmp_path / "demo")
    upstream = tmp_path / "upstream"
    shutil.copytree(original / ".ckeletin", upstream / ".ckeletin")
    for path in (project, upstream):
        seed(path)
    run(project, "just", "init", "demo")
    git(project, "remote", "add", "ckeletin-upstream", str(upstream))
    (project / "customer.txt").write_text("123\n")
    commit(project, "Customer")
    shutil.rmtree(upstream / ".ckeletin")
    current = unpack(tmp_path, "rust", "next")
    shutil.copytree(current / ".ckeletin", upstream / ".ckeletin")
    commit(upstream, "Upgrade")
    # The released app constructs these structs directly. New framework
    # fields require an explicit change to the consuming application.
    framework = files(project / ".ckeletin")
    lock = (project / "Cargo.lock").read_bytes()
    before = snapshot(project)
    result = run(project, "just", "ckeletin-update", check=False)
    assert result.returncode != 0
    assert "missing field" in result.stderr and "CatalogFlag" in result.stderr
    report = update_result(result)
    assert report["status"] == "compile_failed" and report["rolled_back"] is True
    assert files(project / ".ckeletin") == framework
    if (project / "Cargo.lock").read_bytes() != lock:
        print("Released updater regenerated Cargo.lock. Restoring the saved lockfile.", flush=True)
        (project / "Cargo.lock").write_bytes(lock)
    assert_preserved(project, before)
    run(project, "cargo", "build", "--locked", "-p", "cli")
    migrate_application(project, current)
    commit(project, "Migrate application for the incoming framework")
    owned = snapshot(project, (".ckeletin", "Cargo.lock"))
    result = run(project, "just", "ckeletin-update")
    assert update_result(result)["committed"] is True
    assert_preserved(project, owned, (".ckeletin", "Cargo.lock"), same_head=False)
    run(project, "cargo", "build", "--locked", "-p", "cli")
    output = run(project, "target/debug/demo", "--output", "json", "catalog")
    assert json.loads(output.stdout)["data"]["name"] == "demo"
    assert (project / "customer.txt").read_text() == "123\n"
    assert (project / ".ckeletin/VERSION").read_bytes() == (current / ".ckeletin/VERSION").read_bytes()


def migrate_application(project, current):
    print("Applying explicit application migration to the released demo", flush=True)
    (project / ".github/CI_TEMP_PREFIX").write_text("demo\n")
    for path in (project / ".github/workflows").glob("*.yml"):
        # The newer gate requires a per-project temp directory and a job
        # that checks the secret scan. Start from the matching CI template.
        if path.name == "ci.yml":
            source = current / ".github/workflows/ci.yml"
            path.write_text(source.read_text().replace("ckeletin-rust-", "demo-"))
        else:
            body = path.read_text().replace("/tmp/ck-ci.", "/tmp/demo-ci.")
            path.write_text(body.replace("'ck-*'", "'demo-*'"))
    checksums = ".github/gitleaks_8.30.1.sha256"
    shutil.copyfile(current / checksums, project / checksums)
    migrate_catalog(project)


def migrate_catalog(project):
    catalog = project / "crates/cli/src/catalog.rs"
    replace(
        catalog,
        "        possible_values,",
        """        possible_values,
        aliases: Vec::new(),
        value_type: None,
        help_heading: None,""",
    )
    replace(
        catalog,
        "        flags: command_flags(cmd),",
        """        flags: command_flags(cmd),
        aliases: Vec::new(),
        positional_args: Vec::new(),
        valid_args: Vec::new(),
        external_subcommands: false,
        help_heading: None,""",
    )
    replace(
        catalog,
        "        name: root.get_name().to_string(),",
        """        name: root.get_name().to_string(),
        external_subcommands: false,""",
    )
    replace(
        project / "crates/cli/src/main.rs",
        "        file_enabled: audit_enabled,",
        """        file_enabled: audit_enabled,
        file_best_effort: false,""",
    )
