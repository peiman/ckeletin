"""AGENT-001 and AGENT-003. Challenge the native guards without trusting publisher commands."""

from pathlib import Path
import re
import sys
import tempfile

import pytest

from scripts.evidence import provider_guides, universal_guide
from .consumer.project import run, unpack

PYTHON_CHECK = """
from pathlib import Path
from framework.checks.agents import find_agent_violations

errors = find_agent_violations(Path.cwd())
if errors:
    raise SystemExit("\\n".join(errors))
print("find_agent_violations passed")
"""
# A successful command that selected zero tests is inconclusive.
GUARDS = {
    "go": (["go", "test", "-count=1", "-v", "./test/conformance", "-run", "^TestProviderGuides$"],
           "PASS: TestProviderGuides", "AGENT-003"),
    "rust": (["cargo", "test", "--locked", "-p", "ckeletin-conform", "--test", "provider_guides",
              "provider_guides_point_to_project_guide", "--", "--exact"],
             "provider_guides_point_to_project_guide ... ok", "AGENT-003"),
    "python": ([sys.executable, "-c", PYTHON_CHECK], "find_agent_violations passed",
               "does not reference AGENTS.md"),
}


# Keep these commands independent of the mapping in the source under test.
UNIVERSAL = {
    "go": (["go", "test", "-count=1", "-v", "./test/conformance", "-run", "^TestUniversalGuide$"],
           "PASS: TestUniversalGuide", "AGENT-001"),
    "rust": (["cargo", "test", "--locked", "-p", "cli", "--test", "universal_guide",
              "universal_guide_is_present", "--", "--exact"],
             "universal_guide_is_present ... ok", "AGENT-001"),
    "python": ([sys.executable, "-c", PYTHON_CHECK], "find_agent_violations passed", "AGENTS.md is empty"),
}


def challenge_universal(language, root):
    path = root / "AGENTS.md"
    baseline = universal_guide(root)
    if baseline["status"] != "partial":
        raise RuntimeError(f"Cannot challenge original AGENTS.md: {baseline['reason']}")
    original = path.read_bytes()
    # Change headings only. Retain the actual project instructions.
    retitled = original
    for old, new in [(b"Purpose", b"Overview"), (b"Commands", b"Usage"), (b"Troubleshooting", b"Debugging")]:
        retitled = re.sub(rb"(?im)^(#+ +)" + old + rb" *$", rb"\1" + new, retitled)
    try:
        for case, content, valid in [
            ("original", original, True),
            ("missing", None, False),
            ("empty", b"", False),
            ("whitespace", " \t\r\n\u00a0\u2003".encode(), False),
            ("retitled", retitled, True),
            ("restored", original, True),
        ]:
            if case == "retitled" and retitled == original:
                continue  # These titles are optional.
            if content is None:
                path.unlink()
            else:
                path.write_bytes(content)
            observed = universal_guide(root)
            if observed["status"] != ("partial" if valid else "failed"):
                raise AssertionError(f"{case}: unexpected family observation {observed}")
            result = run(root, *UNIVERSAL[language][0], check=False)
            confirm(language, result, valid, universal=True, missing=content is None)
            print("AGENT-001", language, case, "accepted" if valid else "refused", flush=True)
    finally:
        path.write_bytes(original)


def confirm(language, result, valid, *, universal=False, missing=False):
    _, success, reason = (UNIVERSAL if universal else GUARDS)[language]
    if universal and language == "python" and missing:
        reason = "AGENTS.md is missing"
    name = "AGENTS.md" if universal else "CLAUDE.md"
    output = result.stdout + result.stderr
    if valid:
        if result.returncode or success not in output:
            raise RuntimeError(f"Native {name} control did not pass: {output[-1000:]}")
    elif not result.returncode:
        raise AssertionError(f"Native guard accepted a broken {name} control")
    elif result.returncode < 0 or reason not in output or name not in output:
        raise RuntimeError(f"Cannot attribute refusal to {name}: {output[-1000:]}")


def challenge(language, root):
    path = root / "CLAUDE.md"
    original = path.read_bytes()
    try:
        for case, content, valid in [
            ("original", original, True),
            ("reference", b'Read [Guide][project].\n\n[project]: <./AGENTS.md> "Guide"\n', True),
            ("wrong destination", b"[AGENTS.md](retired.md)\n", False),
            ("mixed", b"@AGENTS.md\n[AGENTS.md](retired.md)\n", False),
            ("restored", original, True),
        ]:
            path.write_bytes(content)
            observed = provider_guides(root)
            if observed["status"] != ("partial" if valid else "failed"):
                raise AssertionError(f"{case}: unexpected family observation {observed}")
            confirm(language, run(root, *GUARDS[language][0], check=False), valid)
            print("AGENT-003", language, case, "accepted" if valid else "refused", flush=True)
    finally:
        path.write_bytes(original)


@pytest.mark.parametrize("language", GUARDS)
def test_provider_guides(tmp_path, language):
    root = unpack(tmp_path, "py" if language == "python" else language, "next")
    challenge_universal(language, root)
    challenge(language, root)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        test_provider_guides(Path(work), sys.argv[1])
