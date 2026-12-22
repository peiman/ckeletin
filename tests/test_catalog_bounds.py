"""Catalog-only predictions, missing data and counterexamples for FB-038."""

from subprocess import CompletedProcess

import pytest

from acceptance import catalog_bounds as trial, inventory


def view(**fields):
    arg = {"name": "id", "required": True, **fields}
    leaf = {"name": "validate", "commands": [], "positional_args": [arg], "description": "one ID"}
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


@pytest.mark.parametrize("low, high", [(True, 2), (1.0, 2), (1, 2.0), (1, True)])
def test_fixture_does_not_confuse_json_types(low, high):
    tree = view(value_count={"min": low, "max": high})
    with pytest.raises(ValueError, match="bounds"):
        trial.check_declaration(tree, int(high))


def test_unrelated_fields_do_not_change_the_count():
    tree = view(value_count={"min": 1, "max": None, "source": "parser"})
    trial.check_declaration(tree, None)
    assert trial.ask(tree) == [False, True, True, True]


@pytest.mark.parametrize("count", [
    None, [], {}, {"min": 1}, {"max": None}, {"min": 2, "max": 1},
    {"min": 0, "max": None}, {"min": "1", "max": 2}, {"min": 1, "max": "2"},
    {"min": True, "max": None}, {"min": 1, "max": True},
    {"min": 1.0, "max": 2}, {"min": 1, "max": 2.0},
])
def test_check_all_commands_without_requiring_invoice_metadata(count):
    tree = view()
    other = {"name": "lookup", "commands": [], "positional_args": [{"name": "key", "required": True}]}
    tree["commands"][0]["commands"].append(other)
    list(inventory._paths(tree))
    arg = other["positional_args"][0]
    arg["value_count"] = count
    with pytest.raises(inventory.CatalogViolation, match="invoice lookup.*value_count"):
        list(inventory._paths(tree))
    arg["value_count"] = {"min": 2, "max": 2}
    list(inventory._paths(tree))
    assert trial.ask(tree) is None


@pytest.mark.parametrize("fault", ["optional", "numeric", "missing", "extra", "root"])
def test_one_required_slot_is_the_only_positional(fault):
    tree = view(value_count={"min": 1, "max": 2})
    leaf = tree["commands"][0]["commands"][0]
    args = leaf["positional_args"]
    if fault == "extra":
        args.insert(0, {"name": "prefix", "required": False})
    elif fault == "root":
        tree["positional_args"] = leaf.pop("positional_args")
    elif fault == "missing":
        del args[0]["required"]
    else:
        args[0]["required"] = 1 if fault == "numeric" else False
    with pytest.raises(inventory.CatalogViolation, match="value_count"):
        list(inventory._paths(tree))
    # No total is promised when positional information is incomplete.
    del args[-1]["value_count"]
    list(inventory._paths(tree))


def test_one_per_occurrence_is_structurally_valid_but_fails_on_two_ids():
    tree = view()
    trial.check_append(tree, [2, 0, 0, 0])
    assert trial.ask(tree) is None
    with pytest.raises(AssertionError, match="two IDs"):
        trial.check_append(tree, [2, 0, 2, 2])


def test_single_object_cannot_replace_the_positional_array():
    tree = view(value_count={"min": 1, "max": 2})
    leaf = tree["commands"][0]["commands"][0]
    leaf["positional_args"] = leaf["positional_args"][0]
    with pytest.raises(inventory.CatalogViolation, match="invoice validate.*positional_args"):
        list(inventory._paths(tree))


@pytest.mark.parametrize("legacy", [None, ["id"], {"name": "id"}])
def test_range_check_leaves_older_positional_formats_alone(legacy):
    tree = view()
    tree["commands"][0]["commands"][0]["positional_args"] = legacy
    list(inventory._paths(tree))
