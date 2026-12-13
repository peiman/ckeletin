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
import datetime
import json
import os
import sys
import urllib.error
import urllib.request

import yaml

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
# that warrant regenerating a snapshot — the single source of truth the scheduled
# workflow's detect→refresh seam depends on (mirrors validate_spec.VALID_STATUSES).
DRIFT_STATUSES = ("unchanged", "drifted", "new", "malformed", "unreachable")
NEEDS_REFRESH = ("drifted", "new")


def missing_reports(filenames):
    """Registered publishers are mandatory. Hand-authored reports are still allowed."""
    return sorted({f"{impl}.yaml" for impl in PUBLISHED_REPORTS} - set(filenames))


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def validate_snapshot(impl, data):
    """Apply the same identity and proof checks to fetched and committed reports."""
    if not isinstance(data, dict) or data.get("implementation") != impl:
        raise ValueError(f"{impl}.yaml: implementation must be {impl!r}")
    rows = data.get("requirements")
    if not isinstance(rows, dict) or not rows:
        raise ValueError(f"{impl}: expected a nonempty requirements table")
    for rid, row in rows.items():
        if not isinstance(row, dict):
            raise ValueError(f"{impl} {rid}: expected a mapping")
        if row.get("status") != "met":
            continue
        if not _text(row.get("evidence")):
            raise ValueError(f"{impl} {rid}: met requires nonempty evidence")
        for key in ("tests", "violation_tests"):
            anchors = row.get(key, [])
            if not isinstance(anchors, list) or not all(map(_text, anchors)):
                raise ValueError(f"{impl} {rid}: invalid {key}")
        if not (row.get("tests") or row.get("violation_tests")
                or _text(row.get("violation_evidence"))):
            raise ValueError(f"{impl} {rid}: met requires a test or violation evidence")


def fetch_report(source, timeout=10):
    """Fetch and parse a published conformance report (JSON).

    ``source`` is an http(s) URL or a local file path (the latter for tests).
    """
    if "://" in source:
        with urllib.request.urlopen(source, timeout=timeout) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8"))
    with open(source, "r") as f:
        return json.load(f)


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
            report = fetch_report(source)
            data = report_to_conformance(report, report_date)
            validate_snapshot(impl, data)
            out_path = os.path.join(conformance_dir, f"{impl}.yaml")
            write_conformance_file(out_path, data)
        except (
            urllib.error.URLError, OSError, ValueError, KeyError, TypeError, AttributeError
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
    except (OSError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


def check_drift(conformance_dir, registry=None):
    """Classify each registered implementation WITHOUT writing anything.

    Returns ``{impl: status}`` where status is one of ``DRIFT_STATUSES``:
      - ``"unchanged"``   — the committed snapshot already matches the report
      - ``"drifted"``     — the report's conformance data changed, OR the committed
                            snapshot is unreadable / non-conformant (regenerate to
                            self-heal)
      - ``"new"``         — registered but never aggregated (no committed file yet)
      - ``"malformed"``   — the report fetched but cannot be transformed (the
                            implementation published an invalid report); it cannot
                            be aggregated, so it is surfaced, not auto-refreshed
      - ``"unreachable"`` — the report could not be fetched (network / moved repo)

    The fetch is the ONLY step a failure is treated as transient. A failure to
    transform a fetched report is "malformed" (the impl's fault), and a failure to
    read our own committed file becomes "drifted" (regenerate) — neither is blamed
    on reachability. ``report_date`` is ignored: the committed snapshot's own date
    is reused for the comparison, so a re-stamp is never drift — only a real
    conformance change is. This is the cheap pre-check the scheduled refresh runs
    before aggregating.
    """
    registry = PUBLISHED_REPORTS if registry is None else registry
    results = {}
    for impl, source in registry.items():
        out_path = os.path.join(conformance_dir, f"{impl}.yaml")
        try:
            report = fetch_report(source)
        except (urllib.error.URLError, OSError, ValueError):
            results[impl] = "unreachable"
            continue
        exists = os.path.exists(out_path)
        committed = _read_committed(out_path) if exists else None
        # Transform the FETCHED report; a failure here is a malformed report, not
        # a local or reachability problem.
        try:
            committed_date = committed.get("report_date", "") if committed else ""
            fresh = report_to_conformance(report, committed_date)
            validate_snapshot(impl, fresh)
        except (KeyError, TypeError, AttributeError, ValueError):
            results[impl] = "malformed"
            continue
        if not exists:
            results[impl] = "new"
            continue
        # Drift when the data differs, or the committed file was unreadable /
        # non-conformant (committed is None → regenerate to self-heal).
        results[impl] = "unchanged" if (committed is not None and fresh == committed) else "drifted"
    return results


def run_check(conformance_dir, strict=False, registry=None):
    """Emit the ``--check`` report and return the needs-refresh list.

    Needs-refresh impl names (``drifted``/``new``) go to stdout, one per line —
    the machine-readable stream the scheduled workflow captures. The full per-impl
    summary goes to stderr. Under ``strict``, raises ``SystemExit(1)`` if any
    report is ``malformed`` or ``unreachable`` so CI can alert on a persistently
    broken or moved report.
    """
    results = check_drift(conformance_dir, registry=registry)
    needs_refresh = [impl for impl, st in results.items() if st in NEEDS_REFRESH]
    for impl, st in results.items():
        print(f"  {impl}: {st}", file=sys.stderr)
    print(
        f"Checked {len(results)} report(s); {len(needs_refresh)} need refresh.",
        file=sys.stderr,
    )
    for impl in needs_refresh:
        print(impl)
    if strict and any(st in ("malformed", "unreachable") for st in results.values()):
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
        help="exit non-zero if any registered report could not be fetched",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="dry run: do not write. Print implementations whose published report "
        "has drifted from (or is missing) its committed snapshot — one name per "
        "line on stdout, with the full per-impl summary on stderr. This is the "
        "cheap pre-check the scheduled refresh runs before aggregating.",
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
