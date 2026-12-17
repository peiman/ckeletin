"""Audit observations must fail on incorrect or missing delivery evidence."""

import json

import pytest

from acceptance.shadow import Violation, check_parser, check_result, events, joined_output


@pytest.mark.parametrize("change", [{"timestamp": "yesterday"}, {"level": None}, {"level": ""}])
def test_rejects_bad_metadata(change):
    row = {"timestamp": "2026-03-01T10:00:00+00:00", "level": "info", "command": "catalog"}
    assert list(events("python", [json.dumps(row)])) == [row]
    with pytest.raises(Violation):
        list(events("python", [json.dumps({**row, **change})]))


def test_rejects_missing_and_incorrect_success_payloads():
    data = {"customers": [1]}
    row = {"command": "customer list", "level": "info", "data": data}
    text = json.dumps({"command": "customer list", "status": "success", "data": data})
    args = ("python", "json", "customer list", text, "")
    check_result(*args, [row])
    for rows in ([], [row, row], [dict(row, command="customer add")],
                 [dict(row, data={})], [dict(row, data={"customers": [True]})]):
        with pytest.raises(Violation):
            check_result(*args, rows)


def test_failed_command_cannot_use_success_or_lose_the_error_code():
    error = {"code": "invalid", "message": "expected a numeric ID", "details": None}
    row = {"command": "customer validate", "level": "error", "error": error}
    text = json.dumps({"command": row["command"], "status": "error", "error": error})
    args = ("python", "json", row["command"], text, "")
    check_result(*args, [row], error=True)
    for wrong in (dict(row, level="info"), dict(row, error=error["message"]),
                  dict(row, error=dict(error, code=None)), dict(row, error=dict(error, details={}))):
        with pytest.raises(Violation):
            check_result(*args, [wrong], error=True)


def test_chunk_offsets_are_bytes_and_must_cover_the_whole_write():
    start = {"command": "catalog", "output": "☃", "offset": 0, "output_bytes": 4, "stream": "stdout"}
    end = dict(start, output="!", offset=3)
    assert joined_output([start, end], "catalog") == "☃!"
    for rows in ([start], [end, start], [start, dict(end, offset=1)], [start, end, end]):
        with pytest.raises(Violation):
            joined_output(rows, "catalog")


def test_suppressed_text_cannot_supply_a_missing_result():
    row = {"message": "user output", "command": "catalog", "stream": "stdout", "suppressed": True}
    assert list(events("go", [json.dumps(row)])) == []


def test_document_delivery_requires_matching_bytes_and_destination():
    import hashlib
    from acceptance.shadow import check_document

    content = "Documentation ✓".encode()
    row = {"command": "docs config", "message": "Documentation delivered", "format": "markdown",
           "destination": "stdout", "content_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
    check_document([row], "stdout", content)
    for change in ({"destination": "file"}, {"content_bytes": 0}, {"sha256": "0"*64}):
        with pytest.raises(Violation):
            check_document([{**row, **change}], "stdout", content)


def parser_result(code=0, stdout=b"Usage: demo --help", stderr=b""):
    from subprocess import CompletedProcess
    return CompletedProcess([], code, stdout, stderr)


def test_parser_rejects_file_creation_even_without_a_record():
    with pytest.raises(Violation):
        check_parser("--help", parser_result(), touched=True)


@pytest.mark.parametrize("bad", [
    parser_result(1), parser_result(-9), parser_result(stdout=b""),
    parser_result(stderr=b"cannot open audit log"), parser_result(stdout=b"changed"),
])
def test_parser_help_survives_unavailable_audit_unchanged(bad):
    expected = check_parser("--help", parser_result(), touched=False)
    with pytest.raises(Violation):
        check_parser("--help", bad, touched=False, expected=expected)


def test_parser_checks_exit_and_payload_before_comparing_results():
    invalid = parser_result(2, b"", b"unknown flag: --invalid-flag")
    expected = check_parser("--invalid-flag", invalid, touched=False)
    for result in (parser_result(), parser_result(2, b"", b""), parser_result(101), parser_result(-9)):
        with pytest.raises(Violation):
            check_parser("--invalid-flag", result, touched=False)
    with pytest.raises(Violation):
        check_parser("--invalid-flag", invalid, touched=True, expected=expected)
    for flag in ("--help", "--version"):
        baseline = check_parser(flag, parser_result(), touched=False)
        check_parser(flag, parser_result(), touched=False, expected=baseline)
        with pytest.raises(Violation):
            check_parser(flag, invalid, touched=False)


def test_generated_scripts_need_a_matching_delivery_event():
    import hashlib
    from acceptance.shadow import check_artifact

    content = b"# bash completion for demo\n"
    row = {"command": "completion", "message": "Completion delivered", "format": "bash",
           "destination": "stdout", "content_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
    check_artifact([row], "completion", "bash", "stdout", content)
    for wrong in ([], [row, row], [dict(row, format="zsh")], [dict(row, message="Documentation delivered")],
                  [dict(row, destination="file")], [dict(row, sha256="0" * 64)]):
        with pytest.raises(Violation):
            check_artifact(wrong, "completion", "bash", "stdout", content)


def test_go_ping_requires_the_status_even_if_stdout_is_closed():
    from acceptance.shadow import check_ping_status

    status = {"command": "ping", "stream": "stderr", "output": "preparing output\n"}
    result = {"command": "ping", "message": "Command executed successfully"}
    assert check_ping_status([status, result], status["output"]) == [result]
    assert check_ping_status([status], status["output"]) == []
    for rows in ([], [dict(status, stream="stdout")], [dict(status, output="short")]):
        with pytest.raises(Violation):
            check_ping_status(rows, status["output"])


def test_validation_needs_the_entire_report_and_the_delivered_error():
    from acceptance.shadow import check_validation
    from acceptance.streams import Case

    case = Case("config validate", ("--file", "warning.yaml"), True)
    details = {"config_file": "warning.yaml", "valid": True, "warnings": ["unknown key"], "errors": []}
    error = {"code": None, "message": "validation completed with warnings", "details": details}
    body = {"command": case.command, "status": "error", "data": None, "error": error}
    stdout = json.dumps(body)
    check_validation("json", case, stdout)
    for malformed in (dict(body, data=details), dict(body, error={"message": "failed"}),
                      dict(body, error=dict(error, details=dict(details, warnings=[])))):
        with pytest.raises(Violation):
            check_validation("json", case, json.dumps(malformed))
    output = {"message": "user output", "command": case.command, "stream": "stdout", "output": stdout}
    failure = {"message": "command failed", "command": case.command, "error": error["message"], "error_code": None}
    args = ("go", "json", case.command, stdout, "")
    check_result(*args, [output, failure], error=True)
    for rows in ([output], [failure], [dict(output, output=stdout[:-1]), failure],
                 [output, dict(failure, error="output: result already rendered")]):
        with pytest.raises(Violation):
            check_result(*args, rows, error=True)


def test_shadow_coverage_requires_both_modes_and_the_same_startup_failure():
    from acceptance.shadow import confirm_coverage
    from acceptance.streams import Case

    cases = [Case("customer list"), Case("completion", ("bash",))]
    observed = {(mode, case.command) for case in cases for mode in ("text", "json")}
    failed = {case.command: {"message": "log unavailable"} for case in cases}
    confirm_coverage("go", cases, observed, failed)
    with pytest.raises(AssertionError, match="Incomplete"):
        confirm_coverage("go", cases, observed - {("text", "completion")}, failed)
    with pytest.raises(AssertionError, match="Incomplete"):
        confirm_coverage("go", cases, observed, {"customer list": failed["customer list"]})
    with pytest.raises(Violation, match="same audit"):
        confirm_coverage("go", cases, observed, dict(failed, completion={"message": "unsupported shell"}))


@pytest.mark.parametrize("code", [-9, 0, 101, 127])
def test_a_crash_or_success_cannot_prove_blocked_startup(code):
    from acceptance.shadow import startup_failure

    body = {"status": "error", "command": "check", "data": None, "error": {"message": "blocked"}}
    with pytest.raises(Violation):
        startup_failure("check", parser_result(code, json.dumps(body), ""))


def test_nested_test_commands_cannot_substitute_for_the_python_check_result():
    body = {"command": "check", "status": "success", "data": {"ok": True}, "error": None}
    row = {"command": "check", "level": "info", "data": body["data"], "error": None}
    args = ("python", "json", "check", json.dumps(body), "")
    check_result(*args, [row])
    with pytest.raises(Violation):
        check_result(*args, [dict(row, command="hello"), row])


@pytest.mark.parametrize("scope,exit_code,marker", [("verified", 0, "out001=verified\nout004=verified"), (None, 1, "")])
def test_shadow_marker_needs_completed_coverage(tmp_path, monkeypatch, scope, exit_code, marker):
    from acceptance import shadow

    path = tmp_path / "outputs"
    path.touch()
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(shadow, "exercise", lambda work, language: scope)
    assert shadow.main("go") == exit_code
    assert path.read_text().strip() == marker
