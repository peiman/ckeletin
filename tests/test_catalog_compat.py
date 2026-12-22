"""Loss of existing data must fail even when both catalogs decode identically."""

import pytest

from acceptance import catalog_compat as compat
from acceptance.bounds_reader import slot
from acceptance.catalog_compat import check_core


def tree():
    flag = dict(long="id", required=False, takes_value=True, description="Optional help")
    leaf = dict(name="lookup", description="Find", flags=[flag, dict(flag, long="file")], commands=[])
    parent = dict(name="customer", description="", flags=[], commands=[leaf])
    return dict(name="demo", description="", global_flags=[dict(flag, long="output")], commands=[parent])


def test_extensions_can_be_lost_without_losing_the_core():
    before, after = tree(), tree()
    before["commands"][0]["commands"][0]["exclusive_groups"] = [{"flags": ["id", "file"], "required": True}]
    del after["global_flags"][0]["description"]
    check_core(before, after)


@pytest.mark.parametrize("fault", ["global", "path", "description", "name", "required", "value", "type"])
def test_same_loss_on_both_reads_is_still_loss(fault):
    damaged = tree()
    leaf = damaged["commands"][0]["commands"][0]
    flag = leaf["flags"][0]
    if fault == "global":
        damaged["global_flags"].clear()
    elif fault == "path":
        damaged["commands"][0]["commands"].clear()
    elif fault == "description":
        leaf["description"] = ""
    elif fault == "name":
        flag["long"] = "other"
    elif fault == "required":
        flag["required"] = True
    else:
        flag["takes_value"] = False if fault == "value" else 1
    with pytest.raises(AssertionError, match="core"):
        check_core(tree(), damaged)


def invoice(limit=2):
    leaf = {"name": "validate", "description": "", "flags": [], "commands": [],
            "positional_args": [{"name": "id", "required": True, "value_count": {"min": limit, "max": 2}}]}
    root = tree()
    root["commands"] = [dict(name="invoice", description="", flags=[], commands=[leaf])]
    return root


def test_discarded_range_is_unknown_even_if_one_id_can_be_bound():
    full = invoice()
    stripped = compat.without_count(full)
    assert compat.check_count(full, stripped) is None
    assert compat.check_count(full, full) == [False, False, True, False]
    with pytest.raises(AssertionError, match="forward"):
        compat.check_count(full, stripped, preserve=True)


def test_absent_range_cannot_turn_into_a_promise():
    with pytest.raises(AssertionError, match="range"):
        compat.check_count(compat.without_count(invoice()), invoice(1))


@pytest.mark.parametrize("change", [{"min": 1, "max": 2}, {"min": 2, "max": None}, None])
def test_changed_or_null_range_fails(change):
    altered = invoice()
    slot(altered)["value_count"] = change
    with pytest.raises(AssertionError, match="range"):
        compat.check_count(invoice(), altered)


def test_limit_and_unbounded_cannot_collapse_beyond_observed_counts():
    capped, unlimited = invoice(), invoice()
    slot(capped)["value_count"]["max"] = 3
    slot(unlimited)["value_count"]["max"] = None
    with pytest.raises(AssertionError, match="range"):
        compat.check_count(capped, unlimited)


def test_full_forwarding_preserves_other_unknown_fields_and_types():
    source, altered = invoice(), invoice()
    slot(source)["extra"] = True
    slot(altered)["extra"] = 1
    with pytest.raises(AssertionError, match="forward"):
        compat.check_count(source, altered, preserve=True)


def test_unknown_count_cannot_be_replaced_with_a_repeatability_guess():
    full = invoice()
    stripped = compat.without_count(full)
    slot(stripped)["repeatable"] = False
    with pytest.raises(AssertionError, match="unknown"):
        compat.check_count(full, stripped)


def test_losing_an_id_is_not_the_same_as_losing_its_range():
    stripped = compat.without_count(invoice())
    del stripped["commands"][0]["commands"][0]["positional_args"]
    with pytest.raises(AssertionError, match="invoice ID"):
        compat.check_count(invoice(), stripped)
