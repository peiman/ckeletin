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


def mixed(required=True):
    view = catalog(required)
    view["commands"][0]["flags"].insert(1, {"long": "show-source", "takes_value": False, "required": False})
    return view


@pytest.mark.parametrize("required", [True, False])
def test_switch_has_no_effect_on_the_group(required):
    from acceptance.catalog_groups import ask
    predictions = ask(mixed(required))
    assert predictions == {
        "": not required, "file": True, "id": True, "file id": False,
        "show-source": not required, "file show-source": True, "id show-source": True,
        "file id show-source": False,
    }


def test_switch_order_and_name_are_not_hardcoded():
    view = mixed()
    command = view["commands"][0]
    command["flags"][1]["long"] = "annotate"
    command["flags"].reverse()
    assert predict(view)["annotate id"] is True
    assert predict(view)["annotate"] is False


def test_unknown_stays_unknown_with_an_extra_switch():
    view = mixed()
    del view["commands"][0]["exclusive_groups"]
    assert predict(view) is None


@pytest.mark.parametrize("members", [["id", "file", "show-source"], ["file", "show-source"]])
def test_do_not_silently_count_the_switch_as_an_input(members):
    view = mixed()
    view["commands"][0]["exclusive_groups"][0]["flags"] = members
    with pytest.raises(ValueError):
        predict(view)


def test_wrong_group_rule_fails_in_both_switch_states():
    from acceptance.catalog_groups import differences
    actual = {"neither": 0, "id": 0, "file": 0, "both": 2}
    actual.update({key + "+show-source": code for key, code in actual.items()})
    assert differences(predict(mixed(False)), actual) == []
    assert differences(predict(mixed(True)), actual) == ["neither", "neither+show-source"]


@pytest.mark.parametrize("fault", ["absent", "required", "value", "duplicate", "wrong flag"])
def test_fixture_must_actually_publish_one_optional_switch(fault):
    from acceptance.catalog_groups import without_switch
    view = mixed()
    flags = view["commands"][0]["flags"]
    if fault == "absent":
        flags.pop(1)
    elif fault == "required":
        flags[1]["required"] = True
    elif fault == "value":
        flags[1]["takes_value"] = True
    elif fault == "duplicate":
        flags.append(flags[1])
    else:
        flags[1]["long"] = "other"
    with pytest.raises(AssertionError):
        without_switch(view)


def test_projection_preserves_legacy_fields_without_changing_the_catalog():
    from acceptance.catalog_groups import without_switch
    view = mixed()
    assert without_switch(view) == catalog()
    assert view == mixed()


def test_one_visible_input_cannot_reveal_the_rule():
    view = mixed()
    command = view["commands"][0]
    command["flags"].pop()  # --file remains accepted by the parser.
    with pytest.raises(ValueError):
        predict(view)  # dangling reference
    command["exclusive_groups"][0]["flags"] = ["id"]
    with pytest.raises(ValueError):
        predict(view)  # misleading singleton
    del command["exclusive_groups"]
    assert predict(view) is None
    command["flags"].pop()  # no independent switch either
    assert predict(view) is None


@pytest.mark.parametrize("fault", ["leak", "singleton", "required", "switch", "other"])
def test_hiding_a_member_preserves_all_other_data(fault):
    from acceptance.catalog_groups import check_hidden, without_group
    visible = mixed()
    hidden = without_group(visible)
    command = hidden["commands"][0]
    command["flags"].pop()
    check_hidden(visible, hidden)
    assert visible == mixed()
    if fault == "leak":
        command["exclusive_groups"] = visible["commands"][0]["exclusive_groups"]
    elif fault == "singleton":
        command["exclusive_groups"] = [{"flags": ["id"], "required": True}]
    elif fault == "required":
        command["flags"][0]["required"] = True
    elif fault == "switch":
        command["flags"].pop()
    else:
        hidden["commands"].append({"name": "other"})
    with pytest.raises(AssertionError, match="hidden"):
        check_hidden(visible, hidden)
