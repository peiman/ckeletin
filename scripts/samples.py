"""Bind a bounded observation to its exact source. Never execute publisher instructions."""
import hashlib
import re
from pathlib import Path

from acceptance.guide_task import CASES, FAILURES, instruction, spelling
from .aggregate_conformance import parse_report


DIRECTORY = Path(__file__).resolve().parents[1] / "acceptance/consumer/samples"
# Parent, first commit with the fix, implementation and regression.
CHANGES = {
    "go": ("d2214a5765d815431fa0bbd23db400b124eb44e7", "a25f331017216e927e8855e18407dd7402bada29",
           ".ckeletin/scripts/config-keys/main.go", ".ckeletin/scripts/config-keys/main_test.go"),
    "py": ("de3fc2e499841890a5e590e47119e7d7ef236d71", "911bffcdd6e86e2fd3330721d0ddf8c44f8075d0",
           "framework/checks/layers.py", "tests/test_layers.py"),
    "rust": ("d0363b28b953a1ec88a0101ce1a75cd329c22b28", "32bbb6cf8af49c8f8db71fa5a8d656c67b1a6652",
             "crates/cli/tests/entry_boundary.rs", "crates/cli/tests/entry_boundary.rs"),
}


# Require the specific behavioral observations. A compiler error is not a red test.
PY_CASE = "tests/test_layers.py::LayersTest::test_framework_importing_logic_is_broken"
RUST_CASE = "catches_work_inside_the_entry"
SIGNALS = {
    "py": ({"exit": 1, "observed": ["AssertionError: Lists differ: [] !=",
                                   "forbidden framework import app.logic.greeting", "FAILED " + PY_CASE]},
           {"exit": 0, "observed": [PY_CASE + " PASSED", "1 passed"]}),
    "rust": ({"exit": 101, "observed": ["assertion failed: bootstrap_only(&entry)",
                                       "test " + RUST_CASE + " ... FAILED"]},
             {"exit": 0, "observed": ["test " + RUST_CASE + " ... ok"]}),
    "go": ({"exit": 0, "observed": ["Config constants are up-to-date"]},
           {"exit": 201, "observed": ["cmd/ping.go:29:60: use a generated config.Key constant"]}),
}


def probe_digest():
    path = Path(__file__).resolve().parents[1] / "acceptance/change_sample.py"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def guide(lang, root, pin, record):
    """Match the command, guide, probe and ordered results of the isolated trial."""
    try:
        narrow, full, relative, source = CASES[lang]
        text = (root / "AGENTS.md").read_bytes()
        command, line = instruction(text, full)
        steps = record["steps"]
        if not isinstance(steps, list) or len(steps) != 3:
            return False
        for step, stage in zip(steps, ("subset", "planted", "restored")):
            code = step["code"]
            if type(code) is not int or step["stage"] != stage or step["found"] is not (stage == "planted"):
                return False
            if code != (FAILURES[lang][0] if stage == "planted" else 0):
                return False
        return (record["pin"] == pin and record["command"] == command
                and record["path"] == relative and record["subset"] == spelling(narrow)
                and type(record["line"]) is int and record["line"] == line
                and record["sha256"] == hashlib.sha256(text).hexdigest()
                and record["probe_sha256"] == hashlib.sha256(source.encode()).hexdigest())
    except (OSError, KeyError, TypeError, ValueError):
        return False


def change(lang, root, pin, record, fetch):
    """Require the sampled change, both files and ancestry in this source."""
    parent, commit, implementation, test = CHANGES[lang]
    try:
        if (record["pin"] != pin or record["commit"] != commit or record["parent"] != parent
                or record["probe_sha256"] != probe_digest()):
            return False
        red, green = SIGNALS[lang]
        stages = record["stages"]
        if stages != {"parent": red, "commit": green, "current": green}:
            return False
        if any(type(stage["exit"]) is not int for stage in stages.values()):
            return False
        files = {path: hashlib.sha256((root / path).read_bytes()).hexdigest()
                 for path in {implementation, test}}
        if files != record["files"]:
            return False
        entry = fetch(f"ckeletin-{lang}/commits/{commit}")
        history = fetch(f"ckeletin-{lang}/compare/{commit}...{pin}")
        return (entry["sha"] == commit and [p["sha"] for p in entry["parents"]] == [parent]
                and files.keys() <= {f["filename"] for f in entry["files"]}
                and history["status"] in ("ahead", "identical")
                and history["merge_base_commit"]["sha"] == commit)
    except (OSError, KeyError, TypeError, ValueError):
        return False


def recorded(lang, root, pin, fetch):
    def load(kind):
        try:
            return parse_report((DIRECTORY / f"{lang}-{kind}.json").read_bytes())
        except (OSError, ValueError):
            return None

    if lang not in CHANGES or not isinstance(pin, str) or not re.fullmatch("[0-9a-f]{40}", pin):
        return {}
    return {"guide_sample": guide(lang, root, pin, load("guide")),
            "change_sample": change(lang, root, pin, load("change"), fetch)}
