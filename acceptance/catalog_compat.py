"""Opt-in AGENT-006 trial. Replay groups or invoice counts through the pinned Go types."""

import argparse
import json
import tempfile
from copy import deepcopy
from pathlib import Path

from . import bounds_reader, catalog_bounds
from .catalog_alternatives import calls
from .catalog_groups import INSTALL, ask, exercise, without_group, without_switch
from .consumer.project import run, unpack
from .inventory import invoice_call


def core(node, *, root=True):
    flags = node["global_flags" if root else "flags"]
    return [
        node["name"], node["description"],
        [[f["long"], f["required"], f["takes_value"]] for f in flags],
        [core(child, root=False) for child in node["commands"]],
    ]


def check_core(original, decoded):
    # Compare against the source, too. Two equally lossy reads can agree.
    if json.dumps(core(original)) != json.dumps(core(decoded)):
        raise AssertionError("Reader changed the catalog core")


def arguments(catalog):
    # The original lookup planner only takes the two value flags. Check the
    # switch before projecting it out. The invoice planner sees the whole tree.
    return calls(without_switch(catalog)), invoice_call(catalog, {"id": "456"})


def read(work, reader, view):
    data = json.dumps(view)
    result = json.loads(run(work, reader, stdin=data).stdout)
    check_core(view, result)
    probe = run(work, reader, "strict", stdin=data, check=False)
    if probe.returncode:
        if probe.returncode != 1 or probe.stdout or not probe.stderr.startswith("json: unknown field "):
            raise AssertionError(f"Unexpected strict reader failure: {probe.stderr}")
        return result, probe.stderr.strip()
    if probe.stderr or json.loads(probe.stdout) != result:
        raise AssertionError("Strict and default readers disagree")
    return result, "accepted"


def replay(work, reader, catalog):
    baseline = without_group(catalog)
    decoded, strict = zip(*(read(work, reader, view) for view in (baseline, catalog)))
    if decoded[0] != decoded[1]:
        raise AssertionError("New metadata changed what the existing reader sees")
    if ask(baseline) is not None or ask(decoded[1]) is not None:
        raise AssertionError("A missing or discarded group must leave the rule unknown")
    expected = arguments(catalog)
    if any(arguments(view) != expected for view in (baseline, *decoded)):
        raise AssertionError("Existing lookup or invoice arguments changed")
    print("Core and arguments preserved, group lost on round trip", "strict", *strict, sep=" | ")


def without_count(catalog):
    baseline = deepcopy(catalog)
    bounds_reader.slot(baseline).pop("value_count", None)
    return baseline


def check_count(original, decoded, *, preserve=False):
    """Distinguish binding a known value from knowing the parser will accept it."""
    check_core(original, decoded)
    if preserve and json.dumps(original, sort_keys=True) != json.dumps(decoded, sort_keys=True):
        raise AssertionError("Lossy JSON forwarding")
    before, after = bounds_reader.slot(original), bounds_reader.slot(decoded)
    if before is None or after is None:
        raise AssertionError("Missing invoice ID in compatibility trial")
    if "value_count" in after and (
        "value_count" not in before or after["value_count"] != before["value_count"]
    ):
        raise AssertionError("Reader invented or changed an invoice range")
    if invoice_call(original, {"id": "456"}) != invoice_call(decoded, {"id": "456"}):
        raise AssertionError("Existing invoice arguments changed")
    predictions = catalog_bounds.ask(decoded)
    if "value_count" not in after and predictions is not None:
        raise AssertionError("Discarded range must leave the count unknown")
    return predictions


def replay_count(work, reader, mode, catalog):
    baseline = without_count(catalog)
    old, strict_before = read(work, reader, baseline)
    typed, strict_after = read(work, reader, catalog)
    check_count(baseline, old)
    guesses = check_count(catalog, typed)
    if without_count(typed) != old:
        raise AssertionError("Adding the count changed other decoded fields")
    forwarded = json.loads(run(work, reader, "forward", stdin=json.dumps(catalog)).stdout)
    kept = check_count(catalog, forwarded, preserve=True)
    if kept != catalog_bounds.ask(catalog):
        raise AssertionError("Forwarding changed the count predictions")

    # A previous extension can fail first. Add just the range to a catalog
    # already re-encoded by these types to isolate the new field.
    isolated = "absent"
    arg = bounds_reader.slot(catalog)
    if "value_count" in arg:
        _, control = read(work, reader, old)
        if control != "accepted":
            raise AssertionError("Strict reader rejected its own baseline")
        isolated_view = deepcopy(old)
        bounds_reader.slot(isolated_view)["value_count"] = arg["value_count"]
        _, isolated = read(work, reader, isolated_view)
    print(mode, "typed", json.dumps(guesses), "forwarded", json.dumps(kept),
          "strict", strict_before, strict_after, "isolated", isolated, sep=" | ", flush=True)


def build_reader(work):
    # Keep the reader separate from the disposable producer, including for Go.
    source = work / "reader"
    source.mkdir()
    module = unpack(source, "go", "next")
    reader = source / "read.exe"
    run(module, "go", "build", "-o", reader, Path(__file__).parent / "consumer/catalog_reader.go")
    return reader


def trial(work, language, *, counts=False):
    reader = build_reader(work)
    if counts:
        def observe(mode, catalog):
            replay_count(work, reader, mode, catalog)

        return catalog_bounds.exercise(work, language, observe=observe)
    for policy, catalog in zip(("exactly-one", "at-most-one"), exercise(work, language), strict=True):
        print(language, policy, end=" ")
        replay(work, reader, catalog)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=INSTALL)
    parser.add_argument("--counts", action="store_true", help="Replay positional counts instead of flag groups")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        trial(Path(tmp), args.language, counts=args.counts)
