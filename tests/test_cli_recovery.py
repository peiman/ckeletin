"""One customer task supplies bounded evidence of shell-only operation."""

import json
from subprocess import CompletedProcess

import pytest

from acceptance import machine
from scripts.evidence import assess
from scripts.family_health import outcome


def demo(records, fault=None, structured=False):
    def invoke(args):
        def reply(code, out="", err=""):
            return CompletedProcess(args, code, out, err)

        if args == ["--help"]:
            return reply(0, "customer catalog --output json")
        if args == ["customer", "add", "--help"]:
            return reply(0, "customer add" if fault == "hidden" else "customer add ID")
        assert args[:3] == ["--output", "json", "customer"]
        command = "customer " + args[3]

        def envelope(code, data):
            return reply(code, json.dumps(dict(command=command, data=data,
                error={"message": "missing argument", "code": None} if code else None,
                status="error" if code else "success")))

        if command == "customer list":
            values = records.read_text().splitlines()
            if fault == "stale":
                values = values[:1]
            return envelope(0, {"customers": values})
        assert command == "customer add"
        if len(args) == 4:
            if fault == "early write":
                records.write_text("123\n456\n")
            if fault == "crash":
                return reply(-9, err="ID")
            if fault == "silent":
                return reply(2)
            return envelope(1, None) if structured else reply(2, err="required ID")
        if args[4] == "bad":
            if fault == "invalid write":
                records.write_text("123\nbad\n")
            return envelope(42, None)
        assert args[4] == "456"
        if fault != "no write":
            records.write_text("123\n456\n" + ("456\n" if fault == "twice" else ""))
        return envelope(0, {"valid": fault != "false"})
    return invoke


@pytest.mark.parametrize("structured", [False, True])
def test_both_parser_conventions_allow_recovery(tmp_path, structured):
    records = tmp_path / "customers.txt"
    records.write_text("123\n")
    machine.customer_recovery(records, demo(records, structured=structured))
    assert records.read_text() == "123\n456\n"


@pytest.mark.parametrize("fault", ["hidden", "early write", "crash", "silent", "invalid write",
                                   "no write", "twice", "stale", "false"])
def test_a_success_envelope_alone_is_insufficient(tmp_path, fault):
    records = tmp_path / "customers.txt"
    records.write_text("123\n")
    with pytest.raises(AssertionError):
        machine.customer_recovery(records, demo(records, fault))


def test_only_this_successful_rehearsal_earns_partial_credit(tmp_path):
    rule = "CKSPEC-AGENT-005"
    spec = {"requirements": [{"id": rule, "level": "MUST", "verification": "manual"}],
            "content_sha256": "a" * 64}
    name = "Consumer (python)"
    job = dict(name=name, run_id=41, run_attempt=2, id=1, status="completed", conclusion="success")
    check = dict(name="Check generated machine mode", conclusion="success")
    marker = dict(name="Record AGENT-005 partial evidence", conclusion="success")
    skipped = dict(name="Record OUT-002 violation", conclusion="skipped")
    other = dict(name="Record OUT-003 violation", conclusion="skipped")
    steps = [check, skipped, other]
    for extra, state, expected in [
        ([], "success", "unverified"), ([marker], "success", "partial"),
        ([marker, marker], "success", "unverified"), ([marker], "failure", "unverified"),
        ([dict(marker, conclusion="skipped")], "success", "unverified"),
        ([marker, check], "success", "unverified"),
        ([marker, dict(skipped, conclusion="success")], "success", "unverified"),
    ]:
        result = outcome([dict(job, steps=steps + extra, conclusion=state)], name, 41, 2)
        row = assess("python", tmp_path, spec, result)["requirements"][rule]
        assert row["status"] == expected
        if expected == "partial":
            assert row["url"] == result["url"] and "review" in row["reason"].lower()
