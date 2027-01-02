"""Independent observations on one implementation revision. Never run publisher commands."""
from collections import Counter
from datetime import date
import hashlib
import re

from markdown_it import MarkdownIt

from .aggregate_conformance import parse_report
from .samples import CHANGES


def finding(status, reason, **details):
    return {"status": status, "reason": reason, **details}


def iso(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def current_review(record, digest):
    """A dated, attributable record tied to the exact bytes under review."""
    if not isinstance(record, dict) or record.get("sha256") != digest:
        return False
    day = record.get("reviewed_on")
    return (iso(day) and day <= date.today().isoformat()
            and all(isinstance(record.get(k), str) and record[k].strip()
                    for k in ("reviewer", "reference")))


def _root_text(root):
    """Keep the original bytes for review and the decoded text for parsing."""
    path = root / "CHANGELOG.md"
    try:
        data = path.read_bytes() if path.is_file() else b""
        body = data.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return b"", ""
    return (data, body) if body.strip() else (b"", "")


def changelog_review(root):
    """CL-006 concerns the wording approved for release."""
    return _review_text(root, _root_text(root)[0])


def _review_text(root, content):
    if not content:
        return finding("unverified", "No readable changelog to match against a human review.")
    digest = hashlib.sha256(content).hexdigest()
    missing = finding("unverified", "No current human review of these bytes is recorded. "
                      "Review the complete file after final release edits.",
                      path="CHANGELOG.md", sha256=digest)
    try:
        record = parse_report((root / "changelog-review.json").read_bytes())
    except (OSError, ValueError):
        return missing
    if not current_review(record, digest):
        return missing
    return finding("reviewed", f"Review recorded by {record['reviewer']} on {record['reviewed_on']} "
                   f"({record['reference']}).", path="changelog-review.json", sha256=digest)


def root_history(content, pin, authority):
    """CL-001 separates the file we observed from the practice a reviewer traced."""
    if not content:
        return finding("failed", "Missing, unreadable or empty root changelog.",
                       path="CHANGELOG.md", presence="failed", authority="unverified")
    digest = hashlib.sha256(content).hexdigest()
    if (pin and re.fullmatch(r"[a-f0-9]{40}", pin) and current_review(authority, digest)
            and authority.get("pin") == pin and isinstance(authority.get("authoritative"), bool)):
        governs = authority["authoritative"]
        status = "reviewed" if governs else "failed"
        reason = "The root changelog governs release history." if governs else "Another history takes precedence."
        return finding(status, f"{reason} {authority['reviewer']} on {authority['reviewed_on']} "
                       f"({authority['reference']}).", path="CHANGELOG.md", presence="verified",
                       authority=status, sha256=digest, pin=pin)
    return finding("partial", "Found a nonempty root changelog. Review which record maintainers "
                   "correct when histories disagree.", path="CHANGELOG.md",
                   presence="verified", authority="unverified")


def changelog(root, lang, *, pin=None, authority=None):
    """Check all release headings and compare ranges, including the oldest tag."""
    results = {}

    def record(number, ok, reason, problem, status="verified"):
        results[f"CKSPEC-CL-{number:03}"] = finding(
            status if ok else "failed", reason if ok else problem, path="CHANGELOG.md")

    content, body = _root_text(root)
    results["CKSPEC-CL-001"] = root_history(content, pin, authority)
    results["CKSPEC-CL-006"] = _review_text(root, content)
    if not content:
        return results

    headings = re.findall(r"^## (.+)$", body, re.M)
    draft = "[Unreleased]"
    record(5, headings[:1] == [draft] and headings.count(draft) == 1,
           "One leading [Unreleased] section.", "Expected one leading [Unreleased] section.")
    categories = re.findall(r"^### (.+)$", body, re.M)
    allowed = {"Added", "Changed", "Deprecated", "Removed", "Fixed", "Security"}
    releases = [re.fullmatch(r"\[([^]]+)\] - (.+)", h) for h in headings if h != draft]
    versions = [m[1] for m in releases if m]
    dates = [m[2] for m in releases if m]
    complete = bool(versions) and len(versions) == len(releases)
    record(2, complete and bool(categories) and set(categories) <= allowed
           and dates == sorted(dates, reverse=True),
           "Headings, category names and chronology checked. Entry grouping still needs review.",
           "Missing or invalid heading, category or release order.", "partial")
    record(3, complete and all(map(iso, dates)) and not re.search(r"\b\d\d?/\d\d?/\d{4}\b", body),
           f"Parsed {len(dates)} calendar dates and checked for regional numeric dates.",
           "Expected a real YYYY-MM-DD date for every release and no regional dates.")
    number = r"(?:0|[1-9][0-9]*)"
    semver = all(re.fullmatch(rf"{number}\.{number}\.{number}", v) for v in versions)
    record(4, complete and semver and len(set(versions)) == len(versions)
           and re.search(r"\b(?:Semantic Versioning|SemVer)\b", body, re.I),
           "Version syntax and SemVer statement checked. Compatibility of changes still needs review.",
           "Missing SemVer statement, malformed or repeated version.", "partial")
    base = f"https://github.com/peiman/ckeletin-{lang}/"
    links = re.findall(r"^\[([^]]+)\]:\s*(\S+)\s*$", body, re.M)
    expected = {}
    if versions:
        expected[draft[1:-1]] = base + f"compare/v{versions[0]}...HEAD"
        for newer, older in zip(versions, versions[1:]):
            expected[newer] = base + f"compare/v{older}...v{newer}"
        expected[versions[-1]] = base + f"releases/tag/v{versions[-1]}"
    record(7, complete and len(expected) == len(versions) + 1 and
           all([url for key, url in links if key == v] == [u] for v, u in expected.items()),
           "Matched each comparison range and the first release tag in the changelog.",
           "Missing, repeated or incorrect comparison links or first release tag.")
    return results


def guide_destinations(text):
    """Read actual Markdown links (including references) and standalone imports."""
    for block in MarkdownIt("commonmark").parse(text):
        if block.type != "inline":
            continue
        label = None
        for token in block.children:
            if token.type == "link_open":
                target = token.attrGet("href")
                label = ""
            elif token.type == "link_close":
                if label.strip() == "AGENTS.md" or target.partition("#")[0].rsplit("/", 1)[-1] == "AGENTS.md":
                    yield target
                label = None
            elif label is not None:
                label += token.content
            elif token.type == "text":
                match = re.fullmatch(r"@([^\s]*AGENTS\.md)", token.content.strip())
                if match:
                    yield match[1]


def universal_guide(root):
    path = root / "AGENTS.md"
    try:
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
    except (OSError, UnicodeError):
        return finding("unverified", "Could not read AGENTS.md as UTF-8.", path="AGENTS.md")
    if not text.strip():
        return finding("failed", "Missing or empty AGENTS.md.")
    return finding("partial", "Found a nonblank universal guide. Accuracy and completeness need review.",
                   path="AGENTS.md")


def provider_guides(root, guide=None):
    """Observe direct local pointers in known provider files. Other syntax needs review."""
    if guide is None:
        guide = universal_guide(root)
    seen = []
    uncertain = []
    for name in ("CLAUDE.md", "GEMINI.md", ".cursorrules", ".github/copilot-instructions.md"):
        path = root / name
        if not path.is_file():
            continue
        seen.append(name)
        if guide["status"] == "failed":
            return finding("failed", "Provider guide has no usable project guide.", path=name)
        if guide["status"] == "unverified":
            return finding("unverified", "Could not check the project guide.", path=name)
        text = path.read_text(encoding="utf-8")
        found = False
        for target in guide_destinations(text):
            file = target.partition("#")[0]
            if "://" in file or file.startswith("//"):
                continue
            expected = "AGENTS.md" if path.parent == root else "../AGENTS.md"
            if file.removeprefix("./") != expected:
                return finding("failed", "Provider guide points to the wrong project guide.", path=name)
            found = True
        if not found:
            if "AGENTS.md" not in text:
                return finding("failed", "Provider guide has no pointer to AGENTS.md.", path=name)
            uncertain.append(name)
    if uncertain or not seen:
        return finding("unverified", "No recognizable provider pointer or unsupported reference syntax.")
    return finding("partial", "Found project guide pointers in " + ", ".join(seen) +
                   ". Provider guidance and duplication need review.", path=seen[0])


def enforcement_review(lang, root, pin, record):
    """A judgment is specific to the source of the decisions and their controls."""
    if not isinstance(pin, str) or not re.fullmatch(r"[a-f0-9]{40}", pin):
        return None
    if not isinstance(record, dict) or record.get("kind") != "human" or record.get("pin") != pin:
        return None
    path = {"rust": "CONFORMANCE.md", "go": ".ckeletin/docs/adr/014-adr-enforcement-policy.md",
            "py": "ENFORCEMENT.md"}.get(lang)
    if not path or not isinstance(record.get("complete"), bool):
        return None
    try:
        table = (root / path).read_bytes()
    except OSError:
        return None
    digest = hashlib.sha256(table).hexdigest()
    if not table.strip() or not current_review(record, digest):
        return None
    verdict = "reviewed" if record["complete"] else "failed"
    decision = "confirmed" if record["complete"] else "disputed"
    return finding(verdict, f"Enforcement coverage {decision} by {record['reviewer']} on "
                   f"{record['reviewed_on']} ({record['reference']}).",
                   path=path, pin=pin, sha256=digest)


def assess(lang, root, spec, lifecycle, *, pin=None, authority=None, audit_review=None,
           guide_sample=False, change_sample=False):
    observations = changelog(root, lang, pin=pin, authority=authority)
    guide = universal_guide(root)
    observations["CKSPEC-AGENT-001"] = guide
    if (guide["status"] == "partial" and lifecycle and lifecycle["status"] == "success"
            and lifecycle.get("cases_confirmed") is True and lifecycle.get("guides_confirmed") is True):
        observations["CKSPEC-AGENT-002"] = finding(
            "partial", "The native check accepted the guide, a reference and neutral text. "
            "It caught direct instructions on their own and beside references. "
            "Review context, indirect instructions and other providers or languages.", url=lifecycle["url"])
    observations["CKSPEC-AGENT-003"] = provider_guides(root, guide)
    observations["CKSPEC-AGENT-004"] = finding(
        "unverified", "A reviewer needs to try a common task in a fresh checkout with AGENTS.md alone. "
        "Record prerequisites, recovery, actual scope and any outside help.")
    if guide_sample and guide["status"] == "partial":
        observations["CKSPEC-AGENT-004"] = finding(
            "partial", "The documented full test command caught an injected failure missed by a subset "
            "and passed after restoration. A fresh reader still needs to assess setup, recovery and "
            "other tasks using the guide alone.", path="AGENTS.md")
    if change_sample:
        url = f"https://github.com/peiman/ckeletin-{lang}/commit/{CHANGES[lang][1]}"
        probe = ("An external check exposed the literal key on the parent. The fix and current source "
                 "rejected it and passed the separate Go unit test." if lang == "go" else
                 "One regression failed for the expected reason on the parent and passed at the fix "
                 "and current revision.")
        observations["CKSPEC-TEST-001"] = finding(
            "partial", probe + " Replay cannot establish authoring order or other changes.", url=url)
        observations["CKSPEC-TEST-004"] = finding(
            "partial", "One behavior change and its passing regression landed in the same commit. "
            "Review other commits and their independent buildability.", url=url)
    if (lifecycle and lifecycle.get("status") == "success" and lifecycle.get("machine") == "verified"
            and lifecycle.get("recovery_confirmed") is True):
        observations["CKSPEC-AGENT-005"] = finding(
            "partial", "The generated demo exposed help and a catalog. Shell commands recovered from a missing "
            "ID, rejected bad input and saved one customer, confirmed by a fresh listing and the stored records. "
            "Review whether the guide and shell suffice for every supported task without another interface.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("gaps") == "failed":
        observations["CKSPEC-ENF-003"] = finding(
            "failed", "A published decision lacks a mechanism or gap. See the job for the affected row.",
            url=lifecycle["url"])
    elif (lifecycle and lifecycle.get("status") == "success" and lifecycle.get("gaps") == "partial"
          and lifecycle.get("cases_confirmed") is True):
        observations["CKSPEC-ENF-003"] = finding(
            "partial", "Inspected mechanism and gap fields for partial and honor-system decisions. "
            "One native guard rejected blanks and TBD in both fields. Review the named tools, "
            "remaining responsibilities and reasons automation is infeasible.", url=lifecycle["url"])
    audit = enforcement_review(lang, root, pin, audit_review)
    if lifecycle and lifecycle.get("audit") == "failed":
        observations["CKSPEC-ENF-004"] = finding(
            "failed", "The enforcement audit failed a decision tracking control. See the job for the affected row.",
            url=lifecycle["url"])
    elif audit and audit["status"] == "failed":
        observations["CKSPEC-ENF-004"] = audit
    elif (lifecycle and lifecycle.get("status") == "success" and lifecycle.get("audit") == "partial"
          and lifecycle.get("cases_confirmed") is True):
        observations["CKSPEC-ENF-004"] = dict(audit, url=lifecycle["url"]) if audit else finding(
            "partial", "The native audit check rejected a missing decision and a same-count substitution. "
            "Review decisions absent from both inventories and the accuracy of mechanisms, statuses and gaps.",
            url=lifecycle["url"])
    for suffix, reason in {
        "005": "The declared IDs match the manifest. Generator behavior on omission is untested here.",
        "006": "Violation references or explanations are present. Their effectiveness still needs evidence.",
        "008": "Named test references resolved. Written explanations and check relevance still need review.",
        "010": "Validated publication and totals. Reproduction from the native mapping is untested here.",
    }.items():
        observations["CKSPEC-ENF-" + suffix] = finding("partial", reason, path="conformance-report.json")
    if lifecycle and lifecycle.get("proof") == "partial" and lifecycle.get("cases_confirmed") is True:
        observations["CKSPEC-ENF-006"] = finding(
            "partial", "The generator refused missing or blank violation proof and preserved output. "
            "Effectiveness of individual guards still needs evidence.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("proof") == "failed":
        observations["CKSPEC-ENF-006"] = finding(
            "failed", "The generator accepted missing or blank violation proof or failed to preserve output.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("anchors") == "partial" and lifecycle.get("cases_confirmed") is True:
        observations["CKSPEC-ENF-008"] = finding(
            "partial", "The generator refused missing files or symbols in violation tests and preserved output. "
            "Check relevance and written explanations still need review.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("anchors") == "failed":
        observations["CKSPEC-ENF-008"] = finding(
            "failed", "The generator accepted missing files or symbols in violation tests or failed to preserve output.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("completeness") == "verified" and lifecycle.get("cases_confirmed") is True:
        observations["CKSPEC-ENF-005"] = finding(
            "verified", "The generator covered the target manifest and refused missing IDs, including a "
            "same-count substitution. Refusals preserved prior output and created no partial report.",
            url=lifecycle["url"])
    elif lifecycle and lifecycle.get("completeness") == "failed":
        observations["CKSPEC-ENF-005"] = finding(
            "failed", "The generator accepted an incomplete mapping or produced inconsistent output.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("publication") == "verified" and lifecycle.get("cases_confirmed") is True:
        observations["CKSPEC-ENF-010"] = finding(
            "verified", "Reproduced the pinned report byte for byte, projected a mapping change and "
            "rejected stale evidence and execution claims.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("publication") == "failed":
        observations["CKSPEC-ENF-010"] = finding(
            "failed", "Publication, drift detection or declaration validation failed a controlled check.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("machine") == "verified":
        observations["CKSPEC-OUT-002"] = finding(
            "verified", "Checked JSON status and process exit on every non-exempt leaf of the generated demo "
            "catalog. Tested both output defaults, file and environment overrides, explicit flags, invalid "
            "configuration and command-selected exit 42."
            + (" Checked the declared Bash completion exemption." if lang == "go" else ""),
            url=lifecycle["url"])
    elif lifecycle and lifecycle.get("machine") == "failed":
        observations["CKSPEC-OUT-002"] = finding(
            "failed", "Generated command output, mode precedence or exit code violated the machine-mode contract.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("envelope") in ("verified", "partial", "failed"):
        scope = lifecycle["envelope"]
        reason = {
            "verified": "Checked full command paths, required keys and explicit nulls on every generated "
                        "JSON command. Checked structured errors and code stability on repeated failures.",
            "partial": "Checked command paths and envelope fields. A permitted bare error string left "
                       "structured error coverage incomplete.",
            "failed": "A generated command returned an invalid envelope or an inconsistent error code.",
        }[scope]
        observations["CKSPEC-OUT-003"] = finding(scope, reason, url=lifecycle["url"])
    if lifecycle and lifecycle.get("streams") == "verified":
        observations["CKSPEC-OUT-001"] = finding(
            "verified", "Checked stdout, stderr and fresh audit records on every generated command path "
            "with text and JSON selected, including rejected IDs and exit 42. "
            + {"go": "Separated ping progress and validation diagnostics. Compared Markdown and native shell scripts.",
               "py": "Checked the quality gate, local release verdict and updater dry run.",
               "rust": "Separated the first-run notice from each text result and matched its audit event."}[lang],
            url=lifecycle["url"])
    elif lifecycle and lifecycle.get("streams") == "failed":
        observations["CKSPEC-OUT-001"] = finding(
            "failed", "Observed mixed output on a generated command. See the stream mismatch in the job.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("shadow") == "verified":
        observations["CKSPEC-OUT-004"] = finding(
            "verified", "Matched text and JSON delivery to audit records on every generated command path. "
            "Checked closed pipes, blocked audit startup and parser exits (FB-021). "
            + {"go": "Checked configuration reports, Markdown and four shell completion scripts.",
               "py": "Checked the quality gate, local release verdict and updater dry run.",
               "rust": "Matched the first-run notice and dispatched version output."}[lang],
            url=lifecycle["url"])
    elif lifecycle and lifecycle.get("shadow") == "failed":
        observations["CKSPEC-OUT-004"] = finding(
            "failed", "Generated command output or failure handling violated the audit contract.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("business") == "verified" and all(
            lifecycle.get(key) == "verified" for key in ("machine", "streams", "shadow")):
        checks = {"go": "Go ping with a recording reporter and customer operations",
                  "py": "Python greeting and customer operations",
                  "rust": "Rust ping, formatting and ID validation"}
        observations["CKSPEC-OUT-005"] = finding(
            "verified", checks[lang] + " returned data without writing to either process stream. "
            "Observed both injected writes and matched native diagnostics. Verified CLI routing, mode "
            "and audit separately for the generated commands.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("business") == "failed":
        observations["CKSPEC-OUT-005"] = finding(
            "failed", "A business driver produced output without CLI dispatch or rendering.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("identity") == "verified":
        observations["CKSPEC-OUT-006"] = finding(
            "verified", "Generated text and JSON agreed with version, commit, date and tracked changes "
            "across clean, untracked, modified and restored trees and missing Git metadata.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("identity") == "failed":
        observations["CKSPEC-OUT-006"] = finding(
            "failed", "Generated version output disagreed with the observed build inputs.", url=lifecycle["url"])
    if lifecycle and lifecycle["status"] == "success" and lifecycle.get("layers_confirmed") is True:
        feature = "hello" if lang == "py" else "ping"
        observations["CKSPEC-ARCH-001"] = finding(
            "verified", f"Mapped the pinned application packages and traced {feature} through entry, "
            "command, business logic and shared rendering. Catalog used the same renderer. "
            "The trace caught a business bypass with unchanged dependencies.", url=lifecycle["url"])
    if lifecycle and lifecycle.get("directed") == "verified" and lang in {"go", "py", "rust"}:
        observations["CKSPEC-ARCH-002"] = finding(
            "verified", "Checked all six reverse directions across the four layers. The static graph "
            "was clean and each injected dependency was detected.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("directed") == "partial" and lang == "rust":
        observations["CKSPEC-ARCH-002"] = finding(
            "partial", "Checked all three reverse directions between crates. Cargo cannot separate "
            "entry and command code inside the CLI crate.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("directed") == "failed":
        observations["CKSPEC-ARCH-002"] = finding(
            "failed", "Found a reverse dependency in the pinned source. See the job for the path.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("isolation") == "verified" and lang == "py":
        observations["CKSPEC-ARCH-003"] = finding(
            "verified", "Only command modules import argparse in the static graph. The check detected "
            "injected imports in entry, business, framework and public code.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("isolation") == "verified" and lang == "go":
        observations["CKSPEC-ARCH-003"] = finding(
            "verified", "Only cmd and its output adapter import Cobra and pflag in the static graph. "
            "Presentation shares a standard-library renderer with the adapter. Both APIs passed the "
            "consumer test and the probe detected forbidden imports and paths through the adapter.",
            url=lifecycle["url"])
    elif lifecycle and lifecycle.get("isolation") == "verified" and lang == "rust":
        observations["CKSPEC-ARCH-003"] = finding(
            "verified", "Cargo found clap only in the commands library and its catalog adapter. "
            "The binary compiled and then rejected a direct clap import. The graph detected "
            "injected dependencies on both clap and the adapter.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("isolation") == "partial" and lang in {"go", "rust"}:
        reason = {
            "go": "Cobra and pflag appear in cmd and .ckeletin/pkg/output. The output component mixes "
                  "CLI wiring and rendering. No path from business or the configured infrastructure component.",
            "rust": "Cargo found clap in the CLI and catalog adapter. Domain and infrastructure have "
                    "no local path to clap. The CLI crate combines entry and command code.",
        }
        observations["CKSPEC-ARCH-003"] = finding("partial", reason[lang], url=lifecycle["url"])
    elif lifecycle and lifecycle.get("isolation") == "failed":
        observations["CKSPEC-ARCH-003"] = finding(
            "failed", "Found a forbidden CLI framework dependency. See the job for the path.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("features") == "partial":
        scope = {
            "go": "Checked dev-tagged Go imports and challenged the linter with a peer and Viper.",
            "py": "Checked static feature imports and challenged relative and third-party imports. "
                  "Dynamic imports remain outside the graph.",
            "rust": "Checked production crate dependencies and detected two renamed target-specific edges. "
                    "A module import within domain compiled without a Cargo edge. Serde usage needs review.",
        }
        observations["CKSPEC-ARCH-004"] = finding(
            "partial", scope[lang] + " Whether shared logic was extracted still needs design review.",
            url=lifecycle["url"])
    elif lifecycle and lifecycle.get("features") == "failed":
        observations["CKSPEC-ARCH-004"] = finding(
            "failed", "Observed a forbidden dependency from business logic in the original source.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("infrastructure") == "verified":
        observations["CKSPEC-ARCH-005"] = finding(
            "verified", "No static local dependency path from infrastructure to business or command "
            "layers. Both injected dependencies were detected.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("infrastructure") == "failed":
        observations["CKSPEC-ARCH-005"] = finding(
            "failed", "Found a forbidden dependency in the pinned source. See the job for the path.",
            url=lifecycle["url"])
    if lifecycle and lifecycle["status"] == "success" and lifecycle.get("entry_confirmed") is True:
        if lifecycle.get("enforcement_confirmed") is True and lifecycle.get("released_cases_confirmed") is True:
            guard = {"go": "Go's entry test", "py": "Python's static quality gate",
                     "rust": "Rust's entry test, including a relocated Cargo binary,"}[lang]
            observations["CKSPEC-ENF-001"] = finding(
                "partial", guard + " caught an exit change from 42 to 43 and accepted the same edit "
                "in a comment. The restored command returned 42. Review which other decisions can be "
                "automated and whether their guards run in ordinary development.", url=lifecycle["url"])
        observations["CKSPEC-ARCH-006"] = finding(
            "partial", "Adding two commands left the generated entry unchanged. Both returned 0 and 42. "
            "Native checks caught arithmetic, configuration and status edits. The behavior behind "
            "the calls and the case for excluding startup from coverage still need review.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("locations") == "verified":
        scope = {
            "go": "The native check and dev graph caught direct and two-hop private imports. "
                  "The clean helper passed before and after. Ran the public printer without the CLI.",
            "py": "Checked static public imports. Called the example with and without the CLI. "
                  "Other runtime paths were not exercised.",
            "rust": "Checked Cargo member paths. No public crate on this pin. The workspace check caught "
                    "a renamed private dependency through an allowed helper. The clean helper passed before "
                    "and after. Temporary public peers ran without the CLI after the manifest check caught "
                    "a Windows-only private dependency and the fixture removed it.",
        }
        observations["CKSPEC-ARCH-007"] = finding(
            "verified", "Checked the pinned scaffold and detected misplaced source files. " + scope[lang],
            url=lifecycle["url"])
    elif lifecycle and lifecycle.get("locations") == "failed":
        observations["CKSPEC-ARCH-007"] = finding(
            "failed", "Found misplaced source or a public dependency on private code in the pin.",
            url=lifecycle["url"])
    if (lifecycle and lifecycle.get("release_gate") == "verified"
            and lifecycle.get("ownership") == "verified" and lifecycle.get("cases_confirmed") is True):
        observations["CKSPEC-ENF-009"] = finding(
            "verified", "Checked publication dependencies and ran the reference gate. It rejected a changed or "
            "unavailable spec, a stale report and a synchronized unmet declaration. A named consumer "
            "skipped normally and failed in strict mode. Missing identity failed. The restored reference passed. "
            "No release was published.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("release_gate") == "failed":
        observations["CKSPEC-ENF-009"] = finding(
            "failed", "Publication wiring or a reference gate contradicted the release controls. "
            "See the job for the affected check.", url=lifecycle["url"])
    if lifecycle and lifecycle.get("feedback") == "verified" and lifecycle.get("cases_confirmed") is True:
        if lifecycle.get("ladder_confirmed") is True:
            observations["CKSPEC-ENF-002"] = finding(
                "partial", "The ladder matched the schema and all eight levels survived report generation. "
                "Review whether each label is accurate and each safeguard is the strongest feasible choice.", url=lifecycle["url"])
        observations["CKSPEC-ENF-007"] = finding(
            "verified", "The report flagged missing checks, weaker enforcement and missing violation tests. "
            "Structural and compile-time controls stayed quiet and restoring the mapping cleared the signals.",
            url=lifecycle["url"])
    elif lifecycle and lifecycle.get("feedback") == "failed":
        observations["CKSPEC-ENF-007"] = finding(
            "failed", "Automatic feedback did not match a controlled mapping change. "
            "See the job for the affected signal.", url=lifecycle["url"])
    if lifecycle and lifecycle.get("ownership") == "verified" and lifecycle.get("cases_confirmed") is True:
        observations["CKSPEC-AGENT-007"] = finding(
            "verified", "Checked the scaffold inventory, project identity and preserved edits. "
            "Reference gates stayed inert and project checks rejected misplaced code before and after an update.",
            url=lifecycle["url"])
    elif lifecycle and lifecycle.get("ownership") == "failed":
        observations["CKSPEC-AGENT-007"] = finding(
            "failed", "The generated project violated artifact ownership or gate applicability. "
            "See the job for the affected file or check.", url=lifecycle["url"])
    if lifecycle and lifecycle.get("nested") == "partial" and lifecycle.get("cases_confirmed") is True:
        tools = {"go": "Package checks and formatting", "rust": "Cargo, the scaffold guard and package placement",
                 "py": "The Python check command and named package inspection"}
        observations["CKSPEC-ENF-011"] = finding(
            "partial", f"{tools[lang]} ignored a repository, linked worktree and independent project. "
            "An owned violation still failed. Other tools and layouts remain unverified.",
            url=lifecycle["url"])
    elif lifecycle and lifecycle.get("nested") == "failed":
        observations["CKSPEC-ENF-011"] = finding(
            "failed", "A check reported or changed foreign code, or accepted an owned violation.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("update_notice") == "verified" and lifecycle.get("cases_confirmed") is True:
        observations["CKSPEC-UPD-001"] = finding(
            "verified", "Ordinary quality checks reported newer framework versions and the apply command. "
            "Equal, older and prerelease comparisons followed the notice rules. CI and opt-out made no "
            "upstream request. Offline and missing remotes left the checks green.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("update_notice") == "failed":
        observations["CKSPEC-UPD-001"] = finding(
            "failed", "Observed an incorrect framework notice or a request while notices were disabled.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("updater") == "verified" and lifecycle.get("cases_confirmed") is True:
        observations["CKSPEC-UPD-002"] = finding(
            "verified", "The updater protected local differences and application files, reported the "
            "framework versions and followed an explicit tag and a non-main default branch. Dry runs "
            "and compatibility checks preserved the project. A consumer gate rejected the candidate "
            "and passed after the working policy changed.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("updater") == "failed":
        observations["CKSPEC-UPD-002"] = finding(
            "failed", "Observed a framework update, preservation or reporting violation.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("update_status") == "verified" and lifecycle.get("cases_confirmed") is True:
        observations["CKSPEC-UPD-003"] = finding(
            "verified", "Comparisons followed the upstream default branch. Equal versions with changed "
            "contents did not announce a newer version. Resolved revisions, stops, discard and retention "
            "matched the observed results, including replay and an explicit target off the default tip.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("update_status") == "failed":
        observations["CKSPEC-UPD-003"] = finding(
            "failed", "The machine-readable update status contradicted the observed state.",
            url=lifecycle["url"])
    if lifecycle and lifecycle.get("defaults") == "verified":
        observations["CKSPEC-UPD-004"] = finding(
            "verified", "The project JSON default survived a framework update. File, environment and "
            "flag overrides worked before and after. Removing the default restored text output. "
            "Configuration rejected an unknown option.", url=lifecycle["url"])
    elif lifecycle and lifecycle.get("defaults") == "failed":
        observations["CKSPEC-UPD-004"] = finding(
            "failed", "Observed a project defaults ownership, precedence, fallback or unknown option violation.",
            url=lifecycle["url"])
    if lifecycle and lifecycle["status"] == "success" and lifecycle.get("cases_confirmed") is True:
        observations["CKSPEC-UPD-005"] = finding(
            "verified", "test_consumer exercised dirty files, replay, rejection and recovery.",
            url=lifecycle["url"])
        if proof := lifecycle.get("qualification"):
            upgrade = "prepared patch" if lang == "go" else "upgrade"
            observations["CKSPEC-TEST-005"] = finding(
                "verified", f"PR #{proof['pr']} tested {proof['head'][:12]} before merge, including "
                f"the {proof['release']} {upgrade}. Required check passed in rule suite {proof['suite']}. "
                "The merged tree matches and the pinned lifecycle passed again.",
                url=proof["url"], lifecycle_url=lifecycle["url"])
        else:
            observations["CKSPEC-TEST-005"] = finding(
                "partial", "Consumer lifecycle passed. Pre-merge enforcement requires separate evidence.",
                url=lifecycle["url"])
        catalog_result = "The demo listed nested commands."
        if lifecycle.get("machine") == "verified" and lifecycle.get("catalog") == "partial":
            catalog_result += (" A caller used the catalog to bind a required invoice ID without help. "
                               "The parser rejected its omission and the command rejected a nonnumeric ID. "
                               "The demo listed a newly added invoice inspect command exactly once after a successful call. "
                               "Both customer validate and invoice validate listed --label once as an optional "
                               "value flag, matching direct calls.")
        if lifecycle.get("machine") == "verified" and lifecycle.get("catalog") == "verified":
            parser = {"go": "Cobra", "rust": "clap", "py": "argparse"}[lang]
            observations["CKSPEC-AGENT-006"] = finding(
                "verified", f"Compared the reference JSON catalog to the built {parser} parser in both directions. "
                "Checked parser exits, a root-only option and restoration, plus generated nested "
                "commands, required input and sibling flags. Optional constraint fields remain absent.",
                url=lifecycle["url"])
        else:
            observations["CKSPEC-AGENT-006"] = finding(
                "partial", catalog_result + " Check flag combinations and the completeness and derivation of the remaining commands.",
                url=lifecycle["url"])
    elif lifecycle and lifecycle.get("catalog") == "failed":
        observations["CKSPEC-AGENT-006"] = finding(
            "failed", "The catalog failed a reference parser, command path, local flag, exclusive group or positional count check. See the job for the specific violation.", url=lifecycle["url"])
    if lifecycle and lifecycle["status"] == "success" and lifecycle.get("injection_confirmed") is True:
        scope = {"go": "imports in _test.go files", "rust": "package names in Cargo.lock",
                 "py": "imports under tests/"}[lang]
        observations["CKSPEC-TEST-003"] = finding(
            "partial", "The JSON writer probe caught discarded output and recovered after restoration. "
            f"The local policy detected a planted dependency among {scope}. "
            "Other boundaries and the reasons for any exceptions need review.",
            url=lifecycle["url"])
    elif lifecycle and lifecycle.get("mock_policy_finding") is True:
        observations["CKSPEC-TEST-003"] = finding(
            "unverified", "The writer probe passed. The pinned source triggered the local policy on mocks. "
            "Whether that use is justified under the family SHOULD needs review.",
            url=lifecycle["url"])
    if lifecycle and lifecycle["status"] == "success" and lifecycle.get("boundary_confirmed") is True:
        boundary = "Rejected 849/1000 and accepted 850/1000 statements. "
        if lifecycle.get("coverage_confirmed") is True:
            scope = {
                "go": "task check counted the framework, demo, TUI and check packages without path exclusions.",
                "rust": "just check counted executable statements across two crates. Packing missed statements "
                        "onto one line per crate defeated a line-only test. The scope is documented in the README.",
                "py": "The generated app check passed with all app and framework modules and no excluded lines, "
                      "then rejected an untested module.",
            }
            observations["CKSPEC-TEST-002"] = finding("verified", boundary + scope[lang], url=lifecycle["url"])
        elif lang in {"py", "go"}:
            observations["CKSPEC-TEST-002"] = finding(
                "partial", boundary + "Pipeline inclusion and coverage exclusions need separate evidence.",
                url=lifecycle["url"])
    rows = {}
    for req in spec["requirements"]:
        rid = req["id"]
        result = observations.get(rid, finding("unverified", "No result for this requirement at this revision."))
        rows[rid] = {"title": req.get("title", rid), "level": req["level"], **result}

    def tally(items):
        counts = Counter(item["status"] for item in items)
        return {key: counts[key] for key in ("verified", "partial", "reviewed", "unverified", "failed")}

    counts = tally(rows.values())
    levels = {level: tally(row for row in rows.values() if row["level"] == level)
              for level in sorted({row["level"] for row in rows.values()})}
    status = "failure" if counts["failed"] else "unverified" if counts["partial"] or counts["unverified"] else "complete"
    label = " · ".join(f"{n} {state}" for state, n in counts.items() if n or state == "verified")
    return {"status": status, "label": label, "counts": counts, "by_level": levels,
            "requirements": rows, "spec_sha256": spec["content_sha256"]}
