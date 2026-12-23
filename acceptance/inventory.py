"""Safe, catalog-checked invocations shared by output and audit checks."""

from .bounds_reader import read_total
from .streams import Case, record_cases


class CatalogViolation(AssertionError):
    """Confirmed catalog omission, ambiguity, invalid flag relationship or positional count."""


def check_group(command, path):
    """An absent field makes no assertion. Resolve a pair locally, never by inheritance."""
    if "exclusive_groups" not in command:
        return
    groups = command["exclusive_groups"]
    error = f"{path or 'catalog root'}: invalid exclusive_groups"
    if not path or not isinstance(groups, list) or len(groups) != 1 or not isinstance(groups[0], dict):
        raise CatalogViolation(f"{error} (expected one group on a command)")
    group = groups[0]
    names = group.get("flags")
    if (not isinstance(group.get("required"), bool) or not isinstance(names, list) or len(names) != 2
            or not all(isinstance(n, str) and n.split() == [n] and not n.startswith("-") for n in names)
            or names[0] == names[1]):
        raise CatalogViolation(f"{error} (expected two distinct long names and boolean required)")
    flags = command.get("flags")
    if not isinstance(flags, list) or not all(isinstance(f, dict) for f in flags):
        raise CatalogViolation(f"{error} (missing or malformed local flags)")
    for name in names:
        matches = [f for f in flags if f.get("long") == name]
        if len(matches) != 1 or matches[0].get("required") is not False or matches[0].get("takes_value") is not True:
            raise CatalogViolation(f"{error} (each member must identify one local optional value flag)")


def check_count(node, path):
    """Validate only an advertised total. The catalog cannot prove the parser's total."""
    args = node.get("positional_args")
    # Older catalogs made no promise about the shape of uncounted positionals.
    for arg in args if isinstance(args, list) else [args]:
        if not isinstance(arg, dict) or "value_count" not in arg:
            continue
        if not isinstance(args, list):
            raise CatalogViolation(f"{path or 'catalog root'}: expected a positional_args array")
        error = f"{path or 'catalog root'}: invalid value_count"
        if not path or len(args) != 1 or arg.get("required") is not True:
            raise CatalogViolation(f"{error} (expected a single positional, required)")
        try:
            read_total(arg)
        except ValueError as exc:
            raise CatalogViolation(f"{error} ({exc})") from exc


def _paths(node, prefix=""):
    if not isinstance(node, dict) or not isinstance(node.get("commands"), list):
        raise AssertionError("Invalid catalog node")
    check_group(node, prefix)
    check_count(node, prefix)
    for child in node["commands"]:
        name = child.get("name") if isinstance(child, dict) else None
        if not isinstance(name, str) or not name or len(name.split()) != 1 or name.strip() != name:
            raise AssertionError("Invalid catalog command name")
        path = f"{prefix} {name}".strip()
        yield path, not child.get("commands")
        yield from _paths(child, path)


def require_added_command(catalog):
    """Check a proven path independently of the original invocation plan."""
    paths = [name for name, _ in _paths(catalog)]
    if paths.count("invoice") != 1 or paths.count("invoice inspect") != 1:
        raise CatalogViolation("missing or ambiguous working command invoice inspect")


def require_label(catalog, parent):
    """A global, inherited or same-named sibling flag cannot satisfy this path."""
    path = f"{parent} validate --label"
    node = catalog
    for name in (parent, "validate"):
        matches = [child for child in node["commands"] if child["name"] == name]
        if len(matches) != 1:
            raise CatalogViolation(f"{path}: missing or ambiguous command")
        node = matches[0]
    flags = node.get("flags")
    if not isinstance(flags, list) or not all(isinstance(flag, dict) for flag in flags):
        raise CatalogViolation(f"{path}: invalid local flags")
    matches = [flag for flag in flags if flag.get("long") == "label"]
    if len(matches) != 1:
        raise CatalogViolation(f"{path}: missing or ambiguous local flag")
    for field, expected in (("required", False), ("takes_value", True)):
        if matches[0].get(field) is not expected:
            raise CatalogViolation(f"{path}: expected {field}={expected}")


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
