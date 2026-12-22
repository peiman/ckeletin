"""Opt-in FB-038 trial. Change only disposable invoice commands, never the catalog emitters."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from .consumer.project import replace, run
from .machine import ADAPTERS, check_json, initialize, validate_from_catalog


def go(project):
    source = project / "cmd/demo.go"
    # The helper couples positional metadata to ExactArgs(1). Compare
    # two opaque Cobra validators without leaving stale annotations.
    replace(source, 'parent.AddCommand(idCommand("validate", "Check a numeric ID"))', '''if parent == invoice {
            parent.AddCommand(&cobra.Command{Use: "validate ID", Short: "Check a numeric ID",
                Args: cobra.ExactArgs(1), RunE: runDemo})
        } else {
            parent.AddCommand(idCommand("validate", "Check a numeric ID"))
        }''')
    replace(source, 'result, err := customers.Execute(cmd.Name(), args)', '''if cmd.Parent().Name() == "invoice" {
        for _, id := range args {
            if _, err := customers.Execute("validate", []string{id}); err != nil { return err }
        }
        return ui.RenderSuccess(cmd.OutOrStdout(), "OK", customers.Result{Valid: true})
    }
    result, err := customers.Execute(cmd.Name(), args)''')
    yield "plain-single"
    replace(source, 'Use: "validate ID"', 'Use: "validate ID..."')
    replace(source, "cobra.ExactArgs(1)", "cobra.MinimumNArgs(1)")
    yield "repeated"


def python(project):
    commands = project / "app/commands"
    surface = commands / "surface.py"
    replace(surface, "class Positional:\n    name: str",
            "class Positional:\n    name: str\n    repeated: bool = False")
    replace(surface, '(Positional("id"),)', '(Positional("id", repeated=self.name == "invoice"),)')
    replace(commands / "dispatch.py", 'nargs=None if arg.required else "?"',
            'nargs="+" if arg.repeated else None if arg.required else "?"')
    replace(commands / "records.py", '        data = execute(args.action, getattr(args, "id", None))',
            '''        if args.command == "invoice":
            for identifier in args.id:
                data = execute(args.action, identifier)
        else:
            data = execute(args.action, getattr(args, "id", None))''')
    yield "repeated"


def rust(project):
    source = project / "crates/commands/src/records.rs"
    replace(source, "pub enum Invoice {\n    Validate { id: String },",
            """pub enum Invoice {
    Validate { #[arg(required = true, num_args = 1..)] id: Vec<String> },""")
    replace(source, """        Commands::Customer(Customer::Add { id } | Customer::Validate { id })
        | Commands::Invoice(Invoice::Validate { id }) => {""",
            """        Commands::Invoice(Invoice::Validate { id }) => {
            if !id.iter().all(|value| valid_id(value)) {
                return Err(ExitError::new("expected a numeric ID", 42));
            }
        }
        Commands::Customer(Customer::Add { id } | Customer::Validate { id }) => {""")
    yield "repeated"


INSTALL = {"go": go, "python": python, "rust": rust}


def ask(catalog, reader="arity_reader.py"):
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.run(
            [sys.executable, "-I", "-S", Path(__file__).with_name(reader).resolve()],
            input=json.dumps(catalog), cwd=work, text=True, capture_output=True, timeout=30, check=True,
        )
    return json.loads(result.stdout)


def usage_message(result, ids):
    """Match the actual count failure, since an unrelated refusal proves nothing."""
    if result.stdout:
        message = check_json(result, "invoice validate", 1)["error"]["message"]
    elif result.returncode == 2:
        message = result.stderr
    else:
        raise AssertionError(f"Unexpected usage exit {result.returncode} for {ids}")
    return " ".join(message.split())


def check_usage(result, ids):
    diagnostic = usage_message(result, ids)
    markers = (
        ("accepts 1 arg(s), received 0", "requires at least 1 arg(s), only received 0",
         "the following arguments are required: id",
         "the following required arguments were not provided: <ID>")
        if not ids else
        ("accepts 1 arg(s), received 2", f"unrecognized arguments: {ids[1]}",
         f"unexpected argument '{ids[1]}'")
    )
    if not any(marker in diagnostic for marker in markers):
        raise AssertionError(f"Unexpected diagnostic for {ids}: {diagnostic}")


def check_calls(invoke, records, *, repeated):
    cases = ([], ["456"], ["456", "789"], ["bad"], ["456", "bad"], ["bad", "789"])
    return check_cases(invoke, records, cases, None if repeated else 1, check_usage)


def check_cases(invoke, records, cases, maximum, usage, *, minimum=1):
    before = records.read_bytes()
    exits = []
    for ids in cases:
        result = invoke(["--output", "json", "invoice", "validate", *ids])
        if records.read_bytes() != before:
            raise AssertionError(f"Invoice validation wrote customer records for {ids}")
        if len(ids) < minimum or (maximum is not None and len(ids) > maximum):
            usage(result, ids)
        elif "bad" in ids:
            error = check_json(result, "invoice validate", 42)["error"]
            if error["message"] != "expected a numeric ID":
                raise AssertionError(f"Unexpected business error for {ids}: {error}")
        elif check_json(result, "invoice validate")["data"].get("valid") is not True:
            raise AssertionError(f"Failed to validate {ids}")
        exits.append(result.returncode)
    return exits


def exercise(work, language):
    adapter = ADAPTERS[language]
    project, _ = initialize(work, "py" if language == "python" else language, adapter, "next")
    adapter.customize(project)
    records = project / "customers.txt"
    records.write_bytes(b"123\n")

    def variants():
        yield "single"
        yield from INSTALL[language](project)

    catalogs = {}
    for mode in variants():
        program = adapter.build(project)

        def invoke(args):
            return run(project, *program, *args, check=False, redirect_log=False)

        catalog = check_json(invoke(["--output", "json", "catalog"]), "catalog")["data"]
        prediction = ask(catalog)
        print(mode, "prediction", json.dumps(prediction), flush=True)
        if mode == "single":
            validate_from_catalog(catalog, records, invoke)
        exits = check_calls(invoke, records, repeated=mode == "repeated")
        print(mode, "exits", exits)
        if prediction is not None:
            for rule, guesses in prediction.items():
                missed = [n for n, guess in enumerate(guesses)
                          if guess is not None and guess != (exits[n] == 0)]
                print(mode, rule, "wrong counts", missed)
        # Compare the entire catalog, including any fields this reader ignores.
        # A future serializer may distinguish the variants. Inspect the change.
        for prior, other in catalogs.items():
            print(prior, mode, "same catalog", other == catalog)
        catalogs[mode] = catalog


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=INSTALL)
    with tempfile.TemporaryDirectory() as work:
        exercise(Path(work), parser.parse_args().language)
