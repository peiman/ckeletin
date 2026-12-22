"""Catalog-only predictions, missing data and counterexamples for FB-038."""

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
    from subprocess import CompletedProcess

    result = CompletedProcess([], 2, "", "error: unexpected argument '789' found")
    with pytest.raises(AssertionError, match="Unrelated"):
        trial.check_usage(result, ["456", "789", "321"], 2)
