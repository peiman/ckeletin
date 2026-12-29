"""A later rerun cannot stand in for the required pre-merge consumer job."""
import pytest

from scripts import consumer_cases, family_health, qualification, record_qualification


def test_go_requires_the_released_updater_as_well_as_a_fresh_install():
    def case(name, body=""):
        return f'<testcase classname="acceptance.lifecycle" name="{name}">{body}</testcase>'

    fresh = case("test_consumer[go]") + case("test_go_fresh_candidate") + case("test_go_same_version")
    patch = case("test_go_patch_candidate")
    for missing in ("", patch * 2, case("test_go_patch_candidate", "<skipped/>")):
        with pytest.raises(ValueError):
            consumer_cases.confirm("go", f"<testsuite>{fresh}{missing}</testsuite>")
    consumer_cases.confirm("go", f"<testsuite>{fresh}{patch}</testsuite>")


def test_release_order_is_independent_of_api_order():
    older = {"tag_name": "v0.9.1", "published_at": "2026-04-02T22:34:57Z"}
    current = {"tag_name": "v0.14.2", "published_at": "2026-12-15T00:08:08Z"}
    assert family_health.stable_release([older, current]) == "v0.14.2"


HEAD, MERGE, BASE, RELEASE = (c * 40 for c in "abcd")
PINS = {"next": MERGE, "latest": RELEASE}
TAG = "v1.0.0"
START = "2026-02-02T10:00:00Z"
END = "2026-02-02T10:01:00Z"
PUSH = "2026-02-02T10:02:00Z"


@pytest.fixture
def records():
    step = {"name": qualification.ACTION + BASE, "status": "completed", "conclusion": "success",
            "started_at": START, "completed_at": END}
    passed = {"head_sha": HEAD, "status": "completed", "conclusion": "success", "run_attempt": 1,
              "name": "Consumer acceptance", "id": 13}
    suite = {"id": 9, "repository_name": "ckeletin-py", "ref": "refs/heads/main", "before_sha": BASE,
             "after_sha": MERGE, "result": "pass", "evaluation": "pass", "enforcement": "active",
             "rule_source": {"type": "ruleset", "id": 10}, "rule_type": "required_status_checks",
             "pushed_at": PUSH}
    receipt = {"head": HEAD, "merge": MERGE, "pr": 11, "job": 13, "run": 14, "attempt": 1, "suite": suite,
               "log_sha256": "f" * 64, "action": BASE, "cases": qualification.case_lines("py", PINS, HEAD, TAG)}
    required = {"required_status_checks": [{"context": "Consumer acceptance", "integration_id": 15368}]}
    api = {
        "pulls/11": {"number": 11, "merged": True, "head": {"sha": HEAD, "ref": "branch"},
                     "base": {"ref": "main", "repo": {"full_name": "peiman/ckeletin-py"}},
                     "merge_commit_sha": MERGE, "created_at": START, "merged_at": PUSH},
        f"commits/{MERGE}": {"parents": [{"sha": BASE}, {"sha": HEAD}], "commit": {"tree": {"sha": HEAD}}},
        f"commits/{HEAD}": {"commit": {"tree": {"sha": HEAD}}},
        "actions/jobs/13": dict(passed, run_id=14, started_at=START, completed_at=END, steps=[step]),
        "actions/runs/14": dict(passed, id=14, event="pull_request", head_branch="branch", check_suite_id=33),
        "check-runs/13": dict(passed, app={"id": 15368}, check_suite={"id": 33}),
        "rulesets/10": {"id": 10, "enforcement": "active", "source": "peiman/ckeletin-py",
                        "target": "branch", "updated_at": START,
                        "conditions": {"ref_name": {"include": ["refs/heads/main"], "exclude": []}},
                        "rules": [{"type": "required_status_checks", "parameters": required}]},
    }
    return receipt, api


def verify(records):
    receipt, api = records
    return qualification.verify("py", PINS, receipt, TAG, [{"name": TAG, "commit": {"sha": RELEASE}}],
                                lambda path: api[path.removeprefix("ckeletin-py/")])


@pytest.mark.parametrize("endpoint,field,value", [
    ("pulls/11", "merge_commit_sha", HEAD),
    ("pulls/11", "merged_at", END),
    (f"commits/{HEAD}", "commit", {"tree": {"sha": RELEASE}}),
    ("actions/jobs/13", "head_sha", BASE),
    ("actions/jobs/13", "conclusion", "skipped"),
    ("actions/jobs/13", "steps", []),
    ("actions/runs/14", "event", "push"),
    ("actions/runs/14", "run_attempt", 2),
    ("check-runs/13", "app", {"id": 1}),
    ("check-runs/13", "conclusion", "failure"),
    ("rulesets/10", "rules", []),
    ("rulesets/10", "updated_at", PUSH),
    ("suite", "evaluation", "bypass"),
    ("suite", "result", "fail"),
    ("suite", "enforcement", "evaluate"),
    ("suite", "after_sha", HEAD),
])
def test_unrelated_or_unenforced_results_are_insufficient(records, endpoint, field, value):
    receipt, api = records
    assert verify(records)["pr"] == 11
    target = receipt["suite"] if endpoint == "suite" else api[endpoint]
    target[field] = value
    with pytest.raises(ValueError):
        verify(records)


@pytest.mark.parametrize("bad", ["SKIPPED", "FAILED", "duplicate", "other revision", "no release", "late"])
def test_capture_needs_unique_passing_cases_in_the_action_step(records, bad):
    receipt, api = records
    job = api["actions/jobs/13"]
    banner = f"Testing peiman/ckeletin-py at {HEAD}"
    lines = [banner]
    for name, output in receipt["cases"].items():
        lines.extend([f"acceptance/lifecycle.py::{name} {output[0]}", *output[1:]])

    def extract(content, when=START):
        raw = "".join(f"{when} {line}\n" for line in content).encode()
        return record_qualification.extract("py", PINS, job, raw, TAG)

    assert extract(lines) == receipt["cases"]
    with pytest.raises(ValueError):
        if bad == "duplicate":
            extract(lines + lines[1:])
        elif bad == "other revision":
            extract([line.replace(HEAD, BASE) for line in lines])
        elif bad == "no release":
            extract(lines[:lines.index("PASSED") + 1])
        elif bad == "late":
            extract(lines, PUSH)
        else:
            extract(lines[:-1] + [bad])


def test_lifecycle_and_validated_premerge_evidence_are_both_required(records, tmp_path):
    spec = {"content_sha256": "a" * 64, "requirements": [{"id": "CKSPEC-TEST-005", "level": "MUST"}]}
    job = {"status": "success", "cases_confirmed": True, "url": "later"}
    proof = verify(records)

    def finding(**changes):
        result = family_health.assess("py", tmp_path, spec, dict(job, **changes))
        return result["requirements"]["CKSPEC-TEST-005"]

    assert finding()["status"] == "partial"
    assert finding(qualification=proof, status="failure")["status"] == "unverified"
    assert finding(qualification=proof, cases_confirmed=False)["status"] == "unverified"
    verified = finding(qualification=proof)
    assert verified["status"] == "verified"
    assert verified["url"] == proof["url"]
    assert verified["lifecycle_url"] == "later"


def test_release_or_case_drift_invalidates_a_record(records):
    receipt, _ = records
    stale = [{"name": TAG, "commit": {"sha": BASE}}]
    with pytest.raises(ValueError, match="baseline"):
        qualification.verify("py", PINS, receipt, TAG, stale, None)
    receipt["cases"]["test_recorded_upgrade[python-release]"].pop()
    with pytest.raises(ValueError, match="release case"):
        verify(records)


def test_only_the_new_case_check_can_enable_premerge_credit():
    name = "Consumer (go)"
    job = {"name": name, "id": 12, "run_id": 41, "run_attempt": 2, "status": "completed", "conclusion": "success"}
    old = {"name": "Confirm lifecycle cases", "conclusion": "success"}
    current = {"name": "Confirm lifecycle and released updater cases", "conclusion": "success"}
    for steps, expected in [([old], False), ([current], True), ([current, current], False),
                            ([dict(current, conclusion="skipped")], False)]:
        result = family_health.outcome([dict(job, steps=steps)], name, 41, 2)
        assert result["released_cases_confirmed"] is expected


def test_latest_consumer_check_requires_an_unambiguous_final_pass():
    # A cancelled workflow can leave a failed gate alongside its replacement.
    first = dict(id=1, status="completed", conclusion="failure",
                 started_at="2026-12-29T11:17:25Z", completed_at="2026-12-29T11:17:32Z")
    last = dict(id=2, status="completed", conclusion="success",
                started_at="2026-12-29T11:22:59Z", completed_at="2026-12-29T11:39:55Z")

    def select(*runs, count=None):
        return record_qualification.latest_check({
            "total_count": len(runs) if count is None else count, "check_runs": list(runs),
        })

    assert select(last) == select(first, last) == select(last, first) == last
    for earlier, later in (
        (dict(first, conclusion="success"), dict(last, conclusion="failure")),
        (dict(first, status="in_progress", completed_at=None), last),
        (first, dict(last, started_at=first["completed_at"])),
        (dict(first, completed_at=last["completed_at"]), last),
        (first, dict(last, status="queued", started_at=None, completed_at=None)),
    ):
        with pytest.raises(ValueError):
            select(earlier, later)
    with pytest.raises(ValueError):
        select(last, count=2)
    with pytest.raises(ValueError):
        select()
