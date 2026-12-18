"""Native report generators and their declaration sources."""

import json
from pathlib import Path
import re
import sys
import tomllib

import yaml

from .project import environment, run

COMMANDS = {
    "go": ("task", "generate:conformance-report"),
    "rust": ("just", "conform-report"),
    "python": (sys.executable, "-m", "framework.conform", "--write"),
}
FILES = {"go": "conformance-mapping.yaml", "rust": "conformance-mapping.toml", "python": "framework/mapping.py"}
LIVE = "https://raw.githubusercontent.com/peiman/ckeletin/main/spec/requirements.json"


def patch(language, original, target, changes):
    if language == "python":
        return original + f"\nCLAIMS[{target!r}].update({changes!r})\n"
    if language == "go":
        mapping = yaml.safe_load(original)
        mapping["requirements"][target].update(changes)
        return yaml.safe_dump(mapping, sort_keys=False)
    # This one TOML table contains only strings and arrays of strings.
    title = f"[requirements.{target}]"
    before, rest = original.split(title)
    _, after = rest.split("\n[", 1)
    fields = tomllib.loads(original)["requirements"][target] | changes
    table = "\n".join(f"{key} = {json.dumps(value)}" for key, value in fields.items())
    return f"{before}{title}\n{table}\n\n[{after}"


def prepare(root, language):
    # Keep every real requirement and anchor. Substitute the expensive
    # mapped commands so the probe isolates the gate from their toolchains.
    if language == "go":
        path = root / FILES[language]
        data = yaml.safe_load(path.read_text())
        for row in data["requirements"].values():
            if row.get("checks"):
                row["checks"] = ["test -f go.mod"]
        path.write_text(yaml.safe_dump(data, sort_keys=False))
    elif language == "rust":
        path = root / FILES[language]
        path.write_text(re.sub(r'^checks = \[".*\]$', 'checks = ["test -f Cargo.toml"]',
                               path.read_text(), flags=re.MULTILINE))
    if language in {"go", "rust"}:
        run(root, *COMMANDS[language])


def reference_environment(root, work):
    curl = work / "curl"
    curl.write_text(f'#!/bin/sh\ncase "$*" in *"{LIVE}") ;; *) exit 2 ;; esac\n'
                    'touch "$PROBE/fetched"\ncat "$PROBE/live.json"\n')
    curl.chmod(0o755)
    env = environment(root)
    env.update(PROBE=str(work), PATH=f"{work}:{Path(sys.executable).parent}:{env['PATH']}",
               CKELETIN_REQUIRE_REFERENCE="1")
    return env
