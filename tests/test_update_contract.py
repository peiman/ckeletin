"""The machine-readable spec and the source requirements must publish the same obligations."""

import json
from pathlib import Path

import yaml


def test_consumer_guarantees_are_required_and_automated():
    spec = Path(__file__).resolve().parents[1] / "spec"
    manifest = json.loads((spec / "requirements.json").read_text())
    published = {entry["id"]: entry for entry in manifest["requirements"]}
    for filename, key in [
        ("03-testing.yaml", "CKSPEC-TEST-005"),
        ("07-framework-updates.yaml", "CKSPEC-UPD-005"),
    ]:
        domain = yaml.safe_load((spec / filename).read_text())
        items = [r for r in domain["requirements"] if r["id"] == key]
        assert len(items) == 1
        assert items[0]["level"] == "MUST"
        assert items[0]["verification"] == "automated"
        assert items[0]["since"] == "v0.15.0"
        assert published[key]["title"] == items[0]["title"]
