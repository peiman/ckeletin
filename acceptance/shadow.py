"""Observe OUT-001 and OUT-004 on the generated command path with real files and pipes."""

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest

from .consumer import golang, python_cli, rust
from .consumer.project import environment
from .inventory import expected_exit, plan
from .lifecycle import initialize
from .streams import SHELLS, Case, Streams, StreamViolation, check_streams

ADAPTERS = {"go": golang, "python": python_cli, "rust": rust}


class Violation(AssertionError):
    """Only observed output mismatches are evidence against the implementation."""


def require(condition, message):
    if not condition:
        raise Violation(message)


def parse(text):
    try:
        return json.loads(text)
    except ValueError as exc:
        raise Violation("Invalid JSON in output or audit record") from exc


def events(language, lines):
    for line in lines:
        record = parse(line)
        require(isinstance(record, dict), "Expected an audit object")
        fields = record.get("fields") if language == "rust" else record
        require(isinstance(fields, dict), "Missing event fields")
        message = fields.get("message")
        if language == "go":
            if message not in {"user output", "Command executed successfully", "command failed", "Documentation delivered",
                               "Completion delivered"}:
                continue
            if fields.get("suppressed"):
                continue
        if language == "rust" and message not in {"output.success", "output.message", "output.error"}:
            continue
        stamp = record.get("time" if language == "go" else "timestamp")
        try:
            datetime.fromisoformat(stamp)
        except (ValueError, TypeError) as exc:
            raise Violation(f"Invalid audit timestamp {stamp!r}") from exc
        level = record.get("level")
        require(isinstance(level, str) and level.lower() in {"debug", "info", "error"}, "Missing log level")
        yield fields


def one(rows, command):
    require(len(rows) == 1, f"{command}: expected one shadow event, found {len(rows)}")
    row, = rows
    require(row.get("command") == command, f"{command}: incorrect command in audit event")
    return row


def joined_output(rows, command, stream="stdout"):
    # Go bounds individual records. Check offsets in bytes, including UTF-8.
    require(rows, f"{command}: missing output")
    parts = []
    offset = 0
    for row in rows:
        part = row.get("output")
        require(row.get("command") == command and row.get("stream") == stream, "Wrong output stream")
        require(isinstance(part, str) and row.get("offset", 0) == offset, "Missing or misordered fragment")
        parts.append(part)
        offset += len(part.encode())
    require(all(r.get("output_bytes", offset) == offset for r in rows), "Incomplete shadow output")
    return "".join(parts)


def check_result(language, mode, command, stdout, stderr, rows, *, error=False):
    raw = stderr if error and mode == "text" else stdout
    require(raw.strip(), "Missing user output")
    if mode == "json":
        envelope = parse(raw)
        require(isinstance(envelope, dict) and envelope.get("command") == command, "Wrong JSON command")
        require(envelope.get("status") == ("error" if error else "success"), "Wrong JSON status")
    if language == "go" and command == "config validate":
        # A readable file produces a report even when validation returns
        # warnings. The outcome is a separate event on failure.
        has_report = bool(stdout)
        if mode == "json" and error:
            detail = envelope.get("error")
            has_report = isinstance(detail, dict) and "details" in detail
        if has_report:
            report = [row for row in rows if row.get("message") == "user output"]
            require(joined_output(report, command) == stdout, "Validation report and audit bytes differ")
            rows = [row for row in rows if row.get("message") != "user output"]
        if not error:
            require(not rows, "Unexpected validation outcome")
            return
    if language == "go" and command == "catalog":
        require(joined_output(rows, command) == raw, "Catalog and audit bytes differ")
        return
    row = one(rows, command)
    if error:
        detail = row.get("error")
        if language == "python":
            require(row.get("level") == "error" and isinstance(detail, dict), "Missing error details")
            message, code = detail.get("message"), detail.get("code")
        else:
            expected = "command failed" if language == "go" else "output.error"
            require(row.get("message") == expected, "Failed command logged as success")
            message, code = detail, row.get("error_code")
        if command == "config validate":
            require(isinstance(message, str) and message.startswith("validation "), "Missing config failure")
        else:
            require(message == "expected a numeric ID", "Missing validation failure")
        if mode == "json":
            detail = envelope.get("error")
            require(isinstance(detail, dict) and "code" in detail
                    and detail.get("message") == message and detail["code"] == code,
                    "Incomplete error shadow")
            if language == "python":
                require(row["error"] == detail, "Different error details in audit event")
        else:
            require(raw.strip().removeprefix("Error: ") == message, "Different error text")
        return
    if language == "python":
        require(row.get("level") == "info" and row.get("error") is None, "Expected a success event")
    else:
        expected = "Command executed successfully" if language == "go" else "output.success"
        require(row.get("message") == expected, "Expected a success event")
    data = row.get("data")
    if mode == "json":
        if language == "rust":
            require(isinstance(data, str), "Missing structured audit payload")
            data = parse(data)
        require(data is not None and json.dumps(data, sort_keys=True) == json.dumps(envelope.get("data"), sort_keys=True),
                "Audit data differs from JSON")
    else:
        rendered = {"rust": data, "python": row.get("rendered"), "go": row.get("user_message")}[language]
        require(isinstance(rendered, str) and rendered.rstrip("\n") == raw.removeprefix("✔ ").rstrip("\n"),
                "Audit data differs from text")


def check_validation(mode, case, stdout):
    name = case.args[-1]
    require(bool(stdout), f"{name}: missing validation report")
    if mode == "text":
        marker = {"warning.yaml": "Warnings", "invalid.yaml": "Errors", "valid.yaml": "Configuration is valid"}
        require(name in stdout and marker[name] in stdout, f"{name}: missing validation result")
        return
    envelope = parse(stdout)
    require(isinstance(envelope, dict), "Invalid validation envelope")
    report = envelope.get("data")
    if case.failure:
        require(report is None and isinstance(envelope.get("error"), dict), "Invalid validation error")
        report = envelope["error"].get("details")
    require(isinstance(report, dict) and report.get("config_file") == name
            and report.get("valid") is (name != "invalid.yaml")
            and isinstance(report.get("errors"), list) and bool(report["errors"]) == (name == "invalid.yaml")
            and isinstance(report.get("warnings"), list) and bool(report["warnings"]) == (name == "warning.yaml"),
            f"{name}: incomplete validation report")


def check_artifact(rows, command, kind, destination, content):
    event = one(rows, command)
    expected = "Documentation delivered" if command == "docs config" else "Completion delivered"
    require(event.get("message") == expected and event.get("format") == kind, f"Missing {kind} delivery")
    require(event.get("destination") == destination, "Wrong artifact destination")
    require(content and event.get("content_bytes") == len(content)
            and event.get("sha256") == hashlib.sha256(content).hexdigest(),
            "Artifact size or digest does not match delivered bytes")


def check_document(rows, destination, content):
    check_artifact(rows, "docs config", "markdown", destination, content)


def check_ping_status(rows, stderr):
    status = [r for r in rows if r.get("stream") == "stderr"]
    require(stderr == "preparing output\n" and joined_output(status, "ping", "stderr") == stderr,
            "Go ping status and audit bytes differ")
    return [r for r in rows if r.get("stream") != "stderr"]


def check_parser(flag, result, *, touched, expected=None):
    """Check parser semantics before comparing raw bytes across destinations."""
    require(not touched, f"{flag}: parser touched the audit destination")
    if flag == "--invalid-flag":
        require(0 < result.returncode < 126 and result.returncode != 101
                and flag.encode() in result.stdout + result.stderr,
                "Expected a normal usage error identifying the invalid flag")
    else:
        require(result.returncode == 0 and result.stdout.strip(),
                f"{flag}: expected successful output")
    actual = (result.returncode, result.stdout, result.stderr)
    if expected is not None:
        require(actual == expected, f"{flag}: audit destination changed parser output or status")
    return actual


def check_go_artifacts(project, invoke, read_rows, observed, streams):
    scripts = golang.reference_scripts(project)
    # Reproducible artifacts can be identified by metadata instead of a copy.
    for mode in ("text", "json"):
        name = f"config-{mode}.md"
        args = ["docs", "config"]
        saved = invoke(mode, [*args, "--output-file", name])
        require(saved.returncode == 0 and (project / name).is_file(), "No documentation file")
        content = (project / name).read_bytes()
        streams.artifact(mode, Case("docs config", ("--output-file",)), saved, content)
        if mode == "json":
            require(parse(saved.stdout) == {"status": "success", "command": "docs config", "error": None,
                                            "data": {"format": "markdown", "output_file": name}},
                    "Document receipt differs from delivery")
        check_document(read_rows(), name, content)
        inline = invoke(mode, args)
        require(inline.returncode == 0, "Documentation rendering failed")
        streams.artifact(mode, Case("docs config"), inline, content)
        display = inline.stdout
        if mode == "json":
            envelope = parse(display)
            require(isinstance(envelope, dict) and isinstance(envelope.get("data"), dict),
                    "Missing documentation envelope")
            display = envelope["data"].get("content")
        require(isinstance(display, str) and display.encode() == content, "Generated documentation differs")
        check_document(read_rows(), "stdout", content)
        broken = invoke(mode, args, "stdout")
        require(broken.returncode != 0 and not any(
            r.get("message") == "Documentation delivered" for r in read_rows()),
            "Documentation delivery claimed on a closed pipe")
        observed.add((mode, "docs config"))
        print("OUT-004 go", mode, "docs config matched and closed", flush=True)
        for shell in SHELLS:
            args = ["completion", shell]
            script = invoke(mode, args, text=False)
            require(script.returncode == 0, f"Failed to generate {shell} completion")
            streams.artifact(mode, Case("completion", (shell,)), script, scripts[shell])
            check_artifact(read_rows(), "completion", shell, "stdout", script.stdout)
            broken = invoke(mode, args, "stdout")
            require(broken.returncode != 0 and not read_rows(), "Completion claimed on a closed pipe")
            print("OUT-004 go", mode, "completion", shell, "matched and closed", flush=True)
        observed.add((mode, "completion"))


def startup_failure(command, result):
    envelope = parse(result.stdout)
    require(0 < result.returncode < 126 and result.returncode != 101 and not result.stderr,
            f"{command}: audit startup did not fail normally")
    require(isinstance(envelope, dict) and envelope.get("status") == "error"
            and envelope.get("command") == command and "data" in envelope and envelope["data"] is None
            and isinstance(envelope.get("error"), dict) and envelope["error"].get("message"),
            f"{command}: missing audit startup error envelope")
    return envelope["error"]


def confirm_coverage(language, cases, observed, blocked_errors):
    expected = {case.command for case in cases}
    if ("customer list" not in expected or set(blocked_errors) != expected
            or observed != {(mode, path) for mode in ("json", "text") for path in expected}):
        raise AssertionError("Incomplete shadow checks")
    # A normal application failure must not mask a missing startup check.
    for command, detail in blocked_errors.items():
        require(detail == blocked_errors["customer list"], f"{command}: expected the same audit startup failure")
    print("OUT-004", language, len(expected), "paths matched in both modes, closed and blocked", flush=True)
    return "verified"


def audit_destination(work, project, language):
    """Keep the delivery probe independent of the CLI's default storage policy."""
    env = environment(project)
    if language == "go":
        audit = work / "go-audit"
        env["DEMO_APP_LOG_FILE_PATH"] = str(audit / "demo.log")
    elif language == "python":
        audit = work / "audit.log"
    else:
        audit = work / "config/demo/logs"
    return audit, env


def exercise(work, language):
    adapter = ADAPTERS[language]
    # Lifecycle smoke checks would consume a stream violation as a setup error.
    project, upstream = initialize(work, "py" if language == "python" else language, adapter, "next")
    adapter.customize(project)
    (project / "customers.txt").write_text("123\n")
    program = adapter.build(project)
    streams = Streams(language)
    audit, env = audit_destination(work, project, language)

    def audit_files():
        return sorted(audit.glob("app.log.*")) if language == "rust" else [
            audit / "demo.log" if language == "go" else audit]

    def read_rows():
        paths = audit_files()
        lines = [line for path in paths if path.is_file()
                 for line in path.read_text(encoding="utf-8").splitlines()]
        return list(events(language, lines))

    def invoke(mode, args, closed=None, *, text=True, fresh=True):
        # Only the parser checks intentionally reuse an audit destination.
        if fresh and audit.exists():
            audit.rename(Path(tempfile.mkdtemp(dir=work)) / "previous")
        if closed and (language == "go" or (language == "rust" and closed == "stdout")):
            audit.mkdir(parents=True)
        cmd = [*program, "--output", mode, *args]
        if not closed:
            return subprocess.run(cmd, cwd=project, env=env, text=text,
                                  capture_output=True, timeout=300)
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as broken:
            return subprocess.run(cmd, cwd=project, env=env, text=True, timeout=300,
                                  stdout=broken if closed == "stdout" else subprocess.PIPE,
                                  stderr=broken if closed == "stderr" else subprocess.PIPE)

    catalog = invoke("json", ["catalog"])
    if catalog.returncode != 0:
        raise AssertionError("Could not discover the generated commands")
    try:
        data = check_streams(language, "json", Case("catalog"), catalog.stdout, catalog.stderr)["data"]
        cases = plan(language, data, upstream, project)
    except (ValueError, KeyError, TypeError) as exc:
        raise AssertionError("Invalid catalog response during command discovery") from exc
    observed = set()
    for mode in ("json", "text"):
        for case in cases:
            command, failure = case.command, case.failure
            args = [*command.split(), *case.args]
            if command in {"completion", "docs config"}:
                continue  # Compare generated artifacts below.
            run = invoke(mode, args)
            if run.returncode != expected_exit(case):
                raise AssertionError(f"Unexpected exit for {args}: {run.returncode}")
            stderr = run.stderr
            notice = None
            if language == "rust" and mode == "text" and stderr.startswith("note: writing audit logs under "):
                notice, _, stderr = stderr.partition("\n")
            streams.observe(mode, case, run.stdout, stderr)

            rows = read_rows()
            if language == "rust" and mode == "text":
                require(notice, "Missing first-run notice")
                status = one([r for r in rows if r.get("message") == "output.message"], command)
                require(status.get("text") == notice, "First-run notice was not shadowed")
                rows.remove(status)
            if language == "go" and command == "ping" and mode == "text":
                rows = check_ping_status(rows, stderr)
            if command == "config validate" and case.args[-1] != "missing.yaml":
                check_validation(mode, case, run.stdout)
            check_result(language, mode, command, run.stdout, stderr, rows, error=failure)

            closed = "stderr" if failure and mode == "text" and not run.stdout else "stdout"
            rejected = invoke(mode, args, closed)
            require(rejected.returncode != 0, "Closed pipe reported success")
            if language == "rust" and closed == "stderr":
                require(rejected.returncode == 42, "Closed first-run notice changed the command exit")
            # A diagnostic actually delivered on the other stream is legitimate.
            rejected_rows = read_rows()
            if language == "go" and command == "ping" and mode == "text":
                rejected_rows = check_ping_status(rejected_rows, rejected.stderr)
            for row in rejected_rows:
                require(not failure and mode == "text" and isinstance(row.get("error"), str) and row["error"]
                        and row["error"] in (rejected.stderr or ""),
                        f"{mode} {command}: audit claimed delivery to a closed pipe")

            observed.add((mode, command))
            label = f"{command} {case.args[-1]}" if command == "config validate" else command
            print("OUT-004", language, mode, label, run.returncode, "matched and closed", flush=True)

    if language == "go":
        check_go_artifacts(project, invoke, read_rows, observed, streams)
    streams.finish(cases)

    # FB-021. First observe each parser exit with no log. Then ensure it
    # leaves a real command's existing log intact, including rotated files.
    flags = ["--help", "--invalid-flag"]
    if language != "python":
        flags.append("--version")
    baseline = {}
    for mode in ("text", "json"):
        for flag in flags:
            result = invoke(mode, [flag], text=False)
            baseline[mode, flag] = check_parser(flag, result, touched=audit.exists())

    def snapshot():
        return {p.name: p.read_bytes() for p in audit_files() if p.is_file()}

    control = invoke("json", ["customer", "list"])
    require(control.returncode == 0, "Failed to seed the audit destination")
    check_result(language, "json", "customer list", control.stdout, control.stderr, read_rows())
    before = snapshot()
    for (mode, flag), initial in baseline.items():
        existing = invoke(mode, [flag], text=False, fresh=False)
        check_parser(flag, existing, touched=snapshot() != before, expected=initial)

    # A file in place of a directory works even for a privileged test runner.
    if audit.exists():
        audit.rename(work / "last-audit")
    if language == "python":
        audit.mkdir()
    else:
        audit.touch()
    for (mode, flag), initial in baseline.items():
        blocked = invoke(mode, [flag], text=False, fresh=False)
        check_parser(flag, blocked, touched=False, expected=initial)
        print("FB-021", language, mode, flag, "fresh, existing and blocked logs passed", flush=True)

    blocked_errors = {}
    for case in cases:
        command = case.command
        if command in blocked_errors:
            continue
        result = invoke("json", [*command.split(), *case.args], fresh=False)
        blocked_errors[command] = startup_failure(command, result)
    return confirm_coverage(language, cases, observed, blocked_errors)


@pytest.mark.parametrize("language", ADAPTERS)
def test_shadow_logging(tmp_path, language):
    exercise(tmp_path, language)


def main(language):
    with tempfile.TemporaryDirectory() as tmp:
        try:
            if exercise(Path(tmp), language) != "verified":
                raise AssertionError("Missing catalog verification")
        except (Violation, StreamViolation) as exc:
            rule = "OUT-001" if isinstance(exc, StreamViolation) else "OUT-004"
            if "GITHUB_OUTPUT" in os.environ:
                with open(os.environ["GITHUB_OUTPUT"], "a") as out:
                    print(f"violation={rule}", file=out)
            print(f"{rule} violation: {exc}", file=sys.stderr)
            return 1
        except (AssertionError, KeyError, TypeError, OSError, subprocess.SubprocessError, ValueError) as exc:
            print(f"Output checks inconclusive: {exc}", file=sys.stderr)
            return 1
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print("out001=verified", file=out)
            print("out004=verified", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
