"""Run the same observable checks against local builds of the three reference CLIs."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.fixture(params=["go", "rust", "py"])
def cli(request, tmp_path):
    language = request.param
    executable = {"go": "CKELETIN_GO", "rust": "CKELETIN_RUST", "py": "CKELETIN_PYTHON"}[language]
    program = [str(Path(os.environ[executable]).absolute())]
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT") if k in os.environ}
    env.update(HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path), PYTHONDONTWRITEBYTECODE="1")
    if language == "py":
        source = Path(os.environ["CKELETIN_PY_SOURCE"]).resolve()
        env["PYTHONPATH"] = str(source)
        program += ["-m", "app"]
        for name in ("VERSION", "ckeletin-project.toml"):
            shutil.copyfile(source / name, tmp_path / name)

    def invoke(*args, stdout=subprocess.PIPE):
        return subprocess.run([*program, *args], env=env, cwd=tmp_path, stdout=stdout,
                              stderr=subprocess.PIPE, text=True, timeout=30)

    return language, "hello" if language == "py" else "ping", invoke


def envelope(proc, command, success=True):
    assert (proc.returncode == 0) == success, proc.stderr
    assert proc.stderr == ""
    value = json.loads(proc.stdout)
    assert value["command"] == command
    assert value["status"] == ("success" if success else "error")
    if success:
        assert value["error"] is None
    else:
        assert value["data"] is None
        assert value["error"]["message"]
    return value["data"]


def audit_rows(root):
    for path in root.rglob("*.log*"):
        if path.is_file():
            for line in path.read_text().splitlines():
                row = json.loads(line)
                yield row.get("fields", row)


def test_success_and_audit(cli, tmp_path):
    _, command, run = cli
    data = envelope(run("--output", "json", command), command)
    rows = [r for r in audit_rows(tmp_path) if r.get("command") == command and "data" in r]
    assert rows, "no audit payload for this command"
    stored = rows[-1]["data"]
    assert (json.loads(stored) if isinstance(stored, str) else stored) == data


def test_catalog(cli):
    language, command, run = cli
    data = envelope(run("--output", "json", "catalog"), "catalog")
    assert data["name"] == f"ckeletin-{language}"
    paths = set()

    def visit(entry, prefix=""):
        flags = entry["flags" if prefix else "global_flags"]
        assert isinstance(flags, list)
        for flag in flags:
            assert isinstance(flag["long"], str)
            assert isinstance(flag["required"], bool)
            assert isinstance(flag["takes_value"], bool)
        assert isinstance(entry["commands"], list)
        for child in entry["commands"]:
            path = (prefix + " " + child["name"]).strip()
            assert path and path not in paths
            paths.add(path)
            visit(child, path)

    visit(data)
    assert {command, "catalog"} <= paths
    if language == "go":
        assert {"docs config", "config validate"} <= paths
        envelope(run("--output", "json", "docs", "config"), "docs config")
        envelope(run("--output", "json", "config", "validate"), "config validate", False)


def test_build_identity(cli):
    language, _, run = cli
    version = "--version" if language == "go" else "version"
    data = envelope(run("--output", "json", version), "version")
    assert all(data[key] for key in ("commit", "date", "version"))
    state = data["tree" if language == "go" else "dirty"]
    if data["commit"] == "unknown":
        assert state == "unknown"


def test_invalid_config(cli, tmp_path):
    language, command, run = cli
    (tmp_path / "bad.toml").write_text("[options\n")
    envelope(run("--output", "json", "--config", "bad.toml", command), command, False)
    if language == "rust":
        (tmp_path / "ckeletin-project.toml").write_text("[defaults\n")
        envelope(run("--output", "json", command), command, False)


def test_config_and_flag_precedence(cli, tmp_path):
    language, command, run = cli
    settings = {"go": '[app]\noutput_format = "json"\n', "rust": 'json = true\n',
                "py": '[options]\n"app.output_format" = "json"\n'}
    (tmp_path / "config.toml").write_text(settings[language])
    envelope(run("--config", "config.toml", command), command)
    text = run("--config", "config.toml", "--output", "text", command)
    assert text.returncode == 0 and text.stdout.strip()
    with pytest.raises(json.JSONDecodeError):
        json.loads(text.stdout)


def test_failed_stdout_cannot_log_success(cli, tmp_path):
    _, command, run = cli
    with open(os.devnull, "rb") as readonly:
        proc = run("--output", "json", command, stdout=readonly)
    assert proc.returncode != 0
    for row in audit_rows(tmp_path):
        if row.get("command") == command:
            assert row.get("data") is None
            assert "success" not in row.get("message", "").lower()
