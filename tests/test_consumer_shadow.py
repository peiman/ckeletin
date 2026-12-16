"""Audit observations must fail on incorrect or missing delivery evidence."""

import json

import pytest

from acceptance.shadow import Violation, check_result, events, joined_output


@pytest.mark.parametrize("change", [{"timestamp": "yesterday"}, {"level": None}, {"level": ""}])
def test_rejects_bad_metadata(change):
    row = {"timestamp": "2026-03-01T10:00:00+00:00", "level": "info", "command": "catalog"}
    assert list(events("python", [json.dumps(row)])) == [row]
    with pytest.raises(Violation):
        list(events("python", [json.dumps({**row, **change})]))


def test_rejects_missing_and_incorrect_success_payloads():
    data = {"customers": [1]}
    row = {"command": "customer list", "level": "info", "data": data}
    text = json.dumps({"command": "customer list", "status": "success", "data": data})
    args = ("python", "json", "customer list", text, "")
    check_result(*args, [row])
    for rows in ([], [row, row], [dict(row, command="customer add")],
                 [dict(row, data={})], [dict(row, data={"customers": [True]})]):
        with pytest.raises(Violation):
            check_result(*args, rows)


def test_failed_command_cannot_use_success_or_lose_the_error_code():
    error = {"code": "invalid", "message": "expected a numeric ID"}
    row = {"command": "customer validate", "level": "error", "error": error}
    text = json.dumps({"command": row["command"], "status": "error", "error": error})
    args = ("python", "json", row["command"], text, "")
    check_result(*args, [row])
    for wrong in (dict(row, level="info"), dict(row, error=error["message"]),
                  dict(row, error=dict(error, code=None))):
        with pytest.raises(Violation):
            check_result(*args, [wrong])


def test_chunk_offsets_are_bytes_and_must_cover_the_whole_write():
    start = {"command": "catalog", "output": "☃", "offset": 0, "output_bytes": 4, "stream": "stdout"}
    end = dict(start, output="!", offset=3)
    assert joined_output([start, end], "catalog") == "☃!"
    for rows in ([start], [end, start], [start, dict(end, offset=1)], [start, end, end]):
        with pytest.raises(Violation):
            joined_output(rows, "catalog")


def test_suppressed_text_cannot_supply_a_missing_result():
    row = {"message": "user output", "command": "catalog", "stream": "stdout", "suppressed": True}
    assert list(events("go", [json.dumps(row)])) == []


def test_document_delivery_requires_matching_bytes_and_destination():
    import hashlib
    from acceptance.shadow import check_document

    content = "Documentation ✓".encode()
    row = {"command": "docs config", "message": "Documentation delivered", "format": "markdown",
           "destination": "stdout", "content_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
    check_document([row], "stdout", content)
    for change in ({"destination": "file"}, {"content_bytes": 0}, {"sha256": "0"*64}):
        with pytest.raises(Violation):
            check_document([{**row, **change}], "stdout", content)
