"""A declaration and an observation answer different questions."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from scripts import family_health as health
from scripts.aggregate_conformance import aggregate

DIGEST = "b" * 64
RID = "CKSPEC-TEST-005"
MANIFEST = {"spec_version": "0.16.0", "content_sha256": DIGEST,
            "requirements": [{"id": RID, "level": "MUST", "verification": "automated"}]}


def publication(root):
    (root / "case.py").write_text("def test_reject():\n    pass\n")
    return {"implementation": "ckeletin-py", "spec_version": "0.16.0",
            "scope": "declarations", "spec_sha256": DIGEST,
            "summary": {"total": 1, "declared": 1, "partial": 0, "deferred": 0},
            "requirements": {RID: {
                "status": "declared", "checks": ["run"], "evidence": "test the proposed revision",
                "enforcement_level": "test", "violation_tests": ["case.py::test_reject"]}}}


@pytest.mark.parametrize("case", ["missing", "verdict", "count", "bool", "invalid", "no mechanism",
                                  "no proof", "no symbol", "no file", "wrong digest", "blank",
                                  "misleading status", "wrong type", "unknown", "bad scope", "empty summary"])
def test_false_success_cases_do_not_replace_snapshot(tmp_path, case):
    doc = publication(tmp_path)
    row = doc["requirements"][RID]
    if case == "missing":
        del doc["summary"]
    elif case == "verdict":
        doc["summary"]["passed"] = False
    elif case == "count":
        doc["summary"]["declared"] = 0
    elif case == "bool":
        doc["summary"]["total"] = True
    elif case == "invalid":
        row["enforcement_level"] = "made-up"
    elif case == "no mechanism":
        del row["enforcement_level"]
    elif case == "no proof":
        row["violation_tests"] = []
    elif case == "no symbol":
        row["violation_tests"] = ["case.py::test_renamed"]
    elif case == "no file":
        row["violation_tests"] = ["missing.py::test_missing"]
    elif case == "wrong digest":
        doc["spec_sha256"] = "bad"
    elif case == "blank":
        row["evidence"] = " "
    elif case == "misleading status":
        row["status"] = "met"
    elif case == "wrong type":
        row["checks"] = "cmd"
    elif case == "unknown":
        row["status"] = []
    elif case == "bad scope":
        doc["scope"] = "verified"
    else:
        doc["summary"] = None
    target = tmp_path / "ckeletin-py.yaml"
    target.write_text("last good snapshot")
    source = tmp_path / "report.json"
    source.write_text(json.dumps(doc))
    assert aggregate(str(tmp_path), "2026-12-15", registry={"ckeletin-py": str(source)}) == ([], ["ckeletin-py"])
    assert target.read_text() == "last good snapshot"
    assert health.conformance("py", doc, MANIFEST, tmp_path)["status"] == "failure"


def test_current_source_is_not_a_passing_test(tmp_path):
    doc = publication(tmp_path)
    result = health.conformance("py", doc, MANIFEST, tmp_path)
    assert result["status"] == "unverified"
    assert result["counts"]["unverified"] == 1
    assert "1/1 met" not in result["label"]
    changed = deepcopy(doc)
    changed["spec_sha256"] = "e" * 64
    assert health.conformance("py", changed, MANIFEST, tmp_path)["status"] == "stale"
    assert health.conformance("py", doc, MANIFEST)["status"] == "unknown"


@pytest.mark.parametrize("body", [b"", b" \t\r\n", b"Notes\xff"])
def test_matching_review_requires_readable_nonblank_text(tmp_path, body):
    from scripts.evidence import changelog

    (tmp_path / "CHANGELOG.md").write_bytes(body)
    record = dict(reviewer="Reader", reviewed_on="2025-01-01",
                  reference="review #12", sha256=sha256(body).hexdigest())
    (tmp_path / "changelog-review.json").write_text(json.dumps(record))

    rows = changelog(tmp_path, "go")
    assert rows["CKSPEC-CL-001"]["status"] == "failed"
    assert rows["CKSPEC-CL-006"]["status"] == "unverified"
    assert health.changelog_review(tmp_path) == rows["CKSPEC-CL-006"]


def test_review_can_approve_unchanged_text_but_cannot_follow_an_edit(tmp_path):
    body = b"An unchanged draft\n"
    path = tmp_path / "CHANGELOG.md"
    path.write_bytes(body)
    assert health.changelog_review(tmp_path)["status"] == "unverified"
    proof = tmp_path / "changelog-review.json"
    record = {"reviewer": "Example maintainer", "reviewed_on": "2026-12-15",
              "reference": "review #12", "sha256": sha256(body).hexdigest()}
    for key in record:
        proof.write_text(json.dumps({k: v for k, v in record.items() if k != key}))
        assert health.changelog_review(tmp_path)["status"] == "unverified"
    proof.write_text(json.dumps(record))
    assert health.changelog_review(tmp_path)["status"] == "reviewed"
    path.write_bytes(body + b"More text")
    assert health.changelog_review(tmp_path)["status"] == "unverified"
    path.write_bytes(body)
    assert health.changelog_review(tmp_path)["status"] == "reviewed"
    for broken in ("", "[]", "null", "{"):
        proof.write_text(broken)
        assert health.changelog_review(tmp_path)["status"] == "unverified"


def test_legacy_summary_cannot_disagree_with_rows():
    doc = {"implementation": "ckeletin-py", "spec_version": "0.15.0",
           "requirements": {RID: {"status": "met", "checks": ["test"], "evidence": "check",
                                 "violation_tests": ["file"], "enforcement_level": "test"}},
           "summary": {"total": 1, "met": 1, "passed": False}}
    spec = dict(MANIFEST, spec_version="0.15.0")
    assert health.conformance("py", doc, spec)["status"] == "failure"

def test_case_must_have_actually_run_once():
    from scripts.consumer_cases import confirm
    passed = '<testcase classname="acceptance.lifecycle" name="test_consumer[python]" />'
    upgrade = '<testcase classname="acceptance.lifecycle" name="test_recorded_upgrade[python-release]" />'
    confirm("python", f"<testsuite>{passed}{upgrade}</testsuite>")
    for invalid in ("", passed * 2, passed.replace("python", "rust"), passed.replace("lifecycle", "elsewhere"),
                    *(passed.replace("/>", f"><{state}/></testcase>") for state in ("skipped", "failure", "error"))):
        with pytest.raises(ValueError):
            confirm("python", f"<testsuite>{invalid}{upgrade}</testsuite>")


def test_lifecycle_needs_specific_case_evidence(tmp_path):
    doc = publication(tmp_path)
    other = "CKSPEC-UPD-005"
    spec = deepcopy(MANIFEST)
    spec["requirements"].append(dict(spec["requirements"][0], id=other))
    doc["requirements"][other] = doc["requirements"][RID]
    doc["summary"].update(total=2, declared=2)
    check = {"status": "success", "url": "https://example.com/job"}
    for status in ("success", "skipped", "failure", "unknown"):
        assessment = health.conformance("py", doc, spec, tmp_path, dict(check, status=status))
        assert assessment["counts"]["verified"] == 0
    check["cases_confirmed"] = True
    assessment = health.conformance("py", doc, spec, tmp_path, check)
    assert assessment["requirements"][other]["status"] == "verified"
    assert assessment["requirements"][other]["url"] == check["url"]
    assert assessment["requirements"][RID]["status"] == "partial"
    assert assessment["by_level"]["MUST"]["partial"] == 1
    assert assessment["status"] == "unverified"


def test_repeated_id_is_rejected():
    from scripts.aggregate_conformance import parse_report
    with pytest.raises(ValueError):
        parse_report('{"requirements": {"A": {}, "A": {}}}')


def test_independent_history_observation(tmp_path):
    from scripts.evidence import changelog
    body = """# Changelog
Semantic Versioning
## [Unreleased]
## [1.1.0] - 2024-02-29
### Added
- New operation.
## [1.0.0] - 2024-01-31
### Changed
- Better feedback.

[Unreleased]: https://github.com/peiman/ckeletin-py/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/peiman/ckeletin-py/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/peiman/ckeletin-py/releases/tag/v1.0.0
"""
    path = tmp_path / "CHANGELOG.md"
    path.write_text(body)
    result = changelog(tmp_path, "py")
    assert result["CKSPEC-CL-001"]["status"] == "partial"
    assert result["CKSPEC-CL-001"]["presence"] == "verified"
    assert result["CKSPEC-CL-001"]["authority"] == "unverified"
    for suffix in ("003", "005", "007"):
        assert result["CKSPEC-CL-" + suffix]["status"] == "verified"
    assert result["CKSPEC-CL-004"]["status"] == "partial"
    assert result["CKSPEC-CL-006"]["status"] == "unverified"
    for old, new, rid in (("2024-02-29", "2025-02-29", "003"), ("2024-01-31", "2024-03-01", "002"),
                          ("### Added", "### Gossip", "002"), ("## [Unreleased]", "", "005"),
                          ("1.1.0...HEAD", "1.1.0...main", "007"), ("v1.0.0...", "v0.9.9...", "007"),
                          ("2024-01-31", "01/31/2024", "003"), ("1.1.0]", "01.1.0]", "004")):
        path.write_text(body.replace(old, new))
        assert changelog(tmp_path, "py")["CKSPEC-CL-" + rid]["status"] == "failed"


def test_native_boundary_and_consumer_credit_are_independent(tmp_path):
    doc = publication(tmp_path)
    spec = deepcopy(MANIFEST)
    for rid in ("CKSPEC-TEST-002", "CKSPEC-OUT-002", "CKSPEC-OUT-003", "CKSPEC-AGENT-006"):
        spec["requirements"].append(dict(spec["requirements"][0], id=rid))
        doc["requirements"][rid] = doc["requirements"][RID]
    doc["summary"].update(total=5, declared=5)
    name = "Consumer (python)"
    case = {"name": "Confirm lifecycle cases", "conclusion": "success"}
    floor = {"name": "Check statement coverage boundary", "conclusion": "success"}
    job = {"name": name, "run_id": 41, "run_attempt": 2, "id": 152,
           "status": "completed", "conclusion": "success"}
    for steps, credited in [([case], False), ([case, floor, floor], False),
                            ([case, dict(floor, conclusion="skipped")], False), ([case, floor], True)]:
        check = health.outcome([dict(job, steps=steps)], name, 41, 2)
        results = health.conformance("py", doc, spec, tmp_path, check)["requirements"]
        assert results["CKSPEC-TEST-002"]["status"] == ("partial" if credited else "unverified")
        assert results["CKSPEC-OUT-002"]["status"] == "unverified"
        assert results["CKSPEC-OUT-003"]["status"] == "unverified"
        assert results["CKSPEC-AGENT-006"]["status"] == "partial"


def test_current_aggregate_uses_the_same_manifest_and_source(tmp_path, monkeypatch):
    from scripts import aggregate_conformance as aggregation
    spec = tmp_path / "manifest.json"
    spec.write_text(json.dumps(MANIFEST))
    monkeypatch.setattr(aggregation, "MANIFEST", spec)
    source = tmp_path / "publisher.json"
    doc = publication(tmp_path)
    registry = {"ckeletin-py": str(source)}
    source.write_text(json.dumps(doc))
    assert aggregate(str(tmp_path), "2026-12-15", registry=registry) == (["ckeletin-py"], [])
    snapshot = tmp_path / "ckeletin-py.yaml"
    saved = snapshot.read_bytes()
    for field, value in [("checks", ["case.py::missing"]), ("violation_tests", ["../case.py"]),
                         ("violation_tests", ["case.py::renamed"])]:
        damaged = deepcopy(doc)
        damaged["requirements"][RID][field] = value
        source.write_text(json.dumps(damaged))
        assert aggregation.check_drift(str(tmp_path), registry)["ckeletin-py"] == "malformed"
        assert aggregate(str(tmp_path), "2026-12-16", registry=registry) == ([], ["ckeletin-py"])
        assert snapshot.read_bytes() == saved


def test_incomplete_mapping_cannot_receive_credit(tmp_path):
    doc = publication(tmp_path)
    doc["requirements"][RID]["status"] = "deferred"
    doc["summary"].update(deferred=1, declared=0)
    assert health.conformance("py", doc, MANIFEST, tmp_path)["status"] == "failure"


def test_jobs_cannot_be_relabelled_with_a_different_pin():
    from base64 import b64encode
    revision = "a" * 40
    job = {"head_sha": revision, "run_id": 45, "run_attempt": 2}
    jobs = [job]
    pins = {"go": {"next": "b" * 40}}

    def fetch(path):
        assert path == f"ckeletin/contents/acceptance/consumer/sources.json?ref={revision}"
        return {"content": b64encode(json.dumps(pins).encode()).decode()}

    assert health.source_jobs(jobs, 45, 2, pins, fetch) == jobs
    for wrong in ({"go": {"next": "c" * 40}}, {}, None):
        assert health.source_jobs(jobs, 45, 2, wrong, fetch) == []
    assert health.source_jobs(jobs, 45, 1, pins, fetch) == []
    assert health.source_jobs([job, dict(job, head_sha="d" * 40)], 45, 2, pins, fetch) == []
    assert health.source_jobs(jobs, 45, 2, pins, lambda _: None) == []


def test_inconsistent_extra_verdict_cannot_hide_behind_declared(tmp_path):
    for key in ("passed", "verified", "verdict"):
        doc = publication(tmp_path)
        doc["requirements"][RID][key] = True
        assert health.conformance("py", doc, MANIFEST, tmp_path)["status"] == "failure"


def test_invalid_or_future_review_stays_unverified(tmp_path):
    body = b"Unreleased\n"
    (tmp_path / "CHANGELOG.md").write_bytes(body)
    record = {"reviewer": "Alex", "reviewed_on": "2024-01-01",
              "reference": "review #12", "sha256": sha256(body).hexdigest()}
    for invalid in ({"reviewer": "\n"}, {"reference": {}}, {"reviewed_on": "2023-02-29"},
                    {"reviewed_on": "2999-01-01"}, {"reviewed_on": "20240101"}):
        (tmp_path / "changelog-review.json").write_text(json.dumps({**record, **invalid}))
        assert health.changelog_review(tmp_path)["status"] == "unverified"


@pytest.mark.parametrize("rule,step,credit", [
    ("OUT-002", "Check generated machine mode", "verified"),
    ("OUT-006", "Check generated build identity", "verified"),
    ("OUT-001", "Check generated streams and shadow logging", "verified"),
    ("OUT-004", "Check generated streams and shadow logging", "verified"),
])
def test_output_credit_needs_a_unique_observation_and_violation_marker(tmp_path, rule, step, credit):
    doc = publication(tmp_path)
    rid = "CKSPEC-" + rule
    doc["requirements"][rid] = doc["requirements"].pop(RID)
    spec = deepcopy(MANIFEST)
    spec["requirements"][0]["id"] = rid
    name = "Consumer (python)"
    case = {"name": step, "conclusion": "success"}
    marker = {"name": f"Record {rule} violation", "conclusion": "skipped"}
    job = {"name": name, "run_id": 41, "run_attempt": 2, "id": 152, "status": "completed"}
    failed = dict(case, conclusion="failure")
    for result, steps, expected in [
        ("success", [case, marker], credit),
        ("success", [case], "unverified"),
        ("success", [marker], "unverified"),
        ("success", [case, case, marker], "unverified"),
        ("success", [dict(case, conclusion="skipped"), marker], "unverified"),
        ("failure", [failed, marker], "unverified"),
        ("failure", [failed, dict(marker, conclusion="success")], "failed"),
    ]:
        if rule in {"OUT-001", "OUT-004"}:
            steps.append({"name": f"Record {rule} verification",
                          "conclusion": "success" if result == "success" else "skipped"})
        if rule == "OUT-002":
            steps.append({"name": "Record OUT-003 violation", "conclusion": "skipped"})
        if rule in {"OUT-001", "OUT-004"}:
            other = "OUT-004" if rule == "OUT-001" else "OUT-001"
            steps.append({"name": f"Record {other} violation", "conclusion": "skipped"})
        check = health.outcome([dict(job, conclusion=result, steps=steps)], name, 41, 2)
        row = health.conformance("py", doc, spec, tmp_path, check)["requirements"][rid]
        assert row["status"] == expected
        if expected != "unverified":
            assert row["url"] == check["url"]


def test_output_evidence_is_never_inferred_from_lifecycle_or_ambiguous_markers():
    name = "Consumer (go)"
    job = {"name": name, "run_id": 41, "run_attempt": 2, "id": 152, "status": "completed"}
    lifecycle = {"name": "Confirm lifecycle cases", "conclusion": "success"}
    case = {"name": "Check generated streams and shadow logging", "conclusion": "failure"}
    mixed = {"name": "Record OUT-001 violation", "conclusion": "success"}
    audit = {"name": "Record OUT-004 violation", "conclusion": "success"}
    for state, steps in [("success", [lifecycle]), ("failure", [case, mixed]),
                         ("failure", [case, mixed, audit]), ("failure", [case, audit, audit])]:
        result = health.outcome([dict(job, conclusion=state, steps=steps)], name, 41, 2)
        assert result["streams"] == result["shadow"] == "unverified"


def test_envelope_credit_requires_consistent_markers_in_the_same_attempt(tmp_path):
    doc = publication(tmp_path)
    rid = "CKSPEC-OUT-003"
    doc["requirements"][rid] = doc["requirements"].pop(RID)
    spec = deepcopy(MANIFEST)
    spec["requirements"][0]["id"] = rid
    name = "Consumer (python)"
    job = {"name": name, "run_id": 41, "run_attempt": 2, "id": 152, "status": "completed"}
    labels = ["Check generated machine mode", "Record OUT-002 violation", "Record OUT-003 verification",
              "Record OUT-003 partial evidence", "Record OUT-003 violation"]
    for states, expected in [
        (["success", "skipped", "success", "skipped", "skipped"], "verified"),
        (["success", "skipped", "skipped", "success", "skipped"], "partial"),
        (["success", "skipped", "success", "success", "skipped"], "unverified"),
        (["success", "skipped", "success", "skipped"], "unverified"),
        (["success", "skipped", "skipped", "skipped", "skipped"], "unverified"),
        (["failure", "skipped", "skipped", "skipped", "success"], "failed"),
        (["failure", "success", "skipped", "skipped", "success"], "unverified"),
        (["failure", "skipped", "success", "skipped", "success"], "unverified"),
        (["failure", "skipped", "skipped", "skipped", "skipped"], "unverified"),
    ]:
        steps = [{"name": label, "conclusion": state} for label, state in zip(labels, states)]
        current = dict(job, conclusion=states[0], steps=steps)
        check = health.outcome([current], name, 41, 2)
        row = health.conformance("py", doc, spec, tmp_path, check)["requirements"][rid]
        assert row["status"] == expected
        if expected != "unverified":
            assert row["url"] == check["url"]
        if states[0] == "failure":
            assert check["machine"] == "unverified"
        duplicate = dict(current, steps=[*steps, steps[2]])
        assert health.outcome([duplicate, dict(current, run_attempt=1)], name, 41, 2)["envelope"] == "unverified"


@pytest.mark.parametrize("rule,field,other,independent", [
    ("OUT-001", "streams", "OUT-004", "shadow"),
    ("OUT-004", "shadow", "OUT-001", "streams"),
])
def test_sampled_or_ambiguous_jobs_cannot_verify_the_catalog(rule, field, other, independent):
    name = "Consumer (go)"
    job = {"name": name, "run_id": 41, "run_attempt": 2, "id": 152, "status": "completed", "conclusion": "success"}
    case = {"name": "Check generated streams and shadow logging", "conclusion": "success"}
    markers = [{"name": f"Record {rule} violation", "conclusion": "skipped"} for rule in ("OUT-001", "OUT-004")]
    markers.append({"name": f"Record {other} verification", "conclusion": "success"})
    full = {"name": f"Record {rule} verification", "conclusion": "success"}
    prior = dict(job, run_attempt=1, steps=[case, *markers, full])
    for extra in ([], [full, full], [dict(full, conclusion="skipped")]):
        check = health.outcome([prior, dict(job, steps=[case, *markers, *extra])], name, 41, 2)
        assert check[field] == "unverified"
        assert check[independent] == "verified"


@pytest.mark.parametrize("where,claim", [
    ("report", {"status": "passed"}),
    ("report", {"success": True}),
    ("report", {"execution": {"passed": True}}),
    ("row", {"result": "success"}),
    ("row", {"notes": {"verified": True}}),
    ("row", {"evidence": {"passed": True}}),
    ("row", {"execution": {"verified": True}}),
    ("feedback", {"passed": True}),
    ("feedback", {"signals": [{"verified": True}]}),
    ("summary", {"passed": True}),
])
def test_execution_claims_cannot_be_projected_away(tmp_path, monkeypatch, where, claim):
    from scripts import aggregate_conformance as aggregation

    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(MANIFEST))
    monkeypatch.setattr(aggregation, "MANIFEST", manifest)
    source = tmp_path / "report.json"
    doc = publication(tmp_path)
    doc["feedback"] = [{"id": RID, "signals": ["review-enforcement"], "reason": "review"}]
    source.write_text(json.dumps(doc))
    registry = {"ckeletin-py": str(source)}
    assert aggregate(str(tmp_path), "2026-12-15", registry=registry) == (["ckeletin-py"], [])
    snapshot = tmp_path / "ckeletin-py.yaml"
    saved = snapshot.read_bytes()
    target = {"report": doc, "row": doc["requirements"][RID],
              "summary": doc["summary"], "feedback": doc["feedback"][0]}[where]
    target.update(claim)
    source.write_text(json.dumps(doc))
    assert health.conformance("py", doc, MANIFEST, tmp_path)["status"] == "failure"
    assert aggregation.check_drift(str(tmp_path), registry)["ckeletin-py"] == "malformed"
    assert aggregate(str(tmp_path), "2026-12-16", registry=registry) == ([], ["ckeletin-py"])
    assert snapshot.read_bytes() == saved


@pytest.mark.parametrize("where,field", [
    ("report", "execution"), ("report", "report_date"), ("row", "execution"), ("row", "violation_evidence"),
])
def test_snapshots_cannot_add_execution_claims(tmp_path, where, field):
    from scripts import aggregate_conformance as aggregation

    data = aggregation.report_to_conformance(publication(tmp_path), "2026-12-15")
    target = data if where == "report" else data["requirements"][RID]
    target[field] = {"passed": True}
    with pytest.raises(ValueError):
        aggregation.validate_snapshot("ckeletin-py", data)


@pytest.mark.parametrize("body", [None, b" \n", b"\xff", b"directory"])
def test_changelog_requires_readable_nonempty_root(tmp_path, body):
    from scripts.evidence import changelog
    path = tmp_path / "CHANGELOG.md"
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / path.name).write_text("# Changelog\n## [Unreleased]\n")
    if body == b"directory":
        path.mkdir()
    elif body is not None:
        path.write_bytes(body)
    result = changelog(tmp_path, "go")["CKSPEC-CL-001"]
    assert result["status"] == result["presence"] == "failed"
    assert result["authority"] == "unverified"


def test_changelog_authority_is_independent_of_wording(tmp_path):
    from scripts.evidence import changelog
    path = tmp_path / "CHANGELOG.md"
    path.write_text("# Changelog\nMirror of the release history.\n")
    pin = "a" * 40
    review = dict(sha256=sha256(path.read_bytes()).hexdigest(), reviewer="Reader",
                  reference="correction #12", reviewed_on="2025-01-01")
    decision = dict(review, pin=pin, authoritative=True)

    def evaluate(**changes):
        return changelog(tmp_path, "rust", pin=pin, authority={**decision, **changes})

    root, wording = "CKSPEC-CL-001", "CKSPEC-CL-006"
    assert evaluate()[root]["status"] == "reviewed"
    assert evaluate()[wording]["status"] == "unverified"
    (tmp_path / "changelog-review.json").write_text(json.dumps(review))
    assert changelog(tmp_path, "rust")[root]["status"] == "partial"
    conflict = evaluate(authoritative=False)
    assert conflict[root]["presence"] == "verified"
    assert conflict[root]["authority"] == conflict[root]["status"] == "failed"
    assert conflict[wording]["status"] == "reviewed"
    for change in (dict(pin="b" * 40), dict(sha256=DIGEST), dict(authoritative="false"),
                   dict(reviewer=" "), dict(reference=""), dict(reviewed_on="9999-12-31")):
        assert evaluate(**change)[root]["status"] == "partial"
    path.write_text("Corrected history")
    assert evaluate()[root]["status"] == "partial"
    path.unlink()
    assert evaluate()[root]["status"] == "failed"


def test_family_health_uses_only_the_pinned_authority_decision(tmp_path, monkeypatch):
    monkeypatch.setattr(health, "ROOT", tmp_path)
    (tmp_path / "feedback").mkdir()
    path = tmp_path / "CHANGELOG.md"
    path.write_text("# Changelog")
    pin = "c" * 40
    record = dict(sha256=sha256(path.read_bytes()).hexdigest(), reviewer="Reader",
                  reference="correction #12", reviewed_on="2025-01-01", pin=pin, authoritative=False)
    register = tmp_path / "feedback/register.json"
    rid = "CKSPEC-CL-001"
    spec = deepcopy(MANIFEST)
    spec["requirements"][0].update(id=rid, verification="partial")
    doc = publication(tmp_path)
    doc["requirements"][rid] = doc["requirements"].pop(RID)

    def evaluate(lang, revision):
        register.write_text(json.dumps({"changelog_authority": {lang: record}}))
        return health.conformance("py", doc, spec, tmp_path, pin=revision)

    assert evaluate("go", pin)["counts"]["partial"] == 1
    assert evaluate("py", "d" * 40)["counts"]["partial"] == 1
    assert evaluate("py", pin)["counts"]["failed"] == 1
    record["authoritative"] = True
    assert evaluate("py", pin)["counts"]["reviewed"] == 1


def test_family_health_binds_the_enforcement_review_to_the_right_audit(tmp_path, monkeypatch):
    monkeypatch.setattr(health, "ROOT", tmp_path)
    (tmp_path / "feedback").mkdir()
    register = tmp_path / "feedback/register.json"
    rid = "CKSPEC-ENF-004"
    spec = deepcopy(MANIFEST)
    spec["requirements"][0].update(id=rid, verification="partial")
    doc = publication(tmp_path)
    doc["requirements"][rid] = doc["requirements"].pop(RID)
    pin = "c" * 40
    table = tmp_path / "ENFORCEMENT.md"
    table.write_bytes(b"Current audit")
    record = dict(sha256=sha256(table.read_bytes()).hexdigest(), reviewer="Reader", kind="human",
                  reference="Independent trace", reviewed_on="2025-01-01", pin=pin, complete=True)
    job = dict(status="success", url="job", cases_confirmed=True, audit="partial")

    def grade(lang):
        register.write_text(json.dumps({"enforcement_audit": {lang: record}}))
        return health.conformance("py", doc, spec, tmp_path, job, pin=pin)["requirements"][rid]["status"]

    assert grade("rust") == "partial"
    assert grade("py") == "reviewed"
    record["complete"] = False
    assert grade("py") == "failed"
    table.write_bytes(b"Revised audit")
    assert grade("py") == "partial"


def test_pending_review_identifies_the_exact_text_without_granting_approval(tmp_path):
    changelog = tmp_path / "CHANGELOG.md"
    assert "sha256" not in health.changelog_review(tmp_path)
    for contents in (b"Draft\n", b"Draft\r\n"):
        changelog.write_bytes(contents)
        row = health.changelog_review(tmp_path)
        assert row["status"] == "unverified"
        assert row["path"] == "CHANGELOG.md"
        assert row["sha256"] == sha256(contents).hexdigest()
        assert "human" in row["reason"]
