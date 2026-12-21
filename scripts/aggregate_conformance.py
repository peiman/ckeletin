"""Aggregate published conformance reports into spec-repo conformance files.

Each implementation that publishes a machine-readable conformance report — a
deterministic JSON projection of its own conformance mapping — is fetched and
transformed into conformance/<impl>.yaml. This retires hand-authoring those
files: the implementation's own mapping is the single source of truth, and the
spec repo *aggregates* the published reports rather than duplicating their
status (CKSPEC SSOT / feedback cycle).

Implementations that do NOT yet publish a report are left untouched (graceful
fallback) — their conformance/<impl>.yaml stays hand-authored until they adopt
the published-report pattern.

The published report intentionally carries no timestamp (so the implementation's
sync-check is stable); the aggregator stamps the fetch date as report_date here.
"""

import argparse
import ast
from collections import Counter
from contextlib import contextmanager
import datetime
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import tempfile
import urllib.request

import yaml

if __package__:
    from .schema import enum_values, load_schema
else:
    from schema import enum_values, load_schema


# Registry: implementations that publish a machine-readable conformance report.
# An implementation absent from this map keeps its hand-authored
# conformance/<impl>.yaml (graceful fallback until it adopts the pattern).
PUBLISHED_REPORTS = {
    "ckeletin-go": (
        "https://raw.githubusercontent.com/peiman/ckeletin-go/main/conformance-report.json"
    ),
    "ckeletin-py": (
        "https://raw.githubusercontent.com/peiman/ckeletin-py/main/conformance-report.json"
    ),
    "ckeletin-rust": (
        "https://raw.githubusercontent.com/peiman/ckeletin-rust/main/conformance-report.json"
    ),
}

# Drift classification produced by check_drift(). NEEDS_REFRESH are the statuses
# that can be resolved by regenerating a snapshot after review.
DRIFT_STATUSES = ("unchanged", "drifted", "new", "malformed", "unreachable")
NEEDS_REFRESH = ("drifted", "new")


def missing_reports(filenames):
    """Registered publishers are mandatory. Hand-authored reports are still allowed."""
    return sorted({f"{impl}.yaml" for impl in PUBLISHED_REPORTS} - set(filenames))


def _text(value):
    return isinstance(value, str) and bool(value.strip())


MANIFEST = Path(__file__).resolve().parents[1] / "spec/requirements.json"
LEVELS = enum_values("enforcement_level")
STATUSES = enum_values("status")
# Declarations have a closed shape. A list of known verdict aliases would
# silently discard new execution claims when the report is projected.
_schema = load_schema()
SNAPSHOT = set(_schema["conformance_report"]["fields"])
ENTRY = set(_schema["conformance_entry"]["fields"])
PUBLICATION = (SNAPSHOT - {"report_date"}) | {"summary", "feedback"}
CLAIM = (ENTRY - {"tests"}) | {"checks"}


def declaration_fields(data, allowed, location):
    extra = data.keys() - allowed
    if extra:
        raise ValueError(f"{location}: unexpected declaration fields {sorted(map(str, extra))}")
    if "notes" in data and not isinstance(data["notes"], str):
        raise ValueError(f"{location}: invalid notes")


def validate_feedback(impl, feedback):
    if not isinstance(feedback, list):
        raise ValueError(f"{impl}: expected feedback list")
    for item in feedback:
        if not isinstance(item, dict):
            raise ValueError(f"{impl}: invalid feedback")
        declaration_fields(item, {"id", "signals", "reason"}, f"{impl} feedback")
        if (not _text(item.get("id")) or not _text(item.get("reason"))
                or not isinstance(item.get("signals"), list) or not all(map(_text, item["signals"]))):
            raise ValueError(f"{impl}: invalid feedback fields")


def declarations(version):
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Invalid spec version")
    return tuple(map(int, version.split("."))) >= (0, 16, 0)


def parse_report(content):
    """JSON normally keeps only the last copy of a repeated requirement."""
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError("Repeated key in publication")
        return data
    return json.loads(content, object_pairs_hook=unique)


def resolves(root, anchor):
    """Inspect source without executing commands supplied by the publisher."""
    file, sep, symbol = anchor.partition("::")
    path = (root / file).resolve()
    if Path(file).is_absolute() or not path.is_relative_to(root.resolve()) or not path.is_file():
        return False
    if not sep:
        return True
    if not symbol:
        return False
    source = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        try:
            nodes = ast.parse(source).body
        except SyntaxError:
            return False
        for part in symbol.split("."):
            node = next((n for n in nodes if isinstance(n, (ast.ClassDef, ast.FunctionDef,
                         ast.AsyncFunctionDef)) and n.name == part), None)
            if node is None:
                return False
            nodes = node.body
        return isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    if path.suffix == ".go":
        return bool(re.search(r"^func\s+(?:\([^)]*\)\s+)?" + re.escape(symbol) + r"\s*\(", source, re.M))
    if path.suffix == ".rs":
        return bool(re.search(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+" + re.escape(symbol) + r"\s*\(", source, re.M))
    return False


def validate_snapshot(impl, data):
    """Check the stored shape as well as a fresh projection."""
    if not isinstance(data, dict) or data.get("implementation") != impl:
        raise ValueError(f"{impl}.yaml: implementation must be {impl!r}")
    rows = data.get("requirements")
    if not isinstance(rows, dict) or not rows:
        raise ValueError(f"{impl}: expected a nonempty requirements table")
    current = declarations(data.get("spec_version"))
    if current:
        declaration_fields(data, SNAPSHOT, impl)
        stamp = data.get("report_date")
        if stamp is not None and not isinstance(stamp, (str, datetime.date)):
            raise ValueError(f"{impl}: invalid report date")
        if (data.get("scope") != "declarations" or not _text(data.get("spec_sha256"))
                or not re.fullmatch("[a-f0-9]{64}", data["spec_sha256"])):
            raise ValueError(f"{impl}: expected declaration scope and spec digest")
    allowed = {"declared"} if current else STATUSES - {"declared"}
    for rid, row in rows.items():
        if not isinstance(row, dict):
            raise ValueError(f"{impl} {rid}: expected a mapping")
        status = row.get("status")
        if not _text(status) or status not in allowed:
            raise ValueError(f"{impl} {rid}: invalid status")
        if not current and status != "met":
            continue
        if current:
            declaration_fields(row, ENTRY, f"{impl} {rid}")
            if row.get("violation_evidence") is not None and not _text(row["violation_evidence"]):
                raise ValueError(f"{impl} {rid}: invalid violation evidence")
        if not _text(row.get("evidence")):
            raise ValueError(f"{impl} {rid}: expected nonempty evidence")
        for key in ("tests", "violation_tests"):
            anchors = row.get(key, [])
            if not isinstance(anchors, list) or not all(map(_text, anchors)):
                raise ValueError(f"{impl} {rid}: invalid {key}")
        if current and (not _text(row.get("enforcement_level")) or row["enforcement_level"] not in LEVELS):
            raise ValueError(f"{impl} {rid}: invalid enforcement level")
        if not (row.get("violation_tests") or _text(row.get("violation_evidence"))
                or (not current and row.get("tests"))):
            raise ValueError(f"{impl} {rid}: missing violation test or analysis")


def validate_publication(impl, report):
    """Check raw fields before projection can discard contradictions."""
    if not isinstance(report, dict) or report.get("implementation") != impl:
        raise ValueError(f"{impl}: wrong publisher")
    rows, summary = report.get("requirements"), report.get("summary")
    if not isinstance(rows, dict) or not rows or not isinstance(summary, dict):
        raise ValueError(f"{impl}: missing requirements or totals")
    current = declarations(report.get("spec_version"))
    counts = Counter()
    for rid, row in rows.items():
        if not isinstance(row, dict) or not _text(row.get("status")):
            raise ValueError(f"{impl} {rid}: malformed row")
        for field in ("checks", "violation_tests"):
            if not isinstance(row.get(field, []), list) or not all(map(_text, row.get(field, []))):
                raise ValueError(f"{impl} {rid}: malformed {field}")
        if row.get("violation_evidence") is not None and not _text(row["violation_evidence"]):
            raise ValueError(f"{impl} {rid}: invalid violation evidence")
        if current:
            declaration_fields(row, CLAIM, f"{impl} {rid}")
            if not _text(row.get("evidence")):
                raise ValueError(f"{impl} {rid}: expected nonempty evidence")
        counts[row["status"]] += 1
    key = "declared" if current else "met"
    if current:
        declaration_fields(report, PUBLICATION, impl)
        declaration_fields(summary, (STATUSES - {"met"}) | {"total"}, f"{impl} summary")
        validate_feedback(impl, report.get("feedback", []))
    elif summary.get("passed") is not (counts["met"] == len(rows)):
        raise ValueError(f"{impl}: verdict disagrees with requirements")
    expected = {"total": len(rows), key: counts[key], **counts}
    for field in set(summary) | set(expected):
        if not current and field == "passed":
            continue
        if (field not in STATUSES | {"total"} or type(summary.get(field)) is not int
                or summary[field] != expected.get(field, 0)):
            raise ValueError(f"{impl}: incorrect count for {field}")
    validate_snapshot(impl, report_to_conformance(report, None))


def validate_sources(report, spec, root):
    rows = report["requirements"]
    ids = {item["id"] for item in spec["requirements"]}
    if set(rows) != ids or len(ids) != len(spec["requirements"]):
        raise ValueError("Requirement IDs differ")
    if report["spec_version"] != spec["spec_version"] or report.get("spec_sha256") != spec["content_sha256"]:
        raise ValueError("Spec version or digest differs")
    for rid, row in rows.items():
        checks = [check for check in row.get("checks", [])
                  if re.match(r"^\S+\.(py|go|rs)::", check)]
        for anchor in [*checks, *row.get("violation_tests", [])]:
            if not resolves(root, anchor):
                raise ValueError(f"{rid}: unresolved test {anchor}")


@contextmanager
def archive(impl, revision):
    """Read the report and its references from one public repository archive."""
    if impl not in PUBLISHED_REPORTS or not re.fullmatch(r"main|[0-9a-f]{40}", revision):
        raise ValueError("Unregistered source")
    ref = "refs/heads/main" if revision == "main" else revision
    url = f"https://codeload.github.com/peiman/{impl}/tar.gz/{ref}"
    with tempfile.TemporaryDirectory() as work:
        with urllib.request.urlopen(url, timeout=60) as response:
            path = Path(work) / "source.tar.gz"
            path.write_bytes(response.read())
        with tarfile.open(path) as source:
            if revision != "main" and source.pax_headers.get("comment") != revision:
                raise ValueError("Archive revision differs")
            source.extractall(work, filter="data")
        yield Path(work) / f"{impl}-{revision}"


def validated_report(impl, source, stamp):
    def checked(root, report):
        validate_publication(impl, report)
        if remote or declarations(report["spec_version"]):
            validate_sources(report, json.loads(MANIFEST.read_text()), root)
        return report_to_conformance(report, stamp)

    remote = source == PUBLISHED_REPORTS.get(impl)
    if remote:
        with archive(impl, "main") as root:
            return checked(root, fetch_report(str(root / "conformance-report.json")))
    return checked(Path(source).parent, fetch_report(source))


def fetch_report(source, timeout=10):
    """Fetch and parse a published conformance report (JSON).

    ``source`` is an http(s) URL or a local file path (the latter for tests).
    """
    if "://" in source:
        with urllib.request.urlopen(source, timeout=timeout) as resp:  # noqa: S310
            return parse_report(resp.read())
    with open(source, "r") as f:
        return parse_report(f.read())


def report_to_conformance(report, report_date):
    """Transform a published report dict into the spec-repo conformance shape.

    Output matches what scripts/validate_spec.py requires: a header with
    implementation/spec_version/report_date and a requirements map where each
    entry has at least status + evidence.
    """
    requirements = {}
    for req_id in sorted(report.get("requirements", {})):
        entry = report["requirements"][req_id]
        out = {
            "status": entry["status"],
            "evidence": (entry.get("evidence") or "").strip(),
        }
        if entry.get("enforcement_level"):
            out["enforcement_level"] = entry["enforcement_level"]
        if entry.get("checks"):
            out["tests"] = entry["checks"]
        if entry.get("violation_tests"):
            out["violation_tests"] = entry["violation_tests"]
        violation_evidence = (entry.get("violation_evidence") or "").strip()
        if violation_evidence:
            out["violation_evidence"] = violation_evidence
        requirements[req_id] = out

    return {
        "implementation": report["implementation"],
        "spec_version": report["spec_version"],
        "report_date": report_date,
        **{k: report[k] for k in ("scope", "spec_sha256") if k in report},
        "requirements": requirements,
    }


def _str_representer(dumper, data):
    """Render multi-line strings as literal block scalars for readability."""
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


class _ConformanceDumper(yaml.SafeDumper):
    """Private dumper so the str representer never mutates the global SafeDumper."""


_ConformanceDumper.add_representer(str, _str_representer)


def dump_conformance_yaml(data):
    """Serialize a conformance dict to YAML (deterministic, insertion order)."""
    return yaml.dump(
        data,
        Dumper=_ConformanceDumper,
        default_flow_style=False,
        sort_keys=False,
        allow_unicode=True,
        width=88,
    )


def write_conformance_file(path, data):
    """Write conformance/<impl>.yaml with an auto-generated header banner."""
    banner = (
        f"# {os.path.basename(path)}\n"
        f"# Conformance report for {data['implementation']} against the ckeletin spec.\n"
        "#\n"
        "# AUTO-GENERATED by scripts/aggregate_conformance.py from the implementation's\n"
        "# published conformance-report.json. Do NOT edit by hand — run\n"
        "# 'task generate:conformance' to refresh.\n\n"
    )
    # Build the full content BEFORE opening the file, so a serialization error
    # cannot truncate the existing report (graceful fallback).
    content = banner + dump_conformance_yaml(data)
    with open(path, "w") as f:
        f.write(content)


def aggregate(conformance_dir, report_date, only_impl=None, registry=None):
    """Refresh conformance/<impl>.yaml for every registered implementation.

    Returns (written, failed) lists of implementation names. A fetch failure
    leaves the existing file untouched (graceful fallback).
    """
    registry = PUBLISHED_REPORTS if registry is None else registry
    written, failed = [], []
    for impl, source in registry.items():
        if only_impl and impl != only_impl:
            continue
        # Fetch, transform, and write are all guarded: a fetch failure OR a
        # structurally malformed report (missing keys, wrong types) leaves the
        # existing conformance/<impl>.yaml untouched and does not abort the run
        # for the other implementations (graceful per-impl fallback).
        try:
            data = validated_report(impl, source, report_date)
            out_path = os.path.join(conformance_dir, f"{impl}.yaml")
            write_conformance_file(out_path, data)
        except (
            tarfile.TarError, OSError, ValueError, KeyError, TypeError, AttributeError
        ) as exc:
            print(
                f"⚠ {impl}: could not process report ({exc}); "
                f"leaving conformance/{impl}.yaml unchanged"
            )
            failed.append(impl)
            continue
        print(
            f"✓ {impl}: wrote {os.path.relpath(out_path)} "
            f"({len(data['requirements'])} requirements, spec {data['spec_version']})"
        )
        written.append(impl)
    return written, failed


def _read_committed(path):
    """Parse a committed conformance/<impl>.yaml. Returns the mapping, or None if
    the file is unreadable, unparseable, or not a mapping — all of which mean
    "regenerate it", never "crash the run". (A *missing* file is the caller's
    `os.path.exists` "new" case and isn't reached here.)
    """
    try:
        with open(path, "r") as f:
            data = yaml.safe_load(f)
    except (OSError, UnicodeError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


def _differences(committed, fresh):
    """Report changed fields without printing arbitrary publication text to CI."""
    if committed is None:
        return ["Unreadable snapshot"]
    changes = []
    for field in sorted((set(committed) | set(fresh)) - {"requirements"}, key=str):
        if field not in committed or field not in fresh or committed[field] != fresh[field]:
            changes.append(field if field in SNAPSHOT else "Unexpected header field")
    old, new = committed.get("requirements"), fresh["requirements"]
    if not isinstance(old, dict):
        return changes + ["Invalid requirements table"]
    for rid in sorted(set(old) | set(new), key=str):
        if not isinstance(rid, str) or not re.fullmatch(r"CKSPEC-[A-Z0-9]+-[0-9]+", rid):
            changes.append("Unexpected requirement ID")
        elif rid not in old:
            changes.append(f"{rid}: added to publication")
        elif rid not in new:
            changes.append(f"{rid}: absent from publication")
        elif not isinstance(old[rid], dict):
            changes.append(f"{rid}: invalid snapshot entry")
        elif old[rid] != new[rid]:
            missing = object()
            fields = [
                key for key in sorted(ENTRY)
                if old[rid].get(key, missing) != new[rid].get(key, missing)
            ]
            changes.append(f"{rid}: {', '.join(fields) or 'unexpected field'}")
    return changes


def check_drift(conformance_dir, registry=None, *, details=None):
    """Compare every snapshot with one validated publication, without writes.

    A missing snapshot is new, a changed or unreadable one is drifted.
    Malformed and unreachable describe the publisher, never the local file.
    Reuse the stored date so a re-stamp alone cannot cause drift.
    """
    registry = PUBLISHED_REPORTS if registry is None else registry
    results = {}
    for impl, source in registry.items():
        out_path = os.path.join(conformance_dir, f"{impl}.yaml")
        exists = os.path.exists(out_path)
        committed = _read_committed(out_path) if exists else None
        try:
            stamp = committed.get("report_date", "") if committed else ""
            fresh = validated_report(impl, source, stamp)
        except (OSError, tarfile.TarError):
            results[impl] = "unreachable"
            continue
        except (ValueError, KeyError, TypeError, AttributeError):
            results[impl] = "malformed"
            continue
        if not exists:
            results[impl] = "new"
            continue
        results[impl] = "unchanged" if fresh == committed else "drifted"
        if details is not None and results[impl] == "drifted":
            details[impl] = _differences(committed, fresh)
    return results


def run_check(conformance_dir, strict=False, registry=None):
    """Emit the ``--check`` report and return the needs-refresh list.

    Stdout lists refreshable names only. Strict mode requires a complete
    match, including a successful comparison for each publisher.
    """
    details = {}
    results = check_drift(conformance_dir, registry=registry, details=details)
    needs_refresh = [impl for impl, st in results.items() if st in NEEDS_REFRESH]
    for impl, st in results.items():
        print(f"  {impl}: {st}", file=sys.stderr)
        for change in details.get(impl, []):
            print(f"    {change}", file=sys.stderr)
    print(f"Reports checked: {len(results)}. Snapshots that need refresh: {len(needs_refresh)}.", file=sys.stderr)
    for impl in needs_refresh:
        print(impl)
    if strict and (not results or any(st != "unchanged" for st in results.values())):
        if needs_refresh:
            print("Review changed declarations before refreshing snapshots. See CONTRIBUTING.md.", file=sys.stderr)
        if not results or any(st in ("malformed", "unreachable") for st in results.values()):
            print("Comparison incomplete. Check publisher availability and report validity.", file=sys.stderr)
        raise SystemExit(1)
    return needs_refresh


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--date",
        default=None,
        help="report_date to stamp (default: today, ISO 8601)",
    )
    parser.add_argument(
        "--impl",
        default=None,
        help="aggregate only this implementation (default: all registered)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail on invalid or unavailable reports and, with --check, any snapshot drift",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="dry run: do not write. Print implementations whose published report "
        "has drifted from (or is missing) its committed snapshot — one name per "
        "line on stdout, with the full per-impl summary on stderr.",
    )
    args = parser.parse_args()

    report_date = args.date or datetime.date.today().isoformat()
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    conformance_dir = os.path.join(repo_root, "conformance")

    if args.check:
        run_check(conformance_dir, strict=args.strict)
        return

    written, failed = aggregate(conformance_dir, report_date, only_impl=args.impl)

    print()
    print(f"Aggregated {len(written)} report(s); {len(failed)} could not be refreshed.")
    if failed and args.strict:
        sys.exit(1)


if __name__ == "__main__":
    main()
