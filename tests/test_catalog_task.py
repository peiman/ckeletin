"""The demo caller knows the intended operation and values, not the argument order."""

from copy import deepcopy

import pytest

from acceptance import inventory


def catalog():
    def node(name, **extra):
        return dict(name=name, description="", commands=[], flags=[], **extra)

    leaf = node("validate", positional_args=[dict(name="id", required=True)])
    parent = node("invoice")
    parent["commands"].append(leaf)
    return dict(name="demo", description="", commands=[parent], global_flags=[
        dict(long="output", required=False, takes_value=True)])


def test_invoice_uses_the_named_value():
    tree = catalog()
    original = deepcopy(tree)
    assert inventory.invoice_call(tree, {"id": "456"}) == ["--output", "json", "invoice", "validate", "456"]
    assert tree == original


@pytest.mark.parametrize("args", [
    None, [], {}, [{"name": "id"}], [{"name": "id", "required": 1}],
    [{"name": "id", "required": False}], [{"name": "other", "required": True}],
    [{"name": "id", "required": True}] * 2,
    [{"name": "id", "required": True, "possible_values": ["789"]}],
])
def test_do_not_guess_a_missing_or_misleading_signature(args):
    tree = catalog()
    leaf = tree["commands"][0]["commands"][0]
    if args is None:
        del leaf["positional_args"]
    else:
        leaf["positional_args"] = args
    with pytest.raises(AssertionError):
        inventory.invoice_call(tree, {"id": "456"})


@pytest.mark.parametrize("fault", ["wrong command", "duplicate", "required flag", "switch", "missing flag"])
def test_do_not_send_a_command_from_an_unusable_catalog(fault):
    tree = catalog()
    if fault == "wrong command":
        tree["commands"][0]["commands"][0]["name"] = "delete"
    elif fault == "duplicate":
        tree["commands"] *= 2
    elif fault == "required flag":
        tree["commands"][0]["flags"].append(dict(long="token", required=True, takes_value=True))
    elif fault == "switch":
        tree["global_flags"][0]["takes_value"] = False
    else:
        tree["global_flags"].clear()
    with pytest.raises(AssertionError):
        inventory.invoice_call(tree, {"id": "456"})


def test_catalog_credit_requires_a_single_completed_observation(tmp_path):
    from scripts.evidence import assess
    from scripts.family_health import outcome

    rule = "CKSPEC-AGENT-006"
    spec = {"requirements": [{"id": rule, "level": "SHOULD"}], "content_sha256": "a" * 64}
    name = "Consumer (python)"
    job = dict(name=name, run_id=41, run_attempt=2, id=1, status="completed", conclusion="success")
    check = dict(name="Check generated machine mode", conclusion="success")
    marker = dict(name="Record AGENT-006 partial evidence", conclusion="success")
    steps = [dict(name="Confirm lifecycle cases", conclusion="success"),
             dict(name="Record AGENT-006 violation", conclusion="skipped"),
             dict(name="Record OUT-002 violation", conclusion="skipped"),
             dict(name="Record OUT-003 violation", conclusion="skipped")]
    for extra, observed in [
        ([check, marker], True), ([marker], False), ([check], False),
        ([check, marker, marker], False), ([check, dict(marker, conclusion="skipped")], False),
    ]:
        result = outcome([dict(job, steps=steps + extra)], name, 41, 2)
        row = assess("python", tmp_path, spec, result)["requirements"][rule]
        assert row["status"] == "partial"
        assert ("invoice" in row["reason"]) is observed
        assert "flag combinations" in row["reason"]


@pytest.mark.parametrize("choices", ["456", [456], [None, "456"]])
def test_malformed_choices_do_not_authorize_an_invocation(choices):
    tree = catalog()
    tree["commands"][0]["commands"][0]["positional_args"][0]["possible_values"] = choices
    with pytest.raises(AssertionError):
        inventory.invoice_call(tree, {"id": "456"})


@pytest.mark.parametrize("fault", [None, "omission accepted", "customer write", "false result"])
def test_invoice_task_requires_real_parser_rejection_and_no_write(tmp_path, fault):
    import json
    from subprocess import CompletedProcess

    from acceptance.machine import validate_from_catalog

    records = tmp_path / "customers.txt"
    records.write_text("123\n")

    def invoke(args):
        if len(args) == 4:
            if fault == "customer write":
                records.write_text("123\n456\n")
            return CompletedProcess(args, 0 if fault == "omission accepted" else 2, "", "missing id")
        bad = args[-1] == "bad"
        body = dict(command="invoice validate", status="error" if bad else "success",
                    error={"code": None, "message": "invalid ID"} if bad else None,
                    data=None if bad else {"valid": fault != "false result"})
        return CompletedProcess(args, 42 if bad else 0, json.dumps(body), "")

    if fault:
        with pytest.raises(AssertionError, match="AGENT-006"):
            validate_from_catalog(catalog(), records, invoke)
    else:
        validate_from_catalog(catalog(), records, invoke)


@pytest.mark.parametrize("other", ["skipped", "success", None])
def test_catalog_defects_need_a_distinct_completed_violation(tmp_path, other):
    from scripts.evidence import assess
    from scripts.family_health import outcome

    rule = "CKSPEC-AGENT-006"
    spec = {"requirements": [{"id": rule, "level": "SHOULD"}], "content_sha256": "a" * 64}
    name = "Consumer (python)"
    steps = [dict(name="Check generated machine mode", conclusion="failure"),
             dict(name="Record AGENT-006 partial evidence", conclusion="skipped"),
             dict(name="Record AGENT-006 violation", conclusion="success"),
             dict(name="Record OUT-002 violation", conclusion="skipped")]
    if other:
        steps.append(dict(name="Record OUT-003 violation", conclusion=other))
    job = dict(name=name, run_id=41, run_attempt=2, id=1, status="completed", conclusion="failure", steps=steps)
    result = outcome([job], name, 41, 2)
    row = assess("python", tmp_path, spec, result)["requirements"][rule]
    assert row["status"] == ("failed" if other == "skipped" else "unverified")
    if row["status"] == "failed":
        assert all(term in row["reason"] for term in ("local flag", "exclusive group", "positional count"))
        assert row["url"] == result["url"]
        assert result["machine"] == result["envelope"] == "unverified"


def test_malformed_count_reaches_catalog_evidence_only(tmp_path, monkeypatch, capsys):
    from acceptance import machine

    tree = catalog()
    arg = tree["commands"][0]["commands"][0]["positional_args"][0]
    arg["value_count"] = {"min": 1}
    output = tmp_path / "outputs"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    def exercise(work, language):
        inventory.plan(language, tree, work, work)

    monkeypatch.setattr(machine, "exercise", exercise)
    assert machine.main("python") == 1
    assert "invoice validate: invalid value_count" in capsys.readouterr().err
    assert output.read_text().splitlines() == ["agent006=failed"]
