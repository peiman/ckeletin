"""OUT-001 checks for the disposable customer and invoice application."""

from dataclasses import dataclass
import json

from .consumer.project import catalog_paths


class StreamViolation(AssertionError):
    """The result, status or audit stream leaked into another stream."""


@dataclass(frozen=True)
class Case:
    command: str
    args: tuple[str, ...] = ()
    failure: bool = False


def record_cases(catalog):
    """Only execute commands owned by the demo. Other catalog entries can mutate a project."""
    commands = {"customer list", "customer add", "customer validate", "invoice validate"}
    try:
        paths = list(catalog_paths(catalog))
    except (KeyError, TypeError, RecursionError) as exc:
        raise AssertionError("Invalid generated command catalog") from exc
    if any(paths.count(name) != 1 for name in commands):
        raise AssertionError(f"Missing or ambiguous demo commands in catalog: {paths}")
    # Observe the seeded list before the add operations change it.
    yield Case("customer list")
    for path in paths:
        if path in commands and path != "customer list":
            yield Case(path, ("456",))
            yield Case(path, ("bad",), failure=True)


def _unique_fields(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise AssertionError("Duplicate JSON field in demo output")
    return record


def _result_or_log(text):
    if text.strip() in {"OK", "✔ OK"}:
        return True
    try:
        value = json.loads(text)
    except ValueError:
        return False
    return isinstance(value, dict) and ("level" in value or {"status", "command"} <= value.keys())


def _contains_result(text):
    """Distinguish a result with extra output from a truncated document."""
    decoder = json.JSONDecoder()
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("{"):
            try:
                value, _ = decoder.raw_decode(text.lstrip())
            except ValueError:
                pass
            else:
                if isinstance(value, dict) and {"status", "command"} <= value.keys():
                    return True
        text = text[len(line):]
    return False


def _expected_json(language, case):
    data = {"customers": ["123"]} if case.command == "customer list" else {"valid": True}
    if language == "rust":
        data = {"valid": True, "customers": [], **data}
    failure = {"message": "expected a numeric ID", "code": "invalid" if language == "python" else None}
    return {"command": case.command, "status": "error" if case.failure else "success",
            "data": None if case.failure else data, "error": failure if case.failure else None}


def check_streams(language, mode, case, stdout, stderr):
    """Compare with the fixture independently of what the CLI put in its log.

    Rust's first-run status line has already been separated and matched to
    its own audit event. The demo has no other expected status messages.
    """
    context = f"{language} {mode} {case.command} {case.args}"
    if stderr and (_result_or_log(stderr) or any(map(_result_or_log, stderr.splitlines()))):
        raise StreamViolation(f"{context}: result or log on stderr {stderr[:200]!r}")
    expected_stderr = ""
    if mode == "text":
        success = "✔ OK\n" if language == "go" else "OK\n"
        if case.failure:
            expected_stderr = ("" if language == "python" else "Error: ") + "expected a numeric ID\n"
        if stdout != ("" if case.failure else success):
            if case.failure or success in stdout or any(map(_result_or_log, stdout.splitlines())):
                raise StreamViolation(f"{context}: unexpected stdout {stdout[:200]!r}")
            raise AssertionError(f"{context}: unexpected demo text {stdout[:200]!r}")
    else:
        try:
            envelope = json.loads(stdout, object_pairs_hook=_unique_fields)
        except ValueError as exc:
            if _contains_result(stdout):
                raise StreamViolation(f"{context}: extra output around JSON result") from exc
            raise AssertionError(f"{context}: missing or malformed JSON result") from exc
        # A change in the demo's payload alone is not proof of a routing bug.
        expected = _expected_json(language, case)
        if json.dumps(envelope, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise AssertionError(f"{context}: unexpected demo JSON result {stdout[:200]!r}")

    if stderr != expected_stderr:
        # A new warning on stderr may be legitimate. Fail the fixture check
        # without declaring a violation of the MUST for stream separation.
        raise AssertionError(f"{context}: unexpected diagnostics {stderr[:200]!r}")
