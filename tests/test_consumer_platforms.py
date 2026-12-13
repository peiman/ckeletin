"""The cross-platform demo must use the actual native programs."""
from pathlib import Path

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
