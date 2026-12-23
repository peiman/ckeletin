"""Shared release-to-consumer acceptance. Run explicitly with pytest."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile

import pytest

from .consumer import golang, python_cli, rust
from .consumer.interruption import interrupt_and_recover
from .consumer.reports import reference_environment
from .consumer.project import (
    assert_preserved,
    catalog_paths,
    check_result,
    cli,
    commit,
    files,
    git,
    install_candidate,
    run,
    seed,
    snapshot,
    unpack,
    update_result,
)


def check_demo(project, program):
    catalog = cli(project, program, "--output", "json", "catalog")["data"]
    assert catalog["name"] == "demo"
    paths = list(catalog_paths(catalog))
    assert len(set(paths)) == len(paths)
    assert {"customer add", "customer list", "customer validate", "invoice validate"} <= set(paths)
    listed = cli(project, program, "customer", "list")
    assert listed["command"] == "customer list"
    assert listed["data"]["customers"] == ["123"]
    text = run(project, *program, "--output", "text", "customer", "list")
    assert "OK" in text.stdout and not text.stdout.lstrip().startswith("{")
    for name in ("customer", "invoice"):
        result = cli(project, program, name, "validate", "123")
        assert result["command"] == f"{name} validate"
        assert result["data"]["valid"] is True
        invalid = cli(project, program, name, "validate", "bad", code=42)
        assert invalid["command"] == f"{name} validate"


def initialize(work, language, adapter, revision):
    """Create the disposable checkout without assuming any command works."""
    original = unpack(work, language, revision)
    upstream = work / "upstream"
    shutil.copytree(original, upstream)
    seed(upstream)
    project = work / "demo"
    if adapter is python_cli:
        adapter.init(upstream, project)
        seed(project)
    else:
        shutil.copytree(original, project)
        seed(project)
        adapter.init(project)
        git(project, "remote", "add", "ckeletin-upstream", str(upstream))
    return project, upstream


def prepare(work, language, adapter, revision, *, project_tests=True):
    project, upstream = initialize(work, language, adapter, revision)
    program = adapter.build(project)
    catalog = cli(project, program, "--output", "json", "catalog")
    assert catalog["data"]["name"] == "demo"
    for artifact in (
        "conformance-report.json",
        "ENFORCEMENT.md",
        "conformance-mapping.yaml",
        "conformance-mapping.toml",
    ):
        assert not (project / artifact).exists()
    if project_tests and adapter is python_cli:
        # The scaffold tests check the default audit directory themselves.
        first = run(project, *program, "--output", "json", "check", redirect_log=False)
        assert json.loads(first.stdout)["data"]["ok"] is True
    if project_tests and adapter is golang:
        run(project, "go", "test", "-short", "./...")
    print("first build and identity passed", flush=True)
    adapter.customize(project)
    program = adapter.build(project)
    added = cli(project, program, "customer", "add", "123")
    assert added["command"] == "customer add"
    assert (project / "customers.txt").read_text() == "123\n"
    check_demo(project, program)
    commit(project, "Add customer and invoice commands and project defaults")
    print("commands, persistence, default, catalog and exit 42 passed", flush=True)
    return project, upstream


def publish_go_candidate(work, upstream, incoming=None):
    tree = upstream / ".ckeletin"
    shutil.rmtree(tree)
    shutil.copytree(incoming or unpack(work, "go", "next") / ".ckeletin", tree)
    commit(upstream, "Current framework")


def upgrade_go_release(project, upstream, work, incoming=None):
    installed = (project / ".ckeletin/VERSION").read_text().strip()
    publish_go_candidate(work, upstream, incoming)
    before = snapshot(project, golang.managed)
    result = golang.update(project, upstream, "apply")
    check_result(result, True)
    assert update_result(result)["discarded"] is False
    assert_preserved(project, before, golang.managed, same_head=False)
    assert (project / ".ckeletin/VERSION").read_bytes() == (
        upstream / ".ckeletin/VERSION"
    ).read_bytes()
    check_demo(project, golang.build(project))
    print(f"released Go updater {installed} to candidate passed", flush=True)


def check_release_baseline(project, upstream, adapter):
    """An intervening commit must neither hide a local edit nor implicate a clean tree."""
    marker = "lifecycle.txt"
    for repo in (upstream, project):
        (repo / adapter.framework / marker).write_text("development\n")
        commit(repo, "Change framework without bumping VERSION")
    install_candidate(upstream, adapter, "0.9.1")

    # The committed edit happens to match upstream development exactly.
    edited = snapshot(project)
    result = adapter.update(project, upstream, "apply")
    check_result(result, False)
    assert_preserved(project, edited)
    if adapter is python_cli:
        error = json.loads(result.stdout)["error"]
        assert error["code"] == "update_stopped"
        assert "committed local framework difference" in error["message"]
    else:
        report = update_result(result)
        assert report["reason"] == "local_difference" and report["discarded"] is False
    (project / adapter.framework / marker).unlink()
    commit(project, "Restore the installed release")
    print("committed edit matching upstream development protected", flush=True)


def check_go_preflight(report, target):
    """Only a refusal of this exact candidate can replace the recovery check."""
    assert report["status"] == "stopped" and report["reason"] == "preflight_failed"
    assert report["target_revision"] == target
    assert report["from"] == "0.9.1" and report["to"] is None
    assert report["kept"] is False and report["committed"] is False
    assert report["discarded"] is False


def exercise_updates(project, upstream, adapter):
    check_release_baseline(project, upstream, adapter)
    # The worktree intentionally disagrees with the staged copy of the same file.
    note = project / "notes.txt"
    note.write_text("staged\n")
    git(project, "add", "notes.txt")
    note.write_text("still drafting\n")
    (project / "draft.txt").write_text("untracked\n")
    before = snapshot(project)
    for mode in ("dry", "preview"):
        check_result(adapter.update(project, upstream, mode), True)
        assert_preserved(project, before)
        print(f"{mode} left the consumer unchanged", flush=True)

    for rel in (adapter.lock, adapter.framework + "/VERSION"):
        path = project / rel
        saved = path.read_bytes()
        path.write_bytes(saved + b"\n")
        dirty = snapshot(project)
        check_result(adapter.update(project, upstream, "apply"), False)
        assert_preserved(project, dirty)
        path.write_bytes(saved)
    print("dirty project and framework refusals passed", flush=True)

    owned = snapshot(project, adapter.managed)
    result = adapter.update(project, upstream, "apply")
    check_result(result, True)
    if adapter is python_cli:
        data = json.loads(result.stdout)["data"]
        assert data["kept"] is True and data["discarded"] is False
    else:
        status = update_result(result)
        assert status["status"] == "updated" and status["committed"] is True
        assert status["discarded"] is False
    assert_preserved(project, owned, adapter.managed, same_head=adapter is python_cli)
    if adapter is python_cli:
        # Python hands the reviewed changes to the owner to commit.
        git(project, "add", "--", *adapter.managed)
        git(project, "commit", "-qm", "Accept Python update", "--only", "--", *adapter.managed)
        assert_preserved(project, owned, adapter.managed, same_head=False)
    marker = project / adapter.framework / "lifecycle.txt"
    assert marker.read_text() == "0.9.1\n"
    check_demo(project, adapter.build(project))
    print("successful update preserved the project", flush=True)

    stable = snapshot(project)
    replay = adapter.update(project, upstream, "apply")
    check_result(replay, True)
    if adapter is not python_cli:
        status = update_result(replay)
        assert status["status"] == "up_to_date" and status["committed"] is False
    assert_preserved(project, stable)
    print("same-revision update is idempotent", flush=True)

    install_candidate(upstream, adapter, "0.9.2")
    interrupt_and_recover(project, upstream, adapter)
    assert_preserved(project, stable)
    check_demo(project, adapter.build(project))
    print("interrupted replacement recovered, prior consumer verified", flush=True)

    # Running the recovered program can append to its own audit log. Compare
    # every file, including that log, from just before the broken update.
    stable = snapshot(project)
    protected = snapshot(project, adapter.managed)
    broken = install_candidate(upstream, adapter, "0.9.3", broken=True)
    preview = adapter.update(project, upstream, "preview")
    check_result(preview, False)
    signature = {
        golang: "missingDemoSymbol",
        rust: "deliberately broken lifecycle fixture",
        python_cli: "lifecycle.py",
    }[adapter]
    assert signature in preview.stdout + preview.stderr, "preview failed for the wrong reason"
    assert_preserved(project, stable)
    result = adapter.update(project, upstream, "apply")
    check_result(result, False)
    assert_preserved(project, protected, adapter.managed)
    if adapter is golang:
        report = update_result(result)
        assert "missingDemoSymbol" in result.stderr
        if report["status"] == "stopped":
            check_go_preflight(report, broken)
            assert_preserved(project, stable)
        else:
            # Previously shipped updaters fail after checkout. Verify their
            # recovery contract only when the failed candidate is present.
            assert report["status"] == "prepare_failed" and report["committed"] is False
            assert report["kept"] is True and report["target_revision"] == broken
            assert marker.read_text() == "0.9.3\n"
            partial = snapshot(project)
            retry = adapter.update(project, upstream, "apply")
            check_result(retry, False)
            assert update_result(retry)["reason"] == "uncommitted"
            assert_preserved(project, partial)
            git(project, "restore", "--source=HEAD", "--staged", "--worktree", "--", *adapter.managed)
    elif adapter is rust:
        report = update_result(result)
        assert report["status"] == "compile_failed" and report["committed"] is False
        assert report["rolled_back"] is True
        assert "deliberately broken lifecycle fixture" in result.stdout
    else:
        error = json.loads(result.stdout)["error"]
        assert error["code"] == "update_stopped"
        assert "lifecycle.py" in error["message"]
    assert_preserved(project, stable)
    check_demo(project, adapter.build(project))
    print("broken candidate rejected, prior consumer verified", flush=True)


@pytest.mark.parametrize(
    "language,adapter",
    [
        pytest.param("go", golang, id="go"),
        pytest.param("rust", rust, id="rust"),
        pytest.param("py", python_cli, id="python"),
    ],
)
def test_consumer(tmp_path, language, adapter):
    revision = "start" if adapter is golang else "next"
    project, upstream = prepare(tmp_path, language, adapter, revision)
    if adapter is golang:
        upgrade_go_release(project, upstream, tmp_path)
    exercise_updates(project, upstream, adapter)


def test_go_same_version(tmp_path):
    """A changed tree without a version bump must never overwrite a release."""
    project, upstream = prepare(tmp_path, "go", golang, "latest")
    (upstream / ".ckeletin/lifecycle.txt").write_text("same version, different tree\n")
    commit(upstream, "Change framework without bumping its version")
    before = snapshot(project)
    result = golang.update(project, upstream, "apply")
    check_result(result, False)
    assert update_result(result)["reason"] == "local_difference"
    assert_preserved(project, before)
    check_demo(project, golang.build(project))


@pytest.mark.parametrize("revision", ["older", "previous", "release_023"])
def test_go_older(tmp_path, revision):
    project, upstream = prepare(tmp_path, "go", golang, revision)
    upgrade_go_release(project, upstream, tmp_path)
    check_go_replay(project, upstream)


def check_go_replay(project, upstream):
    stable = snapshot(project)
    result = golang.update(project, upstream, "apply")
    check_result(result, True)
    report = update_result(result)
    assert report["status"] == "up_to_date" and report["committed"] is False
    assert_preserved(project, stable)


def test_go_fresh_candidate(tmp_path):
    # First replay on a fresh project can change modes that later replays leave alone.
    project, upstream = prepare(tmp_path, "go", golang, "next")
    check_go_replay(project, upstream)


@pytest.mark.parametrize(
    "language,adapter,revision",
    [
        pytest.param("py", python_cli, "start", id="python-previous-source"),
        pytest.param("py", python_cli, "latest", id="python-release"),
        pytest.param("rust", rust, "latest", id="rust-release"),
    ],
)
def test_recorded_upgrade(tmp_path, language, adapter, revision):
    """The exact candidate must be imported even if the version is unchanged."""
    project, upstream = prepare(tmp_path, language, adapter, revision)
    tree = upstream / adapter.framework
    shutil.rmtree(tree)
    shutil.copytree(unpack(tmp_path, language, "next") / adapter.framework, tree)
    git(upstream, "add", "--", adapter.framework)
    git(upstream, "commit", "--allow-empty", "-qm", "Candidate framework")
    before = snapshot(project, adapter.managed)
    check_result(adapter.update(project, upstream, "apply"), True)
    if adapter is python_cli:
        assert_preserved(project, before, adapter.managed)
        commit(project, "Accept Python update")
    assert_preserved(project, before, adapter.managed, same_head=False)
    assert (project / ".ckeletin-imported").read_text().strip() == git(upstream, "rev-parse", "HEAD")
    ref = f"HEAD:{adapter.framework}"
    assert git(project, "rev-parse", ref) == git(upstream, "rev-parse", ref)
    stable = snapshot(project)
    check_result(adapter.update(project, upstream, "apply"), True)
    assert_preserved(project, stable)
    check_demo(project, adapter.build(project))


def prepare_go_patch(baseline, candidate):
    """Only an identical release needs a synthetic change for the patch task."""
    if files(baseline) == files(candidate):
        log = candidate / "CHANGELOG.md"
        heading = "## [Unreleased]"
        log.write_text(log.read_text().replace(heading, heading + "\n\n- Exercise a patch update.", 1))


def rehearse_go_patch(candidate, work):
    """Use the spec being tested for a disposable patch. Actual releases still fetch main."""
    manifest = Path(__file__).parents[1] / "spec/requirements.json"
    with tempfile.TemporaryDirectory(dir=work) as directory:
        probe = Path(directory)
        shutil.copyfile(manifest, probe / "live.json")
        result = subprocess.run(
            ["task", "release:framework", "bump=patch", "push=0"], cwd=candidate,
            env=reference_environment(candidate, probe), text=True, timeout=1800,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        assert (probe / "fetched").is_file(), "The patch did not request the conformance manifest"
        assert result.returncode == 0 and "PASSED — mapping checks" in result.stdout, result.stdout[-3000:]


def test_go_patch_candidate(tmp_path):
    """The real patch command may only commit and tag a disposable copy."""
    project, upstream = prepare(tmp_path, "go", golang, "latest")
    candidate = unpack(tmp_path, "go", "next")
    prepare_go_patch(upstream / ".ckeletin", candidate / ".ckeletin")
    seed(candidate)
    assert not git(candidate, "remote")
    installed = (project / ".ckeletin/VERSION").read_text().strip()
    version = candidate / ".ckeletin/VERSION"
    if version.read_text().strip() == installed:
        rehearse_go_patch(candidate, tmp_path)
        prefix, patch = installed.rsplit(".", 1)
        proposed = f"{prefix}.{int(patch) + 1}"
        assert version.read_text().strip() == proposed
        assert git(candidate, "tag", "--points-at", "HEAD") == f"framework-v{proposed}"
    upgrade_go_release(project, upstream, tmp_path, candidate / ".ckeletin")
    check_go_replay(project, upstream)


def test_python_release_candidate(tmp_path):
    """Prove both the reference gate and the recorded revision of a new app."""
    source = unpack(tmp_path, "py", "next")
    sha = seed(source)
    assert not git(source, "remote")
    version = (source / "VERSION").read_text().strip()
    git(source, "tag", f"v{version}")
    run(source, python_cli.python(), "-m", "venv", ".venv")
    program = python_cli.build(source)
    run(source, program[0], "-m", "pip", "install", "-q", "-r", "requirements.txt")
    check = run(source, *program, "--output", "json", "check", redirect_log=False)
    assert json.loads(check.stdout)["data"]["ok"] is True
    verdict = cli(source, program, "--output", "json", "release")
    assert verdict["data"]["message"] == "release subject: ckeletin-py; conform passed"
    project = tmp_path / "demo"
    python_cli.init(source, project)
    assert (project / python_cli.lock).read_text().strip() == sha
    assert cli(project, python_cli.build(project), "--output", "json", "catalog")["data"]["name"] == "demo"


@pytest.mark.parametrize(
    "release,intervening",
    [("older", "before_021"), ("start", "before_022"), ("previous", "before_023")],
)
def test_go_tagged_history(tmp_path, release, intervening):
    """The old updater compares with the last commit carrying the installed version."""
    project, upstream = prepare(tmp_path, "go", golang, release, project_tests=False)
    installed = (project / ".ckeletin/VERSION").read_text().strip()
    intermediate = unpack(tmp_path, "go", intervening) / ".ckeletin"
    assert (intermediate / "VERSION").read_text().strip() == installed
    publish_go_candidate(tmp_path, upstream, intermediate)
    incoming = unpack(tmp_path, "go", "latest") / ".ckeletin"
    publish_go_candidate(tmp_path, upstream, incoming)
    version = (incoming / "VERSION").read_text().strip()
    tag = f"framework-v{version}"
    git(upstream, "tag", "-a", tag, "-m", tag)

    def update(suffix="", *options):
        return run(project, "task", "--silent", "ckeletin:update" + suffix,
                   "version=" + tag, *options, check=False)

    stable = snapshot(project)
    check_result(update(":dry-run"), True)
    assert_preserved(project, stable)
    for suffix in (":check-compatibility", ""):
        result = update(suffix)
        check_result(result, False)
        report = update_result(result)
        assert report["reason"] == "local_difference" and report["discarded"] is False
        assert_preserved(project, stable)

    # Only authorize the one-off replacement in our pristine disposable demo.
    # HEAD^ is the scaffold, before we added the customer and invoice commands.
    assert not git(project, "status", "--porcelain")
    assert git(project, "rev-parse", "HEAD:.ckeletin") == git(project, "rev-parse", "HEAD^:.ckeletin")
    owned = snapshot(project, golang.managed)
    result = update("", "discard_local=1")
    check_result(result, True)
    report = update_result(result)
    assert report["status"] == "updated" and report["discarded"] is True
    assert (report["from"], report["to"]) == (installed, version)
    assert_preserved(project, owned, golang.managed, same_head=False)
    stable = snapshot(project)
    replay = update()
    check_result(replay, True)
    assert update_result(replay)["status"] == "up_to_date"
    assert_preserved(project, stable)
    check_demo(project, golang.build(project))
