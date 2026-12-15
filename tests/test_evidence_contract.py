"""The published rule text, digest and scope must agree."""
from pathlib import Path
import json

import yaml


def test_review_does_not_require_edits():
    root = Path(__file__).parents[1]
    rules = yaml.safe_load((root / "spec/06-changelog.yaml").read_text())["requirements"]
    rule = next(row for row in rules if row["id"] == "CKSPEC-CL-006")
    assert rule["level"] == "MUST" and rule["verification"] == "manual"
    assert "human" in rule["description"] and "unchanged" in rule["description"]
    assert "reviewed and edited" not in rule["description"]
    assert "SHA-256" in rule["description"]
    manifest = json.loads((root / "spec/requirements.json").read_text())
    assert next(item for item in manifest["requirements"] if item["id"] == rule["id"])["modified"] == "v0.16.0"
