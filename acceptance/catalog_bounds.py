"""Opt-in FB-038 experiment. Only patch disposable invoice demos."""

import argparse
import json
import tempfile
from copy import deepcopy
from pathlib import Path

from . import bounds_reader, catalog_arity
from .consumer.project import replace, run
from .machine import ADAPTERS, check_json, initialize, validate_from_catalog


def go(project):
    schema = project / ".ckeletin/pkg/catalog/catalog.go"
    replace(schema, "type Positional struct {", """type ValueCount struct {
    Min int `json:"min"`
    Max *int `json:"max"`
}

type Positional struct {
    Count *ValueCount `json:"value_count,omitempty"`""")
    walker = project / "cmd/catalog.go"
    replace(walker, 'import (', 'import (\n    "encoding/json"')
    replace(walker, "func catalogPositionals(", """func invoiceCommand(minimum, maximum int) *cobra.Command {
    count := catalog.ValueCount{Min: minimum}
    if maximum != 0 { count.Max = &maximum }
    rule := cobra.MinimumNArgs(count.Min)
    if count.Max != nil { rule = cobra.RangeArgs(count.Min, *count.Max) }
    raw, err := json.Marshal(count)
    if err != nil { panic(err) }
    return &cobra.Command{
        Use: "validate ID...", Short: "Check a numeric ID", Args: rule, RunE: runDemo,
        Annotations: map[string]string{requiredArg: "id", "demo.count": string(raw)},
    }
}

func catalogPositionals(""")
    line = "arg := catalog.Positional{Name: name, Required: required}"
    replace(walker, line, line + """
    if raw, ok := cmd.Annotations["demo.count"]; ok {
        if err := json.Unmarshal([]byte(raw), &arg.Count); err != nil { panic(err) }
    }""")
    return (project / "cmd/demo.go",
            '''&cobra.Command{Use: "validate ID...", Short: "Check a numeric ID",
                Args: cobra.MinimumNArgs(1), RunE: runDemo}''',
            ["invoiceCommand(1, 1)", "invoiceCommand(1, 2)", "invoiceCommand(2, 2)", "invoiceCommand(1, 0)"])


def python(project):
    commands = project / "app/commands"
    surface = commands / "surface.py"
    replace(surface, "    repeated: bool = False",
            "    count: tuple[int, int | None] | None = None")
    replace(commands / "dispatch.py",
            '''        parser.add_argument(arg.name, nargs="+" if arg.repeated else None if arg.required else "?", choices=arg.choices or None)''',
            '''        if arg.count is None:
            parser.add_argument(arg.name, nargs=None if arg.required else "?", choices=arg.choices or None)
            continue

        class Counted(argparse.Action):
            def __call__(self, parser, namespace, values, option_string=None):
                low, high = self.count
                if len(values) < low or (high is not None and len(values) > high):
                    parser.error(f"{self.dest} count out of range, received {len(values)}")
                setattr(namespace, self.dest, values)

        action = parser.add_argument(arg.name, nargs="+", action=Counted, choices=arg.choices or None)
        action.count = arg.count''')
    anchor = '            if arg.choices:'
    replace(commands / "catalog.py", anchor, '''            if arg.count is not None:
                low, high = arg.count
                item["value_count"] = {"min": low, "max": high}
''' + anchor)
    return (surface, 'Positional("id", repeated=self.name == "invoice")',
            [f'Positional("id", count={limits} if self.name == "invoice" else None)'
             for limits in ((1, 1), (1, 2), (2, 2), (1, None))])


def rust(project):
    schema = project / ".ckeletin/crate/src/catalog.rs"
    replace(schema, "pub struct CatalogPositional {", """pub struct ValueCount {
    pub min: usize,
    pub max: Option<usize>,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct CatalogPositional {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub value_count: Option<ValueCount>,""")
    walker = project / ".ckeletin/catalog-clap/src/lib.rs"
    replace(walker, "    CatalogPositional {", """    CatalogPositional {
        value_count: arg.get_num_args().filter(|_| {
            arg.is_required_set() && matches!(arg.get_action(), ArgAction::Set)
        }).map(|range| {
            let max = range.max_values();
            ckeletin::catalog::ValueCount {
                min: range.min_values(),
                max: (max != usize::MAX).then_some(max),
            }
        }),""")
    return (project / "crates/commands/src/records.rs", "num_args = 1..",
            [f"action = clap::ArgAction::Set, num_args = {rule}" for rule in ("1", "1..=2", "2", "1..")])


def variants(project, language):
    # Reuse the multi-ID handler and the original demo's business validation.
    for stage in catalog_arity.INSTALL[language](project):
        if stage == "repeated":
            break
    else:
        raise AssertionError("Missing multi-ID demo")
    source, before, rules = {"go": go, "python": python, "rust": rust}[language](project)
    if language == "rust":
        # One value per occurrence is not one value in total for Append.
        control = "action = clap::ArgAction::Append, num_args = 1"
        replace(source, before, control)
        yield "append", 1, None
        before = control
    policies = (("single", 1, 1), ("bounded", 1, 2), ("pair", 2, 2), ("unlimited", 1, None))
    for (mode, minimum, maximum), after in zip(policies, rules, strict=True):
        replace(source, before, after)
        yield mode, minimum, maximum
        before = after


def bit_view(catalog):
    """Project the same declaration onto one bit without leaking the range."""
    view = deepcopy(catalog)
    arg = bounds_reader.slot(view)
    if arg is not None and "value_count" in arg:
        maximum = arg.pop("value_count")["max"]
        arg["repeatable"] = maximum is None or maximum > 1
    return view


def maximum_view(catalog):
    """Retain requiredness and the total maximum, hiding only the minimum."""
    view = deepcopy(catalog)
    arg = bounds_reader.slot(view)
    if arg is not None and "value_count" in arg:
        arg["max_values"] = arg.pop("value_count")["max"]
    return view


def ask(catalog):
    return catalog_arity.ask(catalog, "bounds_reader.py")


def check_counts(node, path=""):
    """Check the proposed extension only. The catalog cannot prove the parser's total."""
    args = node.get("positional_args")
    # Older catalogs made no promise about the shape of uncounted positionals.
    for arg in args if isinstance(args, list) else [args]:
        if not isinstance(arg, dict) or "value_count" not in arg:
            continue
        if not isinstance(args, list):
            raise ValueError(f"{path or 'catalog root'}: expected a positional_args array")
        error = f"{path or 'catalog root'}: invalid value_count"
        if not path or len(args) != 1 or arg.get("required") is not True:
            raise ValueError(f"{error} (expected a single positional, required)")
        try:
            bounds_reader.read_total(arg)
        except ValueError as exc:
            raise ValueError(f"{error} ({exc})") from exc
    for child in node.get("commands", []):
        check_counts(child, f"{path} {child['name']}".strip())


def check_append(catalog, exits):
    """Plant a per-occurrence limit as a total. A real second ID must disprove it."""
    planted = deepcopy(catalog)
    bounds_reader.slot(planted)["value_count"] = {"min": 1, "max": 1}
    check_counts(planted)
    if ask(planted)[2] is not False or exits[2] != 0:
        raise AssertionError("Expected the planted total to reject two IDs that the parser accepts")


def check_declaration(catalog, maximum, *, minimum=1):
    # A finite set of calls cannot prove an unbounded maximum.
    arg = bounds_reader.slot(catalog)
    if arg is None or bounds_reader.read_total(arg) != (minimum, maximum):
        raise AssertionError(f"Declared count differs from the fixture range {minimum}..{maximum}")


def compare(predictions, exits):
    for n, (guess, code) in enumerate(zip(predictions, exits, strict=True)):
        if guess is not None and guess != (code == 0):
            raise AssertionError(f"count {n}: predicted {guess}, observed exit {code}")


def check_usage(result, ids, maximum, *, minimum=1):
    message = catalog_arity.usage_message(result, ids)
    if not ids and "accepts between" not in message:
        return catalog_arity.check_usage(result, ids)
    markers = [f"accepts between {minimum} and {maximum} arg(s), received {len(ids)}",
               f"id count out of range, received {len(ids)}"]
    if minimum == maximum == 2:
        verb = "was" if len(ids) == 1 else "were"
        markers.append(f"2 values required for '<ID> <ID>' but {len(ids)} {verb} provided")
    if maximum is not None and len(ids) > maximum:
        extra = ids[maximum]
        markers.extend((f"unexpected argument '{extra}' found",
                        f"unexpected value '{extra}' for '<ID>...' found"))
    if not any(marker in message for marker in markers):
        raise AssertionError(f"Unrelated count failure for {ids}: {message}")


def exercise(work, language, *, observe=None):
    adapter = ADAPTERS[language]
    project, _ = initialize(work, "py" if language == "python" else language, adapter, "next")
    adapter.customize(project)
    records = project / "customers.txt"
    records.write_bytes(b"123\n")
    cases = ([], ["456"], ["456", "789"], ["456", "789", "321"],
             ["bad"], ["456", "bad"], ["bad", "789"], ["456", "789", "bad"])
    bits, maxima = {}, {}
    for mode, minimum, maximum in variants(project, language):
        program = adapter.build(project)

        def invoke(args):
            return run(project, *program, *args, check=False, redirect_log=False)

        catalog = check_json(invoke(["--output", "json", "catalog"]), "catalog")["data"]
        check_counts(catalog)
        if observe is not None:
            observe(mode, catalog)
        predictions = {"bounds": ask(catalog)}
        # The original bit reader assumes one ID is enough. Keep that
        # comparison separate from the trial that varies the minimum.
        if mode != "pair":
            bits[mode] = bit_view(catalog)
            predictions["bit"] = ask(bits[mode])
        if maximum == 2 or mode == "append":
            maxima[mode] = maximum_view(catalog)
            predictions["maximum"] = ask(maxima[mode])
        for kind, guesses in predictions.items():
            print(mode, kind, json.dumps(guesses), flush=True)
        if mode == "single":
            validate_from_catalog(catalog, records, invoke)
        exits = catalog_arity.check_cases(
            invoke, records, cases, maximum,
            lambda result, ids: check_usage(result, ids, maximum, minimum=minimum),
            minimum=minimum,
        )
        print(mode, "exits", exits, flush=True)
        if mode == "append":
            if any(guesses is not None for guesses in predictions.values()):
                raise AssertionError("Per-occurrence range leaked as a total")
            check_append(catalog, exits)
            continue
        check_declaration(catalog, maximum, minimum=minimum)
        for kind, guesses in predictions.items():
            if guesses is None or (kind == "bounds" and None in guesses):
                raise AssertionError(f"Missing experimental {kind} metadata")
            compare(guesses, exits[:4])
    print("bounded and unlimited share the same bit catalog", bits["bounded"] == bits["unlimited"])
    print("bounded and pair share the same maximum catalog", maxima["bounded"] == maxima["pair"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=ADAPTERS)
    with tempfile.TemporaryDirectory() as work:
        exercise(Path(work), parser.parse_args().language)
