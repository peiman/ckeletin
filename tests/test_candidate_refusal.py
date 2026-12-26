"""Neither an unrelated failure nor a different candidate proves refusal."""

import json
from subprocess import CompletedProcess

import pytest

from acceptance.lifecycle import check_candidate_refusal, golang, python_cli, rust


@pytest.mark.parametrize("adapter", [golang, python_cli, rust])
def test_candidate_refusal(adapter):
    signature = {
        golang: "missingDemoSymbol",
        python_cli: "lifecycle.py",
        rust: "deliberately broken lifecycle fixture",
    }[adapter]

    def result(revision="candidate", message=signature, code=1, kept=False):
        report = {"target_revision": revision, "kept": kept, "committed": False, "discarded": False}
        if adapter is python_cli:
            error = {"code": "update_stopped", "details": report, "message": message}
            text = json.dumps({"error": error})
        else:
            if adapter is rust:
                report.update(status="compile_failed", rolled_back=True)
            else:
                report.update(status="stopped", reason="preflight_failed", to=None)
                report["from"] = "0.9.1"
            text = "CKELETIN_UPDATE_RESULT=" + json.dumps(report)
            if adapter is rust:
                text += "\n" + message
        return CompletedProcess([], code, text, message)

    check_candidate_refusal(adapter, result(), "candidate")
    for failure in (result("other"), result(message="tool unavailable"), result(code=0), result(code=-9), result(kept=True)):
        with pytest.raises(AssertionError):
            check_candidate_refusal(adapter, failure, "candidate")
