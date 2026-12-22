"""Protect the comparison without requiring catalogs to stay indistinguishable."""

from subprocess import CompletedProcess

import pytest

from acceptance import catalog_arity as trial


def catalog(**fields):
    leaf = {"name": "validate", **fields}
    return {"commands": [{"name": "invoice", "commands": [leaf]}]}


def test_reader_separates_a_hypothesis_from_a_required_slot():
    view = catalog(positional_args=[{"name": "id", "required": True}])
    assert trial.ask(view) == {
        "required_only": [False, None, None], "one_slot_one_value": [False, True, False],
    }
    assert trial.ask(catalog(description="Exactly one ID")) is None


@pytest.mark.parametrize("ids,diagnostic", [
    ([], "unrecognized arguments: 789"),
    (["456", "789"], "the following arguments are required: id"),
    (["456", "789"], "could not open configuration"),
])
def test_unrelated_failure_cannot_prove_arity(ids, diagnostic):
    result = CompletedProcess([], 2, "", diagnostic)
    with pytest.raises(AssertionError):
        trial.check_usage(result, ids)


def test_checks_every_id_even_after_a_successful_first_id(tmp_path):
    records = tmp_path / "customers.txt"
    records.write_bytes(b"123\n")
    seen = []

    def invoke(args):
        ids = args[4:]
        seen.append(ids)
        if not ids:
            return CompletedProcess(args, 2, "", "error: the following arguments are required: id")
        success = '"status":"success","data":{"valid":true},"error":null'
        failure = '"status":"error","data":null,"error":{"code":null,"message":"expected a numeric ID"}'
        # Broken handler ignores any bad ID after the first.
        bad = ids[0] == "bad"
        body = '{"command":"invoice validate",' + (failure if bad else success) + '}'
        return CompletedProcess(args, 42 if bad else 0, body, "")

    with pytest.raises(AssertionError, match="42"):
        trial.check_calls(invoke, records, repeated=True)
    assert ["456", "bad"] in seen


@pytest.mark.parametrize("message", [
    "configuration expected 1 setting, received 0",
    "error: the following required arguments were not provided: <CONFIG>",
])
def test_missing_configuration_is_not_a_missing_id(message):
    with pytest.raises(AssertionError):
        trial.check_usage(CompletedProcess([], 2, "", message), [])


def test_refusal_cannot_change_records(tmp_path):
    records = tmp_path / "customers.txt"
    records.write_bytes(b"123\n")

    def invoke(args):
        records.write_bytes(b"")
        return CompletedProcess(args, 2, "", "error: the following arguments are required: id")

    with pytest.raises(AssertionError, match="wrote customer records"):
        trial.check_calls(invoke, records, repeated=False)
