"""Negative controls for OUT-001 on the generated record commands."""

import json

import pytest

from acceptance import shadow
from acceptance.streams import Case, StreamViolation, check_streams, record_cases


LIST = Case("customer list")
INVALID = Case("invoice validate", ("bad",), failure=True)
RESULT = json.dumps({"command": "customer list", "status": "success",
                     "data": {"customers": ["123"]}, "error": None})
LOG = '{"level":"debug","message":"writing result"}\n'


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
