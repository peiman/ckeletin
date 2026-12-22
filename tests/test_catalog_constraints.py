"""AGENT-006 permits omissions but an advertised pair has to be complete."""

import pytest

from acceptance import inventory


def catalog():
    flags = [dict(long=name, required=False, takes_value=True) for name in ("id", "file")]
    flags.append(dict(long="show-source", required=False, takes_value=False))
    leaf = dict(name="lookup", commands=[], flags=flags)
    leaf["exclusive_groups"] = [dict(flags=["file", "id"], required=True)]
    return dict(commands=[dict(name="customer", flags=[], commands=[leaf])]), leaf


def check(tree):
    list(inventory._paths(tree))


def test_absent_is_valid_even_with_one_visible_member():
    tree, leaf = catalog()
    check(tree)
    leaf["exclusive_groups"][0].update(required=False, future=1)
    check(tree)
    leaf["flags"].pop(1)
    with pytest.raises(AssertionError, match="customer lookup"):
        check(tree)
    del leaf["exclusive_groups"]
    check(tree)


@pytest.mark.parametrize("groups", [
    None, "file", {}, [], [None], [[]], [{}], [{"flags": ["id", "file"]}],
    [{"required": True}], [{"required": 1, "flags": ["id", "file"]}],
    [{"required": True, "flags": ["id", "file"]}] * 2,
])
def test_bad_structure(groups):
    tree, leaf = catalog()
    leaf["exclusive_groups"] = groups
    with pytest.raises(AssertionError, match="exclusive_groups"):
        check(tree)


@pytest.mark.parametrize("names", [None, [], "id", [["id"], "file"], ["file"], ["id", "id"],
                                   ["id", "other"], ["id", "show-source"], ["file", "id", "show-source"]])
def test_incomplete_or_unsupported_pair(names):
    tree, leaf = catalog()
    leaf["exclusive_groups"][0]["flags"] = names
    with pytest.raises(AssertionError, match="exclusive_groups"):
        check(tree)


@pytest.mark.parametrize("fault", ["absent", "null", "scalar", "global", "parent", "duplicate", "required",
                                   "missing", "malformed", "type", "empty"])
def test_only_unique_local_optional_values_can_be_members(fault):
    tree, leaf = catalog()
    flags = leaf["flags"]
    if fault == "global":
        tree["global_flags"] = [flags.pop()]
        tree["global_flags"].append(flags.pop())
    elif fault == "parent":
        tree["commands"][0]["flags"].append(flags.pop(1))
    elif fault == "duplicate":
        flags.append(flags[0])
    elif fault == "absent":
        del leaf["flags"]
    elif fault in ("null", "scalar"):
        leaf["flags"] = None if fault == "null" else "file"
    elif fault == "missing":
        del flags[0]["required"]
    elif fault == "malformed":
        flags[0] = None
    elif fault == "type":
        flags[0]["takes_value"] = 1
    elif fault == "empty":
        flags[0]["long"] = leaf["exclusive_groups"][0]["flags"][1] = ""
    else:
        flags[0]["required"] = True
    with pytest.raises(AssertionError, match="exclusive_groups"):
        check(tree)
