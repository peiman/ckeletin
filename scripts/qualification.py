"""Match a recorded TEST-005 pre-merge observation to public GitHub records."""
from datetime import datetime
import json
from pathlib import Path
import re

from .consumer_cases import required_cases

DIRECTORY = Path(__file__).resolve().parents[1] / "acceptance/consumer/qualification"
CONTEXT = "Consumer acceptance"
ACTION = "Run peiman/ckeletin/.github/actions/consumer@"
APP = 15368  # GitHub Actions
MAIN = "refs/heads/main"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def case_lines(lang, pins, head, tag):
    """The verbose pytest output expected for each required case, in isolation."""
    language = "python" if lang == "py" else lang
    lifecycle, *upgrades = required_cases(language)
    demo = ["first build and identity passed", "commands, persistence, default, catalog and exit 42 passed"]
    candidate = f"{lang} next {head}"
    latest = f"{lang} latest {pins['latest']}"
    baseline = [candidate, *demo]
    if lang == "go":
        baseline = [f"go start {pins['start']}", *demo, candidate]
    cases = {lifecycle: [*baseline, "committed edit matching upstream development protected",
                         "dry left the consumer unchanged", "preview left the consumer unchanged",
                         "dirty project and framework refusals passed",
                         "successful update preserved the project", "same-revision update is idempotent",
                         "interrupted replacement recovered, prior consumer verified",
                         "broken candidate rejected, prior consumer verified", "PASSED"]}
    if lang == "go":
        cases[upgrades[0]] = [candidate, *demo, "PASSED"]
        cases[upgrades[1]] = [latest, *demo, "PASSED"]
        updater = f"released Go updater {tag.removeprefix('framework-v')} to candidate passed"
        cases[upgrades[-1]] = [latest, *demo, candidate, updater, "PASSED"]
    else:
        cases[upgrades[-1]] = [latest, *demo, candidate, "PASSED"]
    return cases


def successful(record):
    return record["status"] == "completed" and record["conclusion"] == "success"


def verify(lang, pins, receipt, tag, tags, fetch):
    """Recheck the public records on each run. Never infer enforcement from a later run."""
    repo = f"ckeletin-{lang}"
    full = f"peiman/{repo}"
    pin, head = pins["next"], receipt["head"]
    require(re.fullmatch("[a-f0-9]{40}", head) and receipt["merge"] == pin, "different revision")
    require(tag and [t["commit"]["sha"] for t in tags if t["name"] == tag] == [pins["latest"]],
            "release baseline differs")
    require(receipt["cases"] == case_lines(lang, pins, head, tag), "missing candidate or release case")
    require(re.fullmatch("[0-9a-f]{64}", receipt["log_sha256"]), "missing log digest")
    suite = receipt["suite"]
    rule_id = suite["rule_source"]["id"]
    number, job_id = receipt["pr"], receipt["job"]
    require(all(type(i) is int and i > 0 for i in (rule_id, number, job_id, suite["id"], receipt["run"])),
            "invalid record identifier")

    def get(path):
        return fetch(f"{repo}/{path}")

    pr = get(f"pulls/{number}")
    require(pr["number"] == number and pr["merged"] is True
            and pr["merge_commit_sha"] == pin and pr["head"]["sha"] == head
            and pr["base"]["ref"] == "main" and pr["base"]["repo"]["full_name"] == full,
            "wrong pull request")
    merged = get(f"commits/{pin}")
    require([p["sha"] for p in merged["parents"]] == [suite["before_sha"], head]
            and merged["commit"]["tree"]["sha"] == get(f"commits/{head}")["commit"]["tree"]["sha"],
            "merged code differs from candidate")

    job = get(f"actions/jobs/{job_id}")
    run = get(f"actions/runs/{receipt['run']}")
    check = get(f"check-runs/{job_id}")
    stamp = datetime.fromisoformat
    require(all(successful(r) and r["head_sha"] == head for r in (job, run, check))
            and run["event"] == "pull_request" and run["head_branch"] == pr["head"]["ref"]
            and job["run_id"] == run["id"] == receipt["run"]
            and job["run_attempt"] == run["run_attempt"] == receipt["attempt"]
            and job["id"] == check["id"] == job_id and job["name"] == check["name"] == CONTEXT,
            "wrong candidate run or attempt")
    require(check["app"]["id"] == APP and check["check_suite"]["id"] == run["check_suite_id"]
            and stamp(pr["created_at"]) <= stamp(job["started_at"]) <= stamp(job["completed_at"]) < stamp(pr["merged_at"]),
            "required check did not pass on this head before merge")
    steps = [s for s in job["steps"] if s["name"].startswith(ACTION)]
    require(len(steps) == 1 and successful(steps[0]) and re.fullmatch("[a-f0-9]{40}", receipt["action"])
            and steps[0]["name"] == ACTION + receipt["action"], "missing shared consumer action")

    rule = get(f"rulesets/{rule_id}")
    checks = [check for item in rule["rules"] if item["type"] == "required_status_checks"
              for check in item["parameters"]["required_status_checks"]]
    require(suite["repository_name"] == repo and suite["after_sha"] == pin and suite["ref"] == MAIN
            and suite["result"] == suite["evaluation"] == "pass" and suite["enforcement"] == "active"
            and suite["rule_type"] == "required_status_checks" and suite["rule_source"]["type"] == "ruleset"
            and stamp(job["completed_at"]) <= stamp(suite["pushed_at"]), "rule evaluation did not pass")
    require(rule["id"] == rule_id and rule["source"] == full and rule["enforcement"] == "active"
            and rule["target"] == "branch" and rule["conditions"]["ref_name"] == {"include": [MAIN], "exclude": []}
            and stamp(rule["updated_at"]) <= stamp(job["started_at"])
            and {"context": CONTEXT, "integration_id": APP} in checks, "merge gate not established")
    return {"pr": number, "head": head, "release": tag, "suite": suite["id"],
            "url": f"https://github.com/{full}/actions/runs/{run['id']}/job/{job_id}"}


def recorded(lang, pins, tag, tags, fetch):
    data = json.loads((DIRECTORY / f"{lang}.json").read_text())
    return verify(lang, pins, data, tag, tags, fetch)
