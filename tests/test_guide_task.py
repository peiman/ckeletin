"""A broken runner must never stand in for the planted failure."""

from subprocess import CompletedProcess

import pytest

from acceptance import guide_task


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
            return CompletedProcess(args, 1, "", guide_task.MARKER)
        return CompletedProcess(args, 0, "ok", "")

    monkeypatch.setattr(guide_task, "run", record)
    guide_task.rehearse(tmp_path, language)
    assert calls == [(narrow, True), (full, True), (full, False)]


@pytest.mark.parametrize("code,output", [(127, "missing tool"), (0, "ok"), (0, guide_task.MARKER)])
def test_wrong_failure_or_false_pass(tmp_path, monkeypatch, code, output):
    _, full, relative, _ = guide_task.CASES["py"]
    probe = tmp_path / relative
    probe.parent.mkdir()

    def record(root, *args, **kwargs):
        if args == full:
            return CompletedProcess(args, code, output, "")
        return CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(guide_task, "run", record)
    with pytest.raises(RuntimeError, match="Unexpected test result"):
        guide_task.rehearse(tmp_path, "py")
    assert not probe.exists()
