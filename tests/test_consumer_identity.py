"""Regression cases for comparing the CLI's actual output to build inputs."""

from datetime import datetime, timezone

import pytest

from acceptance.build_identity import Mismatch, verify


@pytest.mark.parametrize("change", [
    {"version": "0.0.0"}, {"commit": "abc1230"}, {"commit": "abc"},
    {"date": "unknown"}, {"dirty": 0}, {"dirty": True}, {"dirty": None},
])
def test_rust_rejects_wrong_provenance(change):
    data = {"version": "1.2.3", "commit": "abc1234", "date": "2024-02-29", "dirty": False}
    text = "1.2.3, commit abc1234, built 2024-02-29"
    args = (text, "1.2.3", "abc1234" + "0" * 33, "2024-02-29", False)
    verify("rust", data, *args)
    with pytest.raises(Mismatch):
        verify("rust", {**data, **change}, *args)


def test_python_missing_fields_must_be_explicit_in_both_formats():
    data = dict.fromkeys(("version", "commit", "date", "dirty"), "unknown")
    text = "unknown\ncommit: unknown\ndate: unknown\ndirty: unknown"
    args = ("unknown", "unknown", "unknown", None)
    verify("python", data, text, *args)
    with pytest.raises(Mismatch, match="text version"):
        verify("python", data, text.replace("dirty: unknown", "dirty: false"), *args)
    del data["dirty"]
    with pytest.raises(Mismatch, match="dirty"):
        verify("python", data, text, *args)


def test_go_without_git_still_requires_the_real_build_time():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    data = {"version": "unknown", "commit": "unknown", "tree": "unknown", "date": "2026-01-01_00:00:00"}
    text = "demo version unknown, commit unknown, built at 2026-01-01_00:00:00, tree unknown"
    args = (text, "unknown", "unknown", (now, now), None)
    verify("go", data, *args)
    for date in ("unknown", "2025-12-31_23:59:59", "2026-01-01_00:00:01"):
        with pytest.raises(Mismatch, match="build"):
            verify("go", dict(data, date=date), *args)
