"""A report cannot borrow a task or development observation from another revision."""
from copy import deepcopy
import hashlib

import pytest

from acceptance import guide_task
from scripts import samples
from scripts.evidence import assess


PIN = "a" * 40


def digest(body):
    return hashlib.sha256(body).hexdigest()


def test_guide_claim_requires_exact_guide_probe_and_all_three_outcomes(tmp_path):
    body = b"Run the tests\npython -m pytest\n"
    guide = tmp_path / "AGENTS.md"
    guide.write_bytes(body)
    record = dict(pin=PIN, command="python -m pytest", line=2, sha256=digest(body),
                  subset="python -m pytest tests/test_docs.py", path=guide_task.CASES["py"][2],
                  probe_sha256=digest(guide_task.CASES["py"][3].encode()),
                  steps=[dict(stage="subset", code=0, found=False),
                         dict(stage="planted", code=1, found=True),
                         dict(stage="restored", code=0, found=False)])
    assert samples.guide("py", tmp_path, PIN, record)
    for field in record:
        assert not samples.guide("py", tmp_path, PIN, {**record, field: None})
    for i, patch in [(0, {"code": 1}), (1, {"code": -9}), (1, {"code": 127}), (1, {"found": False}),
                     (1, {"code": True}), (2, {"stage": "subset"}), (2, {"code": 1})]:
        broken = deepcopy(record)
        broken["steps"][i].update(patch)
        assert not samples.guide("py", tmp_path, PIN, broken)
    assert not samples.guide("py", tmp_path, PIN, {**record, "steps": record["steps"][:2]})
    guide.write_bytes(b"python -m pytest\n")
    assert not samples.guide("py", tmp_path, PIN, record)


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_change_needs_a_reachable_pair_and_the_current_bytes(tmp_path, lang):
    parent, commit, implementation, test = samples.CHANGES[lang]
    files = sorted({implementation, test})
    for path in files:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes(b"code")
    record = dict(pin=PIN, parent=parent, commit=commit,
                  files={path: digest(b"code") for path in files}, probe_sha256=samples.probe_digest(),
                  stages=dict(parent=samples.SIGNALS[lang][0], commit=samples.SIGNALS[lang][1],
                              current=samples.SIGNALS[lang][1]))
    entry = dict(sha=commit, parents=[dict(sha=parent)], files=[dict(filename=f) for f in files])
    comparison = dict(status="ahead", merge_base_commit=dict(sha=commit))

    def fetch(path):
        return {f"ckeletin-{lang}/commits/{commit}": entry,
                f"ckeletin-{lang}/compare/{commit}...{PIN}": comparison}[path]

    def valid(data):
        return samples.change(lang, tmp_path, PIN, data, fetch)

    assert valid(record)
    for field in record:
        assert not valid({**record, field: None})
    wrong = deepcopy(record)
    wrong["stages"]["parent"]["observed"] = ["compilation failed"]
    assert not valid(wrong)
    assert not valid({**record, "stages": ["green", "current"]})
    assert not samples.change(lang, tmp_path, PIN, record, lambda path: None)
    comparison["status"] = "diverged"
    assert not valid(record)
    comparison["status"] = "ahead"
    (tmp_path / test).write_bytes(b"changed")
    assert not valid(record)
    (tmp_path / test).write_bytes(b"code")
    entry["files"].pop()
    assert not valid(record)


def test_samples_never_stand_in_for_review_or_changelog_approval(tmp_path):
    ids = ["CKSPEC-" + name for name in ("TEST-001", "TEST-004", "AGENT-004", "CL-006")]
    spec = dict(content_sha256="b" * 64, requirements=[dict(id=k, level="MUST") for k in ids])
    (tmp_path / "AGENTS.md").write_text("python -m pytest")
    def statuses(**kwargs):
        rows = assess("py", tmp_path, spec, None, pin=PIN, **kwargs)["requirements"]
        return [rows[k]["status"] for k in ids]

    assert statuses() == ["unverified"] * 4
    assert statuses(guide_sample=True) == ["unverified", "unverified", "partial", "unverified"]
    assert statuses(change_sample=True) == ["partial", "partial", "unverified", "unverified"]


def test_wrong_failure_cannot_record_a_behavioral_red(tmp_path, monkeypatch):
    from subprocess import CompletedProcess
    from acceptance import change_sample

    monkeypatch.setattr(change_sample, "run", lambda *a, **k: CompletedProcess([], 101, "", "compile error"))
    with pytest.raises(RuntimeError, match="compile error"):
        change_sample.check(tmp_path, "rust", before=True)


def test_echoed_input_is_not_a_behavioral_red(tmp_path, monkeypatch):
    from subprocess import CompletedProcess
    from acceptance import change_sample

    output = "expected = 'forbidden framework import app.logic.greeting'\nRuntimeError"
    monkeypatch.setattr(change_sample, "run", lambda *a, **k: CompletedProcess([], 1, output, ""))
    with pytest.raises(RuntimeError):
        change_sample.check(tmp_path, "py", before=True)


def test_receipt_must_describe_the_exercised_regression(tmp_path):
    from acceptance.change_sample import expect

    import sys
    observed = expect(tmp_path, sys.executable, "-c", "print('expected observation')",
                      code=0, message="expected observation")
    assert observed == {"exit": 0, "observed": ["expected observation"]}
