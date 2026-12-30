"""Credit needs a complete, unambiguous observation from the selected run."""

from copy import deepcopy

import pytest

from scripts.evidence import assess
from scripts.family_health import outcome


def test_catalog_verification_requires_both_observations(tmp_path):
    rule = "CKSPEC-AGENT-006"
    spec = {"requirements": [{"id": rule, "level": "SHOULD"}], "content_sha256": "a" * 64}
    steps = [
        dict(name=name, conclusion=state) for name, state in [
            ("Check generated machine mode", "success"),
            ("Record AGENT-006 verification", "success"),
            ("Record AGENT-006 partial evidence", "skipped"),
            ("Record AGENT-006 violation", "skipped"),
            ("Record OUT-002 violation", "skipped"),
            ("Record OUT-003 violation", "skipped"),
            ("Confirm lifecycle cases", "success"),
        ]
    ]

    def grade(rows, lang="rust", attempt=2):
        name = f"Consumer ({lang})"
        job = dict(name=name, steps=rows, run_id=41, run_attempt=attempt, id=1,
                   status="completed", conclusion="success")
        trace = outcome([job], name, 41, 2)
        return assess(lang, tmp_path, spec, trace)["requirements"][rule]["status"]

    assert grade(steps) == "verified"
    for index, row in enumerate(steps):
        assert grade(steps[:index] + steps[index+1:]) != "verified"
        assert grade(steps + [row]) != "verified"
        stale = deepcopy(steps)
        stale[index]["conclusion"] = "skipped" if row["conclusion"] == "success" else "success"
        assert grade(stale) != "verified"
    assert grade(steps, attempt=1) != "verified"
    assert grade(steps, lang="go") != "verified"
    assert grade(steps, lang="python") != "verified"


@pytest.mark.parametrize("change", ["extra", "missing", "duplicate", "type", "owner", "description", "exit"])
def test_surface_mismatches_are_observed(change):
    from acceptance.catalog_fidelity import compare
    from acceptance.inventory import CatalogViolation

    flag = dict(long="label", required=False, takes_value=True)
    child = dict(name="ping", description="Ping", commands=[], flags=[flag])
    want = dict(name="demo", description="Test", global_flags=[], commands=[child],
                parser_exits=[dict(path=[], flags=[dict(flag, long="help")], commands=[])])
    got = deepcopy(want)
    compare(want, got)
    flags = got["commands"][0]["flags"]
    if change == "extra":
        got["commands"].append(dict(child, name="ghost"))
    elif change == "missing":
        flags.clear()
    elif change == "duplicate":
        flags.append(flag)
    elif change == "type":
        flags[0]["required"] = 0
    elif change == "owner":
        got["global_flags"].append(flags.pop())
    elif change == "description":
        got["description"] = "Other"
    else:
        got["parser_exits"][0]["path"] = ["ping"]
    with pytest.raises(CatalogViolation):
        compare(want, got)
    compare(want, deepcopy(want))
