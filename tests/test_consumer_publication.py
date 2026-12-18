"""Drift and byte reproduction must be demonstrated independently."""

import json
from subprocess import CompletedProcess

import pytest

from acceptance import publication


def test_reproduction_rejects_reformatting_and_canned_output(tmp_path, monkeypatch):
    report = tmp_path / "conformance-report.json"
    original = json.dumps({"requirements": {publication.TARGET: {"evidence": "original"}}}).encode()
    report.write_bytes(original)
    mapping = tmp_path / publication.FILES["python"]
    mapping.parent.mkdir()
    mapping.write_text("CLAIMS = {}")
    for result, reason in [(original + b"\n", "published bytes"), (original, "changed evidence")]:
        def canned(*args):
            assert not report.exists()
            report.write_bytes(result)

        monkeypatch.setattr(publication, "run", canned)
        with pytest.raises(publication.Violation, match=reason):
            publication.reproduce(tmp_path, "python", report, original)


@pytest.mark.parametrize("code,diagnostic,rewrite,error", [
    (0, "conform drift", False, publication.Violation),
    (1, "conform drift", True, publication.Violation),
    (1, "missing dependency", False, RuntimeError),
])
def test_drift_needs_a_specific_non_destructive_refusal(tmp_path, monkeypatch, code, diagnostic, rewrite, error):
    report = tmp_path / "conformance-report.json"
    original = b'{"requirements":{"example":{"evidence":"original"}}}'
    report.write_bytes(original)

    def simulate(*args, **kwargs):
        if report.read_bytes() == original:
            return CompletedProcess(args, 0, "declaration checks passed")
        assert json.loads(report.read_bytes())["requirements"]["example"]["evidence"] == "Stale. original"
        if rewrite:
            report.write_bytes(original)
        return CompletedProcess(args, code, diagnostic)

    monkeypatch.setattr(publication.subprocess, "run", simulate)
    with pytest.raises(error):
        publication.drift(tmp_path, "python", tmp_path, report)
