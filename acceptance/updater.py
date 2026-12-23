"""UPD-002 on disposable projects with different explicit and default targets."""

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import pytest

from . import update_status
from .consumer import python_cli
from .consumer.project import (
    assert_preserved, check_result, commit, git, install_candidate, replace, run, snapshot, update_result,
)
from .lifecycle import initialize
from .machine import ADAPTERS, check_json


class Violation(AssertionError):
    """The updater demonstrably changed protected state or misreported an update."""


def preserve(project, before, exclude=(), same_head=True):
    try:
        assert_preserved(project, before, exclude, same_head)
    except AssertionError as error:
        raise Violation(str(error)) from error


def report(result, adapter, before, after, discarded, revision=None):
    try:
        data = json.loads(result.stdout)["data"] if adapter is python_cli else update_result(result)
    except (ValueError, KeyError, TypeError, AssertionError) as error:
        raise AssertionError("Could not read the installation receipt") from error
    if not isinstance(data, dict):
        raise AssertionError("Expected an installation receipt object")
    if adapter is python_cli:
        if data.get("stopped") is not False:
            raise AssertionError("Expected Python to keep the update")
        versions = data.get("before"), data.get("after")
    else:
        versions = data.get("from"), data.get("to")
    if versions != (before, after) or data.get("discarded") is not discarded or data.get("kept") is not True:
        raise Violation(f"Expected {before} -> {after}, discarded={discarded}. Got {data}")
    if revision is not None:
        # Missing optional evidence blocks verification. A false claim contradicts it.
        try:
            update_status.require_revision(data, "target_revision", revision)
        except update_status.Violation as error:
            raise Violation(str(error)) from error


def challenge_consumer(language, project, upstream):
    """Only the current working tree contains this defect. HEAD and the index are clean."""
    path, edit = {
        "go": ("main.go", "\nvar _ = consumerPreviewProbe\n"),
        "rust": ("crates/cli/src/main.rs", '\ncompile_error!("consumerPreviewProbe");\n'),
        "python": ("app/__main__.py", 'import sys\nif "catalog" in sys.argv:\n    raise SystemExit("consumerPreviewProbe")\n'),
    }[language]
    entry = project / path
    original = entry.read_bytes()
    try:
        # The Python entry also launches the updater. Fail only the preview invocation.
        change = edit.encode()
        entry.write_bytes(change + original if language == "python" else original + change)
        before = snapshot(project)
        result = ADAPTERS[language].update(project, upstream, "preview", ref=None)
        preserve(project, before)
        check_result(result, False)
        if result.returncode < 0 or "consumerPreviewProbe" not in result.stdout + result.stderr:
            raise AssertionError("Compatibility failure did not identify the consumer edit")
        print("UPD-002", language, "working consumer edit detected and preserved", flush=True)
    finally:
        entry.write_bytes(original)


def challenge_gate(language, project, upstream):
    """The candidate builds. Only the consumer's working policy rejects it."""
    config = project / {"go": "Taskfile.yml", "rust": "Justfile", "python": "ckeletin-project.toml"}[language]
    original = config.read_bytes()
    policy = project / "policy.txt"
    entry = project / "app/preview_policy.py"
    assert not policy.exists() and not entry.exists()
    # The diagnostic lives only in the working policy. Echoed commands cannot
    # masquerade as an observed rejection. The installed version lacks this file.
    command = ("grep -qx stable .ckeletin/stable-only.txt && "
               "{ grep -qx accept policy.txt || { cat policy.txt >&2; exit 1; }; }")
    try:
        if language == "go":
            replace(config, "    vars:\n      BINARY_NAME:", "    vars:\n      PREVIEW_TASK: preview-policy\n      BINARY_NAME:")
            with config.open("a") as out:
                out.write(f"\n  preview-policy:\n    cmds:\n      - |\n        {command}\n")
        elif language == "rust":
            # Use a focused project-owned check here. The other preview
            # controls run the unchanged scaffold's full check recipe.
            replace(config, "\ncheck: ", "\noriginal-check: ")
            with config.open("a") as out:
                out.write(f"\ncheck:\n    @{command}\n")
        else:
            with config.open("a") as out:
                out.write('\n[compatibility]\nsource = "app"\nmodule = "app"\n'
                          'args = ["--output", "json", "catalog"]\ninputs = ["policy.txt"]\n'
                          '[[compatibility.gates]]\nmodule = "app.preview_policy"\n')
            entry.write_text(
                "from pathlib import Path\n"
                "if Path('framework/stable-only.txt').read_text().strip() != 'stable': raise SystemExit(2)\n"
                "rule = Path('policy.txt').read_text().strip()\n"
                "if rule != 'accept': raise SystemExit(rule)\n"
            )
        for rule in ("policyDeclined", "accept"):
            policy.write_text(rule + "\n")
            before = snapshot(project)
            result = ADAPTERS[language].update(project, upstream, "preview", ref=None)
            preserve(project, before)
            check_result(result, rule == "accept")
            if rule != "accept" and (result.returncode < 0 or rule not in result.stdout + result.stderr):
                raise AssertionError("Compatibility failure did not identify the project's policy")
    finally:
        policy.unlink(missing_ok=True)
        if language == "python":
            entry.unlink(missing_ok=True)
        config.write_bytes(original)
    print("UPD-002", language, "consumer gate rejected candidate and passed after policy change", flush=True)


def check_reference(language, project, upstream, reference, revision):
    """Use a real implementation checkout and a resolvable, different target."""
    adapter = ADAPTERS[language]
    before = snapshot(reference)
    if adapter is python_cli:
        # Use the demo's interpreter, but run the reference application.
        result = run(reference, *adapter.build(project), "--output", "json", "update",
                     "--upstream", upstream, "--ref", revision, check=False)
    else:
        result = adapter.update(reference, upstream, "apply", ref=revision)
    assert_preserved(reference, before)
    # A missing baseline or a failed build is not evidence of self-protection.
    if adapter is python_cli:
        error = check_json(result, "update", 1)["error"]
        if error["code"] != "update_stopped" or "reference" not in error["message"]:
            raise AssertionError(result.stdout)
    elif "upstream repo" not in result.stdout or result.returncode < 0:
        raise AssertionError((result.stdout, result.stderr))
    print("UPD-002", language, "reference unchanged", flush=True)


def credit_template(language, project):
    manifest, comment = {
        "go": ("go.mod", "// github.com/peiman/ckeletin-go"),
        "rust": ("Cargo.toml", "# peiman/ckeletin-rust"),
        "python": ("ckeletin-project.toml", "# peiman/ckeletin-py"),
    }[language]
    with (project / manifest).open("a") as out:
        print("\n" + comment, file=out)
    commit(project, "Credit the template in a comment")
    return project / manifest, comment


def exercise(language, work):
    adapter = ADAPTERS[language]
    project, upstream = initialize(work, "py" if language == "python" else language, adapter, "next")
    tree = project / adapter.framework
    version = tree / "VERSION"
    local = tree / "local-note.txt"
    tag = "v8.7.6"
    # Keep main at the installed revision. Neither pin names a framework version.
    reference = work / "reference"
    shutil.copytree(upstream, reference)
    if adapter is python_cli:
        # Without its release tag even an unguarded reference would stop.
        git(upstream, "tag", "v" + version.read_text().strip())
    else:
        git(reference, "remote", "add", "ckeletin-upstream", str(upstream))
    git(upstream, "switch", "-c", "stable")
    selected = install_candidate(upstream, adapter, "0.9.0")
    install_candidate(upstream, adapter, "0.9.1")
    git(upstream, "tag", tag)
    (upstream / adapter.framework / "stable-only.txt").write_text("stable\n")
    install_candidate(upstream, adapter, "0.9.2")

    def observe(mode, *, ref=None, discard=False, reason=None):
        before = snapshot(project)
        result = adapter.update(project, upstream, mode, ref=ref, discard=discard)
        preserve(project, before)
        if result.returncode < 0:
            raise AssertionError("Update interrupted")
        if reason and not result.returncode:
            raise Violation(f"{mode} accepted {reason}")
        check_result(result, not reason)
        if reason:
            if adapter is python_cli:
                error = json.loads(result.stdout)["error"]
                if error["code"] != "update_stopped" or reason not in error["message"]:
                    raise AssertionError(error)
            else:
                status = update_result(result)
                expected = "uncommitted" if reason == "uncommitted" else "local_difference"
                if status["status"] != "stopped" or status["reason"] != expected:
                    raise AssertionError(status)
                if status["discarded"] is not False or status["committed"] is not False:
                    raise Violation("Stopped update reported a discard or commit")
        if local.name not in result.stdout + result.stderr:
            raise Violation(f"{mode} did not identify the local difference")
        print("UPD-002", language, mode, local.read_text().strip(), "discard", discard, flush=True)

    def apply(target, ref=None, discard=False, revision=None):
        before = version.read_text().strip()
        protected = snapshot(project, adapter.managed)
        result = adapter.update(project, upstream, "apply", ref=ref, discard=discard)
        check_result(result, True)
        preserve(project, protected, adapter.managed, same_head=adapter is python_cli)
        if version.read_text().strip() != target or local.exists():
            raise Violation(f"Expected a complete replacement with {target}")
        report(result, adapter, before, target, discard, revision)
        if (tree / "lifecycle.txt").read_text().strip() != target:
            raise Violation("Installed framework contents disagree with VERSION")
        if adapter is python_cli:
            commit(project, "Accept the fixture update")
        print("UPD-002", language, ref or "default", before, target, "discard", discard, flush=True)

    check_reference(language, project, upstream, reference, selected)
    manifest, comment = credit_template(language, project)
    apply("0.9.0", ref=selected, revision=selected)
    if comment not in manifest.read_text():
        raise Violation(f"Template credit removed from {manifest.name}")
    print("UPD-002", language, "installed", selected, "with template credit", flush=True)

    local.write_text("uncommitted\n")
    observe("dry", reason="uncommitted" if adapter is python_cli else None)
    observe("apply", reason="uncommitted")
    observe("apply", reason="uncommitted", discard=True)
    local.write_text("committed\n")
    commit(project, "Record a local framework change")
    observe("dry")
    observe("apply", reason="committed local")
    # Python checks an isolated copy. The other two refuse before replacement.
    observe("preview", reason=None if adapter is python_cli else "committed local")
    apply("0.9.1", ref=tag, discard=True)
    stable = tree / "stable-only.txt"
    if stable.exists():
        raise Violation("Explicit ref imported files from the default branch")
    clean = snapshot(project)
    dry = adapter.update(project, upstream, "dry", ref=None)
    preserve(project, clean)
    check_result(dry, True)
    if adapter is python_cli:
        if json.loads(dry.stdout)["data"]["after"] != "0.9.2":
            raise Violation("Dry run selected the wrong version")
    elif stable.name not in dry.stdout:
        raise Violation("Dry run did not show the default branch addition")
    challenge_consumer(language, project, upstream)
    challenge_gate(language, project, upstream)
    apply("0.9.2")
    if stable.read_text() != "stable\n":
        raise Violation("Missing default branch contents")

    # A successful no-op cannot prove compatibility testing. Demand the
    # diagnostic from this candidate and the exact pre-check state afterwards.
    install_candidate(upstream, adapter, "0.9.3", broken=True)
    before = snapshot(project)
    preview = adapter.update(project, upstream, "preview", ref=None)
    preserve(project, before)
    check_result(preview, False)
    signature = {"go": "missingDemoSymbol", "rust": "deliberately broken lifecycle fixture",
                 "python": "lifecycle.py"}[language]
    if preview.returncode < 0 or signature not in preview.stdout + preview.stderr:
        raise AssertionError("Compatibility failure did not identify the planted defect")
    print("UPD-002", language, "broken default candidate detected and discarded", flush=True)


def record(status):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"upd002={status}", file=out)


def check(language, work):
    try:
        exercise(language, work)
    except Violation:
        record("failed")
        raise
    record("verified")
    print("UPD-002", language, "verified")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_update_contract(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
