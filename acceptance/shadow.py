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
from .lifecycle import prepare
from .streams import Case, StreamViolation, check_streams, record_cases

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
            if message not in {"user output", "Command executed successfully", "command failed", "Documentation delivered"}:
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


def joined_output(rows, command):
    # Go bounds individual records. Check offsets in bytes, including UTF-8.
    require(rows, f"{command}: missing output")
    parts = []
    offset = 0
    for row in rows:
        part = row.get("output")
        require(row.get("command") == command and row.get("stream") == "stdout", "Wrong output stream")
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
        require(message == "expected a numeric ID", "Missing validation failure")
        if mode == "json":
            require(envelope.get("error") == {"message": message, "code": code}, "Incomplete error shadow")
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


def check_document(rows, destination, content):
    event = one(rows, "docs config")
    require(event.get("message") == "Documentation delivered" and event.get("format") == "markdown",
            "Missing documentation delivery")
    require(event.get("destination") == destination, "Wrong documentation destination")
    require(content and event.get("content_bytes") == len(content)
            and event.get("sha256") == hashlib.sha256(content).hexdigest(),
            "Document size or digest does not match delivered bytes")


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


def exercise(work, language):
    adapter = ADAPTERS[language]
    project, _ = prepare(work, "py" if language == "python" else language,
                         adapter, "next", project_tests=False)
    program = adapter.build(project)
    audit = {"go": project / "logs", "python": work / "audit.log",
             "rust": work / "config/demo/logs"}[language]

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
            return subprocess.run(cmd, cwd=project, env=environment(project), text=text,
                                  capture_output=True, timeout=60)
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as broken:
            return subprocess.run(cmd, cwd=project, env=environment(project), text=True, timeout=60,
                                  stdout=broken if closed == "stdout" else subprocess.PIPE,
                                  stderr=broken if closed == "stderr" else subprocess.PIPE)

    catalog = invoke("json", ["catalog"])
    if catalog.returncode != 0:
        raise AssertionError("Could not discover the generated commands")
    try:
        records = list(record_cases(json.loads(catalog.stdout)["data"]))
    except (ValueError, KeyError, TypeError) as exc:
        raise AssertionError("Invalid catalog response during command discovery") from exc
    cases = [*records, Case("catalog")]
    blocked_commands = ["customer list"]
    if language != "go":
        cases.append(Case("version"))  # Dispatched command, unlike the version flag.
        blocked_commands.append("version")
    for mode in ("json", "text"):
        for case in cases:
            command, failure = case.command, case.failure
            args = [*command.split(), *case.args]
            run = invoke(mode, args)
            if run.returncode != (42 if failure else 0):
                raise AssertionError(f"Unexpected exit for {args}: {run.returncode}")
            rows = read_rows()
            stderr = run.stderr
            if language == "rust" and mode == "text":
                notice, _, stderr = stderr.partition("\n")
                require(notice.startswith("note: writing audit logs under "), "Missing first-run notice")
                status = one([r for r in rows if r.get("message") == "output.message"], command)
                require(status.get("text") == notice, "First-run notice was not shadowed")
                rows.remove(status)
            if case in records:
                check_streams(language, mode, case, run.stdout, stderr)
            check_result(language, mode, command, run.stdout, stderr, rows, error=failure)
            if case in records:
                print("OUT-001", language, mode, *args, "stdout, stderr and audit matched", flush=True)
            else:
                print(language, mode, command, "matched", flush=True)

            closed = "stderr" if failure and mode == "text" else "stdout"
            rejected = invoke(mode, args, closed)
            require(rejected.returncode != 0, "Closed pipe reported success")
            if language == "rust" and closed == "stderr":
                require(rejected.returncode == 42, "Closed first-run notice changed the command exit")
            # A diagnostic actually delivered on the other stream is legitimate.
            for row in read_rows():
                require(not failure and mode == "text" and isinstance(row.get("error"), str) and row["error"]
                        and row["error"] in (rejected.stderr or ""),
                        f"{mode} {command}: audit claimed delivery to a closed pipe")

    if language == "go":
        # Reproducible artifacts can be identified by metadata instead of a copy.
        for mode in ("text", "json"):
            name = f"config-{mode}.md"
            args = ["docs", "config"]
            saved = invoke(mode, [*args, "--output-file", name])
            require(saved.returncode == 0 and (project / name).is_file(), "No documentation file")
            content = (project / name).read_bytes()
            check_document(read_rows(), name, content)
            inline = invoke(mode, args)
            require(inline.returncode == 0, "Documentation rendering failed")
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
            print("go", mode, "documentation size, digest and destination matched", flush=True)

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

    for command in blocked_commands:
        result = invoke("json", command.split(), fresh=False)
        envelope = parse(result.stdout)
        require(0 < result.returncode < 126 and result.returncode != 101 and not result.stderr,
                "Audit startup did not fail normally")
        require(isinstance(envelope, dict) and envelope.get("status") == "error"
                and envelope.get("command") == command and envelope.get("data") is None
                and isinstance(envelope.get("error"), dict) and envelope["error"].get("message"),
                "Missing audit startup error envelope")
    print(language, "closed pipes and blocked audit destination checked", flush=True)


@pytest.mark.parametrize("language", ADAPTERS)
def test_shadow_logging(tmp_path, language):
    exercise(tmp_path, language)


def main(language):
    with tempfile.TemporaryDirectory() as tmp:
        try:
            exercise(Path(tmp), language)
        except (Violation, StreamViolation) as exc:
            rule = "OUT-001" if isinstance(exc, StreamViolation) else "OUT-004"
            if "GITHUB_OUTPUT" in os.environ:
                with open(os.environ["GITHUB_OUTPUT"], "a") as out:
                    print(f"violation={rule}", file=out)
            print(f"{rule} violation: {exc}", file=sys.stderr)
            return 1
        except (AssertionError, OSError, subprocess.SubprocessError, ValueError) as exc:
            print(f"Output checks inconclusive: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
