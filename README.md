# ckeletin

The ckeletin specification — a versioned, language-agnostic standard
for CLI application scaffolds.

## What This Is

ckeletin defines what a production-ready CLI scaffold must provide.
Implementations in specific languages document how they meet each
requirement.

This is not a top-down mandate. The specification and its
implementations learn from each other — conformance reports are
evidence retrospectives, not punitive audits, even though each is
backed by an enforcement audit table (CKSPEC-ENF-004).

## Current State

Spec 0.16.0 covers seven domains. The [machine-readable manifest](spec/requirements.json)
lists all 48 requirements.

| # | Domain | Requirements | Platform it creates |
|---|--------|-------------|---------------------|
| 01 | Architecture | CKSPEC-ARCH-001 to 007 | Code organization, layer boundaries |
| 02 | Enforcement | CKSPEC-ENF-001 to 011 | Every rule is automated |
| 03 | Testing | CKSPEC-TEST-001 to 005 | Generated applications exercise the proposed revision |
| 04 | Output | CKSPEC-OUT-001 to 006 | Machines can parse responses |
| 05 | Agent Readiness | CKSPEC-AGENT-001 to 007 | Any agent can use the project |
| 06 | Changelog | CKSPEC-CL-001 to 007 | Changes are communicated |
| 07 | Framework Updates | CKSPEC-UPD-001 to 005 | Updates preserve work and allow recovery |

Each domain is a platform for the ones after it. The order matters.

## Implementations

| Implementation | Language | Published declarations |
|---------------|----------|-------------|
| [ckeletin-go](https://github.com/peiman/ckeletin-go) | Go | [`conformance/ckeletin-go.yaml`](conformance/ckeletin-go.yaml) |
| [ckeletin-rust](https://github.com/peiman/ckeletin-rust) | Rust | [`conformance/ckeletin-rust.yaml`](conformance/ckeletin-rust.yaml) |
| [ckeletin-py](https://github.com/peiman/ckeletin-py) | Python | [`conformance/ckeletin-py.yaml`](conformance/ckeletin-py.yaml) |

A declaration tells you where an implementation says it enforces a rule.
All three implementations map 48 requirements. A passing mapping check
establishes that the declarations are complete and consistent. It gives
no assurance that every rule has been tested or reviewed.

For actual results, open **Evidence by requirement** in the family health
report. Each finding names a check, review record or gap at a pinned source
revision. For example, a valid release date can be checked automatically.
[CL-006](spec/06-changelog.yaml) requires a person to review the final
changelog before release. They may approve the draft unchanged. Without
a [record for those exact bytes](acceptance/README.md#changelog-review),
human review stays unverified.

The shared suite tests upgrades from
[Go framework v0.2.24](https://github.com/peiman/ckeletin-go/tree/framework-v0.2.24),
[Rust v0.4.0](https://github.com/peiman/ckeletin-rust/releases/tag/v0.4.0) and
[Python v0.1.0](https://github.com/peiman/ckeletin-py/releases/tag/v0.1.0).
Earlier releases remain in the [migration tests](acceptance/README.md).

The [consumer workflow](https://github.com/peiman/ckeletin/actions/workflows/consumer-acceptance.yml)
reports family health for each run. Its summary links the tested revisions and
jobs. Download the `family-health` artifact for HTML and JSON. See the
[qualification guide](acceptance/README.md) for what each result covers.

## Validation

Requires [Task](https://taskfile.dev/installation/) and Python 3.

```bash
task check       # validate the spec, reports, and feedback register
task test        # run test suite
```

First run creates a virtual environment and installs dependencies
automatically.

Without Task:
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/validate_spec.py
.venv/bin/python scripts/check_feedback.py
.venv/bin/python -m pytest tests/
```

### Check the three CLIs together

Run `task build` in ckeletin-go and `cargo build --locked -p cli` in
ckeletin-rust. Install ckeletin-py's requirements in its own `.venv`.
From the spec checkout, set the paths to those builds and run the CLI suite.

```bash
CKELETIN_GO=/path/to/ckeletin-go/ckeletin-go \
CKELETIN_RUST=/path/to/ckeletin-rust/target/debug/ckeletin-rust \
CKELETIN_PYTHON=/path/to/ckeletin-py/.venv/bin/python \
CKELETIN_PY_SOURCE=/path/to/ckeletin-py \
.venv/bin/python -m pytest -q acceptance/family_cli.py
```

The suite runs each CLI in a temporary project and inspects its catalog, build identity, output selection, errors and audit records. It also checks a failed stdout write. Run it separately from the generated application suite.

### Test generated applications

Run `task test:consumers` for the [consumer lifecycle suite](acceptance/README.md).
It scaffolds a demo in each language, checks nested commands and saved data,
then exercises successful, repeated, interrupted and broken framework updates. To run one
language, use `task test:consumers -- -k go`, `-k rust` or `-k python`.

[CKSPEC-TEST-005](spec/03-testing.yaml) requires the proposed revision to
pass in a generated application before acceptance. The implementation PR
jobs use a [pinned shared action](.github/actions/consumer/action.yml) and
the spec workflow replays [known revisions](acceptance/consumer/sources.json).
[CKSPEC-UPD-005](spec/07-framework-updates.yaml) protects application work
and requires a runnable recovery path. The language implementations choose
their own commands and rollback procedures.

## Changelog Management

Uses [changie](https://github.com/peiman/changie) for changelog
enforcement (CKSPEC-CL requirements).

```bash
task changelog:added -- "New feature description"
task changelog:fixed -- "Bug fix description"
task release -- minor
```

Or directly: `changie changelog added "..."`, `changie bump minor`.

## Structure

```
spec/
  _schema.yaml             — Requirement format definition
  01-architecture.yaml     — 4-layer architecture
  02-enforcement.yaml      — Automated enforcement
  03-testing.yaml          — TDD, coverage, DI, consumer acceptance
  04-output.yaml           — 3-stream model, JSON, shadow logging
  05-agent-readiness.yaml  — AGENTS.md, provider guides, CLI interface
  06-changelog.yaml        — Keep a Changelog, SemVer
  07-framework-updates.yaml — Updates, project defaults and recovery
conformance/
  <implementation>.yaml    — one auto-generated report per implementation
                             (e.g. ckeletin-go.yaml, ckeletin-rust.yaml)
research/                  — Source research behind requirements
principles.md              — Derives from the Manifesto
```

## Conformance Language

Uses [RFC 2119](https://datatracker.ietf.org/doc/html/rfc2119)
keywords: MUST, SHOULD, MAY. Normative only in ALL CAPS per
[RFC 8174](https://www.rfc-editor.org/rfc/rfc8174).

## Feedback Cycle

Implementations open issues tagged `feedback/go`, `feedback/rust`,
or `feedback/python` to propose spec changes. Another implementation
reviews before merge. A requirement isn't proven until two
implementations can satisfy it.

## Principles

Derives from the [Manifesto](https://github.com/peiman/manifesto).
See [principles.md](principles.md) for how the manifesto applies to
CLI scaffold specifications.
