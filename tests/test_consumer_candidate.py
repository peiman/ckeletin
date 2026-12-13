"""The synthetic upstream must be a self-consistent Rust release."""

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
