"""A broken runner must never stand in for the planted failure."""

import hashlib
import json
from subprocess import CompletedProcess

import pytest

from acceptance import guide_task


FAILURES = {
    "go": (201, "guide_trial_test.go:5: GUIDE_TRIAL_004"),
    "rust": (101, "thread 'guide_trial' panicked at crates/cli/tests/aaa_guide_trial.rs:3:5:\nGUIDE_TRIAL_004"),
    "py": (1, "AssertionError: GUIDE_TRIAL_004"),
}


@pytest.mark.parametrize("language", guide_task.CASES)
def test_scope_and_recovery(tmp_path, monkeypatch, language):
    narrow, full, relative, _ = guide_task.CASES[language]
    probe = tmp_path / relative
    probe.parent.mkdir(parents=True)
    calls = []

    def record(root, *args, **kwargs):
        calls.append((args, probe.exists()))
        if args == full and probe.exists():
            assert guide_task.MARKER in probe.read_text()
            return CompletedProcess(args, *FAILURES[language], "")
        return CompletedProcess(args, 0, "ok", "")

    monkeypatch.setattr(guide_task, "run", record)
    guide_task.rehearse(tmp_path, language)
    assert calls == [(narrow, True), (full, True), (full, False)]


@pytest.mark.parametrize("code,output", [(127, "missing tool"), (0, "ok"), (0, guide_task.MARKER),
                                         (-9, guide_task.MARKER), (127, FAILURES["py"][1]),
                                         (1, 'assert False, "GUIDE_TRIAL_004"')])
def test_wrong_failure_or_false_pass(tmp_path, monkeypatch, code, output):
    _, full, relative, _ = guide_task.CASES["py"]
    probe = tmp_path / relative
    probe.parent.mkdir()

    def record(root, *args, **kwargs):
        if args == full and probe.exists():
            return CompletedProcess(args, code, output, "")
        return CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(guide_task, "run", record)
    with pytest.raises(RuntimeError, match="Unexpected test result"):
        guide_task.rehearse(tmp_path, "py")
    assert not probe.exists()


@pytest.mark.parametrize("language, command", [("go", "task test"), ("rust", "just test"), ("py", "python -m pytest")])
def test_record_is_bound_to_the_guide_and_the_completed_trial(tmp_path, monkeypatch, language, command):
    narrow, full, relative, source = guide_task.CASES[language]
    (tmp_path / relative).parent.mkdir(parents=True)
    guide = tmp_path / "AGENTS.md"
    guide.write_text("Test\n" + (f"Run `{command}`. Then check." if language == "rust" else command))
    record = tmp_path / "record.json"
    commands = iter((narrow, full, full))

    def execute(root, *args, **kwargs):
        assert args == next(commands)
        if args == full and (root / relative).exists():
            return CompletedProcess(args, *FAILURES[language], "")
        return CompletedProcess(args, 0, "ok", "")

    monkeypatch.setattr(guide_task, "run", execute)
    guide_task.rehearse(tmp_path, language, record)
    assert json.loads(record.read_text()) == {
        "pin": guide_task.PINS[language]["next"], "sha256": hashlib.sha256(guide.read_bytes()).hexdigest(),
        "command": command, "line": 2, "subset": guide_task.spelling(narrow), "path": relative,
        "probe_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "steps": [{"stage": "subset", "code": 0, "found": False},
                  {"stage": "planted", "code": FAILURES[language][0], "found": True},
                  {"stage": "restored", "code": 0, "found": False}],
    }


@pytest.mark.parametrize("fault", ["wrong instruction", "changed guide", "failed restoration"])
def test_no_record_for_unsupported_or_unfinished_trial(tmp_path, monkeypatch, fault):
    _, full, relative, _ = guide_task.CASES["py"]
    probe = tmp_path / relative
    probe.parent.mkdir()
    guide = tmp_path / "AGENTS.md"
    guide.write_text("python -m pytest tests/test_docs.py" if fault == "wrong instruction" else "python -m pytest")
    record = tmp_path / "record.json"

    def execute(root, *args, **kwargs):
        assert fault != "wrong instruction"
        if args == full and probe.exists():
            return CompletedProcess(args, *FAILURES["py"], "")
        if not probe.exists():
            if fault == "changed guide":
                guide.write_text("changed")
            else:
                return CompletedProcess(args, 1, "other failure", "")
        return CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(guide_task, "run", execute)
    with pytest.raises((ValueError, RuntimeError)):
        guide_task.rehearse(tmp_path, "py", record)
    assert not probe.exists() and not record.exists()


def test_hidden_instruction_is_not_a_guide():
    with pytest.raises(ValueError):
        guide_task.instruction(b"<!--\npython -m pytest\n-->", guide_task.CASES["py"][1])
