"""Health uses this run's evidence and separates candidates from releases."""
import json

from scripts import family_health as health


def job(name, conclusion="success", attempt=2):
    return {"name": name, "id": 29, "run_id": 71, "run_attempt": attempt,
            "status": "completed", "conclusion": conclusion}


def test_health_never_inherits_a_green_result():
    name = "Platform (go, windows-latest)"
    for rows in ([], [job(name, attempt=1)], [job(name), job(name)],
                 [dict(job(name), run_id=72)]):
        assert health.outcome(rows, name, 71, 2)["status"] == "unknown"
    assert health.outcome([job(name)], name, 71, 2)["status"] == "success"
    for state in ("failure", "skipped", "cancelled", "timed_out", None):
        result = health.outcome([job(name, state)], name, 71, 2)
        assert result["status"] != "success"
        assert result["url"].endswith("/runs/71/job/29")


def test_conformance_requires_current_ids_and_proof():
    spec = {"spec_version": "1", "requirements": [{"id": "test"}]}
    row = {"status": "met", "evidence": "automation", "checks": ["test_cli"]}
    report = {"implementation": "ckeletin-go", "spec_version": "1", "requirements": {"test": row}}
    assert health.conformance("go", report, spec)["status"] == "failure"
    for fields in ({"spec_version": "0"}, {"implementation": "wrong"},
                   {"requirements": {"another": row}},
                   {"requirements": {"test": dict(row, checks=[])}},
                   {"requirements": {"test": dict(row, status="partial")}}):
        assert health.conformance("go", {**report, **fields}, spec)["status"] != "success"


def test_release_labels_are_distinct_from_tested_sources():
    tags = [{"name": "framework-v0.2.9"}, {"name": "v1.0.0"},
            {"name": "framework-v0.2.23"}, {"name": "framework-v0.2.24-rc1"}]
    assert health.framework_tag(tags) == "framework-v0.2.23"
    assert health.framework_tag([]) is None
    assert health.stable_release([{"tag_name": "draft", "draft": True},
                                  {"tag_name": "test", "prerelease": True}]) is None


def test_report_preserves_unknowns_and_escapes_text(tmp_path):
    def offline(path):
        raise OSError("offline")

    doc = health.collect(71, 2, "c" * 40, offline)
    assert len(doc["implementations"]) == 3
    assert len(doc["checks"]) == 14
    assert all(row["status"] == "unknown" for row in doc["checks"].values())
    assert all(row["release"] == "unknown" for row in doc["implementations"])
    doc["implementations"][0]["release"] = "<img onerror=bad>"
    health.write(doc, tmp_path)
    assert json.loads((tmp_path / "health.json").read_text()) == doc
    html = (tmp_path / "index.html").read_text()
    assert "<img" not in html and "&lt;img" in html
    assert "ioguard" in html and "Muster" in html and "Windows" in html
    for name in ("ioguard", "muster"):
        for stage in ("start", "adoption"):
            assert doc["sources"][name][stage] in html
    assert "0/9" in html and "unknown" in html
    assert "unknown" in (tmp_path / "summary.md").read_text()
