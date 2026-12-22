"""Catalog-only predictions, missing data and counterexamples for FB-038."""

from subprocess import CompletedProcess

import pytest

from acceptance import catalog_bounds as trial


def view(**fields):
    arg = {"name": "id", "required": True, **fields}
    leaf = {"name": "validate", "positional_args": [arg], "description": "one ID"}
    return {"commands": [{"name": "invoice", "commands": [leaf]}]}


def test_one_bit_cannot_decide_the_third_id():
    bounded = view(value_count={"min": 1, "max": 2})
    unlimited = view(value_count={"min": 1, "max": None})
    assert trial.bit_view(bounded) == trial.bit_view(unlimited) == view(repeatable=True)
    assert trial.ask(view(repeatable=True)) == [False, True, True, None]
    assert trial.ask(bounded) == [False, True, True, False]
    assert trial.ask(unlimited) == [False, True, True, True]


def test_one_id_and_omission_are_distinct():
    single = view(value_count={"min": 1, "max": 1})
    assert trial.ask(single) == trial.ask(view(repeatable=False)) == [False, True, False, False]
    assert trial.ask(view()) is None


@pytest.mark.parametrize("count", [
    {}, {"min": 1}, {"max": 2}, {"min": True, "max": 1}, {"min": 1, "max": False},
    {"min": 1, "max": 0}, {"min": 0, "max": 1}, {"min": 1, "max": "many"},
])
def test_malformed_range_is_never_unlimited(count):
    with pytest.raises(ValueError):
        trial.bounds_reader.predict(view(value_count=count))


def test_cached_limit_is_detected():
    with pytest.raises(AssertionError, match="count 3"):
        trial.compare([False, True, True, False], [2, 0, 0, 0])
    with pytest.raises(AssertionError, match="count 3"):
        trial.compare([False, True, True, True], [2, 0, 0, 2])


def test_three_observations_cannot_prove_unlimited():
    capped = view(value_count={"min": 1, "max": 3})
    unlimited = view(value_count={"min": 1, "max": None})
    assert trial.ask(capped) == trial.ask(unlimited)
    with pytest.raises(AssertionError, match="fixture"):
        trial.check_declaration(capped, None)


def test_missing_slot_and_per_occurrence_limit_are_unknown():
    catalog = view()
    del catalog["commands"][0]["commands"][0]["positional_args"]
    assert trial.ask(trial.bit_view(catalog)) is None
    assert trial.ask(trial.bit_view(view())) is None


def test_rejection_must_match_the_actual_extra_id():
    result = CompletedProcess([], 2, "", "error: unexpected argument '789' found")
    with pytest.raises(AssertionError, match="Unrelated"):
        trial.check_usage(result, ["456", "789", "321"], 2)


def test_required_and_maximum_cannot_decide_one_id():
    flexible = view(value_count={"min": 1, "max": 2})
    pair = view(value_count={"min": 2, "max": 2})
    smaller = trial.maximum_view(flexible)
    assert smaller == trial.maximum_view(pair) == view(max_values=2)
    assert trial.ask(smaller) == [False, None, True, False]
    assert trial.ask(flexible) == [False, True, True, False]
    assert trial.ask(pair) == [False, False, True, False]
    with pytest.raises(AssertionError, match="count 1"):
        trial.compare(trial.ask(flexible), [2, 2, 0, 2])
    with pytest.raises(AssertionError, match="count 1"):
        trial.compare(trial.ask(pair), [2, 0, 0, 2])


def test_omitting_a_range_does_not_invent_a_maximum():
    assert trial.ask(trial.maximum_view(view())) is None


@pytest.mark.parametrize("fields", [
    {"max_values": True}, {"max_values": 0}, {"max_values": "2"},
    {"max_values": 2, "value_count": {"min": 2, "max": 2}},
    {"max_values": 2, "repeatable": True},
])
def test_bad_or_conflicting_maximum_is_rejected(fields):
    with pytest.raises(ValueError):
        trial.bounds_reader.predict(view(**fields))


def test_exact_pair_does_not_accept_a_stale_minimum():
    with pytest.raises(AssertionError, match="fixture"):
        trial.check_declaration(view(value_count={"min": 1, "max": 2}), 2, minimum=2)


def test_pair_requires_an_id_count_diagnostic():
    def reject(message):
        return CompletedProcess([], 2, "", message)

    actual = "2 values required for '<ID> <ID>' but 1 was provided"
    trial.check_usage(reject(actual), ["456"], 2, minimum=2)
    for wrong in [actual.replace("1 was", "3 were"), actual.replace("ID", "FILE"),
                  "could not open configuration", "expected a numeric ID"]:
        with pytest.raises(AssertionError, match="Unrelated"):
            trial.check_usage(reject(wrong), ["456"], 2, minimum=2)


def test_one_bad_id_must_not_reach_pair_validation(tmp_path):
    records = tmp_path / "customers.txt"
    records.write_bytes(b"123\n")

    def invoke(args):
        body = ('{"command":"invoice validate","status":"error","data":null,'
                '"error":{"code":null,"message":"expected a numeric ID"}}')
        return CompletedProcess(args, 42, body, "")

    with pytest.raises(AssertionError, match="Unexpected usage exit 42|unexpected fixture exit 42"):
        trial.catalog_arity.check_cases(invoke, records, [["bad"]], 2,
                                       lambda r, ids: trial.check_usage(r, ids, 2, minimum=2),
                                       minimum=2)
