"""Opt-in AGENT-004 rehearsal on one disposable source archive. Record one tested instruction."""

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

from markdown_it import MarkdownIt

from .consumer.project import PINS, run, unpack

MARKER = "GUIDE_TRIAL_004"
# Review these examples against the guide at the selected pin. Never execute Markdown.
CASES = {
    "go": (
        ("go", "test", "./internal/config/commands"), ("task", "test"),
        ".ckeletin/scripts/scaffold/guide_trial_test.go",
        'package main\n\nimport "testing"\n\nfunc TestGuideTrial(t *testing.T) { t.Fatal("GUIDE_TRIAL_004") }\n',
    ),
    "rust": (
        ("cargo", "test", "-p", "domain"), ("just", "test"),
        "crates/cli/tests/aaa_guide_trial.rs",
        '#[test]\nfn guide_trial() {\n    panic!("GUIDE_TRIAL_004");\n}\n',
    ),
    "py": (
        (sys.executable, "-m", "pytest", "tests/test_docs.py"), (sys.executable, "-m", "pytest"),
        "tests/test_aaa_guide_trial.py",
        'def test_guide_trial():\n    assert False, "GUIDE_TRIAL_004"\n',
    ),
}


FAILURES = {
    "go": (201, f"guide_trial_test.go:5: {MARKER}"),
    "py": (1, f"AssertionError: {MARKER}"),
    "rust": (101, "panicked at crates/cli/tests/aaa_guide_trial.rs:3:5:"),
}


def observe(root, language, command, stage):
    result = run(root, *command, check=False, redirect_log=False)
    output = result.stdout + result.stderr
    found = MARKER in output
    print(*command, f"exit={result.returncode} marker={found}", flush=True)
    planted = stage == "planted"
    code, diagnostic = FAILURES[language]
    if (result.returncode != (code if planted else 0) or found != planted
            or (planted and diagnostic not in output)):
        raise RuntimeError(f"Unexpected test result\n{result.stdout[-3000:]}\n{result.stderr[-2000:]}")
    return {"stage": stage, "code": result.returncode, "found": found}


def spelling(args):
    return " ".join("python" if arg == sys.executable else arg for arg in args)


def instruction(guide, full):
    command = spelling(full)
    body = guide.decode("utf-8")
    hidden = {line for token in MarkdownIt().parse(body) if token.type == "html_block" and token.map
              for line in range(*token.map)}
    for line, text in enumerate(body.splitlines(), 1):
        if line - 1 not in hidden and (text == command or text.startswith(f"Run `{command}`.")):
            return command, line
    raise ValueError(f"Review AGENTS.md before recording {command}")


def rehearse(root, language, record=None):
    narrow, full, relative, source = CASES[language]
    if record is not None:
        guide = (root / "AGENTS.md").read_bytes()
        command, line = instruction(guide, full)
    probe = root / relative
    with probe.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(source)
    try:
        steps = [observe(root, language, narrow, "subset"), observe(root, language, full, "planted")]
    finally:
        probe.unlink()
    steps.append(observe(root, language, full, "restored"))
    if record is not None:
        if guide != (root / "AGENTS.md").read_bytes():
            raise ValueError("AGENTS.md changed during rehearsal")
        result = {
            "pin": PINS[language]["next"], "sha256": hashlib.sha256(guide).hexdigest(),
            "command": command, "line": line, "subset": spelling(narrow), "path": relative,
            "probe_sha256": hashlib.sha256(source.encode()).hexdigest(),
            "steps": steps,
        }
        record.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=CASES)
    parser.add_argument("--record", type=Path, help="Write the pinned result after successful restoration")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        rehearse(unpack(Path(work), args.language, "next"), args.language, args.record)
