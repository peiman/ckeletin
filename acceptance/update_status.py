"""UPD-003 checks public machine output against independent repository state."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest

from .consumer import golang, python_cli
from .consumer.project import (
    assert_preserved, check_result, commit, environment, git, install_candidate, snapshot, update_result,
)
from .lifecycle import initialize
from .machine import ADAPTERS, check_json


class Violation(AssertionError):
    """The machine result contradicts an observed comparison or replacement."""


def compare(result, adapter, current, latest, available):
    check_result(result, True)
    if adapter is python_cli:
        payload = check_json(result, "check")["data"]
        data = payload.get("framework_update") if isinstance(payload, dict) else None
    else:
        try:
            data = json.loads(result.stdout)
        except ValueError as exc:
            raise Violation("Successful comparison returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise Violation("Missing machine-readable comparison")
    if (data.get("current"), data.get("latest")) != (current, latest) or data.get("update_available") is not available:
        raise Violation(f"Expected {current}, {latest}, available={available}. Got {data}")


def outcome(result, adapter, status, before, after, *, discarded=False, committed=False, reason=None):
    stopped = status == "stopped"
    kept = status in ("updated", "staged")
    check_result(result, not stopped)
    if adapter is python_cli:
        body = check_json(result, "update", None if stopped else 0)
        if stopped and body["error"]["code"] != "update_stopped":
            raise AssertionError("Unexpected update failure")
        data = body["error"].get("details") if stopped else body["data"]
        if not isinstance(data, dict) or data.get("stopped") is not stopped:
            raise Violation("Missing or incorrect update stop flag")
        versions = data.get("before"), data.get("after")
    else:
        try:
            data = update_result(result)
        except (AssertionError, ValueError) as exc:
            if stopped and "CKELETIN_UPDATE_RESULT=" not in result.stdout:
                # The command may have failed before reaching the updater.
                raise AssertionError("Could not establish update refusal") from exc
            raise Violation("Expected exactly one JSON update result") from exc
        if not isinstance(data, dict):
            raise Violation("Missing update status")
        if data.get("status") != status or data.get("committed") is not committed:
            raise Violation(f"Expected {status}. Got {data}")
        # A stop has no replacement version. The installed version stays put.
        if stopped and ("to" not in data or data["to"] is not None or not reason or data.get("reason") != reason):
            raise Violation(f"Invalid stopped result: {data}")
        versions = data.get("from"), data.get("from" if stopped else "to")
    if (versions != (before, after) or data.get("kept") is not kept
            or data.get("discarded") is not discarded):
        raise Violation(f"Expected {before} -> {after}, kept={kept}, discarded={discarded}. Got {data}")


def exercise(language, work):
    adapter = ADAPTERS[language]
    project, upstream = initialize(work, "py" if language == "python" else language, adapter, "next")
    framework = project / adapter.framework
    version = framework / "VERSION"
    initial = version.read_text().strip()
    if adapter is python_cli:
        # Use the Git transport so a cached origin/main cannot pass via a local VERSION read.
        git(project, "remote", "add", "origin", upstream.as_uri())
        git(project, "fetch", "origin", "main")
        command = [*adapter.build(project), "--output", "json", "check"]
    elif adapter is golang:
        command = ["task", "--silent", "ckeletin:check-update", "format=json"]
    else:
        command = ["just", "ckeletin-check-update", "json"]

    def comparison(latest, available):
        env = environment(project, redirect_log=False)
        # Python reports the automatic notice on check outside CI.
        for key in ("CI", "GITHUB_ACTIONS", "CKELETIN_NO_UPDATE_NOTICE"):
            env.pop(key, None)
        result = subprocess.run(command, cwd=project, env=env, text=True, capture_output=True, timeout=900)
        compare(result, adapter, initial, latest, available)
        print("UPD-003", language, initial, latest, "available", available, flush=True)

    comparison(initial, False)
    git(upstream, "switch", "-c", "stable")
    candidate = "0.9.2"
    install_candidate(upstream, adapter, candidate)
    comparison(candidate, True)

    def stop(label, reason, **options):
        before = snapshot(project)
        result = adapter.update(project, upstream, "apply", **options)
        assert_preserved(project, before)
        outcome(result, adapter, "stopped", initial, initial, reason=reason)
        print("UPD-003", language, label, "stopped", flush=True)

    stop("missing ref", "unknown_ref", ref="missing-ref")
    lock = project / adapter.lock
    original = lock.read_bytes()
    try:
        lock.write_bytes(original + b"\n")
        stop("supporting file", "local_project_changes", ref=None)
    finally:
        lock.write_bytes(original)

    note = framework / "local-note.txt"
    note.write_text("local edit\n")
    stop("uncommitted", "uncommitted", ref=None, discard=True)
    commit(project, "Record a local framework difference")
    stop("committed", "local_difference", ref=None)

    protected = snapshot(project, adapter.managed)
    result = adapter.update(project, upstream, "apply", ref=None, discard=True)
    check_result(result, True)
    assert_preserved(project, protected, adapter.managed, same_head=adapter is python_cli)
    if note.exists() or version.read_text().strip() != candidate:
        raise AssertionError("Expected the requested replacement on disk")
    outcome(result, adapter, "updated", initial, candidate, discarded=True, committed=adapter is not python_cli)
    print("UPD-003", language, "replacement kept and local difference discarded", flush=True)
    if adapter is python_cli:
        commit(project, "Accept the fixture update")
    before = snapshot(project)
    replay = adapter.update(project, upstream, "apply", ref=None)
    assert_preserved(project, before)
    outcome(replay, adapter, "up_to_date", candidate, candidate)
    print("UPD-003", language, "replay unchanged", flush=True)

    # Kept is independent of committed. Exercise an update left for review.
    install_candidate(upstream, adapter, "0.9.3")
    protected = snapshot(project, adapter.managed)
    options = {} if adapter is python_cli else {"commit": False}
    pending = adapter.update(project, upstream, "apply", ref=None, **options)
    check_result(pending, True)
    assert_preserved(project, protected, adapter.managed)
    if version.read_text().strip() != "0.9.3":
        raise AssertionError("Expected the uncommitted candidate on disk")
    expected = "staged" if adapter is golang else "updated"
    outcome(pending, adapter, expected, candidate, "0.9.3")
    print("UPD-003", language, "kept without commit", flush=True)


def record(status):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print(f"upd003={status}", file=out)


def check(language, work):
    try:
        exercise(language, work)
    except Violation:
        record("failed")
        raise
    record("verified")
    print("UPD-003", language, "verified")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_update_status(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
