"""ENF-009. Exercise the reference checks without running a publisher."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import pytest
import yaml

from .consumer.project import environment, run, unpack


class Violation(AssertionError):
    """The release path allowed an unverified result."""


TAG = "startsWith(github.ref, 'refs/tags/v')"
RUST = "github.repository == 'peiman/ckeletin-rust'"
PYTHON = "github.repository == 'peiman/ckeletin-py'"
LIVE = "https://raw.githubusercontent.com/peiman/ckeletin/main/spec/requirements.json"
COMMAND = {"go": "task conform", "rust": "just conform", "python": "python -m app release"}


def require(ok, message):
    if not ok:
        raise Violation(message)


def dependency(language, jobs):
    # Recognize the actual job predicates. An unrestricted expression such
    # as always() or failure() can override the default success dependency.
    gate, publisher = ("conformance", "release") if language == "go" else ("conform", "publish")
    check, publish = jobs.get(gate, {}), jobs.get(publisher, {})
    needs = publish.get("needs", [])
    require(gate in (needs if isinstance(needs, list) else [needs]), "Publisher bypasses conformance")
    predicates = {"go": (TAG, TAG), "rust": (None, None),
                  "python": (PYTHON, "github.event_name == 'workflow_dispatch' && " + TAG)}
    require((check.get("if"), publish.get("if")) == predicates[language]
            and not check.get("continue-on-error"), "Unexpected release conditions")
    return check, publish


def workflow(root, language):
    def load(name):
        path = root / ".github/workflows" / name
        require(path.is_file(), f"Missing release workflow {name}")
        return yaml.safe_load(path.read_text())

    flow = load("ci.yml" if language == "go" else "release.yml")
    gate, publish = dependency(language, flow["jobs"])
    # PyYAML parses the unquoted Actions key "on" as True.
    events = flow[True]
    if language == "python":
        require("workflow_dispatch" in events and events.get("schedule"), "Missing release or drift trigger")
    else:
        require(events["push"]["tags"] == (["*"] if language == "go" else ["v*"]), "Missing tag trigger")
        drift = load("conformance.yml" if language == "go" else "spec-drift.yml")
        require(drift[True].get("schedule"), "Missing scheduled drift check")
        if language == "rust":
            require(any(LIVE in step.get("run", "") and "spec_version" in step["run"]
                        for job in drift["jobs"].values() for step in job.get("steps", [])),
                    "Scheduled drift check does not read the current spec")
    artifact = "goreleaser/goreleaser-action@" if language == "go" else "gh release create"
    publishers = [job for job in flow["jobs"].values()
                  for step in job.get("steps", []) if artifact in (step.get("uses", "") + step.get("run", ""))]
    require(publishers == [publish], "Publication must occur only in the gated job")
    if language == "go":
        path = "./.github/workflows/reusable-conformance.yml"
        require(gate.get("uses") == drift["jobs"]["conformance"].get("uses") == path,
                "The release and scheduled checks must use the conformance workflow")
        gate = load("reusable-conformance.yml")["jobs"]["conformance"]
        require(not gate.get("continue-on-error") and "if" not in gate, "Reusable gate can skip or ignore errors")
    steps = gate["steps"]
    reference = RUST if language == "rust" else None
    required = [s for s in steps if s.get("if") == reference and not s.get("continue-on-error")]
    native = [s for s in required if s.get("run") == COMMAND[language]]
    require(len(native) == 1 and native[0].get("env") == {"CKELETIN_REQUIRE_REFERENCE": "1"},
            "Missing mandatory reference check")
    if language == "rust":
        require(any(s.get("if") == f"!({RUST})" and "verified nothing" in s.get("run", "")
                    for s in steps), "Silent derived release")
    if language != "go":
        manifest = "framework/spec-requirements.json" if language == "python" else "conformance/requirements.json"
        compare = f"set -euo pipefail\ncurl -fsSL --retry 3 {LIVE} | cmp {manifest} -"
        require(any(s.get("run", "").strip() == compare and s.get("shell") == "bash"
                    for s in required[:required.index(native[0])]), "Missing mandatory live manifest comparison")
        return compare
    return None


def verdict(case, code, output, evidence, positive=False):
    if positive and code:
        raise RuntimeError(f"Clean control failed: {output[-1200:]}")
    if not positive and code == 0:
        raise Violation(f"{case} was accepted")
    if evidence not in output:
        if positive:
            raise Violation(f"Missing positive subject or verdict: {evidence}")
        raise RuntimeError(f"{case} failed for an unexpected reason: {output[-800:]}")


def prepare(root, language):
    # Keep every real requirement and anchor. Substitute the expensive
    # mapped commands so the probe isolates the gate from their toolchains.
    if language == "go":
        path = root / "conformance-mapping.yaml"
        data = yaml.safe_load(path.read_text())
        for row in data["requirements"].values():
            if row.get("checks"):
                row["checks"] = ["test -f go.mod"]
        path.write_text(yaml.safe_dump(data, sort_keys=False))
        run(root, "task", "generate:conformance-report")
    elif language == "rust":
        path = root / "conformance-mapping.toml"
        path.write_text(re.sub(r'^checks = \[".*\]$', 'checks = ["test -f Cargo.toml"]',
                               path.read_text(), flags=re.MULTILINE))
        run(root, "just", "conform-report")


def exercise(language, work):
    root = unpack(work, "py" if language == "python" else language, "next")
    compare = workflow(root, language)
    if language == "go":
        # The framework tag is a second release path, independent of GoReleaser.
        # Its fixture has no remote and never asks the script to push.
        case = "TestReleaseFramework_WritesVersionAndTag"
        output = run(root, "go", "test", "-count=1", "-v", "-run", f"^{case}$", "./test/integration")
        require(f"--- PASS: {case}" in output.stdout, "Missing framework tag control")
        print("ENF-009 go framework tag checked", flush=True)
    prepare(root, language)
    manifest = Path(__file__).parents[1] / "spec/requirements.json"
    live = work / "live.json"
    fetched = work / "fetched"
    curl = work / "curl"
    curl.write_text(f'#!/bin/sh\ncase "$*" in *"{LIVE}") ;; *) exit 2 ;; esac\n'
                    'touch "$PROBE/fetched"\ncat "$PROBE/live.json"\n')
    curl.chmod(0o755)
    env = environment(root)
    env.update(PROBE=str(work), PATH=f"{work}:{Path(sys.executable).parent}:{env['PATH']}",
               CKELETIN_REQUIRE_REFERENCE="1", GITHUB_REF="refs/tags/v1.0.0")

    def check_case(case, expected, positive=False):
        fetched.unlink(missing_ok=True)
        for command in ([compare] if compare else []) + [COMMAND[language]]:
            result = subprocess.run(["bash", "-c", command], cwd=root, env=env, text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
            if result.returncode:
                break
        if case in {"clean", "changed spec", "offline"} and not fetched.is_file():
            raise RuntimeError("The live request did not reach the controlled endpoint")
        verdict(case, result.returncode, result.stdout, expected, positive)
        if positive:
            require({"go": "ckeletin-go conformance check", "rust": "Conformance subject: peiman/ckeletin-rust",
                     "python": "release subject: ckeletin-py"}[language] in result.stdout, "Missing reference subject")
        print("ENF-009", language, case, "checked", flush=True)

    live.write_bytes(manifest.read_bytes())
    check_case("clean", "conform passed" if language == "python" else "PASSED", positive=True)
    live.write_text(json.dumps(dict(json.loads(manifest.read_bytes()), spec_version="999.0.0")))
    check_case("changed spec", "SPEC VERSION MISMATCH" if language == "go" else "differ")
    live.unlink()
    check_case("offline", "no spec data available" if language == "go" else "live.json")
    live.write_bytes(manifest.read_bytes())
    report = root / "conformance-report.json"
    original = report.read_bytes()
    report.write_text("{}\n")
    check_case("stale report", "conform drift" if language == "python" else "out of sync")
    report.write_bytes(original)
    identity, old = {"go": ("go.mod", "peiman/ckeletin-go"), "rust": ("Cargo.toml", "peiman/ckeletin-rust"),
                     "python": ("ckeletin-project.toml", "ckeletin-py")}[language]
    path = root / identity
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, "example/demo"))
    check_case("wrong subject", "Verified nothing" if language == "go" else "verified nothing")


def record(status):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"enf009={status}", file=out)


def check(language, work):
    try:
        exercise(language, work)
    except Violation:
        record("failed")
        raise
    record("verified")
    print("ENF-009", language, "verified")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_release_gate(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
