"""OUT-005 needs successful business calls, real controls and matching job evidence."""

import json
from types import SimpleNamespace

import pytest

from acceptance import output_isolation as probe
from scripts import family_health as health


@pytest.mark.parametrize("streams", [("debug\n", ""), ("", "debug\n")])
def test_baseline_output_fails_only_business_isolation(tmp_path, monkeypatch, streams):
    receipt = tmp_path / "receipt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(receipt))
    monkeypatch.setattr(probe, "observe", lambda *_: streams)
    monkeypatch.setattr(probe, "check", lambda lang, work: probe.exercise(work, lang))
    assert probe.main("go") == 1
    assert receipt.read_text() == "out005=failed\n"


@pytest.mark.parametrize("problem", ["missing", "swapped", "duplicate", "guard", "build", "none"])
def test_controls_cannot_be_mistaken_for_a_real_violation(tmp_path, monkeypatch, problem):
    receipt = tmp_path / "receipt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(receipt))
    monkeypatch.setattr(probe, "check", lambda lang, work: probe.exercise(tmp_path, lang))
    controls = probe.CONTROLS["python"]
    for control in controls:
        path = tmp_path / control.file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(control.before)
    out, err = ("OUT-005\n", ""), ("", "OUT-005\n")
    second = {"swapped": out, "duplicate": ("", "OUT-005\n" * 2)}.get(problem, err)
    results = iter([("", ""), out, second])

    def observe(*args):
        if problem == "build":
            raise AssertionError("build failed")
        return next(results)

    monkeypatch.setattr(probe, "observe", observe)
    monkeypatch.setattr(probe, "guard", lambda *args: problem != "guard" or len(args) == 2)
    if problem == "missing":
        monkeypatch.setitem(probe.CONTROLS, "python", controls[:1])
    if problem == "none":
        assert probe.main("python") == 0
        assert receipt.read_text() == "out005=verified\n"
    else:
        with pytest.raises(AssertionError) as caught:
            probe.main("python")
        assert not isinstance(caught.value, probe.Violation)
        assert not receipt.exists()
    for control in controls:
        assert (tmp_path / control.file).read_text() == control.before


@pytest.mark.parametrize("lang", ["python", "go", "rust"])
def test_native_rejection_must_locate_the_injected_line(tmp_path, monkeypatch, lang):
    control = probe.CONTROLS[lang][0]
    if lang == "rust":
        message = {"code": {"code": "clippy::print_stdout"}, "level": "error",
                   "spans": [{"file_name": control.file, "line_start": 9, "is_primary": True}]}
        output = json.dumps({"reason": "compiler-message", "message": message})
        code = 101
    elif lang == "go":
        output = "Direct output in business logic\n" + control.file + ":9:" + control.addition
        code = 201
    else:
        output = json.dumps([control.file + ":9: layer writes a stream directly"])
        code = 0
    result = SimpleNamespace(stdout=output, returncode=code)
    monkeypatch.setattr(probe, "run", lambda *args, **kwargs: result)
    assert probe.guard(tmp_path, lang, control, 9)
    assert not probe.guard(tmp_path, lang, control, 10)
    if lang == "rust":
        result.stdout = output.replace("print_stdout", "print_stderr")
        with pytest.raises(ValueError, match="Unrelated"):
            probe.guard(tmp_path, lang, control, 9)


def test_health_needs_one_matching_attempt_and_distinguishes_failure():
    name = "Consumer (go)"
    job = {"name": name, "id": 29, "run_id": 71, "run_attempt": 2, "status": "completed"}
    check = {"name": "Check business output isolation", "conclusion": "success"}
    marker = {"name": "Record OUT-005 violation", "conclusion": "skipped"}
    full = {"name": "Record OUT-005 verification", "conclusion": "success"}
    skipped = dict(full, conclusion="skipped")
    broken, found = dict(check, conclusion="failure"), dict(marker, conclusion="success")
    prior = dict(job, run_attempt=1, conclusion="success", steps=[check, marker, full])
    for steps, conclusion, expected in [
        ([check, marker, full], "success", "verified"),
        ([check, marker], "success", "unverified"),
        ([check, marker, full, full], "success", "unverified"),
        ([check, marker, skipped], "success", "unverified"),
        ([check, found, full], "success", "unverified"),
        ([broken, marker, skipped], "failure", "unverified"),
        ([broken, found, full], "failure", "unverified"),
        ([broken, found, skipped], "failure", "failed"),
    ]:
        current = dict(job, conclusion=conclusion, steps=steps)
        assert health.outcome([prior, current], name, 71, 2)["business"] == expected


@pytest.mark.parametrize("lang", ["go", "py", "rust"])
def test_verification_also_requires_cli_evidence(tmp_path, lang):
    rule = "CKSPEC-OUT-005"
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": rule, "level": "MUST"}]}
    results = dict(status="success", url="job/29", business="verified", streams="verified",
                   machine="verified", shadow="verified")

    def assess(job):
        return health.assess(lang, tmp_path, spec, job)["requirements"][rule]

    assert assess(results)["status"] == "verified"
    assert assess(results)["url"] == "job/29"
    for field in ("business", "streams", "machine", "shadow"):
        assert assess({**results, field: "unverified"})["status"] == "unverified"
    assert assess(dict(status="failure", business="failed", url="job/29"))["status"] == "failed"
