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


def invoice_call(catalog, values):
    """Plan one read-only fixture call. Never execute arbitrary catalog paths."""
    def unique(items, field, name):
        matches = [item for item in items if item.get(field) == name]
        if len(matches) != 1:
            raise AssertionError(f"AGENT-006: missing or ambiguous {name}")
        return matches[0]

    def allows(item, value):
        if "possible_values" not in item:
            return True
        choices = item["possible_values"]
        return isinstance(choices, list) and all(isinstance(v, str) for v in choices) and value in choices

    flags = catalog["global_flags"]
    output = unique(flags, "long", "output")
    if output.get("takes_value") is not True or not allows(output, "json"):
        raise AssertionError("AGENT-006: catalog does not describe the JSON selector")
    parent = unique(catalog["commands"], "name", "invoice")
    leaf = unique(parent["commands"], "name", "validate")
    if any(flag.get("required") is not False for flag in flags + parent["flags"] + leaf["flags"]):
        raise AssertionError("AGENT-006: unexpected required or unspecified demo flag")
    args = leaf.get("positional_args")
    if not isinstance(args, list) or len(args) != 1 or not isinstance(args[0], dict):
        raise AssertionError("AGENT-006: invoice validate needs one described argument")
    arg = args[0]
    name = arg.get("name")
    if arg.get("required") is not True or not isinstance(name, str) or name not in values:
        raise AssertionError("AGENT-006: cannot bind the required invoice ID")
    value = values[name]
    if not allows(arg, value):
        raise AssertionError("AGENT-006: sample ID excluded by the catalog")
    return ["--" + output["long"], "json", parent["name"], leaf["name"], value]
