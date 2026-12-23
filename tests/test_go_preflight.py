"""A generic failure is not proof of a safe refusal."""

import pytest

from acceptance.lifecycle import check_go_preflight


def test_preflight_receipt():
    report = {
        "status": "stopped", "reason": "preflight_failed", "target_revision": "candidate",
        "from": "0.9.1", "to": None, "kept": False, "committed": False, "discarded": False,
    }
    check_go_preflight(report, "candidate")
    for field, wrong in {
        "status": "prepare_failed", "reason": "unknown_ref", "target_revision": "other",
        "from": "0.9.2", "to": "0.9.3", "kept": True, "committed": True, "discarded": True,
    }.items():
        with pytest.raises(AssertionError):
            check_go_preflight({**report, field: wrong}, "candidate")
