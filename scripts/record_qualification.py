"""Capture only the rule evaluation and required lifecycle cases for a merged pin."""
import argparse
from datetime import datetime
import hashlib
import json
import re
import subprocess

from . import family_health as health
from .qualification import ACTION, DIRECTORY, case_lines, require, successful, verify


def extract(lang, pins, job, raw, tag):
    step, = [s for s in job["steps"] if s["name"].startswith(ACTION)]
    head = job["head_sha"]
    lines = []
    for line in raw.decode("utf-8-sig").splitlines():
        stamp, _, text = line.partition(" ")
        if re.fullmatch(r"\d{4}-\d\d-\d\dT[0-9:.]+Z", stamp):
            instant = datetime.fromisoformat(stamp).replace(microsecond=0)
            if datetime.fromisoformat(step["started_at"]) <= instant <= datetime.fromisoformat(step["completed_at"]):
                lines.append(text)
    require([s for s in lines if s.startswith("Testing peiman/")] == [f"Testing peiman/ckeletin-{lang} at {head}"],
            "missing or ambiguous checkout")
    cases = {}
    for name, expected in case_lines(lang, pins, head, tag).items():
        prefix = f"acceptance/lifecycle.py::{name} "
        start, = [i for i, line in enumerate(lines) if line.startswith(prefix)]
        block = [lines[start].removeprefix(prefix)]
        for text in lines[start + 1:]:
            if text == "PASSED" or text.startswith("acceptance/"):
                block.append(text)
                break
            if name == "test_consumer[go]" and re.fullmatch(r"released Go updater [0-9.]+ to candidate passed", text):
                continue
            block.append(text)
        require(block == expected, f"unexpected evidence for {name}")
        cases[name] = block
    return cases


def latest_check(checks):
    """GitHub can return a latest check per suite, in either order."""
    runs = checks["check_runs"]
    require(runs and len(runs) == checks["total_count"], "missing or incomplete consumer checks")
    require(all(r["status"] == "completed" and r["started_at"] and r["completed_at"] for r in runs),
            "unfinished consumer check")
    stamp = datetime.fromisoformat
    *previous, last = sorted(runs, key=lambda r: stamp(r["started_at"]))
    require(all(stamp(r["completed_at"]) < stamp(last["started_at"]) for r in previous),
            "ambiguous consumer checks")
    require(successful(last), "latest consumer check did not pass")
    return last


def capture(lang, number):
    repo = f"ckeletin-{lang}"
    pins = json.loads((DIRECTORY.parent / "sources.json").read_text())[lang]

    def get(path):
        return health.api(f"{repo}/{path}")

    pr = get(f"pulls/{number}")
    head = pr["head"]["sha"]
    checks = get(f"commits/{head}/check-runs?check_name=Consumer%20acceptance&filter=latest")
    check = latest_check(checks)
    job = get(f"actions/jobs/{check['id']}")
    step, = [s for s in job["steps"] if s["name"].startswith(ACTION)]
    suites = get("rulesets/rule-suites?ref=refs/heads/main&per_page=100")
    match, = [s for s in suites if s["after_sha"] == pins["next"]]
    suite = get(f"rulesets/rule-suites/{match['id']}")
    rule, = [r for r in suite["rule_evaluations"] if r["rule_type"] == "required_status_checks"]
    raw = subprocess.check_output(["gh", "api", "--allow-escape-sequences",
                                   f"repos/peiman/{repo}/actions/jobs/{job['id']}/logs"], timeout=90)
    tags = get("tags?per_page=100")
    tag = health.framework_tag(tags) if lang == "go" else health.stable_release(get("releases?per_page=100"))
    receipt = {
        "pr": number, "head": head, "merge": pins["next"], "job": job["id"],
        "run": job["run_id"], "attempt": job["run_attempt"], "action": step["name"].removeprefix(ACTION),
        "log_sha256": hashlib.sha256(raw).hexdigest(),
        "cases": extract(lang, pins, job, raw, tag),
        "suite": {**{k: suite[k] for k in ("id", "repository_name", "ref", "before_sha", "after_sha",
                                           "pushed_at", "result")},
                  **{k: rule[k] for k in ("rule_source", "rule_type", "enforcement")}, "evaluation": rule["result"]},
    }
    print(verify(lang, pins, receipt, tag, tags, health.api))
    DIRECTORY.mkdir(exist_ok=True)
    (DIRECTORY / f"{lang}.json").write_text(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=health.LANGUAGES)
    parser.add_argument("pr", type=int)
    args = parser.parse_args()
    capture(args.language, args.pr)
