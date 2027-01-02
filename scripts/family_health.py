"""Report one spec workflow attempt. Only public, pinned sources are queried."""
import argparse
import base64
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import re
import subprocess
import tarfile
import sys

from scripts.aggregate_conformance import archive, parse_report, validate_publication, validate_sources
from scripts import qualification, samples
from scripts.evidence import assess, changelog_review

ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = {"go": "Go", "rust": "Rust", "py": "Python"}
PLATFORMS = {"ubuntu": "Linux", "macos": "macOS", "windows": "Windows"}
RUNS = "https://github.com/peiman/ckeletin/actions/runs"
CASES = {
    "go": "Go upgrade, historical migration and patch rehearsal",
    "rust": "Rust released upgrade and recovery",
    "python": "Python released upgrade and release rehearsal",
    "rust-migration": "Rust application migration",
    "rust-downstream": "Rust downstream compatibility",
}


def api(path):
    body = subprocess.check_output(["gh", "api", "repos/peiman/" + path], timeout=45)
    return json.loads(body)


def read(fetch, path):
    try:
        return fetch(path)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Unavailable: {path} ({type(error).__name__})", file=sys.stderr)
        return None


def outcome(jobs, name, run, attempt):
    rows = [j for j in jobs if j.get("run_id") == run and j.get("run_attempt") == attempt
            and j.get("name") == name]
    if len(rows) != 1:
        return {"status": "unknown", "url": f"{RUNS}/{run}/attempts/{attempt}"}
    job = rows[0]
    state = job.get("conclusion") if job.get("status") == "completed" else job.get("status")

    def confirmed(label, conclusion="success"):
        matches = [step for step in job.get("steps", []) if step.get("name") == label]
        return len(matches) == 1 and matches[0].get("conclusion") == conclusion

    def observation(check, marker, scope="verified"):
        if state == "success" and confirmed(check) and confirmed(marker, "skipped"):
            return scope
        if state == "failure" and confirmed(check, "failure") and confirmed(marker):
            return "failed"
        return "unverified"

    def output_observation(check, rule, other, scope):
        # Both requirements share a build. A single observed mismatch stops
        # the check, so contradictory or missing markers cannot earn credit.
        if not confirmed(f"Record {other} violation", "skipped"):
            return "unverified"
        if rule in {"OUT-001", "OUT-004"}:
            # Older jobs ran a sample under the same step name.
            if not confirmed(f"Record {rule} verification", "success" if state == "success" else "skipped"):
                return "unverified"
        if scope is None:
            return scoped_observation(check, rule)
        return observation(check, f"Record {rule} violation", scope)

    def scoped_observation(check, rule):
        full = f"Record {rule} verification"
        partial = f"Record {rule} partial evidence"
        scope = "unverified"
        if confirmed(full) and confirmed(partial, "skipped"):
            scope = "verified"
        elif confirmed(partial) and confirmed(full, "skipped"):
            scope = "partial"
        result = observation(check, f"Record {rule} violation", scope)
        if result == "failed" and not (confirmed(full, "skipped") and confirmed(partial, "skipped")):
            return "unverified"
        return result

    released_cases = confirmed("Confirm lifecycle and released updater cases")
    machine = "Check generated machine mode"
    shadow = "Check generated streams and shadow logging"

    def marked_observation(check, rule, scope="verified"):
        label = "partial evidence" if scope == "partial" else "verification"
        if not confirmed(f"Record {rule} {label}", "success" if state == "success" else "skipped"):
            return "unverified"
        return observation(check, f"Record {rule} violation", scope)

    def catalog_observation():
        if not all(confirmed(f"Record {rule} violation", "skipped") for rule in ("OUT-002", "OUT-003")):
            return "unverified"
        if any(step.get("name") == "Record AGENT-006 verification" for step in job.get("steps", [])):
            return scoped_observation(machine, "AGENT-006")
        return marked_observation(machine, "AGENT-006", "partial")

    return {"status": state or "unknown", "url": f"{RUNS}/{run}/job/{int(job['id'])}",
            "recovery_confirmed": confirmed("Record AGENT-005 partial evidence"),
            "catalog": catalog_observation(),
            "machine": output_observation(machine, "OUT-002", "OUT-003", "verified"),
            "envelope": output_observation(machine, "OUT-003", "OUT-002", None),
            "streams": output_observation(shadow, "OUT-001", "OUT-004", "verified"),
            "shadow": output_observation(shadow, "OUT-004", "OUT-001", "verified"),
            "gaps": marked_observation("Check enforcement gaps", "ENF-003", "partial"),
            "audit": marked_observation("Check enforcement audit", "ENF-004", "partial"),
            "proof": marked_observation("Check violation proof", "ENF-006", "partial"),
            "anchors": marked_observation("Check dangling anchors", "ENF-008", "partial"),
            "publication": marked_observation("Check published reports", "ENF-010"),
            "completeness": marked_observation("Check generator completeness", "ENF-005"),
            "release_gate": marked_observation("Check release gate and conformance subject", "ENF-009"),
            "ladder_confirmed": confirmed("Record ENF-002 partial evidence"),
            "feedback": marked_observation("Check automatic feedback signals", "ENF-007"),
            "guides_confirmed": confirmed("Challenge universal guides and provider links")
                                and confirmed("Record AGENT-002 partial evidence"),
            "ownership": marked_observation("Check scaffold artifact ownership", "AGENT-007"),
            "nested": marked_observation("Check nested checkout boundaries", "ENF-011", "partial"),
            "update_notice": marked_observation("Check framework update notice", "UPD-001"),
            "update_status": marked_observation("Check update status and resolved revisions", "UPD-003"),
            "updater": marked_observation("Check framework update contract and consumer gate", "UPD-002"),
            "defaults": marked_observation("Check project defaults", "UPD-004"),
            "business": marked_observation("Check business output isolation", "OUT-005"),
            "identity": observation("Check generated build identity", "Record OUT-006 violation"),
            "infrastructure": observation("Check infrastructure independence", "Record ARCH-005 violation"),
            "features": marked_observation("Check business dependencies", "ARCH-004", "partial"),
            "layers_confirmed": confirmed("Check four-layer architecture") and confirmed("Record ARCH-001 verification"),
            "injection_confirmed": (confirmed("Check dependency injection")
                                    and confirmed("Record TEST-003 partial evidence")
                                    and confirmed("Record TEST-003 local policy finding", "skipped")),
            "mock_policy_finding": (state == "failure" and confirmed("Check dependency injection", "failure")
                                    and confirmed("Record TEST-003 partial evidence", "skipped")
                                    and confirmed("Record TEST-003 local policy finding")),
            "enforcement_confirmed": confirmed("Record ENF-001 partial evidence"),
            "entry_confirmed": confirmed("Check entry bootstrap") and confirmed("Record ARCH-006 partial evidence"),
            "locations": marked_observation("Check package locations", "ARCH-007"),
            "directed": scoped_observation("Check directed dependencies", "ARCH-002"),
            "isolation": scoped_observation("Check CLI framework isolation", "ARCH-003"),
            "cases_confirmed": released_cases or confirmed("Confirm lifecycle cases"),
            "released_cases_confirmed": released_cases,
            "coverage_confirmed": confirmed("Record TEST-002 verification"),
            "boundary_confirmed": confirmed("Check statement coverage boundary")}


def conformance(lang, report, spec, root=None, lifecycle=None, *, pin=None, fetch=None):
    try:
        validate_publication("ckeletin-" + lang, report)
        if (report["spec_version"] != spec["spec_version"]
                or report.get("spec_sha256") != spec.get("content_sha256")):
            return {"status": "stale", "label": "Spec version or content differs"}
        if root is None:
            return {"status": "unknown", "label": "Source unavailable"}
        validate_sources(report, spec, root)
        register = parse_report((ROOT / "feedback/register.json").read_bytes())
        authority = register.get("changelog_authority", {}).get(lang)
        trials = samples.recorded(lang, root, pin, lambda path: read(fetch, path)) if fetch else {}
        return assess(lang, root, spec, lifecycle, pin=pin, authority=authority, **trials,
                      audit_review=register.get("enforcement_audit", {}).get(lang))
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        return {"status": "failure", "label": "Invalid report", "reason": str(error)}


def framework_tag(tags):
    versions = {}
    for tag in tags:
        match = re.fullmatch(r"framework-v(\d+)\.(\d+)\.(\d+)", tag["name"])
        if match:
            versions[tuple(map(int, match.groups()))] = tag["name"]
    return versions[max(versions)] if versions else None


def stable_release(releases):
    stable = [r for r in releases if not r.get("prerelease") and not r.get("draft")
              and not r["tag_name"].startswith("framework-")]
    if not stable:
        return None
    return max(stable, key=lambda r: r.get("published_at") or "")["tag_name"]


def implementation(lang, pins, spec, fetch, lifecycle):
    repo = "ckeletin-" + lang
    pin = pins["next"]
    releases = read(fetch, repo + "/releases?per_page=100")
    release = "unknown" if releases is None else stable_release(releases) or "No release"
    tags = read(fetch, repo + "/tags?per_page=100")
    baseline = framework_tag(tags or []) if lang == "go" else release
    if lifecycle["status"] == "success" and lifecycle.get("released_cases_confirmed") is True:
        try:
            proof = qualification.recorded(lang, pins, baseline, tags, fetch)
            lifecycle = dict(lifecycle, qualification=proof)
        except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
            print(f"{repo}: pre-merge evidence unavailable ({type(error).__name__})", file=sys.stderr)
    raw = read(fetch, f"{repo}/contents/conformance-report.json?ref={pin}")
    verdict = {"status": "unknown", "label": "Unavailable"}
    if raw is not None:
        try:
            content = base64.b64decode(raw["content"])
            with archive(repo, pin) as root:
                if content != (root / "conformance-report.json").read_bytes():
                    raise ValueError("Pinned publication differs from the source archive")
                verdict = conformance(lang, parse_report(content), spec, root, lifecycle, pin=pin, fetch=fetch)
        except (OSError, tarfile.TarError) as error:
            verdict = {"status": "unknown", "label": "Source unavailable", "reason": str(error)}
        except (KeyError, ValueError, TypeError) as error:
            verdict = {"status": "failure", "label": "Invalid publication", "reason": str(error)}
    result = {"name": LANGUAGES[lang], "pin": pin, "repo": repo,
              "conformance": verdict, "release": release}
    if lang == "go":
        result["framework"] = "unknown" if tags is None else baseline or "No tag"
    return result


def source_jobs(jobs, run, attempt, pins, fetch):
    """Only join jobs whose workflow revision selected these exact source pins."""
    jobs = [job for job in jobs if job.get("run_id") == run and job.get("run_attempt") == attempt]
    heads = {job.get("head_sha") for job in jobs}
    if len(heads) != 1:
        return []
    head = heads.pop()
    if not isinstance(head, str) or not re.fullmatch("[0-9a-f]{40}", head):
        return []
    raw = read(fetch, f"ckeletin/contents/acceptance/consumer/sources.json?ref={head}")
    try:
        if parse_report(base64.b64decode(raw["content"])) == pins:
            return jobs
    except (KeyError, TypeError, ValueError):
        pass
    return []


def collect(run, attempt, revision, fetch=api):
    spec = json.loads((ROOT / "spec/requirements.json").read_text())
    pins = json.loads((ROOT / "acceptance/consumer/sources.json").read_text())
    path = f"ckeletin/actions/runs/{run}/attempts/{attempt}/jobs?per_page=100"
    jobs = (read(fetch, path) or {}).get("jobs", [])
    jobs = source_jobs(jobs, run, attempt, pins, fetch)
    names = [f"Consumer ({case})" for case in CASES]
    names += [f"Platform ({name.lower()}, {os}-latest)"
              for name in LANGUAGES.values() for os in PLATFORMS]
    checks = {name: outcome(jobs, name, run, attempt) for name in names}
    return {
        "run": run, "attempt": attempt, "revision": revision,
        "as_of": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "spec": spec["spec_version"], "sources": pins,
        "workflow_head": jobs[0]["head_sha"] if jobs else None,
        "checks": checks,
        "implementations": [
            implementation(k, pins[k], spec, fetch, checks[f"Consumer ({name.lower()})"])
            for k, name in LANGUAGES.items()
        ],
    }


def render(doc):
    checks = doc["checks"]
    run = f"{RUNS}/{doc['run']}/attempts/{doc['attempt']}"
    passed = sum(c["status"] == "success" for key, c in checks.items() if key.startswith("Platform"))
    heading = f'{passed}/9 native demos passed'
    summary = [f'## [Ckeletin family · spec {doc["spec"]}]({run})', heading, "",
               "| Source | Requirement evidence | Linux | macOS | Windows | Lifecycle | Latest release |",
               "|---|---|---|---|---|---|---|"]
    details, levels = [], []
    rows = []
    for item in doc["implementations"]:
        label = item["name"]
        source = f'https://github.com/peiman/{item["repo"]}'
        commit = f'{source}/tree/{item["pin"]}'
        report = item["conformance"]
        text = f'{report["label"]} · {report["status"]}'
        for level, counts in report.get("by_level", {}).items():
            values = " | ".join(str(counts[key]) for key in ("verified", "partial", "reviewed", "unverified", "failed"))
            levels.append(f"| {label} | {level} | {values} |")
        details.append(render_requirements(item, source))
        if "counts" in report:
            text = report["label"]
        statuses = [checks[f"Platform ({label.lower()}, {os}-latest)"] for os in PLATFORMS]
        statuses.append(checks[f"Consumer ({label.lower()})"])
        links = [f'[{s["status"]}]({s["url"]})' for s in statuses]
        release = item["release"]
        if "framework" in item:
            release += " / " + item["framework"]
        summary.append("| " + " | ".join([f'[{label} {item["pin"][:8]}]({commit})', text,
                                           *links, escape(release).replace("|", "&#124;")]) + " |")
        cells = "".join(f"<td>{badge(s)}</td>" for s in statuses)
        rows.append(f'<tr><th><a href="{commit}">{label}<small>{item["pin"][:10]}</small></a></th>'
                    f'<td><a href="{source}/blob/{item["pin"]}/conformance-report.json" class="{report["status"]}">'
                    f'{escape(text)}</a></td>{cells}<td><a href="{source}/releases">'
                    f'{escape(release)}</a></td></tr>')
    evidence = []
    summary += ["", "### Requirement evidence", "",
                "Each declaration describes a mapping. Only observed results earn credit.",
                "The HTML and JSON list the check or gap for each requirement.", "",
                "| Source | Level | Verified | Partial | Reviewed | Unverified | Failed |",
                "|---|---|---:|---:|---:|---:|---:|", *levels, "", "### Upgrade paths"]
    for case, description in CASES.items():
        check = checks[f"Consumer ({case})"]
        evidence.append(f'<li>{description}{badge(check)}</li>')
        summary.append(f'- {description} · [{check["status"]}]({check["url"]})')
    downstream = []
    for name in ("ioguard", "muster"):
        label = "Muster" if name == "muster" else name
        links = []
        for stage in ("start", "adoption"):
            pin = doc["sources"][name][stage]
            url = f"https://github.com/peiman/{name}/tree/{pin}"
            links.append(f'<a href="{url}">{pin[:9]}</a>')
            summary.append(f'- [{label} {stage} {pin[:9]}]({url})')
        downstream.append(f'<li>{label}<span>{links[0]} → {links[1]}</span></li>')
    note = "Native demos cover first use. Linux runs the update and recovery tests. Rehearsals publish nothing."
    summary += ["", note, "The downstream job checks historical migrations and adopted application behavior. Download the family-health artifact for HTML and JSON."]
    template = (ROOT / "scripts/family_health.html").read_text()
    page = template.replace("@rows@", "".join(rows)).replace("@paths@", "".join(evidence))
    page = page.replace("@downstream@", "".join(downstream)).replace("@note@", note)
    page = page.replace("@run@", run).replace("@stamp@", escape(doc["as_of"]))
    page = page.replace("@title@", heading).replace("@version@", escape(doc["spec"]))
    page = page.replace("@details@", "".join(details))
    return page, "\n".join(summary) + "\n"


def render_requirements(item, source):
    report = item["conformance"]
    title = escape(item["name"])
    rows = []
    for rid, row in report.get("requirements", {}).items():
        reason = escape(row["reason"])
        url = row.get("url")
        if "path" in row:
            url = f'{source}/blob/{item["pin"]}/{row["path"]}'
        if url:
            reason = f'<a href="{escape(url)}">{reason}</a>'
        status = escape(row["status"])
        rows.append(f'<tr><th>{escape(rid)}<small>{escape(row["title"])}</small></th>'
                    f'<td>{escape(row["level"])}</td><td class="{status}">{status}</td><td>{reason}</td></tr>')
    if not rows:
        return f'<p>{title} · {escape(report.get("reason", report["label"]))}</p>'
    return (f'<details><summary>{title} · {escape(report["label"])}</summary>'
            '<table><thead><tr><th>Requirement</th><th>Level</th><th>Finding</th><th>Evidence or gap</th>'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table></details>')


def badge(result):
    status = escape(result["status"])
    return f'<a class="badge {status}" href="{escape(result["url"])}">{status}</a>'


def write(doc, directory):
    directory.mkdir(exist_ok=True, parents=True)
    page, summary = render(doc)
    (directory / "index.html").write_text(page, encoding="utf-8")
    (directory / "summary.md").write_text(summary, encoding="utf-8")
    (directory / "health.json").write_text(json.dumps(doc, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=int)
    parser.add_argument("attempt", type=int)
    parser.add_argument("revision")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    doc = collect(args.run, args.attempt, args.revision)
    write(doc, args.directory)
    if not doc["workflow_head"] or any(item["conformance"]["status"] in {"failure", "stale", "unknown"}
           for item in doc["implementations"]):
        sys.exit("Missing, stale or failed evidence. See the family health artifact.")
