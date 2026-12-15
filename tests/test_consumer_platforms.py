"""The cross-platform demo must use the actual native programs."""
from pathlib import Path

import pytest
import yaml

from acceptance.consumer import golang, python_cli, rust


def test_native_executable_paths(monkeypatch, tmp_path):
    project = tmp_path / "demo"
    for adapter in (golang, rust):
        monkeypatch.setattr(adapter, "run", lambda *args: None)
    for windows, suffix, interpreter in (
        (True, ".exe", "Scripts/python.exe"),
        (False, "", "bin/python"),
    ):
        for adapter in (golang, rust, python_cli):
            monkeypatch.setattr(adapter, "WINDOWS", windows)
        assert golang.build(project) == [tmp_path / ("demo-cli" + suffix)]
        assert rust.build(project) == [project / ("target/debug/demo" + suffix)]
        assert python_cli.build(project) == [project / ".venv" / interpreter, "-m", "app"]


@pytest.mark.parametrize("package,dispatch", [("cli", "main.rs"), ("commands", "lib.rs")])
def test_rust_customization_uses_the_command_crate(monkeypatch, tmp_path, package, dispatch):
    domain = tmp_path / "crates/domain/src"
    domain.mkdir(parents=True)
    (domain / "lib.rs").write_text("pub mod ping;")
    entry = tmp_path / "crates/cli/src/main.rs"
    entry.parent.mkdir(parents=True)
    entry.write_text("fn main() { commands::run(); }")
    tests = tmp_path / "crates/cli/tests/cli.rs"
    tests.parent.mkdir()
    tests.write_text('.arg("catalog")')
    (tmp_path / "ckeletin-project.toml").write_text("# [defaults]")
    src = tmp_path / "crates" / package / "src"
    src.mkdir(parents=True, exist_ok=True)
    (src.parent / "Cargo.toml").write_text(f'[package]\nname = "{package}"')
    (src / "root.rs").write_text("pub enum Commands {")
    (src / dispatch).write_text(
        'mod root;\nroot::Commands::Catalog => "catalog",\n'
        'root::Commands::Catalog => catalog::execute(&output).map_err(|e| Box::new(e) as _),')
    calls = []
    monkeypatch.setattr(rust, "run", lambda *args: calls.append(args))
    rust.customize(tmp_path)
    assert (src / "records.rs").is_file() and (domain / "customers.rs").is_file()
    assert "records::execute" in (src / dispatch).read_text()
    assert "Customer(crate::records::Customer)" in (src / "root.rs").read_text()
    # All edited crates need formatting, including the binary integration tests.
    assert len(calls) == 1
    assert calls[0][:3] == (tmp_path, "cargo", "fmt")
    assert calls[0][3::2] == ("-p",) * len({"cli", "domain", package})
    assert set(calls[0][4::2]) == {"cli", "domain", package}
    if package == "commands":
        assert entry.read_text() == "fn main() { commands::run(); }"
        assert not entry.with_name("records.rs").exists()


def test_workflow_qualifies_all_nine_consumers():
    workflow = Path(".github/workflows/consumer-acceptance.yml")
    jobs = yaml.safe_load(workflow.read_text())["jobs"]
    platform = jobs["platform"]
    assert platform["runs-on"] == "${{ matrix.os }}"
    assert platform["strategy"]["fail-fast"] is False
    assert platform["strategy"]["matrix"] == {
        "os": ["ubuntu-latest", "macos-latest", "windows-latest"],
        "language": ["go", "rust", "python"],
    }
    assert "acceptance/platforms.py" in platform["steps"][-1]["run"]
    assert "continue-on-error" not in platform
    assert jobs["consumer"]["runs-on"] == "ubuntu-latest"
