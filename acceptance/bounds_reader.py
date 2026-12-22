"""Fresh reader for the invoice forms. Only the catalog arrives on stdin."""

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


def read_total(arg):
    """Missing metadata is unknown. Only an explicit null maximum is unbounded."""
    if "value_count" not in arg:
        return None
    count = arg["value_count"]
    if not isinstance(count, dict) or not {"min", "max"} <= count.keys():
        raise ValueError("Expected explicit bounds")
    low, high = count["min"], count["max"]
    if type(low) is not int or low < 1 or (high is not None and (type(high) is not int or high < low)):
        raise ValueError("Invalid bounds for a required positional")
    return low, high


def predict(catalog):
    arg = slot(catalog)
    if arg is None:
        return None
    if "max_values" in arg:
        high = arg["max_values"]
        if type(high) is not int or high < 1 or "value_count" in arg or "repeatable" in arg:
            raise ValueError("Expected only a finite maximum")
        # A required slot excludes zero. The maximum is attainable.
        # Counts strictly between them need a minimum to decide.
        return [False if n == 0 or n > high else True if n == high else None for n in range(4)]
    if "repeatable" in arg:
        bit = arg["repeatable"]
        if type(bit) is not bool or "value_count" in arg:
            raise ValueError("Expected one repeatability bit")
        # The three bit-comparison forms admit one ID and contiguous counts.
        # A second ID is enough to show repetition. A third is undecided.
        return [False, True, bit, None if bit else False]
    total = read_total(arg)
    if total is None:
        return None
    low, high = total
    return [low <= n and (high is None or n <= high) for n in range(4)]


if __name__ == "__main__":
    print(json.dumps(predict(json.load(sys.stdin))))
