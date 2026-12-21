"""Opt-in AGENT-006 experiment on disposable demos. No conformance credit."""

import argparse
import json
import tempfile
from pathlib import Path

from .consumer.project import replace, run
from .machine import ADAPTERS, check_json, initialize, validate_from_catalog


def go(project):
    source = project / "cmd/lookup.go"
    source.write_text('''package cmd

import (
    "os"
    "strings"
    "example.org/demo/internal/ui"
    "github.com/spf13/cobra"
)

func init() {
    var id, file string
    c := &cobra.Command{Use: "lookup", Short: "Look up customers", Args: cobra.NoArgs}
    c.Flags().StringVar(&id, "id", "", "Customer ID")
    c.Flags().StringVar(&file, "file", "", "Customer file")
    c.RunE = func(cmd *cobra.Command, args []string) error {
        ids := []string{}
        if id != "" { ids = append(ids, id) }
        if file != "" {
            data, err := os.ReadFile(file)
            if err != nil { return err }
            ids = append(ids, strings.TrimSpace(string(data)))
        }
        return ui.RenderSuccess(cmd.OutOrStdout(), "OK", map[string]any{"customers": ids})
    }
    MustAddToRoot(c)
}
''')
    return source, '    MustAddToRoot(c)', '''    c.MarkFlagsOneRequired("id", "file")
    c.MarkFlagsMutuallyExclusive("id", "file")
    MustAddToRoot(c)'''


def python(project):
    commands = project / "app/commands"
    surface = commands / "surface.py"
    replace(surface, "def command_list()", '''def lookup(settings, ns):
    from pathlib import Path
    from framework.output import render

    ids = [ns.id] if ns.id else []
    if ns.file:
        ids.append(Path(ns.file).read_text().strip())
    return render(command="lookup", data={"customers": ids}, text="OK", settings=settings)


def command_list()''')
    replace(surface, '        Command("customer",', '''        Command("lookup", "Look up customers", lookup, flags=(
            Flag("--id", False, True), Flag("--file", False, True))),
        Command("customer",''')
    return commands / "dispatch.py", "        for flag in command.flags:", '''        if command.name == "lookup":
            command_parser = command_parser.add_mutually_exclusive_group(required=True)
        for flag in command.flags:'''


def rust(project):
    src = project / "crates/commands/src"
    root = src / "root.rs"
    replace(root, "pub enum Commands {", '''pub enum Commands {
    /// Look up customers
    Lookup {
        #[arg(long)]
        id: Option<String>,
        #[arg(long)]
        file: Option<String>,
    },''')
    replace(src / "lib.rs", 'root::Commands::Catalog => "catalog",',
            'root::Commands::Lookup { .. } => "lookup",\n        root::Commands::Catalog => "catalog",')
    replace(src / "records.rs", "    match command {", """    match command {
        Commands::Lookup { id, file } => {
            customers.extend(id.iter().cloned());
            if let Some(path) = file {
                customers.push(read_to_string(path)?.trim().to_owned());
            }
        }""")
    return root, "    Lookup {", '''    #[command(group(clap::ArgGroup::new("source").args(["id", "file"]).required(true).multiple(false)))]
    Lookup {'''


INSTALL = {"go": go, "python": python, "rust": rust}


def build_pair(work, language):
    adapter = ADAPTERS[language]
    key = "py" if language == "python" else language
    project, _ = initialize(work, key, adapter, "next")
    adapter.customize(project)
    change = INSTALL[language](project)
    (project / "customers.txt").write_bytes(b"123\n")
    (project / "ids.txt").write_bytes(b"789\n")
    for policy in ("independent", "exactly-one"):
        if policy == "exactly-one":
            replace(*change)
        program = adapter.build(project)
        yield policy, project, program


def calls(catalog):
    """Enumerate the combinations. A flag's own required bit says nothing about a group."""
    matches = [c for c in catalog["commands"] if c["name"] == "lookup"]
    if len(matches) != 1:
        raise AssertionError("Expected one lookup command")
    flags = matches[0]["flags"]
    if sorted(f["long"] for f in flags) != ["file", "id"]:
        raise AssertionError("Expected lookup with exactly two known flags")
    options = {}
    for flag in flags:
        if flag["takes_value"] is not True or flag["required"] is not False:
            raise AssertionError("Expected individually optional values")
        options[flag["long"]] = "--" + flag["long"]
    by_id = [options["id"], "456"]
    by_file = [options["file"], "ids.txt"]
    return {"neither": [], "id": by_id, "file": by_file, "both": by_id + by_file}


def check_refusal(result, case, *, hidden_file=False):
    """Identify the observed group errors. Unrecognized diagnostics need inspection."""
    if result.stdout:
        message = check_json(result, "lookup", result.returncode)["error"]["message"]
    else:
        message = result.stderr
    # argparse lists only visible members when the entire group is missing.
    if (hidden_file and case == "neither" and result.returncode == 2 and not result.stdout
            and message.rstrip().endswith("error: one of the arguments --id is required")):
        return
    mentions_pair = ("--id" in message and "--file" in message) or any(
        names in message for names in ("[id file]", "[file id]")
    )
    markers = {"neither": ("required",),
               "both": ("not allowed with", "cannot be used with", "none of the others")}
    if result.returncode not in (1, 2) or not mentions_pair or not any(m in message for m in markers[case]):
        raise AssertionError(f"Unexpected refusal: {result.returncode} {message!r}")


def check_inputs(project, policy, catalog, invoke, *, show_source=False, hidden_file=False):
    expected = {"neither": [], "id": ["456"], "file": ["789"], "both": ["456", "789"]}
    if show_source:
        expected = {"neither": [], "id": ["id=456"], "file": ["file=789"], "both": ["id=456", "file=789"]}
    rejected = {"independent": (), "exactly-one": ("neither", "both"), "at-most-one": ("both",)}[policy]
    observed = {}
    for case, args in calls(catalog).items():
        if show_source:
            args.append("--show-source")
        result = invoke(["--output", "json", "lookup", *args])
        if ((project / "customers.txt").read_bytes() != b"123\n"
                or (project / "ids.txt").read_bytes() != b"789\n"):
            raise AssertionError(f"{policy} {case} changed fixture data")
        if case in rejected:
            check_refusal(result, case, hidden_file=hidden_file)
        else:
            data = check_json(result, "lookup")["data"]
            if data["customers"] != expected[case]:
                raise AssertionError(f"{policy} {case} returned {data}")
        observed[case] = result.returncode
    return observed


def exercise(work, language):
    catalogs = []
    help_text = []
    for policy, project, program in build_pair(work, language):
        def invoke(args):
            return run(project, *program, *args, check=False, redirect_log=False)

        catalog = check_json(invoke(["--output", "json", "catalog"]), "catalog")["data"]
        catalogs.append(catalog)
        outcomes = check_inputs(project, policy, catalog, invoke)
        validate_from_catalog(catalog, project / "customers.txt", invoke)
        print(language, policy, json.dumps(outcomes), flush=True)
        help_text.append(run(project, *program, "lookup", "--help").stdout)
    # A future catalog may distinguish the variants. Inspect its new fields
    # instead of freezing today's information loss as a passing condition.
    print(language, "same catalog:", catalogs[0] == catalogs[1])
    print(language, "same command help:", help_text[0] == help_text[1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=INSTALL)
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp), parser.parse_args().language)
