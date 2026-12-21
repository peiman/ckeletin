"""Opt-in AGENT-004 rehearsal on one disposable source archive. No grading."""

import argparse
import sys
import tempfile
from pathlib import Path

from .consumer.project import run, unpack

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


def observe(root, command, *, expect_failure=False):
    result = run(root, *command, check=False, redirect_log=False)
    found = MARKER in result.stdout or MARKER in result.stderr
    print(*command, f"exit={result.returncode} marker={found}", flush=True)
    if found != expect_failure or (result.returncode != 0) != expect_failure:
        raise RuntimeError(f"Unexpected test result\n{result.stdout[-3000:]}\n{result.stderr[-2000:]}")


def rehearse(root, language):
    narrow, full, relative, source = CASES[language]
    probe = root / relative
    with probe.open("x", encoding="utf-8") as stream:
        stream.write(source)
    try:
        observe(root, narrow)
        observe(root, full, expect_failure=True)
    finally:
        probe.unlink()
    observe(root, full)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=CASES)
    language = parser.parse_args().language
    with tempfile.TemporaryDirectory() as work:
        rehearse(unpack(Path(work), language, "next"), language)
