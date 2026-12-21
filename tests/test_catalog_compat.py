"""Loss of existing data must fail even when both catalogs decode identically."""

import pytest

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
