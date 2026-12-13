"""Reproduce edits that previously left the family gates green."""
from pathlib import Path
import shutil

import pytest
import yaml

from scripts.check_feedback import check_consumers
from scripts.validate_spec import validate_all, validate_requirements_json_sync

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("defect", ["missing", "copy", "anonymous", "blank", "no-anchor"])
def test_both_checks_reject_broken_snapshots(tmp_path, defect):
    reports = tmp_path / "conformance"
    shutil.copytree(ROOT / "conformance", reports)
    go = reports / "ckeletin-go.yaml"
    rust = reports / "ckeletin-rust.yaml"
    if defect == "missing":
        rust.unlink()
    elif defect == "copy":
        shutil.copyfile(rust, go)
    else:
        data = yaml.safe_load(go.read_text())
        entry = data["requirements"]["CKSPEC-OUT-002"]
        if defect == "anonymous":
            del data["implementation"]
        elif defect == "blank":
            entry["evidence"] = "  "
        else:
            entry.update(tests=[], violation_tests=[" "], violation_evidence="  ")
        go.write_text(yaml.safe_dump(data))
    with pytest.raises(SystemExit):
        check_consumers(reports)
    errors, _ = validate_all(ROOT / "spec", reports)
    assert errors


@pytest.mark.parametrize("before,after", [("85%", "86%"), ("unittest.mock", "another library")])
def test_prose_changes_invalidate_manifest(tmp_path, before, after):
    spec = tmp_path / "spec"
    shutil.copytree(ROOT / "spec", spec)
    path = spec / "03-testing.yaml"
    assert before in path.read_text()
    path.write_text(path.read_text().replace(before, after))
    assert validate_requirements_json_sync(spec)


def test_python_report_is_required_alongside_go_and_rust():
    from scripts.aggregate_conformance import PUBLISHED_REPORTS, missing_reports

    python = "ckeletin-py"
    other_files = [f"{name}.yaml" for name in PUBLISHED_REPORTS if name != python]
    assert missing_reports(other_files) == ["ckeletin-py.yaml"]
    assert PUBLISHED_REPORTS[python] == (
        "https://raw.githubusercontent.com/peiman/ckeletin-py/main/conformance-report.json"
    )
