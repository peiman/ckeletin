"""Opt-in AGENT-006 trial. Replay both rules through the unmodified Go catalog types."""

import argparse
import json
import tempfile
from pathlib import Path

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


def replay(work, reader, catalog):
    baseline = without_group(catalog)
    decoded, strict = [], []
    for view in (baseline, catalog):
        data = json.dumps(view)
        result = json.loads(run(work, reader, stdin=data).stdout)
        check_core(view, result)
        decoded.append(result)
        probe = run(work, reader, "strict", stdin=data, check=False)
        if probe.returncode and (probe.returncode != 1 or not probe.stderr.startswith("json: unknown field ")):
            raise AssertionError(f"Unexpected strict reader failure: {probe.stderr}")
        strict.append(probe.stderr.strip() or "accepted")

    if decoded[0] != decoded[1]:
        raise AssertionError("New metadata changed what the existing reader sees")
    if ask(baseline) is not None or ask(decoded[1]) is not None:
        raise AssertionError("A missing or discarded group must leave the rule unknown")
    expected = arguments(catalog)
    if any(arguments(view) != expected for view in (baseline, *decoded)):
        raise AssertionError("Existing lookup or invoice arguments changed")
    print("Core and arguments preserved, group lost on round trip", "strict", *strict, sep=" | ")


def trial(work, language):
    # Keep the reader separate from the disposable producer, including for Go.
    source = work / "reader"
    source.mkdir()
    module = unpack(source, "go", "next")
    reader = source / "read.exe"
    run(module, "go", "build", "-o", reader, Path(__file__).parent / "consumer/catalog_reader.go")
    for policy, catalog in zip(("exactly-one", "at-most-one"), exercise(work, language), strict=True):
        print(language, policy, end=" ")
        replay(work, reader, catalog)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=INSTALL)
    with tempfile.TemporaryDirectory() as tmp:
        trial(Path(tmp), parser.parse_args().language)
