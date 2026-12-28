"""Placement, private dependencies and attribution for ARCH-007."""
from subprocess import CompletedProcess

import pytest

from acceptance import package_location as location
from scripts import family_health as health


@pytest.mark.parametrize("language,allowed,forbidden", [
    ("go", ["main.go", "main_test.go", ".ckeletin/scripts/tools.go", "pkg/p/p.go",
            ".ckeletin/test/upgradecheck/veto_test.go"],
     ["extra_test.go", "pkgextra/p.go", "internality/p.go",
      ".ckeletin/test/loose.go", ".ckeletin/test/upgradecheck_extra/lookalike.go"]),
    ("python", ["app/__init__.py", "app/__main__.py", "app/public/api.py", "tests/test_a.py"],
     ["loose.py", "app/extra.py", "app/publicity/api.py", "tests_extra/test.py"]),
    ("rust", ["crates/commands/build.rs", "crates/domain/tests/a.rs", ".ckeletin/crate/src/lib.rs"],
     ["loose.rs", "crates/domain/src_extra/lib.rs", "crates/domain/other.rs"]),
])
def test_designated_paths_are_exact(tmp_path, language, allowed, forbidden):
    for name in allowed + forbidden:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    assert location.misplaced(tmp_path, language) == sorted(forbidden)


@pytest.mark.parametrize("code,output", [(0, "probe private"), (1, "syntax error"), (1, "private"),
                                          (-9, "probe private")])
def test_rejection_requires_specific_diagnostic(code, output):
    with pytest.raises(ValueError):
        location.assert_native(CompletedProcess([], code, output, ""), "probe", "private")


def test_only_original_source_can_record_a_violation(tmp_path, monkeypatch):
    receipt = tmp_path / "receipt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(receipt))
    monkeypatch.setattr(location, "unpack", lambda *args: tmp_path)
    (tmp_path / "main.go").touch()

    def incomplete(source):
        def native(*expected):
            location.assert_native(CompletedProcess([], 0, "", ""), *expected)
        location.challenge(source, "go", native, {
            "directory": ("pkgextra/a.go", "", "misplaced"), "root": ("a.go", "", "misplaced")
        })

    monkeypatch.setattr(location, "go", incomplete)
    with pytest.raises(ValueError, match="Expected"):
        location.check("go", tmp_path)
    assert not (tmp_path / "pkgextra").exists()
    assert not receipt.exists()
    (tmp_path / "extra.go").touch()
    with pytest.raises(SystemExit, match="extra.go"):
        location.check("go", tmp_path)
    assert receipt.read_text() == "arch007=failed\n"
    receipt.unlink()
    (tmp_path / "extra.go").unlink()
    monkeypatch.setattr(location, "go", lambda source: ["pkg/client", "internal/config"])
    with pytest.raises(SystemExit, match="pkg/client -> internal/config"):
        location.check("go", tmp_path)
    assert receipt.read_text() == "arch007=failed\n"


@pytest.mark.parametrize("lang", ["go", "rust", "py"])
def test_only_consistent_current_attempt_can_earn_credit(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-ARCH-007", "level": "MUST"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    check = {"name": "Check package locations", "conclusion": "success"}
    marker = {"name": "Record ARCH-007 violation", "conclusion": "skipped"}
    verified = {"name": "Record ARCH-007 verification", "conclusion": "success"}
    skipped = dict(verified, conclusion="skipped")
    broken, found = dict(check, conclusion="failure"), dict(marker, conclusion="success")
    prior = dict(job, run_attempt=1, conclusion="success", steps=[check, marker, verified])
    for steps, conclusion, expected in [
        ([check, marker, verified], "success", "verified"),
        ([check, marker], "success", "unverified"),
        ([check, marker, verified, verified], "success", "unverified"),
        ([check, marker, skipped], "success", "unverified"),
        ([check, found, verified], "success", "unverified"),
        ([broken, marker, skipped], "failure", "unverified"),
        ([broken, found, verified], "failure", "unverified"),
        ([broken, found, skipped], "failure", "failed"),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        result = health.outcome([prior, current], name, 71, 2)
        row = health.assess(lang, tmp_path, spec, result)["requirements"]["CKSPEC-ARCH-007"]
        assert row["status"] == expected
        if expected == "verified":
            assert row["url"].endswith("/job/29")
            assert "pinned scaffold" in row["reason"]


def test_checker_must_pass_again_after_placement_controls(tmp_path):
    """A checker stuck in a failed state cannot verify the restored scaffold."""
    controls = {
        "root": ("loose.py", "", "misplaced"),
        "directory": ("api_extra/module.py", "", "misplaced"),
    }
    observed = []

    def native(*expected):
        if expected:
            assert (tmp_path / expected[0]).exists()
            observed.append(expected[0])
        elif observed:
            assert not list(tmp_path.iterdir())
            raise ValueError("checker still rejects clean source")

    with pytest.raises(ValueError, match="still rejects clean source"):
        location.challenge(tmp_path, "python", native, controls)
    assert observed == ["loose.py", "api_extra/module.py"]


def test_public_call_reveals_runtime_dependency_only_when_private_code_is_absent(tmp_path, monkeypatch):
    app = tmp_path / "app"
    (app / "public").mkdir(parents=True)
    (app / "__init__.py").touch()
    (app / "logic").mkdir()
    (app / "logic/__init__.py").write_text('value = "ckeletin-py"\n')
    api = app / "public/api.py"
    api.write_text('from importlib import import_module\n'
                   'def surface(): return import_module("app.logic").value\n')
    # Simulate the clean static graph. The public call is the only witness.
    layers = {"public": {"app.public.api"}, "business": {"app.logic"},
              "command": {"app.commands"}, "entry": {"app.__main__"}}
    graph = {name: set() for layer in layers.values() for name in layer}
    monkeypatch.setattr(location, "python_reader", lambda _: lambda: (graph, layers, {}))
    monkeypatch.setattr(location, "unpack", lambda *_: tmp_path)
    receipt = tmp_path / "receipt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(receipt))
    with pytest.raises(SystemExit, match="app.public.api.surface -> app.logic"):
        location.check("python", tmp_path)
    assert receipt.read_text() == "arch007=failed\n"
    receipt.unlink()

    # A missing third-party dependency is inconclusive, not a private edge.
    api.write_text('import absent_dependency\n')
    with pytest.raises(ValueError, match="absent_dependency"):
        location.check("python", tmp_path)
    assert not receipt.exists()
    api.write_text('def surface(): return "ckeletin-py"\n')
    assert not location.python_surface(tmp_path)
