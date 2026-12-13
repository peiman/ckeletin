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
    if len(args) != 3 or args[0] not in REPOS:
        print(
            "consumer acceptance: expected a supported implementation repository, commit and checkout",
            file=sys.stderr,
        )
        return 2
    repo, sha, checkout = args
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
        cases = ["acceptance/lifecycle.py"]
        if language == "rust":
            cases += ["acceptance/released.py", "acceptance/downstream.py"]
        return pytest.main(["-sv", *cases, "-k", "python" if language == "py" else language])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
