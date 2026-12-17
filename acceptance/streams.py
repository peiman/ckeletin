"""OUT-001 checks for the generated command catalog."""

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
    if language == "python":
        failure["details"] = None
    return {"command": case.command, "status": "error" if case.failure else "success",
            "data": None if case.failure else data, "error": failure if case.failure else None}


def _catalog_text(language, data):
    if language == "python":
        return ", ".join(item["name"] for item in data["commands"]) + "\n"
    separator = " — " if language == "rust" else " - "
    lines = [data["name"] + separator + data["description"]]
    if data["global_flags"]:
        lines += ["", "Global flags:"]
        for flag in data["global_flags"]:
            value = " <value>" if flag["takes_value"] else ""
            desc = "  " + flag["description"] if flag.get("description") else ""
            lines.append("  --" + flag["long"] + value + desc)
    lines += ["", "Commands:"]
    lines += [f"  {item['name']:<12} {item['description']}" for item in data["commands"]]
    return "\n".join(lines) + ("\n\n" if language == "rust" else "\n")


def _validation_text(envelope):
    error = envelope["error"]
    if error is not None and not isinstance(error, dict):
        raise AssertionError("Invalid validation error")
    report = error.get("details") if error else envelope["data"]
    diagnostic = f"Error: {error['message']}\n" if error else ""
    if not report:
        return "", diagnostic
    lines = [f"Validating: {report['config_file']}", ""]
    for key, title in [("errors", "❌ Errors"), ("warnings", "⚠️  Warnings")]:
        entries = report[key]
        if entries:
            lines.append(f"{title} ({len(entries)}):")
            lines.extend(f"  {i}. {item}" for i, item in enumerate(entries, 1))
            lines.append("")
    if report["valid"]:
        lines.append("✅ Configuration is valid" + (" (with warnings)" if report["warnings"] else "!"))
    else:
        lines.append("❌ Configuration is invalid")
    return "\n".join(lines) + "\n", diagnostic


def _text_pair(language, case, reference):
    """Derive dynamic result text from the JSON run, never from the audit file."""
    cmd = case.command
    if cmd.startswith(("customer ", "invoice ")):
        if case.failure:
            return "", ("" if language == "python" else "Error: ") + "expected a numeric ID\n"
        return ("✔ OK\n" if language == "go" else "OK\n"), ""
    if cmd == "ping":
        return ("✔ Pong! Pong\n", "preparing output\n") if language == "go" else ("Pong! demo is alive\n", "")
    if cmd == "config validate":
        return _validation_text(reference)
    data = reference["data"]
    if cmd == "catalog":
        return _catalog_text(language, data), ""
    if cmd == "version":
        if language == "rust":
            suffix = " (tree unknown)" if data["dirty"] is None else " (dirty)" if data["dirty"] else ""
            return "{version}, commit {commit}, built {date}".format(**data) + suffix + "\n", ""
        return "{version}\ncommit: {commit}\ndate: {date}\ndirty: {dirty}\n".format(**data), ""
    if cmd == "check":
        return "ok\n", ""
    if cmd in {"hello", "conform", "release", "update"}:
        return data["message"] + "\n", ""
    raise AssertionError(f"No stream fixture for {cmd}")


def _diagnostics(context, stderr, expected, result):
    if stderr == expected:
        return
    copied = result.strip() and f"\n{result.strip()}\n" in f"\n{stderr.strip()}\n"
    if copied or _result_or_log(stderr) or any(map(_result_or_log, stderr.splitlines())):
        raise StreamViolation(f"{context}: result or log on stderr")
    # An unfamiliar warning can legitimately belong on stderr, even in JSON mode.
    raise AssertionError(f"{context}: unexpected diagnostics {stderr[:200]!r}")


def _check_text(context, stdout, stderr, expected, diagnostic):
    if stdout != expected and (not expected or expected in stdout
            or (diagnostic and diagnostic.strip() in stdout)
            or any(map(_result_or_log, stdout.splitlines()))):
        raise StreamViolation(f"{context}: extra output on stdout")
    _diagnostics(context, stderr, diagnostic, expected)
    if stdout != expected:
        raise AssertionError(f"{context}: unexpected result text {stdout[:200]!r}")


def check_streams(language, mode, case, stdout, stderr, reference=None):
    """Check result framing and placement before comparing any shadow data."""
    context = f"{language} {mode} {case.command}"
    if mode == "text":
        expected, diagnostic = _text_pair(language, case, reference)
        _check_text(context, stdout, stderr, expected, diagnostic)
        return
    _diagnostics(context, stderr, "", stdout)
    try:
        envelope = json.loads(stdout, object_pairs_hook=_unique_fields)
    except ValueError as exc:
        if _contains_result(stdout) or any(map(_result_or_log, stdout.splitlines())):
            raise StreamViolation(f"{context}: extra output around JSON result") from exc
        raise AssertionError(f"{context}: missing or malformed JSON result") from exc
    if isinstance(envelope, dict) and "level" in envelope and "status" not in envelope:
        raise StreamViolation(f"{context}: log on stdout")
    if (not isinstance(envelope, dict) or envelope.get("command") != case.command
            or envelope.get("status") != ("error" if case.failure else "success")):
        raise AssertionError(f"{context}: unexpected JSON result")
    if case.command.startswith(("customer ", "invoice ")):
        expected = _expected_json(language, case)
        if json.dumps(envelope, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise AssertionError(f"{context}: unexpected demo JSON result")
    return envelope


SHELLS = ("bash", "zsh", "fish", "powershell")


class Streams:
    def __init__(self, language):
        self.language = language
        self.references = {}
        self.observed = set()

    def observe(self, mode, case, stdout, stderr):
        envelope = check_streams(self.language, mode, case, stdout, stderr, self.references.get(case))
        if mode == "json":
            self.references[case] = envelope
        self.record(mode, case)

    def artifact(self, mode, case, result, content):
        """Use a saved document or a direct shell-generator result as the reference."""
        context = f"go {mode} {case.command} {case.args}"
        if case.command == "docs config" and mode == "json":
            envelope = check_streams("go", mode, case, result.stdout, result.stderr)
            if not case.args and envelope["data"]["content"] != content.decode():
                raise AssertionError(f"{context}: unexpected Markdown payload")
        else:
            expected = "" if case.args and case.command == "docs config" else content.decode()
            stdout = result.stdout.decode() if isinstance(result.stdout, bytes) else result.stdout
            stderr = result.stderr.decode() if isinstance(result.stderr, bytes) else result.stderr
            _check_text(context, stdout, stderr, expected, "")
        self.record(mode, case)

    def record(self, mode, case):
        if (mode, case) in self.observed:
            raise AssertionError("Duplicate stream observation")
        self.observed.add((mode, case))
        label = " ".join((case.command, *case.args)) if case.command != "update" else "update --dry-run"
        print("OUT-001", self.language, mode, label, "streams separated", flush=True)

    def finish(self, cases):
        expected = set(cases)
        if self.language == "go":
            expected.update(Case("completion", (shell,)) for shell in SHELLS)
            expected.add(Case("docs config", ("--output-file",)))
        if not cases or self.observed != {(mode, case) for case in expected for mode in ("text", "json")}:
            raise AssertionError("Incomplete stream observations")
        print("OUT-001", self.language, len({c.command for c in cases}), "paths",
              len(self.observed), "stream pairs checked", flush=True)
