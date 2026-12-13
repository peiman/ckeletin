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
