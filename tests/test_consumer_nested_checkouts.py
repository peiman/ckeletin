"""Only attribute confirmed checkout boundary violations to the implementation."""

import json
from subprocess import CompletedProcess

import pytest

from acceptance import nested_checkouts as nested
from scripts import family_health as health


def test_rejection_needs_the_owned_diagnostic():
    expected = "app/logic/owned.py:1: config get uses a raw string"
    nested.observe(CompletedProcess([], 1, expected, ""), expected)
    with pytest.raises(nested.Violation):
        nested.observe(CompletedProcess([], 0, "", ""), expected)
    for result in [CompletedProcess([], 1, "compiler error", ""), CompletedProcess([], -9, expected, "")]:
        with pytest.raises(AssertionError) as error:
            nested.observe(result, expected)
        assert not isinstance(error.value, nested.Violation)


def test_nested_diagnostic_or_mutation_fails(tmp_path):
    with pytest.raises(nested.Violation):
        nested.observe(CompletedProcess([], 1, "pkg/enf011-linked/file.go", ""), None)
    owned = "app/logic/owned.py:1: config get uses a raw string"
    with pytest.raises(nested.Violation):
        nested.observe(CompletedProcess([], 1, owned + " app/logic/enf011-repo/test.py", ""), owned)
    path = tmp_path / "source"
    path.write_bytes(b"rewritten")
    with pytest.raises(nested.Violation):
        nested.unchanged({path: b"original"})


@pytest.mark.parametrize("error", [AssertionError("setup failed"), nested.Violation("wrong command")])
def test_only_observed_violations_mark_failure(tmp_path, monkeypatch, error):
    def fail(*args):
        raise error

    path = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(nested, "exercise", fail)
    with pytest.raises(type(error)):
        nested.check("go", tmp_path)
    if isinstance(error, nested.Violation):
        assert path.read_text() == "enf011=failed\n"
    else:
        assert not path.exists()


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_nested_evidence_requires_the_current_attempt(tmp_path, lang):
    name = "Consumer (" + ("python" if lang == "py" else lang) + ")"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-ENF-011", "level": "MUST"}]}
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    case = {"name": "Confirm lifecycle and released updater cases", "conclusion": "success"}
    check = {"name": "Check nested checkout boundaries", "conclusion": "success"}
    marker = {"name": "Record ENF-011 partial evidence", "conclusion": "success"}
    violation = {"name": "Record ENF-011 violation", "conclusion": "skipped"}
    passed = [case, check, marker, violation]
    failed = [dict(check, conclusion="failure"), dict(marker, conclusion="skipped"),
              dict(violation, conclusion="success")]
    prior = dict(job, run_attempt=1, conclusion="success", steps=passed)
    for steps, conclusion, expected in [
        (passed, "success", "partial"),
        (failed, "failure", "failed"),
        (passed, "failure", "unverified"),
        (passed[1:], "success", "unverified"),
        ([case], "success", "unverified"),
        (passed + [marker], "success", "unverified"),
        ([case, check, violation], "success", "unverified"),
        ([case, marker, violation], "success", "unverified"),
        ([case, check, marker, failed[2]], "success", "unverified"),
        (failed[:2], "failure", "unverified"),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        outcome = health.outcome([prior, current], name, 71, 2)
        row = health.assess(lang, tmp_path, spec, outcome)["requirements"]["CKSPEC-ENF-011"]
        assert row["status"] == expected
        if expected != "unverified":
            assert row["url"].endswith("/job/29")


def test_named_package_requires_inventory_and_exact_direction():
    expected = ["toolbox.api", "toolbox.bridge", "toolbox.engine"]
    inventory = ["toolbox", *expected]

    def observe(code, modules, chain):
        body = json.dumps({"modules": modules, "forbidden_chain": chain})
        nested.observe_package(CompletedProcess([], code, body, ""), expected)

    observe(1, inventory, expected)
    for code, modules, chain in [
        (0, inventory, None), (1, inventory[:-1], expected),
        (1, inventory + ["toolbox.foreign"], expected), (1, inventory, list(reversed(expected))),
    ]:
        with pytest.raises(nested.Violation):
            observe(code, modules, chain)
    for code, message in [(2, '{"error": "parse failure"}'), (-9, ""), (1, "build failed")]:
        with pytest.raises(AssertionError) as error:
            nested.observe_package(CompletedProcess([], code, message, ""), expected)
        assert not isinstance(error.value, nested.Violation)
