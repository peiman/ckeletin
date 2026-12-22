"""Fresh reader for the three invoice forms. Only the catalog arrives on stdin."""

import json
import sys


def slot(catalog):
    parent, = [c for c in catalog["commands"] if c["name"] == "invoice"]
    leaf, = [c for c in parent["commands"] if c["name"] == "validate"]
    if "positional_args" not in leaf:
        return None
    arg, = leaf["positional_args"]
    if arg["name"] != "id" or arg["required"] is not True:
        raise ValueError("Expected a required ID")
    return arg


def predict(catalog):
    arg = slot(catalog)
    if arg is None:
        return None
    if "repeatable" in arg:
        bit = arg["repeatable"]
        if type(bit) is not bool or "value_count" in arg:
            raise ValueError("Expected one repeatability bit")
        # All three fixture forms admit one ID and contiguous counts.
        # A second ID is enough to show repetition. A third is undecided.
        return [False, True, bit, None if bit else False]
    if "value_count" not in arg:
        return None
    count = arg["value_count"]
    if not isinstance(count, dict) or set(count) != {"min", "max"}:
        raise ValueError("Expected explicit bounds")
    low, high = count["min"], count["max"]
    if type(low) is not int or low < 1 or (high is not None and (type(high) is not int or high < low)):
        raise ValueError("Invalid bounds for a required ID")
    return [low <= n and (high is None or n <= high) for n in range(4)]


if __name__ == "__main__":
    print(json.dumps(predict(json.load(sys.stdin))))
