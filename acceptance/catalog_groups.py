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
from .inventory import check_group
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
    predicate = "!arg.is_global_set() && !arg.is_positional() && !is_help_or_version(arg)"
    replace(walker, f".filter(|arg| {predicate})", ".filter(|arg| published_flag(arg))")
    replace(walker, "fn walk(cmd:", """fn published_flag(arg: &Arg) -> bool {
    !arg.is_hide_set() && """ + predicate + """
}

fn walk(cmd:""")
    replace(walker, "        commands: child_commands(cmd),", """        commands: child_commands(cmd),
        exclusive_groups: cmd.get_groups().filter_map(|group| {
            if group.clone().is_multiple() { return None; }
            let mut flags = group.get_args().map(|id| {
                cmd.get_arguments()
                    .find(|arg| arg.get_id() == id && published_flag(arg))
                    .and_then(Arg::get_long).map(str::to_owned)
            }).collect::<Option<Vec<_>>>()?;
            if flags.len() != 2 { return None; }
            flags.sort();
            Some(ckeletin::catalog::ExclusiveGroup { flags, required: group.is_required_set() })
        }).collect(),""")
    src = project / "crates/commands/src"
    replace(src / "root.rs", "    Lookup {", """    Lookup {
        #[arg(long)]
        show_source: bool,""")
    replace(src / "records.rs", """Commands::Lookup { id, file } => {
            customers.extend(id.iter().cloned());
            if let Some(path) = file {
                customers.push(read_to_string(path)?.trim().to_owned());
            }""", """Commands::Lookup { id, file, show_source } => {
            if let Some(value) = id {
                customers.push(if *show_source { format!("id={value}") } else { value.clone() });
            }
            if let Some(path) = file {
                let value = read_to_string(path)?.trim().to_owned();
                customers.push(if *show_source { format!("file={value}") } else { value });
            }""")
    return (src / "root.rs", ".required(true).multiple(false)",
            ".required(false).multiple(false)", ".required(false).multiple(true)")


def python(project):
    """Declare membership once on the two flags, independently of the group mode."""
    commands = project / "app/commands"
    surface = commands / "surface.py"
    replace(surface, "    description: str | None = None", """    description: str | None = None
    in_group: bool = False
    hidden: bool = False""")
    replace(surface, 'Flag("--id", False, True), Flag("--file", False, True)', """
            Flag("--id", False, True, in_group=True),
            Flag("--show-source", False, False),
            Flag("--file", False, True, in_group=True)""".lstrip())
    replace(surface, """    ids = [ns.id] if ns.id else []
    if ns.file:
        ids.append(Path(ns.file).read_text().strip())""", """    ids = []
    if ns.id:
        ids.append(f"id={ns.id}" if ns.show_source else ns.id)
    if ns.file:
        value = Path(ns.file).read_text().strip()
        ids.append(f"file={value}" if ns.show_source else value)""")
    replace(surface, "    children: tuple[str, ...] = ()", """    children: tuple[str, ...] = ()
    exclusive_required: bool | None = None""")
    replace(surface, 'lookup, flags=(', 'lookup, exclusive_required=True, flags=(')
    replace(commands / "dispatch.py", '''        if command.name == "lookup":
            command_parser = command_parser.add_mutually_exclusive_group(required=True)''',
            '''        group = command_parser
        if command.exclusive_required is not None:
            group = command_parser.add_mutually_exclusive_group(required=command.exclusive_required)''')
    replace(commands / "dispatch.py", "        for flag in command.flags:", '''        for flag in command.flags:
            target = group if flag.in_group else command_parser
            help_text = argparse.SUPPRESS if flag.hidden else None''')
    for argument in ("required=flag.required", 'action="store_true"'):
        call = f'add_argument(flag.long, dest=dest, {argument})'
        replace(commands / "dispatch.py", "command_parser." + call, "target." + call[:-1] + ", help=help_text)")
    replace(commands / "catalog.py", "[_flag(flag) for flag in command.flags]",
            "[_flag(flag) for flag in command.flags if not flag.hidden]")
    replace(commands / "catalog.py", "    if command.positionals:", '''    members = sorted(
        flag.long.lstrip("-") for flag in command.flags if flag.in_group
    )
    visible = {flag["long"] for flag in result["flags"]}
    if command.exclusive_required is not None and len(members) == 2 and visible.issuperset(members):
        result["exclusive_groups"] = [{"flags": members, "required": command.exclusive_required}]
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
    replace(catalog, "catalogFlags(c.LocalNonPersistentFlags()),", "flags,")
    replace(catalog, "out = append(out, catalog.Command{", """flags := catalogFlags(c.LocalNonPersistentFlags())
        out = append(out, catalog.Command{""")
    replace(catalog, "PositionalArgs: catalogPositionals(c),", """PositionalArgs: catalogPositionals(c),
            ExclusiveGroups: exclusiveGroups(c, flags),""")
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

func exclusiveGroups(c *cobra.Command, flags []catalog.Flag) []catalog.ExclusiveGroup {
    spec, ok := c.Annotations[exclusiveKey]
    if !ok { return nil }
    fields := strings.Fields(spec)
    if len(fields) != 3 { return nil }
    visible := make(map[string]bool)
    for _, flag := range flags { visible[flag.Long] = true }
    if !visible[fields[1]] || !visible[fields[2]] { return nil }
    return []catalog.ExclusiveGroup{{Flags: fields[1:], Required: fields[0] == "required"}}
}
''')
    source = project / "cmd/lookup.go"
    replace(source, "    c.RunE = func", """    show := c.Flags().Bool("show-source", false, "Label the input source")
    c.RunE = func""")
    replace(source, '        if id != "" { ids = append(ids, id) }', """        label := func(source, value string) string {
            if *show { return source + "=" + value }
            return value
        }
        if id != "" { ids = append(ids, label("id", id)) }""")
    replace(source, "ids = append(ids, strings.TrimSpace(string(data)))",
            'ids = append(ids, label("file", strings.TrimSpace(string(data))))')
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
    if len(observed) == 8:
        names.update({case + "+show-source": (name + " show-source").strip()
                      for case, name in names.items()})
    if set(names) != set(observed) or set(names.values()) != set(predicted):
        raise AssertionError("Mismatched combinations")
    return [case for case, name in names.items() if predicted[name] is not (observed[case] == 0)]


def without_group(catalog):
    copy = deepcopy(catalog)
    lookup, = [c for c in copy["commands"] if c["name"] == "lookup"]
    del lookup["exclusive_groups"]
    return copy


def without_switch(catalog):
    """Check the added switch before projecting back to the original two inputs."""
    copy = deepcopy(catalog)
    lookup, = [c for c in copy["commands"] if c["name"] == "lookup"]
    flags = lookup["flags"]
    switches = [f for f in flags if f["long"] == "show-source"]
    if len(switches) != 1 or switches[0]["required"] is not False or switches[0]["takes_value"] is not False:
        raise AssertionError("Expected one optional --show-source switch")
    flags.remove(switches[0])
    return copy


def check_hidden(visible, hidden):
    """Only the omitted flag and the relation that depends on it may disappear."""
    expected = without_group(visible)
    lookup, = [c for c in expected["commands"] if c["name"] == "lookup"]
    member, = [f for f in lookup["flags"] if f["long"] == "file"]
    lookup["flags"].remove(member)
    if hidden != expected:
        raise AssertionError("Unexpected catalog change for hidden --file")


def hide_file(language, source):
    if language == "go":
        replace(source, "    MustAddToRoot(c)", """    if err := c.Flags().MarkHidden("file"); err != nil { panic(err) }
    MustAddToRoot(c)""")
    elif language == "rust":
        replace(source, "#[arg(long)]\n        file: Option<String>",
                "#[arg(long, hide = true)]\n        file: Option<String>")
    else:
        replace(source, 'Flag("--file", False, True, in_group=True)',
                'Flag("--file", False, True, in_group=True, hidden=True)')


def observe(project, program, policy, *, baseline=None, mixed=False, visible=None):
    def invoke(args):
        return run(project, *program, *args, check=False, redirect_log=False)

    catalog = check_json(invoke(["--output", "json", "catalog"]), "catalog")["data"]
    lookup, = [c for c in catalog["commands"] if c["name"] == "lookup"]
    check_group(lookup, "lookup")
    prediction = ask(catalog)
    print(policy, "prediction", json.dumps(prediction), flush=True)
    if visible is not None:
        check_hidden(visible, catalog)
        # Exercise the still-valid hidden input with the original fixture plan.
        # The isolated reader above receives only the current public catalog.
        print(policy, "hidden --file, incomplete group omitted", flush=True)
    view = visible if visible is not None else catalog
    inputs = without_switch(view) if mixed else view
    if baseline is None:
        if prediction is not None:
            raise AssertionError("Revisit the control if the pinned catalog starts describing groups")
    elif prediction is None or without_group(inputs) != baseline:
        raise AssertionError("Missing group or changed pre-existing catalog data")
    hidden = visible is not None
    actual = check_inputs(project, policy, inputs, invoke, hidden_file=hidden)
    if mixed:
        switched = check_inputs(project, policy, inputs, invoke, show_source=True, hidden_file=hidden)
        actual.update({case + "+show-source": code for case, code in switched.items()})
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
    exact, prior, _ = observe(project, build(project), "exactly-one", baseline=baseline, mixed=True)
    replace(source, required, optional)
    limited, _, actual = observe(project, build(project), "at-most-one", baseline=baseline, mixed=True)
    if differences(prior, actual) != ["neither", "neither+show-source"]:
        raise AssertionError("Stale catalog did not mispredict both cases without an input")
    before = source.read_text()
    hide_file(language, source)
    observe(project, build(project), "at-most-one", visible=limited, mixed=True)
    replace(source, optional, required)
    observe(project, build(project), "exactly-one", visible=exact, mixed=True)
    source.write_text(before)
    replace(source, optional, independent)
    ungrouped, _, _ = observe(project, build(project), "independent", mixed=True)
    if without_switch(ungrouped) != original:
        raise AssertionError("Ungrouped catalog changed")
    source.write_text(before)
    replace(source, optional, required)
    restored, _, _ = observe(project, build(project), "exactly-one", baseline=baseline, mixed=True)
    if restored != exact:
        raise AssertionError("Reverting the declaration did not restore the catalog")
    print(language, "stale prediction detected, independent flags preserved and original group restored")
    return exact, limited


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=INSTALL)
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp), parser.parse_args().language)
