"""Safe, catalog-checked invocations shared by output and audit checks."""

from .streams import Case, record_cases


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


def plan(language, catalog, upstream, project):
    """Each executable path needs an explicit safe invocation."""
    paths = list(_paths(catalog))
    if len({name for name, _ in paths}) != len(paths):
        raise AssertionError("Duplicate command path")
    leaves = {name for name, leaf in paths if leaf}
    cases = list(record_cases(catalog)) + [Case("catalog")]
    files = {}
    if language == "go":
        cases += [Case("ping"), Case("docs config")]
        for name, body in [("valid", "app:\n  log_level: info\n"), ("warning", "unknown_key_xyz: 1\n"),
                           ("invalid", "app:\n  log_level: invalid\n"), ("missing", None)]:
            if body is not None:
                files[f"{name}.yaml"] = body
            cases.append(Case("config validate", ("--file", f"{name}.yaml"), name != "valid"))
        cases.append(Case("completion", ("bash",)))
    elif language == "rust":
        cases += [Case("ping"), Case("version")]
    else:
        # The Python release command only checks the local subject. The
        # updater reads a disposable local repository and must stay dry.
        cases += [Case(name) for name in ("hello", "version", "check", "conform", "release")]
        cases.append(Case("update", ("--upstream", str(upstream), "--ref", "main", "--dry-run")))
    expected = {case.command for case in cases}
    if leaves != expected:
        raise AssertionError(f"Unmatched catalog paths: {sorted(leaves ^ expected)}")
    for name, body in files.items():
        (project / name).write_text(body)
    return cases


def expected_exit(case):
    if case.command == "config validate" and case.failure:
        return 1
    return 42 if case.failure else 0
