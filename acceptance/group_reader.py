"""Experimental catalog-only caller for a lookup pair and an optional switch."""

import json
import sys
from itertools import combinations


def predict(catalog):
    """Return a truth table keyed by the supplied flags, or None for unknown."""
    command, = [c for c in catalog["commands"] if c["name"] == "lookup"]
    flags = command["flags"]
    names = [f["long"] for f in flags]
    if (len(names) not in (1, 2, 3) or not all(isinstance(n, str) and n and n.split() == [n] for n in names)
            or len(set(names)) != len(names)
            or any(f["required"] is not False or not isinstance(f["takes_value"], bool) for f in flags)):
        raise ValueError("Expected distinct, individually optional flags")
    values = {f["long"] for f in flags if f["takes_value"]}
    if "exclusive_groups" not in command and len(values) == 1 and len(flags) <= 2:
        return None  # Another input might have been omitted.
    if len(values) != 2:
        raise ValueError("Expected two values and at most one switch")
    if "exclusive_groups" not in command:
        return None
    groups = command["exclusive_groups"]
    if not isinstance(groups, list) or len(groups) != 1 or not isinstance(groups[0], dict):
        raise ValueError("Expected one exclusive group")
    group = groups[0]
    members = group.get("flags")
    required = group.get("required")
    if (not isinstance(required, bool) or not isinstance(members, list)
            or not all(isinstance(n, str) for n in members) or sorted(members) != sorted(values)):
        raise ValueError("Expected an explicit group rule over the two input flags")
    table = {}
    for size in range(len(names) + 1):
        for selection in combinations(sorted(names), size):
            count = len(set(members).intersection(selection))
            table[" ".join(selection)] = count == 1 or (not required and count == 0)
    return table


if __name__ == "__main__":
    print(json.dumps(predict(json.load(sys.stdin)), sort_keys=True))
