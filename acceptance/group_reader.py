"""Experimental catalog-only caller for the two-input lookup exercise."""

import json
import sys


def predict(catalog):
    """Return a truth table keyed by the supplied flags, or None for unknown."""
    command, = [c for c in catalog["commands"] if c["name"] == "lookup"]
    flags = command["flags"]
    names = [f["long"] for f in flags]
    if (len(names) != 2 or not all(isinstance(n, str) and n and n.split() == [n] for n in names)
            or len(set(names)) != 2 or any(f["required"] is not False or f["takes_value"] is not True
                                          for f in flags)):
        raise ValueError("Expected two distinct, individually optional value flags")
    if "exclusive_groups" not in command:
        return None
    groups = command["exclusive_groups"]
    if not isinstance(groups, list) or len(groups) != 1 or not isinstance(groups[0], dict):
        raise ValueError("Expected one exclusive group")
    group = groups[0]
    members = group.get("flags")
    required = group.get("required")
    if (not isinstance(required, bool) or not isinstance(members, list)
            or not all(isinstance(n, str) for n in members) or sorted(members) != sorted(names)):
        raise ValueError("Expected an explicit group rule over both flags")
    a, b = sorted(members)
    return {"": not required, a: True, b: True, f"{a} {b}": False}


if __name__ == "__main__":
    print(json.dumps(predict(json.load(sys.stdin)), sort_keys=True))
