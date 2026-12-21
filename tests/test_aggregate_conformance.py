"""Tests for scripts/aggregate_conformance.py."""

import json
import os
from pathlib import Path

import pytest
import yaml

from scripts.aggregate_conformance import (
    NEEDS_REFRESH,
    aggregate,
    check_drift,
    dump_conformance_yaml,
    fetch_report,
    report_to_conformance,
    run_check,
)
from scripts.validate_spec import (
    collect_all_ids,
    generate_requirements_data,
    validate_conformance_coverage,
    validate_conformance_entry,
    validate_conformance_header,
)


def _sample_report():
    """A minimal but representative published report."""
    return {
        "implementation": "ckeletin-go",
        "spec_version": "0.6.0",
        "summary": {"total": 2, "met": 2, "partial": 0, "deferred": 0, "passed": True},
        "requirements": {
            "CKSPEC-ARCH-001": {
                "status": "met",
                "enforcement_level": "linter",
                "evidence": "go-arch-lint enforces the four layers.\n",
                "checks": ["task validate:layering"],
                "violation_tests": ["test/conformance/violation_test.go::TestViolation_ARCH001"],
                "violation_evidence": None,
            },
            "CKSPEC-ENF-001": {
                "status": "met",
                "enforcement_level": "honor-system",
                "evidence": "Meta-requirement.\n",
                "checks": [],
                "violation_tests": [],
                "violation_evidence": "Assessed at review.\n",
            },
        },
    }


class TestReportToConformance:
    def test_header_fields(self):
        out = report_to_conformance(_sample_report(), "2026-06-04")
        assert out["implementation"] == "ckeletin-go"
        assert out["spec_version"] == "0.6.0"
        assert out["report_date"] == "2026-06-04"

    def test_every_entry_has_required_fields(self):
        out = report_to_conformance(_sample_report(), "2026-06-04")
        for req_id, entry in out["requirements"].items():
            assert "status" in entry, req_id
            assert "evidence" in entry, req_id

    def test_checks_become_tests(self):
        out = report_to_conformance(_sample_report(), "2026-06-04")
        assert out["requirements"]["CKSPEC-ARCH-001"]["tests"] == ["task validate:layering"]

    def test_optional_fields_present_when_set(self):
        out = report_to_conformance(_sample_report(), "2026-06-04")
        arch = out["requirements"]["CKSPEC-ARCH-001"]
        assert arch["enforcement_level"] == "linter"
        assert arch["violation_tests"] == [
            "test/conformance/violation_test.go::TestViolation_ARCH001"
        ]

    def test_empty_optional_fields_omitted(self):
        out = report_to_conformance(_sample_report(), "2026-06-04")
        enf = out["requirements"]["CKSPEC-ENF-001"]
        # ENF-001 has empty checks/violation_tests and null violation_evidence handling
        assert "tests" not in enf
        assert "violation_tests" not in enf
        # but it has a violation_evidence string, which IS carried
        assert enf["violation_evidence"] == "Assessed at review."

    def test_evidence_trailing_whitespace_stripped(self):
        out = report_to_conformance(_sample_report(), "2026-06-04")
        assert out["requirements"]["CKSPEC-ARCH-001"]["evidence"] == (
            "go-arch-lint enforces the four layers."
        )

    def test_requirements_sorted_by_id(self):
        report = _sample_report()
        # Insert in reverse order to prove the transform sorts.
        report["requirements"] = dict(reversed(list(report["requirements"].items())))
        out = report_to_conformance(report, "2026-06-04")
        assert list(out["requirements"].keys()) == ["CKSPEC-ARCH-001", "CKSPEC-ENF-001"]


class TestPassesSpecValidation:
    def test_transformed_entries_pass_validators(self):
        out = report_to_conformance(_sample_report(), "2026-06-04")
        assert validate_conformance_header(out, "ckeletin-go.yaml") == []
        for req_id, entry in out["requirements"].items():
            assert validate_conformance_entry(req_id, entry, "ckeletin-go.yaml") == []

    def test_full_coverage_against_real_spec(self, spec_dir):
        """A report covering every real spec ID aggregates to a complete file."""
        spec_ids = {rid for rid, _ in collect_all_ids(spec_dir)}
        data = generate_requirements_data(spec_dir)
        report = {
            "implementation": "ckeletin-go",
            "spec_version": data["spec_version"],
            "requirements": {
                rid: {"status": "met", "evidence": "covered", "checks": ["test -f x"]}
                for rid in spec_ids
            },
        }
        out = report_to_conformance(report, "2026-06-04")
        conformance_ids = set(out["requirements"])
        assert validate_conformance_coverage(spec_ids, conformance_ids, "f.yaml") == []

    def test_dumped_yaml_round_trips(self):
        out = report_to_conformance(_sample_report(), "2026-06-04")
        reparsed = yaml.safe_load(dump_conformance_yaml(out))
        assert reparsed["implementation"] == "ckeletin-go"
        assert set(reparsed["requirements"]) == {"CKSPEC-ARCH-001", "CKSPEC-ENF-001"}


class TestFetchAndAggregate:
    def test_fetch_report_from_local_file(self, tmp_path):
        report = _sample_report()
        p = tmp_path / "report.json"
        p.write_text(json.dumps(report))
        assert fetch_report(str(p))["implementation"] == "ckeletin-go"

    def test_aggregate_writes_file(self, tmp_path):
        report = _sample_report()
        src = tmp_path / "report.json"
        src.write_text(json.dumps(report))
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir()
        written, failed = aggregate(
            str(conf_dir), "2026-06-04",
            registry={"ckeletin-go": str(src)},
        )
        assert written == ["ckeletin-go"]
        assert failed == []
        produced = yaml.safe_load((conf_dir / "ckeletin-go.yaml").read_text())
        assert produced["report_date"] == "2026-06-04"
        assert len(produced["requirements"]) == 2

    def test_aggregate_graceful_on_fetch_failure(self, tmp_path):
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir()
        existing = conf_dir / "ckeletin-go.yaml"
        existing.write_text("implementation: ckeletin-go\n")  # pre-existing, must survive
        written, failed = aggregate(
            str(conf_dir), "2026-06-04",
            registry={"ckeletin-go": str(tmp_path / "does-not-exist.json")},
        )
        assert written == []
        assert failed == ["ckeletin-go"]
        # The existing file is untouched (graceful fallback).
        assert existing.read_text() == "implementation: ckeletin-go\n"

    def test_generated_header_marks_auto_generated(self, tmp_path):
        report = _sample_report()
        src = tmp_path / "report.json"
        src.write_text(json.dumps(report))
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir()
        aggregate(str(conf_dir), "2026-06-04", registry={"ckeletin-go": str(src)})
        text = (conf_dir / "ckeletin-go.yaml").read_text()
        assert "AUTO-GENERATED" in text
        assert "Do NOT edit by hand" in text

    def test_aggregate_graceful_on_malformed_report(self, tmp_path):
        # Valid JSON, but structurally malformed (a requirement entry has no 'status').
        bad = {
            "implementation": "ckeletin-go",
            "spec_version": "0.6.0",
            "requirements": {"CKSPEC-ARCH-001": {"evidence": "x"}},
        }
        src = tmp_path / "bad.json"
        src.write_text(json.dumps(bad))
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir()
        existing = conf_dir / "ckeletin-go.yaml"
        existing.write_text("implementation: ckeletin-go\n")
        written, failed = aggregate(
            str(conf_dir), "2026-06-04",
            registry={"ckeletin-go": str(src)},
        )
        assert written == []
        assert failed == ["ckeletin-go"]
        # The existing file is left untouched (graceful fallback, not truncated).
        assert existing.read_text() == "implementation: ckeletin-go\n"

    def test_one_malformed_report_does_not_block_others(self, tmp_path):
        good = _sample_report()
        good_src = tmp_path / "good.json"
        good_src.write_text(json.dumps(good))
        bad_src = tmp_path / "bad.json"
        bad_src.write_text(json.dumps({"implementation": "x"}))  # missing spec_version
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir()
        written, failed = aggregate(
            str(conf_dir), "2026-06-04",
            # Bad impl first; the good one must still be processed.
            registry={"ckeletin-bad": str(bad_src), "ckeletin-go": str(good_src)},
        )
        assert failed == ["ckeletin-bad"]
        assert written == ["ckeletin-go"]
        assert (conf_dir / "ckeletin-go.yaml").exists()
        assert not (conf_dir / "ckeletin-bad.yaml").exists()


class TestCheckDrift:
    """Classify every registered implementation without writing."""

    def _aggregated(self, tmp_path, report, date="2026-06-04"):
        """Write report.json and aggregate it into conformance/<impl>.yaml,
        returning (conf_dir, src_path, registry)."""
        src = tmp_path / "report.json"
        src.write_text(json.dumps(report))
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir(exist_ok=True)
        registry = {report["implementation"]: str(src)}
        aggregate(str(conf_dir), date, registry=registry)
        return conf_dir, src, registry

    def test_unchanged_when_committed_matches_report(self, tmp_path):
        conf_dir, _src, registry = self._aggregated(tmp_path, _sample_report())
        assert check_drift(str(conf_dir), registry=registry) == {"ckeletin-go": "unchanged"}

    def test_drifted_when_report_data_changes(self, tmp_path):
        conf_dir, src, registry = self._aggregated(tmp_path, _sample_report())
        # The published report now reports a different status — a real change.
        changed = _sample_report()
        changed["requirements"]["CKSPEC-ARCH-001"]["status"] = "partial"
        changed["summary"].update(met=1, partial=1, passed=False)
        src.write_text(json.dumps(changed))
        assert check_drift(str(conf_dir), registry=registry) == {"ckeletin-go": "drifted"}

    def test_report_date_difference_alone_is_not_drift(self, tmp_path):
        # Committed snapshot stamped with an OLD date; report content identical.
        conf_dir, _src, registry = self._aggregated(tmp_path, _sample_report(), date="2020-01-01")
        # A re-stamp is not drift — only a real conformance change is.
        assert check_drift(str(conf_dir), registry=registry) == {"ckeletin-go": "unchanged"}

    def test_new_when_no_committed_file(self, tmp_path):
        src = tmp_path / "report.json"
        src.write_text(json.dumps(_sample_report()))
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir()
        # Registered, but never aggregated → a first run is needed.
        assert check_drift(str(conf_dir), registry={"ckeletin-go": str(src)}) == {
            "ckeletin-go": "new"
        }

    def test_unreachable_when_source_missing(self, tmp_path):
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir()
        registry = {"ckeletin-go": str(tmp_path / "nope.json")}
        assert check_drift(str(conf_dir), registry=registry) == {"ckeletin-go": "unreachable"}

    def test_corrupt_committed_yaml_self_heals_as_drifted(self, tmp_path):
        # A committed snapshot that won't parse must not crash the whole run
        # (per-impl graceful fallback) and — since the report fetches fine — it
        # should be regenerated, i.e. classified "drifted", not skipped.
        src = tmp_path / "report.json"
        src.write_text(json.dumps(_sample_report()))
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir()
        (conf_dir / "ckeletin-go.yaml").write_text("implementation: x\n  : : bad\n[unclosed\n")
        assert check_drift(str(conf_dir), registry={"ckeletin-go": str(src)}) == {
            "ckeletin-go": "drifted"
        }

    def test_malformed_fetchable_report_is_malformed_not_unreachable(self, tmp_path):
        # The report fetches (valid JSON, present) but is structurally invalid
        # (a requirement entry missing 'status'): it cannot be aggregated, so it
        # is "malformed" — distinct from a network failure ("unreachable").
        conf_dir, src, registry = self._aggregated(tmp_path, _sample_report())
        bad = _sample_report()
        del bad["requirements"]["CKSPEC-ARCH-001"]["status"]
        src.write_text(json.dumps(bad))
        assert check_drift(str(conf_dir), registry=registry) == {"ckeletin-go": "malformed"}

    def test_committed_missing_report_date_is_drifted(self, tmp_path):
        # A committed snapshot lacking a required field is non-conformant and
        # must be regenerated, not silently passed as "unchanged".
        conf_dir, _src, registry = self._aggregated(tmp_path, _sample_report())
        committed = yaml.safe_load((conf_dir / "ckeletin-go.yaml").read_text())
        del committed["report_date"]
        (conf_dir / "ckeletin-go.yaml").write_text(yaml.safe_dump(committed))
        assert check_drift(str(conf_dir), registry=registry) == {"ckeletin-go": "drifted"}


class TestRunCheck:
    """run_check is the --check CLI contract the scheduled workflow consumes:
    needs-refresh names on stdout (one per line), the summary on stderr."""

    def _two_impls(self, tmp_path, drift_second=True):
        a = _sample_report()
        a_src = tmp_path / "a.json"
        a_src.write_text(json.dumps(a))
        b = _sample_report()
        b["implementation"] = "ckeletin-rust"
        b_src = tmp_path / "b.json"
        b_src.write_text(json.dumps(b))
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir()
        registry = {"ckeletin-go": str(a_src), "ckeletin-rust": str(b_src)}
        aggregate(str(conf_dir), "2026-06-04", registry=registry)
        if drift_second:
            b["requirements"]["CKSPEC-ENF-001"]["status"] = "deferred"
            b["summary"].update(met=1, deferred=1, passed=False)
            b_src.write_text(json.dumps(b))
        return conf_dir, registry

    def test_stdout_lists_needs_refresh_only(self, tmp_path, capsys):
        conf_dir, registry = self._two_impls(tmp_path)
        capsys.readouterr()  # drain the aggregate() setup output
        run_check(str(conf_dir), registry=registry)
        out = capsys.readouterr()
        # stdout: exactly the drifted impl, one per line — the unchanged one absent.
        assert out.out.split() == ["ckeletin-rust"]

    def test_summary_goes_to_stderr_not_stdout(self, tmp_path, capsys):
        conf_dir, registry = self._two_impls(tmp_path)
        capsys.readouterr()  # drain the aggregate() setup output
        run_check(str(conf_dir), registry=registry)
        out = capsys.readouterr()
        assert "need refresh" in out.err
        assert "ckeletin-go: unchanged" in out.err
        assert "need refresh" not in out.out  # machine-readable stream stays clean

    def test_strict_drift_and_recovery(self, tmp_path, capsys):
        conf_dir, registry = self._two_impls(tmp_path, drift_second=False)
        rust = conf_dir / "ckeletin-rust.yaml"
        original = rust.read_bytes()
        source = tmp_path / "b.json"
        report = json.loads(source.read_text())
        claim = report["requirements"]["CKSPEC-ENF-001"]
        claim["evidence"] = "New evidence for review."
        source.write_text(json.dumps(report))
        before = {p.name: p.read_bytes() for p in conf_dir.iterdir()}
        capsys.readouterr()
        with pytest.raises(SystemExit) as failure:
            run_check(conf_dir, strict=True, registry=registry)
        assert failure.value.code == 1
        output = capsys.readouterr()
        assert output.out.splitlines() == ["ckeletin-rust"]
        assert "ckeletin-go: unchanged" in output.err
        assert "ckeletin-rust: drifted" in output.err
        assert "CKSPEC-ENF-001: evidence" in output.err
        assert {p.name: p.read_bytes() for p in conf_dir.iterdir()} == before

        # A separate, explicit refresh must resolve the discrepancy.
        aggregate(conf_dir, "2026-06-05", only_impl="ckeletin-rust", registry=registry)
        assert rust.read_bytes() != original
        capsys.readouterr()
        assert run_check(conf_dir, strict=True, registry=registry) == []
        assert "ckeletin-rust: unchanged" in capsys.readouterr().err

    def test_strict_missing_snapshot_and_broken_source(self, tmp_path, capsys):
        conf_dir, registry = self._two_impls(tmp_path, drift_second=False)
        missing = conf_dir / "ckeletin-go.yaml"
        missing.unlink()
        (tmp_path / "b.json").write_text("invalid json")
        capsys.readouterr()
        with pytest.raises(SystemExit):
            run_check(conf_dir, strict=True, registry=registry)
        output = capsys.readouterr()
        assert output.out.splitlines() == ["ckeletin-go"]
        assert "ckeletin-go: new" in output.err
        assert "ckeletin-rust: malformed" in output.err
        assert not missing.exists()

    def test_strict_missing_snapshot_alone_fails(self, tmp_path):
        conf_dir, registry = self._two_impls(tmp_path, drift_second=False)
        (conf_dir / "ckeletin-go.yaml").unlink()
        with pytest.raises(SystemExit):
            run_check(conf_dir, strict=True, registry=registry)

    def test_strict_unreadable_snapshot_keeps_other_results(self, tmp_path, capsys):
        conf_dir, registry = self._two_impls(tmp_path, drift_second=False)
        (conf_dir / "ckeletin-go.yaml").write_bytes(b"\xff")
        with pytest.raises(SystemExit):
            run_check(conf_dir, strict=True, registry=registry)
        err = capsys.readouterr().err
        assert "ckeletin-go: drifted" in err
        assert "ckeletin-rust: unchanged" in err

    def test_strict_exits_on_unreachable(self, tmp_path):
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir()
        registry = {"ckeletin-go": str(tmp_path / "nope.json")}
        with pytest.raises(SystemExit):
            run_check(str(conf_dir), strict=True, registry=registry)

    def test_non_strict_does_not_exit_on_unreachable(self, tmp_path, capsys):
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir()
        registry = {"ckeletin-go": str(tmp_path / "nope.json")}
        # Returns cleanly; unreachable is logged but not emitted as needs-refresh.
        assert run_check(str(conf_dir), registry=registry) == []
        assert capsys.readouterr().out.strip() == ""

    def test_needs_refresh_grouping_constant(self):
        # Only valid publications can be used to prepare a snapshot update.
        assert set(NEEDS_REFRESH) == {"drifted", "new"}

    def test_mixed_registry_classified_independently(self, tmp_path):
        # One unchanged, one drifted, in a single pass.
        a = _sample_report()
        a_src = tmp_path / "a.json"
        a_src.write_text(json.dumps(a))
        b = _sample_report()
        b["implementation"] = "ckeletin-rust"
        b_src = tmp_path / "b.json"
        b_src.write_text(json.dumps(b))
        conf_dir = tmp_path / "conformance"
        conf_dir.mkdir()
        registry = {"ckeletin-go": str(a_src), "ckeletin-rust": str(b_src)}
        aggregate(str(conf_dir), "2026-06-04", registry=registry)
        # ckeletin-rust's report now drifts; ckeletin-go's does not.
        b["requirements"]["CKSPEC-ENF-001"]["status"] = "deferred"
        b["summary"].update(met=1, deferred=1, passed=False)
        b_src.write_text(json.dumps(b))
        assert check_drift(str(conf_dir), registry=registry) == {
            "ckeletin-go": "unchanged",
            "ckeletin-rust": "drifted",
        }


@pytest.mark.parametrize("defect", ["identity", "blank", "missing-check", "malformed-check", "empty"])
def test_invalid_publication_never_replaces_snapshot(tmp_path, defect):
    report = _sample_report()
    src = tmp_path / "report.json"
    registry = {"ckeletin-go": str(src)}
    entry = report["requirements"]["CKSPEC-ARCH-001"]
    if defect == "identity":
        report["implementation"] = "ckeletin-rust"
    elif defect == "blank":
        entry["evidence"] = "   "
    elif defect == "empty":
        report["requirements"] = {}
    else:
        entry.update(checks=[" "] if defect == "missing-check" else "test", violation_tests=[])
    src.write_text(json.dumps(report))
    snapshot = tmp_path / "ckeletin-go.yaml"
    snapshot.write_text("last known good")
    assert aggregate(str(tmp_path), "2026-06-04", registry=registry) == ([], ["ckeletin-go"])
    assert snapshot.read_text() == "last known good"
    assert check_drift(str(tmp_path), registry=registry) == {"ckeletin-go": "malformed"}
    snapshot.unlink()
    assert check_drift(str(tmp_path), registry=registry) == {"ckeletin-go": "malformed"}

def test_daily_check_is_read_only_and_strict():
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.load((root / ".github/workflows/refresh-conformance.yml").read_text(),
                         Loader=yaml.BaseLoader)
    assert {"schedule", "workflow_dispatch"} <= set(workflow["on"])
    assert workflow["permissions"] == {"contents": "read"}
    job, = workflow["jobs"].values()
    assert job.get("permissions", workflow["permissions"]) == {"contents": "read"}
    checkout, = (step for step in job["steps"] if step.get("uses", "").startswith("actions/checkout@"))
    assert checkout["with"]["persist-credentials"] == "false"
    command, = (step["run"] for step in job["steps"] if "aggregate_conformance.py" in step.get("run", ""))
    assert "aggregate_conformance.py --check --strict" in command
    assert "pipefail" in command
    task = yaml.safe_load((root / "Taskfile.yml").read_text())["tasks"]["check:conformance"]
    assert any("aggregate_conformance.py --check --strict" in cmd for cmd in task["cmds"])
