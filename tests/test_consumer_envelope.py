"""OUT-003 checks the result a caller parses, independently of a correct exit."""

import json
from subprocess import CompletedProcess

import pytest

from acceptance import machine
from acceptance.envelope import Envelopes, EnvelopeViolation


PATH = "invoice validate"
SUCCESS = {"status": "success", "command": PATH, "data": {}, "error": None}
FAILURE = {"status": "error", "command": PATH, "data": None, "error": {"code": None, "message": "bad ID"}}


def check(body, code, observations=None):
    process = CompletedProcess([], code, json.dumps(body), "")
    machine.check_json(process, PATH, code, envelopes=observations)


@pytest.mark.parametrize("body,code", [(SUCCESS, 0), (FAILURE, 42)])
@pytest.mark.parametrize("key", ["command", "data", "error"])
def test_keys_cannot_be_omitted_even_when_null(body, code, key):
    with pytest.raises(EnvelopeViolation, match=key):
        check({k: v for k, v in body.items() if k != key}, code)


@pytest.mark.parametrize("wrong", [None, "validate", "demo invoice validate", "customer validate", "invoice  validate"])
def test_dispatched_command_requires_exact_path(wrong):
    with pytest.raises(EnvelopeViolation, match="path"):
        check(dict(FAILURE, command=wrong), 42)


@pytest.mark.parametrize("error", [
    None, "", "  ", [], False, {"message": "bad ID"}, {"code": None},
    {"code": "invalid", "message": " "}, {"code": None, "message": 3},
    *[{"code": code, "message": "bad ID"} for code in ("", " ", True, {}, [], 1.5)],
])
def test_bad_errors_do_not_pass_with_a_correct_exit(error):
    with pytest.raises(EnvelopeViolation):
        check(dict(FAILURE, error=error), 42)


def test_absent_values_must_be_null():
    with pytest.raises(EnvelopeViolation, match="null error"):
        check(dict(SUCCESS, error="oops"), 0)
    with pytest.raises(EnvelopeViolation, match="null data"):
        check(dict(FAILURE, data=False), 42)


@pytest.mark.parametrize("code", [None, "invalid", 0])
def test_payloads_extensions_and_repeated_error_codes(code):
    seen = Envelopes()
    for data in [False, 0, [], {"count": 0}]:
        check(dict(SUCCESS, data=data, trace="example"), 0, seen)
    for message in ["bad ID", "expected numeric ID"]:
        check(dict(FAILURE, error=dict(message=message, code=code, details=[])), 42, seen)
    assert seen.finish("go", {PATH}) == "verified"
    with pytest.raises(EnvelopeViolation, match="changed"):
        check(dict(FAILURE, error=dict(message="bad ID", code="different")), 42, seen)


def test_only_complete_observations_can_earn_credit():
    seen = Envelopes()
    check(SUCCESS, 0, seen)
    with pytest.raises(AssertionError, match="incomplete"):
        seen.finish("rust", {PATH})
    check(dict(FAILURE, error="bad ID"), 42, seen)
    check(FAILURE, 42, seen)
    with pytest.raises(AssertionError, match="incomplete"):
        seen.finish("rust", {PATH, "customer validate"})
    assert seen.finish("rust", {PATH}) == "partial"


@pytest.mark.parametrize("scope", ["verified", "partial"])
def test_only_completed_observations_publish_scope(tmp_path, monkeypatch, scope):
    marker = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(marker))
    monkeypatch.setattr(machine, "exercise", lambda work, language: scope)
    assert machine.main("go") == 0
    assert marker.read_text().strip() == f"out003={scope}"
