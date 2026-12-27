"""Negative controls for OUT-001 on the generated command catalog."""

import json
from types import SimpleNamespace

import pytest

from acceptance import shadow
from acceptance.streams import Case, Streams, StreamViolation, check_streams, record_cases


LIST = Case("customer list")
INVALID = Case("invoice validate", ("bad",), failure=True)
RESULT = json.dumps({"command": "customer list", "status": "success",
                     "data": {"customers": ["123"]}, "error": None})
LOG = '{"level":"debug","message":"writing result"}\n'


def test_go_shadow_probe_owns_its_destination(tmp_path, monkeypatch):
    project = tmp_path / "demo"
    monkeypatch.setenv("DEMO_APP_LOG_FILE_PATH", "caller.log")
    audit, env = shadow.audit_destination(tmp_path, project, "go")
    assert not audit.is_relative_to(project)
    assert env["DEMO_APP_LOG_FILE_PATH"] == str(audit / "demo.log")
    assert not audit.exists()  # Parser-only exits must leave it absent.


def test_only_discovered_fixture_commands_run():
    def node(name, *children):
        return {"name": name, "commands": list(children)}

    catalog = node("demo", node("release"), node("invoice", node("validate")),
                   node("customer", node("add"), node("validate"), node("list")), node("update"))
    cases = list(record_cases(catalog))
    assert cases[0] == LIST
    assert len(cases) == 7
    assert set(cases[1:]) == {Case(command, (arg,), bad)
                             for command in ("customer add", "customer validate", "invoice validate")
                             for arg, bad in [("456", False), ("bad", True)]}
    for commands in [catalog["commands"][2:], catalog["commands"] * 2]:
        with pytest.raises(AssertionError, match="Missing or ambiguous"):
            list(record_cases(node("demo", *commands)))


@pytest.mark.parametrize("case,mode,out,err", [
    (LIST, "text", "OK\n", "OK\n"),
    (LIST, "text", "progress\nOK\n", ""),
    (LIST, "text", "OK\n", LOG),
    (INVALID, "text", "private result\n", "expected a numeric ID\n"),
    (INVALID, "text", "", LOG + "expected a numeric ID\n"),
    (LIST, "json", LOG + RESULT, ""),
    (LIST, "json", RESULT + RESULT, ""),
    (LIST, "json", RESULT, RESULT),
    (LIST, "json", RESULT, LOG),
])
def test_mixed_streams_are_violations(case, mode, out, err):
    with pytest.raises(StreamViolation):
        check_streams("python", mode, case, out, err)


@pytest.mark.parametrize("out,err", [
    ("", ""), ("null", ""), ("42", ""), ("{}", ""), (RESULT[:-1], ""),
    (RESULT, "[warning] retrying\n"),
    (RESULT.replace("123", "456"), ""),
    (RESULT.replace('"data":', '"data": null, "data":'), ""),
])
def test_fixture_drift_stops_credit_without_claiming_a_routing_violation(out, err):
    with pytest.raises(AssertionError) as caught:
        check_streams("python", "json", LIST, out, err)
    assert not isinstance(caught.value, StreamViolation)


def test_fixture_accepts_expected_results_and_diagnostics():
    check_streams("python", "json", LIST, RESULT, "")
    check_streams("go", "text", LIST, "✔ OK\n", "")
    check_streams("rust", "text", INVALID, "", "Error: expected a numeric ID\n")
    check_streams("python", "text", INVALID, "", "expected a numeric ID\n")

@pytest.mark.parametrize("catalog", [None, "", 3, {}, {"commands": None}, {"commands": [{}]}])
def test_bad_catalog_stops_discovery(catalog):
    with pytest.raises(AssertionError, match="catalog"):
        list(record_cases(catalog))


@pytest.mark.parametrize("error,marker", [
    (StreamViolation("mixed"), "violation=OUT-001"),
    (shadow.Violation("missing event"), "violation=OUT-004"),
    (AssertionError("unexpected fixture"), ""),
    (OSError("build failed"), ""),
])
def test_failed_checks_report_only_observed_violations(tmp_path, monkeypatch, capsys, error, marker):
    def fail(work, language):
        raise error

    path = tmp_path / "output"
    path.touch()
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    monkeypatch.setattr(shadow, "exercise", fail)
    assert shadow.main("go") == 1
    assert path.read_text().strip() == marker
    diagnostic = capsys.readouterr().err
    assert str(error) in diagnostic and "Traceback" not in diagnostic


def test_ping_status_belongs_on_stderr():
    ping = Case("ping")
    result, status = "✔ Pong! Pong\n", "preparing output\n"
    check_streams("go", "text", ping, result, status)
    for out, err in [(status + result, ""), (result, status + result), (result + LOG, status)]:
        with pytest.raises(StreamViolation):
            check_streams("go", "text", ping, out, err)
    for err in ("", status * 2, status + "warning\n"):
        with pytest.raises(AssertionError) as caught:
            check_streams("go", "text", ping, result, err)
        assert not isinstance(caught.value, StreamViolation)


@pytest.mark.parametrize("command,data,result", [
    ("catalog", {"commands": [{"name": "customer"}, {"name": "hello"}]}, "customer, hello\n"),
    ("hello", {"message": "a greeting"}, "a greeting\n"),
    ("check", {}, "ok\n"),
])
def test_matching_shadow_cannot_hide_mixed_output(command, data, result):
    streams = Streams("python")
    case = Case(command)
    streams.observe("json", case, json.dumps({"command": command, "status": "success", "data": data}), "")
    mixed = "progress\n" + result
    row = {"command": command, "level": "info", "error": None, "rendered": mixed}
    shadow.check_result("python", "text", command, mixed, "", [row])
    for out, err in [(mixed, ""), ("", result), (result, LOG)]:
        with pytest.raises(StreamViolation):
            streams.observe("text", case, out, err)
    streams.observe("text", case, result, "")
    streams.finish([case])


def test_a_log_cannot_replace_the_json_response():
    with pytest.raises(StreamViolation):
        check_streams("rust", "json", Case("version"), LOG, "")


def test_validation_warning_is_report_data_and_failure_is_a_diagnostic():
    case = Case("config validate", ("--file", "warning.yaml"), failure=True)
    details = {"config_file": "warning.yaml", "valid": True, "warnings": ["unknown key"], "errors": []}
    envelope = {"command": case.command, "status": "error", "data": None,
                "error": {"message": "validation completed with warnings", "details": details}}
    report = ("Validating: warning.yaml\n\n⚠️  Warnings (1):\n  1. unknown key\n\n"
              "✅ Configuration is valid (with warnings)\n")
    diagnostic = "Error: validation completed with warnings\n"
    streams = Streams("go")
    streams.observe("json", case, json.dumps(envelope), "")
    for out, err in [(report + diagnostic, ""), ("", report + diagnostic)]:
        with pytest.raises(StreamViolation):
            streams.observe("text", case, out, err)
    streams.observe("text", case, report, diagnostic)


@pytest.mark.parametrize("mode", ["json", "text"])
def test_completion_is_a_native_script_even_in_json_mode(mode):
    case = Case("completion", ("fish",))
    script = b"complete -c demo\n"
    streams = Streams("go")
    for out, err in [(LOG.encode() + script, b""), (script, script)]:
        with pytest.raises(StreamViolation):
            streams.artifact(mode, case, SimpleNamespace(stdout=out, stderr=err), script)
    streams.artifact(mode, case, SimpleNamespace(stdout=script, stderr=b""), script)


def test_saved_markdown_is_the_inline_reference():
    streams = Streams("go")
    for args, out in [((), "progress\n# Demo\n"), (("--output-file",), "# Demo\n")]:
        with pytest.raises(StreamViolation):
            streams.artifact("text", Case("docs config", args), SimpleNamespace(stdout=out, stderr=""), b"# Demo\n")


def test_credit_requires_each_input_mode_and_artifact_once():
    streams = Streams("go")
    cases = [LIST, INVALID, Case("docs config"), Case("completion", ("bash",))]
    for case in cases + [Case("docs config", ("--output-file",)),
                         Case("completion", ("fish",)), Case("completion", ("zsh",))]:
        for mode in ("text", "json"):
            streams.record(mode, case)
    last = Case("completion", ("powershell",))
    streams.record("text", last)
    with pytest.raises(AssertionError, match="Incomplete"):
        streams.finish(cases)
    with pytest.raises(AssertionError, match="Duplicate"):
        streams.record("text", last)
    streams.record("json", last)
    streams.finish(cases)


def test_python_demo_validation_error_has_null_details():
    error = {"code": "invalid", "message": "expected a numeric ID", "details": None}
    body = {"command": INVALID.command, "status": "error", "data": None, "error": error}
    assert check_streams("python", "json", INVALID, json.dumps(body), "") == body
    for wrong in (dict(error, details={"unrelated": True}), {k: v for k, v in error.items() if k != "details"}):
        with pytest.raises(AssertionError, match="unexpected demo JSON result"):
            check_streams("python", "json", INVALID, json.dumps(dict(body, error=wrong)), "")
