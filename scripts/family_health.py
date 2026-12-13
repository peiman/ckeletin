"""Report one spec workflow attempt. Only public, pinned sources are queried."""
import argparse
import base64
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import re
import subprocess
import sys

from scripts.aggregate_conformance import report_to_conformance, validate_snapshot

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
    return {"status": state or "unknown", "url": f"{RUNS}/{run}/job/{int(job['id'])}"}


def conformance(lang, report, spec):
    expected = {item["id"] for item in spec["requirements"]}
    try:
        data = report_to_conformance(report, None)
        validate_snapshot("ckeletin-" + lang, data)
        if data["spec_version"] != spec["spec_version"]:
            return {"status": "stale", "label": "Spec version differs"}
        rows = data["requirements"]
        met = sum(rows.get(rid, {}).get("status") == "met" for rid in expected)
        passed = set(rows) == expected and met == len(expected)
        return {"status": "success" if passed else "failure", "label": f"{met}/{len(expected)} met"}
    except (AttributeError, KeyError, TypeError, ValueError):
        return {"status": "failure", "label": "Invalid report"}


def framework_tag(tags):
    versions = {}
    for tag in tags:
        match = re.fullmatch(r"framework-v(\d+)\.(\d+)\.(\d+)", tag["name"])
        if match:
            versions[tuple(map(int, match.groups()))] = tag["name"]
    return versions[max(versions)] if versions else None


def stable_release(releases):
    return next((r["tag_name"] for r in releases if not r.get("prerelease")
                 and not r.get("draft") and not r["tag_name"].startswith("framework-")), None)


def implementation(lang, pin, spec, fetch):
    repo = "ckeletin-" + lang
    raw = read(fetch, f"{repo}/contents/conformance-report.json?ref={pin}")
    verdict = {"status": "unknown", "label": "Unavailable"}
    if raw is not None:
        try:
            verdict = conformance(lang, json.loads(base64.b64decode(raw["content"])), spec)
        except (KeyError, ValueError, TypeError):
            verdict = {"status": "failure", "label": "Invalid publication"}
    releases = read(fetch, repo + "/releases?per_page=100")
    release = "unknown" if releases is None else stable_release(releases) or "No release"
    result = {"name": LANGUAGES[lang], "pin": pin, "repo": repo,
              "conformance": verdict, "release": release}
    if lang == "go":
        tags = read(fetch, repo + "/tags?per_page=100")
        result["framework"] = "unknown" if tags is None else framework_tag(tags) or "No tag"
    return result


def collect(run, attempt, revision, fetch=api):
    spec = json.loads((ROOT / "spec/requirements.json").read_text())
    pins = json.loads((ROOT / "acceptance/consumer/sources.json").read_text())
    path = f"ckeletin/actions/runs/{run}/attempts/{attempt}/jobs?per_page=100"
    jobs = (read(fetch, path) or {}).get("jobs", [])
    names = [f"Consumer ({case})" for case in CASES]
    names += [f"Platform ({name.lower()}, {os}-latest)"
              for name in LANGUAGES.values() for os in PLATFORMS]
    return {
        "run": run, "attempt": attempt, "revision": revision,
        "as_of": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "spec": spec["spec_version"], "sources": pins,
        "checks": {name: outcome(jobs, name, run, attempt) for name in names},
        "implementations": [implementation(k, pins[k]["next"], spec, fetch) for k in LANGUAGES],
    }


def render(doc):
    checks = doc["checks"]
    run = f"{RUNS}/{doc['run']}/attempts/{doc['attempt']}"
    passed = sum(c["status"] == "success" for key, c in checks.items() if key.startswith("Platform"))
    heading = f'{passed}/9 native demos passed'
    summary = [f'## [Ckeletin family · spec {doc["spec"]}]({run})', heading, "",
               "| Source | Pinned report | Linux | macOS | Windows | Lifecycle | Latest release |",
               "|---|---|---|---|---|---|---|"]
    rows = []
    for item in doc["implementations"]:
        label = item["name"]
        source = f'https://github.com/peiman/{item["repo"]}'
        commit = f'{source}/tree/{item["pin"]}'
        report = item["conformance"]
        text = f'{report["label"]} · {report["status"]}'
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
    summary += ["", "### Upgrade paths"]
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
    return page, "\n".join(summary) + "\n"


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
    write(collect(args.run, args.attempt, args.revision), args.directory)
