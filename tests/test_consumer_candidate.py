"""Exercise the synthetic changes used by the release rehearsals."""

from acceptance.consumer import rust
from acceptance.consumer.project import install_candidate, seed


def test_candidate_updates_framework_and_crate_versions_together(tmp_path):
    framework = tmp_path / ".ckeletin"
    framework.mkdir()
    (framework / "VERSION").write_text("0.2.41\n")
    manifests = [framework / name / "Cargo.toml" for name in ("crate", "catalog-clap")]
    for manifest in manifests:
        manifest.parent.mkdir()
        manifest.write_text('[package]\nversion = "0.2.41"\n')
    seed(tmp_path)
    for version in ("0.9.1", "0.9.2"):
        install_candidate(tmp_path, rust, version)
        assert (framework / "VERSION").read_text().strip() == version
        for manifest in manifests:
            assert manifest.read_text() == f'[package]\nversion = "{version}"\n'


def test_go_patch_rehearsal_only_seeds_an_unchanged_release(tmp_path):
    """A missing changelog on a real candidate must still fail the patch task."""
    from acceptance.lifecycle import prepare_go_patch

    baseline, candidate = tmp_path / "baseline", tmp_path / "candidate"
    for tree in (baseline, candidate):
        tree.mkdir()
        (tree / "VERSION").write_text("0.2.23\n")
        (tree / "CHANGELOG.md").write_text("## [Unreleased]\n\n## [0.2.23] - 2026-12-13\n")
    change = candidate / "change.go"
    change.write_text("package framework\n")
    prepare_go_patch(baseline, candidate)
    assert (candidate / "CHANGELOG.md").read_bytes() == (baseline / "CHANGELOG.md").read_bytes()

    change.unlink()
    prepare_go_patch(baseline, candidate)
    assert "\n- " in (candidate / "CHANGELOG.md").read_text().split("## [0.2.23]")[0]
    assert "\n- " not in (baseline / "CHANGELOG.md").read_text()


def test_patch_requires_the_reviewed_manifest_and_a_completed_check(tmp_path, monkeypatch):
    import os
    from pathlib import Path

    import pytest
    from acceptance.consumer.reports import LIVE
    from acceptance.lifecycle import rehearse_go_patch

    # Compare against an independent copy. The candidate must not supply its own answer.
    candidate = tmp_path / "candidate"
    candidate.mkdir()
    (candidate / "conformance").mkdir()
    (candidate / "conformance/requirements.json").write_text("{}")
    expected = Path(__file__).parents[1] / "spec/requirements.json"
    (candidate / "expected").write_bytes(expected.read_bytes())
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    task = tmp_path / "task"

    def install(body):
        task.write_text('#!/bin/sh\nset -eu\ntest "$*" = "release:framework bump=patch push=0"\n' + body)
        task.chmod(0o755)

    passed = 'echo "PASSED — mapping checks"\n'
    fetch = f'curl -fsSL "{LIVE}" | cmp expected -\n'
    install(passed)
    with pytest.raises(AssertionError, match="did not request"):
        rehearse_go_patch(candidate, tmp_path)
    install(fetch + "echo skipped\n")
    with pytest.raises(AssertionError, match="skipped"):
        rehearse_go_patch(candidate, tmp_path)
    install(fetch + passed + "exit 1\n")
    with pytest.raises(AssertionError):
        rehearse_go_patch(candidate, tmp_path)
    install(fetch + passed)
    rehearse_go_patch(candidate, tmp_path)
