"""Credit standard validation only when the current job proved the threshold."""
from subprocess import CompletedProcess

import pytest

from acceptance import coverage_boundary as coverage
from scripts import family_health as health


@pytest.mark.parametrize("language", ["go", "rust", "python"])
def test_verification_requires_both_steps_in_one_current_job(tmp_path, language):
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-TEST-002", "level": "MUST"}]}
    name = f"Consumer ({language})"
    check = {"name": "Check statement coverage boundary", "conclusion": "success"}
    marker = {"name": "Record TEST-002 verification", "conclusion": "success"}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    prior = dict(job, run_attempt=1, conclusion="success", steps=[check, marker])
    lang = "py" if language == "python" else language
    for steps, conclusion, expected in [
        ([check, marker], "success", "verified"),
        ([check], "success", "partial" if lang != "rust" else "unverified"),
        ([marker], "success", "unverified"),
        ([check, check, marker], "success", "unverified"),
        ([check, marker], "failure", "unverified"),
    ]:
        result = health.outcome([prior, dict(job, conclusion=conclusion, steps=steps)], name, 71, 2)
        row = health.assess(lang, tmp_path, spec, result)["requirements"]["CKSPEC-TEST-002"]
        assert row["status"] == expected
        if expected == "verified":
            assert row["url"].endswith("/job/29")


@pytest.mark.parametrize("lang", ["go", "rust"])
def test_gate_requires_exact_counts_and_a_specific_failure(lang):
    if lang == "go":
        below = "Project Coverage: 84.9% (849/1000 statements)"
        at = "Project Coverage: 85.0% (850/1000 statements)"
        failure = "Coverage check failed!"
    else:
        below = "Statement coverage: 849/1000 (minimum 85%)"
        at = "Statement coverage: 850/1000 (minimum 85%)"
        failure = "statement coverage below 85% or empty"
    coverage.confirm(CompletedProcess([], 1, below, failure), lang, 849)
    coverage.confirm(CompletedProcess([], 0, at, ""), lang, 850)
    for result, count in [
        (CompletedProcess([], 0, below, failure), 849),
        (CompletedProcess([], 1, "", "compiler error"), 849),
        (CompletedProcess([], 1, below, "unrelated failure"), 849),
        (CompletedProcess([], 1, at, failure), 849),
        (CompletedProcess([], 1, below + "\n" + below, failure), 849),
        (CompletedProcess([], 0, at, failure), 850),
        (CompletedProcess([], 1, at, "unrelated failure"), 850),
        (CompletedProcess([], 0, at + "\n" + below, ""), 850),
    ]:
        with pytest.raises(ValueError):
            coverage.confirm(result, lang, count)


def test_no_marker_if_the_standard_command_bypasses_the_gate(tmp_path, monkeypatch):
    marker = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(marker))
    monkeypatch.setattr(coverage, "unpack", lambda *a: tmp_path)
    monkeypatch.setattr(coverage, "rust_project", lambda *a: lambda count: None)
    monkeypatch.setattr(coverage, "run", lambda *a, **kw: CompletedProcess([], 0, "Statement coverage: 849/1000 (minimum 85%)", ""))
    with pytest.raises(ValueError):
        coverage.check("rust", tmp_path)
    assert not marker.exists()


def test_rust_scope_needs_specific_exclusions(tmp_path):
    readme = tmp_path / "README.md"
    readme.write_text("### Coverage\nWe count statements.\n### Tools\nTests, examples, build scripts, benches, conformance generator.")
    with pytest.raises(ValueError, match="coverage scope"):
        coverage.rust_scope(tmp_path)


def test_rust_coverage_example_does_not_require_the_application():
    import tomllib

    manifest = """[package]
name = "cli"
[[bin]]
name = "demo"
[dependencies]
commands = { path = "../commands" }
[dev-dependencies]
commands = { path = "../commands", features = ["test-support"] }
proc-macro2 = { version = "1", features = ["span-locations"] }
syn = { version = "2", features = ["full", "visit"] }
serde = { workspace = true }
serde_json = { workspace = true }

[[example]]
name = "statement_coverage"
test = true
"""
    fixture = tomllib.loads(coverage.rust_cli_manifest(manifest))
    source = tomllib.loads(manifest)
    assert set(fixture["dev-dependencies"]) == {"syn", "serde", "serde_json", "proc-macro2"}
    for key, value in fixture["dev-dependencies"].items():
        assert value == source["dev-dependencies"][key]
    assert fixture["example"] == source["example"]
    assert "dependencies" not in fixture
