"""Opt-in AGENT-006 prototype. Only modify disposable consumer projects."""

import argparse
import json
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

from .catalog_alternatives import build_pair, check_inputs
from .consumer.project import replace, run
from .machine import ADAPTERS, check_json, validate_from_catalog


def rust(project):
    """Read the actual clap group, translating argument IDs to visible long names."""
    schema = project / ".ckeletin/crate/src/catalog.rs"
    replace(schema, "/// A command and its subcommands.", """#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ExclusiveGroup {
    pub flags: Vec<String>,
    pub required: bool,
}

/// A command and its subcommands.""")
    replace(schema, "    pub flags: Vec<CatalogFlag>,", """    pub flags: Vec<CatalogFlag>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub exclusive_groups: Vec<ExclusiveGroup>,""")
    replace(schema, "                flags: vec![],", """                flags: vec![],
                exclusive_groups: vec![],""")
    walker = project / ".ckeletin/catalog-clap/src/lib.rs"
    replace(walker, "        commands: child_commands(cmd),", """        commands: child_commands(cmd),
        exclusive_groups: cmd.get_groups().filter_map(|group| {
            if group.clone().is_multiple() { return None; }
            let mut flags = group.get_args().map(|id| {
                cmd.get_arguments()
                    .find(|arg| arg.get_id() == id && !arg.is_global_set() && !is_help_or_version(arg))
                    .and_then(Arg::get_long).map(str::to_owned)
            }).collect::<Option<Vec<_>>>()?;
            if flags.len() < 2 { return None; }
            flags.sort();
            Some(ckeletin::catalog::ExclusiveGroup { flags, required: group.is_required_set() })
        }).collect(),""")
    return (project / "crates/commands/src/root.rs", ".required(true).multiple(false)",
            ".required(false).multiple(false)", ".required(false).multiple(true)")


def python(project):
    """The demo groups all local flags of lookup. Let both consumers read Command."""
    commands = project / "app/commands"
    surface = commands / "surface.py"
    replace(surface, "    children: tuple[str, ...] = ()", """    children: tuple[str, ...] = ()
    exclusive_required: bool | None = None""")
    replace(surface, 'lookup, flags=(', 'lookup, exclusive_required=True, flags=(')
    replace(commands / "dispatch.py", '''        if command.name == "lookup":
            command_parser = command_parser.add_mutually_exclusive_group(required=True)''',
            '''        if command.exclusive_required is not None:
            command_parser = command_parser.add_mutually_exclusive_group(required=command.exclusive_required)''')
    replace(commands / "catalog.py", "    if command.positionals:", '''    if command.exclusive_required is not None:
        result["exclusive_groups"] = [{
            "flags": sorted(flag["long"] for flag in result["flags"]),
            "required": command.exclusive_required,
        }]
    if command.positionals:''')
    return surface, "exclusive_required=True", "exclusive_required=False", "exclusive_required=None"


def go(project):
    """Use one registration helper instead of reading Cobra's private annotation keys."""
    schema = project / ".ckeletin/pkg/catalog/catalog.go"
    replace(schema, "// Command is a command and its subcommands.", '''type ExclusiveGroup struct {
    Flags []string `json:"flags"`
    Required bool `json:"required"`
}

// Command is a command and its subcommands.''')
    replace(schema, "type Command struct {", '''type Command struct {
    ExclusiveGroups []ExclusiveGroup `json:"exclusive_groups,omitempty"`''')
    catalog = project / "cmd/catalog.go"
    replace(catalog, "PositionalArgs: catalogPositionals(c),", """PositionalArgs: catalogPositionals(c),
            ExclusiveGroups: exclusiveGroups(c),""")
    with catalog.open("a") as out:
        out.write('''
const exclusiveKey = "demo.exclusive"

func exclusive(c *cobra.Command, required bool, names ...string) {
    c.MarkFlagsMutuallyExclusive(names...)
    if required { c.MarkFlagsOneRequired(names...) }
    if c.Annotations == nil { c.Annotations = make(map[string]string) }
    mode := "optional"
    if required { mode = "required" }
    c.Annotations[exclusiveKey] = mode + " " + strings.Join(names, " ")
}

func exclusiveGroups(c *cobra.Command) []catalog.ExclusiveGroup {
    spec, ok := c.Annotations[exclusiveKey]
    if !ok { return nil }
    fields := strings.Fields(spec)
    return []catalog.ExclusiveGroup{{Flags: fields[1:], Required: fields[0] == "required"}}
}
''')
    source = project / "cmd/lookup.go"
    replace(source, '''    c.MarkFlagsOneRequired("id", "file")
    c.MarkFlagsMutuallyExclusive("id", "file")''', '    exclusive(c, true, "file", "id")')
    return source, 'exclusive(c, true, "file", "id")', 'exclusive(c, false, "file", "id")', ""


INSTALL = {"go": go, "python": python, "rust": rust}


def ask(catalog):
    """Start a fresh reader before any lookup. No language, policy or parser output."""
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.run(
            [sys.executable, "-I", "-S", Path(__file__).with_name("group_reader.py").resolve()],
            input=json.dumps(catalog), cwd=work, text=True, capture_output=True, timeout=30, check=True,
        )
    return json.loads(result.stdout)


def differences(predicted, observed):
    names = {"neither": "", "id": "id", "file": "file", "both": "file id"}
    return [case for case, name in names.items() if predicted[name] is not (observed[case] == 0)]


def without_group(catalog):
    copy = deepcopy(catalog)
    lookup, = [c for c in copy["commands"] if c["name"] == "lookup"]
    del lookup["exclusive_groups"]
    return copy


def observe(project, program, policy, *, baseline=None):
    def invoke(args):
        return run(project, *program, *args, check=False, redirect_log=False)

    catalog = check_json(invoke(["--output", "json", "catalog"]), "catalog")["data"]
    prediction = ask(catalog)
    print(policy, "prediction", json.dumps(prediction), flush=True)
    if baseline is None:
        if prediction is not None:
            raise AssertionError("Revisit the control if the pinned catalog starts describing groups")
    elif prediction is None or without_group(catalog) != baseline:
        raise AssertionError("Missing group or changed pre-existing catalog data")
    actual = check_inputs(project, policy, catalog, invoke)
    print(policy, "exits", json.dumps(actual), flush=True)
    if prediction is not None and (misses := differences(prediction, actual)):
        raise AssertionError(f"Incorrect group prediction for {misses}")
    validate_from_catalog(catalog, project / "customers.txt", invoke)
    return catalog, prediction, actual


def exercise(work, language):
    for policy, project, program in build_pair(work, language):
        baseline, _, _ = observe(project, program, policy)
        if policy == "independent":
            original = baseline

    # The control currently enforces exactly one through the native parser.
    source, required, optional, independent = INSTALL[language](project)
    build = ADAPTERS[language].build
    exact, prior, _ = observe(project, build(project), "exactly-one", baseline=baseline)
    replace(source, required, optional)
    _, _, actual = observe(project, build(project), "at-most-one", baseline=baseline)
    if differences(prior, actual) != ["neither"]:
        raise AssertionError("Stale catalog did not mispredict precisely the missing pair")
    # Removing a restriction must not invent a promise about opaque validation.
    before = source.read_text()
    replace(source, optional, independent)
    ungrouped, _, _ = observe(project, build(project), "independent")
    if ungrouped != original:
        raise AssertionError("Ungrouped catalog changed")
    source.write_text(before)
    replace(source, optional, required)
    restored, _, _ = observe(project, build(project), "exactly-one", baseline=baseline)
    if restored != exact:
        raise AssertionError("Reverting the declaration did not restore the catalog")
    print(language, "stale prediction detected, independent flags preserved and original group restored")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=INSTALL)
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp), parser.parse_args().language)
