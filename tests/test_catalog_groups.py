"""AGENT-006 group prototype. The caller only receives a catalog."""

import pytest

from acceptance.group_reader import predict


def catalog(required=True):
    return {"commands": [{
        "name": "lookup",
        "flags": [{"long": name, "takes_value": True, "required": False} for name in ("id", "file")],
        "exclusive_groups": [{"flags": ["file", "id"], "required": required}],
    }]}


@pytest.mark.parametrize("required", [True, False])
def test_predict_from_catalog_only(required):
    assert predict(catalog(required)) == {
        "": not required, "file": True, "id": True, "file id": False,
    }


def test_group_is_about_distinct_names_not_order_or_spelling():
    view = catalog()
    command = view["commands"][0]
    command["flags"][0]["long"] = "source"
    command["exclusive_groups"][0]["flags"] = ["source", "file"]
    assert predict(view) == {"": False, "file": True, "source": True, "file source": False}


def test_missing_group_is_unknown():
    view = catalog()
    del view["commands"][0]["exclusive_groups"]
    assert predict(view) is None


@pytest.mark.parametrize("groups", [
    [], None, {}, [{}], [{"flags": ["file", "id"]}],
    [{"flags": ["id", "file"], "required": 0}],
    [{"flags": ["id", "id"], "required": True}],
    [{"flags": ["file", "other"], "required": True}],
    [{"flags": ["file", "id"], "required": True}] * 2,
])
def test_malformed_or_unsupported_groups_do_not_look_optional(groups):
    view = catalog()
    view["commands"][0]["exclusive_groups"] = groups
    with pytest.raises(ValueError):
        predict(view)


@pytest.mark.parametrize("fault", ["wrong command", "duplicate", "required", "switch", "extra"])
def test_only_the_two_optional_value_flags_are_in_scope(fault):
    view = catalog()
    command = view["commands"][0]
    if fault == "wrong command":
        command["name"] = "other"
    elif fault == "duplicate":
        view["commands"].append(command)
    elif fault == "extra":
        command["flags"].append(dict(command["flags"][0], long="third"))
    else:
        command["flags"][0].update(required=fault == "required", takes_value=fault != "switch")
    with pytest.raises(ValueError):
        predict(view)


def test_stale_group_is_caught_only_on_neither():
    from acceptance.catalog_groups import differences
    actual = {"neither": 0, "id": 0, "file": 0, "both": 2}
    assert differences(predict(catalog(False)), actual) == []
    assert differences(predict(catalog(True)), actual) == ["neither"]


def test_new_fields_must_not_change_existing_catalog_data():
    from acceptance.catalog_groups import without_group
    view = catalog()
    original = without_group(view)
    assert "exclusive_groups" in view["commands"][0]
    assert "exclusive_groups" not in original["commands"][0]
    view["commands"][0]["flags"][0]["required"] = True
    assert without_group(view) != original


def test_isolated_caller_gets_the_catalog_only():
    from acceptance.catalog_groups import ask
    view = catalog(False)
    assert ask(view) == predict(view)
    del view["commands"][0]["exclusive_groups"]
    assert ask(view) is None
