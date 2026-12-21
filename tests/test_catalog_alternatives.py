"""Protect the comparison without requiring a catalog to keep losing information."""

from subprocess import CompletedProcess

import pytest

from acceptance import catalog_alternatives as trial


def surface(*names):
    return {"commands": [{"name": "lookup", "flags": [
        {"long": name, "takes_value": True, "required": False} for name in names
    ]}]}


def test_optional_flags_do_not_predict_a_group():
    view = surface("file", "id")
    assert trial.calls(view) == {
        "neither": [], "id": ["--id", "456"], "file": ["--file", "ids.txt"],
        "both": ["--id", "456", "--file", "ids.txt"],
    }


@pytest.mark.parametrize("names", [(), ("id",), ("id", "id"), ("id", "file", "delete")])
def test_incomplete_or_ambiguous_comparison_is_inconclusive(names):
    with pytest.raises(AssertionError):
        trial.calls(surface(*names))


@pytest.mark.parametrize("field,value", [("required", True), ("takes_value", False), ("required", None)])
def test_wrong_shape_cannot_stand_in_for_two_optional_values(field, value):
    view = surface("id", "file")
    view["commands"][0]["flags"][0][field] = value
    with pytest.raises(AssertionError):
        trial.calls(view)


@pytest.mark.parametrize("code,out,err", [
    (2, "", "invalid file"), (2, "", "usage: --id --file\nfile missing"),
    (2, "", "argument --file: not allowed with argument --id"),
    (0, "", ""), (2, "", "missing configuration"), (42, "", "--id --file"),
    (1, '{"status":"success","data":"id file"}', ""),
])
def test_arbitrary_failure_is_not_a_group_refusal(code, out, err):
    with pytest.raises(AssertionError):
        trial.check_refusal(CompletedProcess([], code, out, err), "neither")


def test_recheck_each_input_even_if_a_later_call_restores_it(tmp_path):
    records = tmp_path / "customers.txt"
    records.write_bytes(b"123\n")
    (tmp_path / "ids.txt").write_bytes(b"789\n")

    def invoke(args):
        records.write_bytes(b"456\n")
        return CompletedProcess(args, 2, "", "one of --id --file required")

    with pytest.raises(AssertionError, match="changed"):
        trial.check_inputs(tmp_path, "exactly-one", surface("id", "file"), invoke)


def test_cannot_treat_missing_input_as_conflicting_flags():
    with pytest.raises(AssertionError):
        trial.check_refusal(CompletedProcess([], 2, "", "one of --id --file required"), "both")


def test_ambiguous_path_is_inconclusive():
    view = surface("file", "id")
    view["commands"] *= 2
    with pytest.raises(AssertionError):
        trial.calls(view)


@pytest.mark.parametrize("names", ["id file", "file id"])
@pytest.mark.parametrize("case,reason", [
    ("neither", "at least one of the flags in the group [{}] is required"),
    ("both", "if any flags in the group [{}] are set none of the others can be"),
])
def test_group_diagnostic_identifies_the_pair_in_either_order(names, case, reason):
    trial.check_refusal(CompletedProcess([], 1, "", reason.format(names)), case)


@pytest.mark.parametrize("names", ["id other", "file file", "id file other"])
def test_other_group_cannot_explain_lookup_refusal(names):
    trial_result = CompletedProcess([], 1, "", f"one of the flags in [{names}] is required")
    with pytest.raises(AssertionError):
        trial.check_refusal(trial_result, "neither")


def test_accepted_switch_must_affect_the_result(tmp_path):
    (tmp_path / "customers.txt").write_bytes(b"123\n")
    (tmp_path / "ids.txt").write_bytes(b"789\n")

    def ignore_switch(args):
        assert "--show-source" in args
        if "--id" not in args:
            return CompletedProcess(args, 2, "", "one of --id --file required")
        return CompletedProcess(args, 0,
            '{"command":"lookup","status":"success","data":{"customers":["456"]},"error":null}', "")

    with pytest.raises(AssertionError, match="returned"):
        trial.check_inputs(tmp_path, "exactly-one", surface("id", "file"), ignore_switch, show_source=True)


def test_argparse_can_omit_a_hidden_member_only_from_the_missing_input_error():
    refusal = CompletedProcess([], 2, "", "demo lookup: error: one of the arguments --id is required\n")
    trial.check_refusal(refusal, "neither", hidden_file=True)
    with pytest.raises(AssertionError):
        trial.check_refusal(refusal, "neither")
    with pytest.raises(AssertionError):
        trial.check_refusal(refusal, "both", hidden_file=True)
    with pytest.raises(AssertionError):
        trial.check_refusal(CompletedProcess([], 2, "", "error: --id is required"), "neither", hidden_file=True)
