"""AGENT-007. Check the export boundary before and after a framework replacement."""

import os
from pathlib import Path
import sys
import tempfile

import pytest
import yaml

from .consumer import python_cli
from .consumer.project import check_result, commit, files, install_candidate, run, snapshot
from .infrastructure import injected
from .lifecycle import initialize
from .machine import ADAPTERS
from .updater import preserve


class Violation(AssertionError):
    """A consumer inherited reference claims or lost its own artifacts or gates."""


# Independent inventory of the pinned scaffolds. Directory entries classify
# subtrees. Listed exceptions take precedence over their parent directory.
EVIDENCE = {"conformance-report.json", "CONFORMANCE.md", "ENFORCEMENT.md"}
UPSTREAM = {
    "go": {"pkg", "conformance/requirements.json", "test/conformance", "test/integration/scaffold_init_test.go",
           "test/integration/framework_release_test.go", "scripts/release-framework.sh",
           ".github/workflows/consumer.yml", ".github/workflows/conformance.yml",
           "conformance-mapping.yaml", "docs/benchmarks.md", "docs/adr/100-plugin-architecture.md",
           "logo/ckeletin-go-banner.png", "logo/ckeletin-go-banner-1280x640.png",
           "logo/ckeletin-go-banner.psd", "logo/ckeletin-go-logo-large.png"},
    "rust": {"conformance", "docs", "conformance-mapping.toml",
             "logo/ckeletin-rust-banner.png", "logo/ckeletin-rust-logo-large.png"},
    "python": {"RESULTS.md", ".github", "logo"},
}
COMMON = {"README.md", "AGENTS.md", "CLAUDE.md", "CHANGELOG.md", ".gitignore"}
CONSUMER = {
    "go": set(""".ckeletin-output-allowlist .claude .cursorrules .devcontainer .gitattributes
        .github .gitleaks.toml .go-arch-lint.yml .go-version .golangci.yml .goreleaser.yml
        .lefthook.yml .lichen.yaml .semgrep.yml CODE_OF_CONDUCT.md CONTRIBUTING.md
        CONVENTIONS.md LICENSE SECURITY.md Taskfile.yml cmd codecov.yml config.schema.json
        docs go.mod go.sum internal logo main.go main_test.go test testdata""".split()),
    "rust": set(""".cargo .github Cargo.lock Cargo.toml Justfile LICENSE-APACHE LICENSE-MIT
        ckeletin-project.toml crates deny.toml lefthook.yml logo rust-toolchain.toml""".split()),
    "python": set(""".coveragerc .importlinter LICENSE VERSION app ckeletin-project.toml
        requirements.txt tests""".split()),
}


def inventory(language, original, exported):
    """Every input needs a disposition. Unexpected inputs require reassessment."""
    removed = EVIDENCE | UPSTREAM[language] | {"SHOWCASE.md"}
    kept = COMMON | CONSUMER[language] | {ADAPTERS[language].framework}
    for path in sorted(original | exported):
        root = path.split("/", 1)[0]
        if path in removed or any(str(parent) in removed for parent in Path(path).parents):
            if path in exported:
                raise Violation(f"Inherited reference artifact: {path}")
        elif language == "python" and path == ".ckeletin-imported":
            continue  # Generated source revision, checked by the update suite.
        elif root not in kept or path not in original:
            raise ValueError(f"Unclassified scaffold artifact: {path}")
        elif path not in exported:
            raise Violation(f"Missing project or framework artifact: {path}")


def announce(result, subject, message):
    text = result.stdout + result.stderr
    assert result.returncode >= 0, text[-1500:]
    if result.returncode or subject not in text or message not in text:
        raise Violation(f"Expected {subject!r} and {message!r}, got {result.returncode}: {text[-1200:]}")


def gates(language, project):
    def command(*args):
        return run(project, *args, check=False)

    def jobs(name):
        return yaml.safe_load((project / ".github/workflows" / name).read_text())["jobs"]

    if language == "go":
        announce(command("task", "conform"), "subject: derived project (example.org/demo)", "Gate is a no-op")
        ci = jobs("ci.yml")
        gate = jobs("reusable-conformance.yml")["conformance"]["steps"]
        if (ci["conformance"]["uses"] != "./.github/workflows/reusable-conformance.yml"
                or not {"build", "test-matrix", "conformance"} <= set(ci["release"]["needs"])
                or len(gate) != 1 or "derived project" not in gate[0].get("run", "")):
            raise Violation("Expected the consumer release to retain its build and tests with an inert gate")
    elif language == "rust":
        for task, action in (("conform", "conform"), ("conform-report", "report"), ("conform-refresh", "refresh")):
            announce(command("just", task), "upstream-only ckeletin-rust", f"consumer repo — nothing to {action}")
        release = jobs("release.yml")
        steps = release["conform"]["steps"]
        reference = [s for s in steps if s.get("run") == "just conform" or "cmp conformance/" in s.get("run", "")]
        if (len(reference) != 2 or any(s.get("if") != "github.repository == 'peiman/ckeletin-rust'" for s in reference)
                or not any(s.get("if") == "!(github.repository == 'peiman/ckeletin-rust')"
                           and "verified nothing" in s.get("run", "") for s in steps)
                or release["publish"]["needs"] != "conform"
                or not any("CARGO_PKG_VERSION" in s.get("name", "") for s in steps)):
            raise Violation("Expected reference guards and consumer tag validation")
    else:
        for task in ("conform", "release"):
            announce(command(*python_cli.build(project), task), f"{task} subject: demo", "verified nothing")


def active(language, project):
    """Consumer enforcement must still detect a real misplaced file."""
    if language == "go":
        args = ["bash", ".ckeletin/scripts/validate-package-organization.sh"]
        name, code, witness = "orphan.go", "package main\n", "outside designated Go directories"
    elif language == "rust":
        args = ["cargo", "test", "--locked", "-p", "cli", "--test",
                "package_location", "sources_belong_to_workspace_members"]
        name, code, witness = "orphan.rs", "pub struct Probe;\n", "outside designated Rust directories"
    else:
        script = ("from framework.checks.layers import root_python_files\nfrom pathlib import Path\n"
                  "errors = root_python_files(Path.cwd())\nprint(errors)\nraise SystemExit(bool(errors))")
        args = [python_cli.build(project)[0], "-c", script]
        name, code, witness = "orphan.py", "x = 1\n", "outside a layer directory"
    run(project, *args)
    assert not (project / name).exists()
    with injected(project / name, code):
        result = run(project, *args, check=False)
        text = result.stdout + result.stderr
        if result.returncode == 0:
            raise Violation(f"Accepted {name} outside the project layers")
        assert result.returncode > 0 and name in text and witness in text, text[-1500:]
    run(project, *args)


def exercise(language, work):
    adapter = ADAPTERS[language]
    project, upstream = initialize(work, "py" if language == "python" else language, adapter, "next")
    original = set(files(upstream))
    assert "conformance-report.json" in original
    inventory(language, original, set(files(project)))
    for name in ("README.md", "AGENTS.md", "CHANGELOG.md"):
        path = project / name
        text = path.read_text()
        if not text.strip() or text == (upstream / name).read_text():
            raise Violation(f"Expected reset {name}")
        if name != "CHANGELOG.md" and ("demo" not in text.splitlines()[0] or
                any(token in text for token in ("CONFORMANCE.md", "demo is a reference implementation",
                                               "demo is a Go CLI scaffold", "conformance-mapping."))):
            raise Violation(f"Reference identity or missing project name in {name}")
        with path.open("a") as doc:
            doc.write("\nConsumer-owned edit.\n")
    commit(project, "Customize the consumer guides and changelog")
    print("AGENT-007", language, "classified export and project identity checked", flush=True)
    for stage in ("initial", "updated"):
        if stage == "updated":
            install_candidate(upstream, adapter, "0.9.1")
            protected = snapshot(project, adapter.managed)
            result = adapter.update(project, upstream, "apply")
            check_result(result, True)
            preserve(project, protected, adapter.managed, same_head=adapter is python_cli)
            assert (project / adapter.framework / "lifecycle.txt").read_text() == "0.9.1\n"
        before = files(project)
        gates(language, project)
        if files(project) != before:
            raise Violation("Upstream-only gate wrote consumer files")
        active(language, project)
        print("AGENT-007", language, stage, "reference gate inert, misplaced file rejected", flush=True)


def record(status):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"agent007={status}", file=out)


def check(language, work):
    try:
        exercise(language, work)
    except Violation:
        record("failed")
        raise
    record("verified")
    print("AGENT-007", language, "verified")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_ownership(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
