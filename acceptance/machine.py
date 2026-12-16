"""OUT-002 and OUT-003 on the full catalog of each disposable application."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest

from .consumer import golang, python_cli, rust
from .consumer.project import environment, replace
from .envelope import Envelopes, EnvelopeViolation
from .lifecycle import initialize
from .streams import Case, record_cases

ADAPTERS = {"go": golang, "python": python_cli, "rust": rust}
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


def check_json(result, command, code=0, *, envelopes=None):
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
    (envelopes if envelopes is not None else Envelopes()).observe(body, command, code)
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


def _paths(node, prefix=""):
    if not isinstance(node, dict) or not isinstance(node.get("commands"), list):
        raise AssertionError("Invalid catalog node")
    for child in node["commands"]:
        name = child.get("name") if isinstance(child, dict) else None
        if not isinstance(name, str) or not name or len(name.split()) != 1 or name.strip() != name:
            raise AssertionError("Invalid catalog command name")
        path = f"{prefix} {name}".strip()
        yield path, not child.get("commands")
        yield from _paths(child, path)


def plan(language, catalog, upstream):
    """Each executable path needs an explicit safe invocation or a declared exemption."""
    paths = list(_paths(catalog))
    if len({name for name, _ in paths}) != len(paths):
        raise AssertionError("Duplicate command path")
    leaves = {name for name, leaf in paths if leaf}
    cases = list(record_cases(catalog)) + [Case("catalog")]
    exempt = set()
    if language == "go":
        cases += [Case("ping"), Case("docs config"), Case("config validate", ("--file", "missing.yaml"), True)]
        exempt.add("completion")
    elif language == "rust":
        cases += [Case("ping"), Case("version")]
    else:
        # The Python release command only checks the local subject. The
        # updater reads a disposable local repository and must stay dry.
        cases += [Case(name) for name in ("hello", "version", "check", "conform", "release")]
        cases.append(Case("update", ("--upstream", str(upstream), "--ref", "main", "--dry-run")))
    expected = {case.command for case in cases} | exempt
    if leaves != expected:
        raise AssertionError(f"Unmatched catalog paths: {sorted(leaves ^ expected)}")
    return cases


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
    cases = plan(language, catalog, upstream)
    for case in cases:
        args = ["--output", "json", *case.command.split(), *case.args]
        code = 42 if case.failure else 0
        if case.command == "config validate":
            code = 1
        check_json(invoke(args), case.command, code, envelopes=envelopes)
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
    return envelopes.finish(language, paths)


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
        except EnvelopeViolation as exc:
            _record("out003=failed")
            print(f"OUT-003 violation: {exc}", file=sys.stderr)
            return 1
        except Violation as exc:
            _record("violation=true")
            print(f"OUT-002 violation: {exc}", file=sys.stderr)
            return 1
        except (AssertionError, KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            print(f"OUT-002/OUT-003 inconclusive: {exc}", file=sys.stderr)
            return 1
    _record(f"out003={scope}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
