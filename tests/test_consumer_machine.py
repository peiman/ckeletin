"""OUT-002 needs an actual invocation for every catalog leaf."""

import json
from subprocess import CompletedProcess

import pytest

from acceptance import machine


def result(status="success", code=0, command="customer list", stderr=""):
    error = {"code": None, "message": "invalid ID"} if status == "error" else None
    body = {"status": status, "command": command, "data": None if error else {}, "error": error}
    return CompletedProcess([], code, json.dumps(body), stderr)


@pytest.mark.parametrize("stdout", [
    "", "null", "[]", "true", "1", "{}", '{"status":',
    '{"status":"maybe"}', '{"status":"success","status":"success","command":"customer list"}',
    '{"status":"success","command":"customer list","data":NaN}',
    'notice\n{"status":"success","command":"customer list"}',
    '{"status":"success","command":"customer list"}{}',
])
def test_one_unambiguous_json_result(stdout):
    with pytest.raises(machine.Violation):
        machine.check_json(CompletedProcess([], 0, stdout, ""), "customer list")


@pytest.mark.parametrize("status,code", [("success", 42), ("error", 0), ("error", 1), ("success", 0)])
def test_exit_must_agree_and_preserve_the_selected_code(status, code):
    with pytest.raises(machine.Violation):
        machine.check_json(result(status, code), "customer list", 42)


def test_machine_status_does_not_require_one_universal_error_code():
    machine.check_json(result(), "customer list")
    machine.check_json(result("error", 42), "customer list", 42)
    machine.check_json(result("error", 2), "customer list", None)


@pytest.mark.parametrize("proc", [
    result(stderr="warning"), result(code=-9), result("error", 1),
])
def test_inconclusive_cases_do_not_prove_a_violation(proc):
    with pytest.raises(AssertionError) as raised:
        machine.check_json(proc, "customer list")
    assert not isinstance(raised.value, machine.Violation)


def node(name, *children):
    return {"name": name, "commands": list(children)}


def catalog():
    return node("demo", node("customer", node("list"), node("validate"), node("add")),
                node("invoice", node("validate")), node("catalog"), node("version"), node("ping"))


@pytest.mark.parametrize("extra", [
    None, {}, 3, node(""), node("extra path"), node("ping"), node("publish"), node("other", node("ping")),
])
def test_unknown_or_ambiguous_commands_stop_before_execution(tmp_path, extra):
    tree = catalog()
    cases = machine.plan("rust", tree, tmp_path, tmp_path)
    assert len({c.command for c in cases}) == 7
    tree["commands"].append(extra)
    with pytest.raises(AssertionError):
        machine.plan("rust", tree, tmp_path, tmp_path)


def test_missing_command_cannot_shrink_the_matrix(tmp_path):
    tree = catalog()
    tree["commands"].pop()
    with pytest.raises(AssertionError, match="ping"):
        machine.plan("rust", tree, tmp_path, tmp_path)


@pytest.mark.parametrize("default", ["json", "text"])
def test_ignoring_the_requested_format_on_errors_is_detected(tmp_path, default):
    def invoke(args, env):
        # A faulty CLI always uses the project default on failure.
        failure = args[-1] == "bad"
        if failure:
            mode = default
        elif "--output" in args:
            mode = args[args.index("--output") + 1]
        elif env:
            mode = env
        elif "--config" in args:
            mode = "text" if default == "json" else "json"
        else:
            mode = default
        if mode == "json":
            return result("error", 42, "invoice validate") if failure else result()
        return CompletedProcess([], 42, "", "expected a numeric ID") if failure else CompletedProcess([], 0, "OK", "")

    with pytest.raises(machine.Violation):
        machine.precedence(tmp_path, "go", invoke, default)


@pytest.mark.parametrize("error,expected", [
    (machine.Violation("wrong exit"), "violation=true"),
    (machine.EnvelopeViolation("missing error"), "out003=failed"),
    (machine.CatalogViolation("dangling group"), "agent006=failed"),
    (AssertionError("new path"), ""),
    (OSError("cannot build"), ""),
])
def test_only_observed_failures_mark_the_job(tmp_path, monkeypatch, capsys, error, expected):
    def fail(work, language):
        raise error

    path = tmp_path / "marker"
    path.touch()
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(machine, "exercise", fail)
    assert machine.main("rust") == 1
    assert path.read_text().strip() == expected
    diagnostic = capsys.readouterr().err
    assert str(error) in diagnostic and "Traceback" not in diagnostic


def test_go_inventory_exercises_reports_and_native_scripts(tmp_path):
    tree = catalog()
    tree["commands"].pop(-2)  # Only Rust has version in this catalog.
    tree["commands"].extend([node("docs", node("config")), node("config", node("validate")), node("completion")])
    cases = machine.plan("go", tree, tmp_path, tmp_path)
    assert [case.args for case in cases if case.command == "completion"] == [("bash",)]
    validation = [case for case in cases if case.command == "config validate"]
    assert {case.args[-1]: machine.expected_exit(case) for case in validation} == {
        "valid.yaml": 0, "warning.yaml": 1, "invalid.yaml": 1, "missing.yaml": 1,
    }
    assert {p.name for p in tmp_path.iterdir()} == {"valid.yaml", "warning.yaml", "invalid.yaml"}


def test_different_validation_failures_may_have_different_codes_for_the_same_exit():
    seen = machine.Envelopes()
    for name in ("invalid", "warning", "invalid"):
        cmd = "config validate"
        body = {"status": "error", "command": cmd, "data": None, "error": {"message": "failed", "code": name}}
        proc = CompletedProcess([], 1, json.dumps(body), "")
        machine.check_json(proc, cmd, 1, envelopes=seen, scenario=("--file", name))


def test_new_command_discovery_is_independent_of_the_execution_plan(tmp_path, monkeypatch, capsys):
    """The original demo inventory still matches when the new child is missing."""
    tree = catalog()
    assert machine.plan("rust", tree, tmp_path, tmp_path)
    records = tmp_path / "customers.txt"
    records.write_text("123\n")
    calls = []

    def invoke(args):
        calls.append(args)
        assert args[:2] == ["--output", "json"]
        if args[2:] == ["invoice", "inspect", "123"]:
            command, data = "invoice inspect", {"valid": True}
        else:
            assert args[2:] == ["catalog"]
            command, data = "catalog", tree
        return CompletedProcess([], 0, json.dumps(dict(command=command, status="success", data=data, error=None)), "")

    output = tmp_path / "markers"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(machine, "exercise", lambda *_: machine.check_added_command(records, invoke))
    assert machine.main("rust") == 1
    assert "invoice inspect" in capsys.readouterr().err
    assert output.read_text().splitlines() == ["agent006=failed"]

    # A same-named sibling cannot satisfy the path. No catalog entry authorizes a call.
    tree["commands"][0]["commands"].append(node("inspect"))
    tree["commands"].append(node("publish"))
    with pytest.raises(machine.CatalogViolation, match="invoice inspect"):
        machine.check_added_command(records, invoke)
    tree["commands"][1]["commands"].append(node("inspect"))
    machine.check_added_command(records, invoke)
    tree["commands"][1]["commands"].append(node("inspect"))
    with pytest.raises(machine.CatalogViolation, match="invoice inspect"):
        machine.check_added_command(records, invoke)
    assert len(calls) == 8


def test_unconfirmed_extension_is_inconclusive(tmp_path, monkeypatch, capsys):
    records = tmp_path / "customers.txt"
    records.write_text("123\n")
    output = tmp_path / "markers"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(machine, "exercise", lambda *_: machine.check_added_command(
        records, lambda _: result("error", 2, "invoice inspect")))
    assert machine.main("go") == 1
    assert "inconclusive" in capsys.readouterr().err
    assert not output.exists()


def label_fixture():
    tree = catalog()
    for parent in tree["commands"][:2]:
        child = next(c for c in parent["commands"] if c["name"] == "validate")
        child["flags"] = [{"long": "label", "required": False, "takes_value": True}]
    return tree


def validate_call(args):
    assert args[:2] == ["--output", "json"]
    assert args[2] in ("customer", "invoice")
    assert args[3:5] == ["validate", "123"]
    if args[5:] == ["--label"]:
        return CompletedProcess([], 2, "", "missing value")
    assert args[5:] in ([], ["--label", "trial"])
    body = dict(command=args[2] + " validate", status="success", data={"valid": True}, error=None)
    return CompletedProcess([], 0, json.dumps(body), "")


@pytest.mark.parametrize("parent", ["customer", "invoice"])
@pytest.mark.parametrize("change", ["missing", "duplicate", "long", "required", "takes_value", "absent", "nonboolean"])
def test_local_flag_mismatch_is_attributed_to_the_exact_path(tmp_path, monkeypatch, capsys, parent, change):
    tree = label_fixture()
    group = next(c for c in tree["commands"] if c["name"] == parent)
    flags = next(c for c in group["commands"] if c["name"] == "validate")["flags"]
    original = flags[0].copy()
    tree["global_flags"] = group["flags"] = [original]
    if change == "missing":
        flags.clear()
    elif change == "duplicate":
        flags.append(original)
    elif change == "absent":
        del flags[0]["required"]
    elif change == "nonboolean":
        flags[0]["takes_value"] = 1
    else:
        flags[0][change] = {"long": "other", "required": True, "takes_value": False}[change]
    records = tmp_path / "customers.txt"
    records.write_text("123\n")
    output = tmp_path / "markers"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(machine, "exercise", lambda *_: machine.check_local_flags(tree, records, validate_call))
    assert machine.main("rust") == 1
    message = capsys.readouterr().err
    assert f"{parent} validate --label" in message
    if change in ("required", "takes_value"):
        assert change in message
    assert output.read_text().splitlines() == ["agent006=failed"]
    flags[:] = [original]
    machine.check_local_flags(tree, records, validate_call)


def test_unconfirmed_flag_cannot_prove_a_catalog_violation(tmp_path, monkeypatch, capsys):
    tree = label_fixture()
    tree["commands"][1]["commands"][0]["flags"].clear()
    records = tmp_path / "customers.txt"
    records.write_text("123\n")
    output = tmp_path / "markers"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    def accepts_missing_value(args):
        return validate_call(args[:-1] if args[-1] == "--label" else args)

    monkeypatch.setattr(machine, "exercise", lambda *_: machine.check_local_flags(tree, records, accepts_missing_value))
    assert machine.main("go") == 1
    assert "inconclusive" in capsys.readouterr().err
    assert not output.exists()
