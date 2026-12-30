"""OUT-002 and OUT-003 across the demo catalog, plus recovery and catalog checks."""

import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest

from .catalog_fidelity import rust_reference
from .go_catalog import go_reference
from .python_catalog import python_reference
from .consumer import golang, python_cli, rust
from .consumer.project import environment, replace
from .envelope import Envelopes, EnvelopeViolation
from .inventory import CatalogViolation, expected_exit, invoice_call, plan, require_added_command, require_label
from .lifecycle import initialize

ADAPTERS = {"go": golang, "python": python_cli, "rust": rust}
REFERENCES = {"go": go_reference, "python": python_reference, "rust": rust_reference}
ENV_KEYS = {"go": "DEMO_APP_OUTPUT_FORMAT", "python": "CKELETIN_APP_OUTPUT_FORMAT", "rust": "DEMO_JSON"}


class Violation(AssertionError):
    """Observed machine-mode, status or exit-code mismatch."""


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise Violation("Duplicate field in JSON result")
    return result


def _invalid_constant(value):
    raise Violation(f"Non-JSON constant {value}")


def check_json(result, command, code=0, *, envelopes=None, scenario=None):
    """A declared failure must preserve its chosen code, not just exit nonzero."""
    if result.returncode < 0:
        raise AssertionError(f"{command} terminated by signal {-result.returncode}")
    try:
        body = json.loads(result.stdout, object_pairs_hook=_object, parse_constant=_invalid_constant)
    except ValueError as exc:
        raise Violation(f"{command}: expected one JSON result, got {result.stdout[:120]!r}") from exc
    if not isinstance(body, dict) or body.get("status") not in ("success", "error"):
        raise Violation(f"{command}: missing or invalid machine status")
    if (body["status"] == "success") != (result.returncode == 0):
        raise Violation(f"{command}: {body['status']} with exit {result.returncode}")
    if code == 42 and result.returncode != code:
        raise Violation(f"{command}: selected exit 42 became {result.returncode}")
    if (code is None and result.returncode == 0) or (code is not None and result.returncode != code):
        raise AssertionError(f"{command}: unexpected fixture exit {result.returncode}, expected {code}")
    if result.stderr:
        # Silence is SHOULD. An unexpected diagnostic needs investigation.
        raise AssertionError(f"{command}: unexpected machine-mode stderr {result.stderr[:120]!r}")
    (envelopes if envelopes is not None else Envelopes()).observe(body, command, code if scenario is None else scenario)
    return body


def check_text(result, command, code):
    if result.returncode != code:
        raise AssertionError(f"{command}: unexpected text exit {result.returncode}")
    if result.stdout.lstrip().startswith("{"):
        raise Violation(f"{command}: received JSON after requesting text")
    if code == 0:
        if result.stdout.strip() not in ("OK", "✔ OK"):
            raise AssertionError(f"{command}: unexpected demo text")
    elif result.stdout or "expected a numeric ID" not in result.stderr:
        raise AssertionError(f"{command}: unexpected validation diagnostic")


def preference(language, mode):
    if language == "rust":
        return str(mode == "json").lower()
    return mode


def settings(language, mode):
    if language == "rust":
        return f"json = {preference(language, mode)}\n"
    if language == "go":
        return f'[app]\noutput_format = "{mode}"\n'
    return f'[options]\n"app.output_format" = "{mode}"\n'


def precedence(work, language, invoke, default, envelopes=None):
    other = "text" if default == "json" else "json"
    path = work / "options.toml"
    path.write_text(settings(language, other))
    for command, args, code in [("customer list", [], 0), ("invoice validate", ["bad"], 42)]:
        for label, file, env, flag, expected in [
            ("default", False, None, None, default),
            ("flag", False, None, other, other),
            ("file", True, None, None, other),
            ("environment", False, other, None, other),
            ("flag-over-file", True, None, default, default),
            ("flag-over-environment", False, other, default, default),
            ("flag-over-both", True, other, default, default),
        ]:
            options = ["--config", str(path)] if file else []
            if flag:
                options += ["--output", flag]
            result = invoke([*options, *command.split(), *args], env)
            if expected == "json":
                check_json(result, command, code, envelopes=envelopes)
            else:
                check_text(result, command, code)
            print("OUT-002", language, label, expected, command, code, flush=True)


def customer_recovery(records, invoke):
    """AGENT-005 sample. The caller has checked the catalog against the safe plan."""
    def check_records(expected):
        if records.read_text() != "".join(item + "\n" for item in expected):
            raise AssertionError(f"AGENT-005: unexpected saved records, expected {expected}")

    def listing(expected):
        result = invoke(["--output", "json", "customer", "list"])
        data = check_json(result, "customer list")["data"]
        if not isinstance(data, dict) or data.get("customers") != expected:
            raise AssertionError("AGENT-005: customer list contradicted the expected records")
        check_records(expected)

    initial = ["123"]
    root = invoke(["--help"])
    if root.returncode or not all(word in root.stdout for word in ("catalog", "customer", "--output", "json")):
        raise AssertionError("AGENT-005: root help did not expose the demo commands and JSON option")
    check_records(initial)
    listing(initial)

    add = ["--output", "json", "customer", "add"]
    missing = invoke(add)
    # Usage diagnostics may precede dispatch. Both parser conventions are valid.
    if missing.returncode not in (1, 2):
        raise AssertionError("AGENT-005: missing ID did not produce the demo usage exit")
    if missing.stdout:
        try:
            check_json(missing, "customer add", missing.returncode)
        except (Violation, EnvelopeViolation) as exc:
            # Parser output is outside the dispatched OUT-002/003 contract.
            raise AssertionError("AGENT-005: unrecognized usage response") from exc
    elif not re.search(r"\bid\b", missing.stderr, re.IGNORECASE):
        raise AssertionError("AGENT-005: missing ID diagnostic did not identify the argument")
    check_records(initial)
    help_result = invoke(["customer", "add", "--help"])
    if help_result.returncode or not re.search(r"\bid\b", help_result.stdout, re.IGNORECASE):
        raise AssertionError("AGENT-005: command help omitted the ID")
    check_records(initial)

    check_json(invoke([*add, "bad"]), "customer add", 42)
    check_records(initial)
    data = check_json(invoke([*add, "456"]), "customer add")["data"]
    if not isinstance(data, dict) or data.get("valid") is not True:
        raise AssertionError("AGENT-005: customer add did not confirm the valid ID")
    expected = ["123", "456"]
    check_records(expected)
    listing(expected)


def validate_from_catalog(catalog, records, invoke):
    """The operation and expected effects come from the fixture, never from help."""
    args = invoice_call(catalog, {"id": "456"})
    before = records.read_bytes()
    result = check_json(invoke(args), "invoice validate")["data"]
    if not isinstance(result, dict) or result.get("valid") is not True:
        raise AssertionError("AGENT-006: the described invoice call did not validate the known ID")
    if records.read_bytes() != before:
        raise AssertionError("AGENT-006: invoice validation changed customer records")
    if invoke(args[:-1]).returncode not in (1, 2):
        raise AssertionError("AGENT-006: expected a usage error without the required ID")
    check_json(invoke([*args[:-1], "bad"]), "invoice validate", 42)
    if records.read_bytes() != before:
        raise AssertionError("AGENT-006: rejected validation changed customer records")


def check_added_command(records, invoke):
    """Only call the read-only command we added, never arbitrary discovered paths."""
    before = records.read_bytes()
    result = check_json(invoke(["--output", "json", "invoice", "inspect", "123"]), "invoice inspect")
    if not isinstance(result["data"], dict) or result["data"].get("valid") is not True:
        raise AssertionError("invoice inspect did not validate the fixture ID")
    catalog = check_json(invoke(["--output", "json", "catalog"]), "catalog")
    if records.read_bytes() != before:
        raise AssertionError("catalog discovery changed customer records")
    require_added_command(catalog["data"])
    return catalog["data"]


def check_local_flags(catalog, records, invoke):
    """Prove the fixture accepts an optional value flag before judging its metadata."""
    before = records.read_bytes()
    for parent in ("customer", "invoice"):
        command = f"{parent} validate"
        args = ["--output", "json", parent, "validate", "123"]
        for extra in ([], ["--label", "trial"]):
            data = check_json(invoke(args + extra), command)["data"]
            if not isinstance(data, dict) or data.get("valid") is not True:
                raise AssertionError(f"{command}: validation did not succeed")
        if invoke(args + ["--label"]).returncode not in (1, 2):
            raise AssertionError(f"{command}: expected usage error for --label without a value")
        if records.read_bytes() != before:
            raise AssertionError(f"{command}: flag probe changed customer records")
        require_label(catalog, parent)


def exercise(work, language):
    adapter = ADAPTERS[language]
    # Do not let the lifecycle smoke tests consume a real routing or exit
    # failure as an inconclusive setup error before this observation runs.
    project, upstream = initialize(work, "py" if language == "python" else language, adapter, "next")
    adapter.customize(project)
    (project / "customers.txt").write_text("123\n")
    program = adapter.build(project)

    def invoke(args, mode=None):
        # The Python check command runs scaffold tests with their own log paths.
        env = environment(project, redirect_log=False)
        if mode:
            env[ENV_KEYS[language]] = preference(language, mode)
        return subprocess.run([*program, *args], cwd=project, env=env, text=True,
                              capture_output=True, timeout=300)

    envelopes = Envelopes()
    catalog = check_json(invoke(["--output", "json", "catalog"]), "catalog", envelopes=envelopes)["data"]
    cases = [case for case in plan(language, catalog, upstream, project) if case.command != "completion"]
    records = project / "customers.txt"
    validate_from_catalog(catalog, records, invoke)
    print("AGENT-006", language, "invoice ID bound from catalog, omission and invalid ID rejected", flush=True)
    customer_recovery(records, invoke)
    print("AGENT-005", language, "usage recovery, validation and one persisted customer confirmed", flush=True)
    records.write_text("123\n")  # Restore the seed for the independent inventory checks.
    for case in cases:
        args = ["--output", "json", *case.command.split(), *case.args]
        code = expected_exit(case)
        scenario = case.args if case.command == "config validate" else None
        check_json(invoke(args), case.command, code, envelopes=envelopes, scenario=scenario)
        print("OUT-002", language, "command", case.command, code, flush=True)

    if language == "go":
        report = json.loads((upstream / "conformance-report.json").read_text())
        evidence = report["requirements"]["CKSPEC-OUT-002"]["evidence"]
        if "`completion` is exempt" not in evidence:
            raise AssertionError("Missing completion exemption")
        script = invoke(["--output", "json", "completion", "bash"])
        if script.returncode or not script.stdout.startswith("# bash completion for demo"):
            raise AssertionError("Expected the native Bash completion artifact")
        print("OUT-002 go completion declared shell artifact", flush=True)

    bad = work / "broken.toml"
    bad.write_text("[broken\n")
    for env, flag in [("json", None), ("text", "json"), ("json", "text")]:
        args = ["--config", str(bad)]
        if flag:
            args += ["--output", flag]
        result = invoke([*args, "customer", "list"], env)
        if flag == "text":
            if result.returncode <= 0:
                raise AssertionError("Configuration error did not exit normally with a failure")
            if result.stdout or not result.stderr.strip():
                raise Violation("Expected a text configuration error")
        else:
            check_json(result, "customer list", None, envelopes=envelopes)
        print("OUT-002", language, "broken config", env, flag, result.returncode, flush=True)

    precedence(work, language, invoke, "json", envelopes)
    # Prove both directions. An ignored JSON option could otherwise pass
    # because the demo already defaults to JSON. Go and Rust embed defaults.
    defaults = project / "ckeletin-project.toml"
    if language == "go":
        defaults = project / "internal/projectdefaults/ckeletin-project.toml"
    if language == "rust":
        replace(defaults, "[defaults]\njson = true", "[defaults]\njson = false")
    else:
        replace(defaults, '"app.output_format" = "json"', '"app.output_format" = "text"')
    program = adapter.build(project)
    precedence(work, language, invoke, "text", envelopes)
    paths = {case.command for case in cases}
    print("OUT-002", language, len(paths), "JSON command paths passed", flush=True)
    scope = envelopes.finish(language, paths)

    # The original inventory cannot detect the loss of a later addition.
    # Keep this separate from its fixed, safe matrix of output scenarios.
    adapter.extend_catalog(project)
    program = adapter.build(project)
    catalog = check_added_command(records, invoke)
    check_local_flags(catalog, records, invoke)
    print("AGENT-006", language, "invoice inspect listed once and both validate --label flags checked", flush=True)
    _record("agent005=partial")
    REFERENCES[language](upstream, check_json)
    _record("agent006=verified")
    return scope


@pytest.mark.parametrize("language", ADAPTERS)
def test_machine_mode(tmp_path, language):
    exercise(tmp_path, language)


def _record(marker):
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print(marker, file=out)


def main(language):
    with tempfile.TemporaryDirectory() as tmp:
        try:
            scope = exercise(Path(tmp), language)
        except CatalogViolation as exc:
            _record("agent006=failed")
            print(f"AGENT-006 violation: {exc}", file=sys.stderr)
            return 1
        except EnvelopeViolation as exc:
            _record("out003=failed")
            print(f"OUT-003 violation: {exc}", file=sys.stderr)
            return 1
        except Violation as exc:
            _record("violation=true")
            print(f"OUT-002 violation: {exc}", file=sys.stderr)
            return 1
        except (AssertionError, KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            print(f"Generated CLI check inconclusive: {exc}", file=sys.stderr)
            return 1
    _record(f"out003={scope}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
