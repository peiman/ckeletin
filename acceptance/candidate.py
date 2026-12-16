"""Run the shared suite against the checked-out head of an implementation PR."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from .consumer.project import PINS, git, run

REPOS = {"peiman/ckeletin-" + name: name for name in ("go", "rust", "py")}


def archive(root: Path, language: str, sha: str, cache: Path) -> None:
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("candidate must be a full lowercase commit ID")
    if not (root / ".git").exists() or git(root, "rev-parse", "HEAD") != sha:
        raise ValueError("checkout does not match the candidate commit")
    run(
        root,
        "git",
        "archive",
        "--format=tar.gz",
        f"--prefix=ckeletin-{language}-{sha}/",
        "--output",
        cache / f"{sha}.tar.gz",
        sha,
    )


def main(args):
    suite = args[3] if len(args) == 4 else "lifecycle"
    if len(args) not in (3, 4) or args[0] not in REPOS or suite not in ("lifecycle", "native"):
        print(
            "consumer acceptance: expected a supported implementation repository, commit, checkout and optional lifecycle or native suite",
            file=sys.stderr,
        )
        return 2
    repo, sha, checkout = args[:3]
    language = REPOS[repo]
    with tempfile.TemporaryDirectory() as work:
        try:
            archive(Path(checkout).resolve(), language, sha, Path(work))
        except (ValueError, AssertionError, OSError, subprocess.SubprocessError) as error:
            print(f"consumer candidate rejected: {error}", file=sys.stderr)
            return 2
        print(f"Testing {repo} at {sha}", flush=True)
        PINS[language]["next"] = sha
        os.environ["CKELETIN_ARCHIVES"] = work
        case = "python" if language == "py" else language
        if suite == "native":
            return pytest.main(["-sv", f"acceptance/platforms.py::test_native_demo[{case}]"])
        cases = ["acceptance/lifecycle.py", "acceptance/build_identity.py", "acceptance/shadow.py", "acceptance/machine.py"]
        if language == "rust":
            cases += ["acceptance/released.py", "acceptance/downstream.py"]
        return pytest.main(["-sv", *cases, "-k", case])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
