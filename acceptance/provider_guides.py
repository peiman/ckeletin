"""AGENT-003. Challenge the native guard without trusting publisher commands."""

from pathlib import Path
import sys
import tempfile

import pytest

from scripts.evidence import provider_guides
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


def confirm(language, result, valid):
    _, success, reason = GUARDS[language]
    output = result.stdout + result.stderr
    if valid:
        if result.returncode or success not in output:
            raise RuntimeError(f"Native provider control did not pass: {output[-1000:]}")
    elif not result.returncode:
        raise AssertionError("Native guard accepted a broken provider pointer")
    elif reason not in output or "CLAUDE.md" not in output:
        raise RuntimeError(f"Cannot attribute refusal to the broken guide: {output[-1000:]}")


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
    challenge(language, unpack(tmp_path, "py" if language == "python" else language, "next"))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        test_provider_guides(Path(work), sys.argv[1])
