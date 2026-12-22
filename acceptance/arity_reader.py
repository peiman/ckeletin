"""Read only the invoice catalog. Positions in each prediction mean zero, one and two IDs."""

import json
import sys


def predict(catalog):
    parent, = [c for c in catalog["commands"] if c["name"] == "invoice"]
    leaf, = [c for c in parent["commands"] if c["name"] == "validate"]
    args = leaf.get("positional_args")
    if args is None:
        return None
    arg, = args
    if arg["name"] != "id" or arg["required"] is not True:
        raise ValueError("Expected the fixture's required ID")
    # Required rules out zero. It does not say whether one is enough
    # or two is too many. Also test the stronger assumption below.
    return {"required_only": [False, None, None], "one_slot_one_value": [False, True, False]}


if __name__ == "__main__":
    print(json.dumps(predict(json.load(sys.stdin))))
