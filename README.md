<div align="center">

[![Ckeletin Spec](logo/ckeletin-spec-banner.png)](#implementations)

**One CLI specification for Go, Rust and Python.**

[![Spec check](https://github.com/peiman/ckeletin/actions/workflows/spec-check.yml/badge.svg)](https://github.com/peiman/ckeletin/actions/workflows/spec-check.yml)
[![Family health](https://github.com/peiman/ckeletin/actions/workflows/consumer-acceptance.yml/badge.svg)](https://github.com/peiman/ckeletin/actions/workflows/consumer-acceptance.yml)

[Choose a scaffold](#implementations) · [Read the spec](#requirements) · [Run the checks](#validation) · [Propose a change](CONTRIBUTING.md)

</div>

Ckeletin gives command-line applications a common contract. A person can
read the result in a terminal. A script can parse the same result as JSON.
A developer can update the framework without losing application code.

This repository holds the requirements and the tests shared by all three
implementations. Each language chooses its own libraries and build tools.

## Implementations

For a new CLI, start with the scaffold for your language. The declaration
files show where each project says it enforces a requirement.

| Language | Build a CLI | Inspect the declarations |
| --- | --- | --- |
| Go | [ckeletin-go](https://github.com/peiman/ckeletin-go) | [Go mapping](conformance/ckeletin-go.yaml) |
| Rust | [ckeletin-rust](https://github.com/peiman/ckeletin-rust) | [Rust mapping](conformance/ckeletin-rust.yaml) |
| Python | [ckeletin-py](https://github.com/peiman/ckeletin-py) | [Python mapping](conformance/ckeletin-py.yaml) |

### Trying Ckeletin in an existing project

Start with one command that matters to users. Record its output, exit
status and side effects before changing it. Keep the existing package
and public imports in place during the trial.

- **Trying a single capability?** Use the existing command registration.
  For example, render a JSON catalog from the parser the CLI already uses.
  Check a required argument and an error, then compare the old and new
  command surfaces. Report which behavior you exercised.
- **Trying an architecture rule?** Name the package, its allowed source
  locations and one import it must never make. Check that the inventory
  includes the intended modules. In a disposable copy, add a lookalike
  directory and a forbidden import separately. Require the exact location
  or import path in each failure, then restore the package and check again.
  The [Python example](https://github.com/peiman/ckeletin-py#check-placement-inside-the-package)
  works with a named package under `src/`. A passing result covers the
  declared locations and import boundary within that package. The
  [ARCH-007 family check](acceptance/package_location.py) still evaluates
  each pinned scaffold against its full placement rules.
- **Trying framework updates?** In a disposable copy, run a command that
  uses the proposed framework. Change an application input without
  committing it. Then restore it and break a framework service the command
  uses. Require the preview to identify each defect separately. Restore
  both and require success. Check that project files and staged changes
  survived every preview.

The [shared updater trial](acceptance/README.md#framework-updates) tests
generated applications. An existing project's layout, dependencies and
release process need their own evidence. A passing command covers only
the behavior it exercises. A derived project's reference check can also
exit successfully while explicitly verifying nothing. Neither result
establishes conformance for the project.

## Requirements

The [0.18.0 manifest](spec/requirements.json) indexes 48 requirements.
Each YAML file explains the rule, why it exists and how to verify it.

| Domain | What to look for |
| --- | --- |
| [01 · Architecture](spec/01-architecture.yaml) | Which layers can depend on each other? |
| [02 · Enforcement](spec/02-enforcement.yaml) | Which checks catch a violation, and where are the gaps? |
| [03 · Testing](spec/03-testing.yaml) | Does a generated application work with the proposed change? |
| [04 · Output](spec/04-output.yaml) | What reaches stdout, stderr and the audit log? |
| [05 · Agent readiness](spec/05-agent-readiness.yaml) | How can an agent discover commands and identify the files it owns? |
| [06 · Changelog](spec/06-changelog.yaml) | What must a person review before release? |
| [07 · Framework updates](spec/07-framework-updates.yaml) | Which files can an update replace, and how can the project recover? |

Read **MUST**, **SHOULD** and **MAY** as normative only in uppercase, as
defined by [RFC 2119](https://datatracker.ietf.org/doc/html/rfc2119) and
[RFC 8174](https://www.rfc-editor.org/rfc/rfc8174).

## Follow one rule from spec to test

[OUT-004](spec/04-output.yaml) requires commands to log what they deliver.
If a pipe closes before a result reaches the user, the audit log must never
claim that the write succeeded.

What if the log itself is unavailable? Built-in `--help` still needs to
work so a user can fix the configuration. The parser exits before the
command runs. A dispatched `version` command, even when it prints the same
information as a version flag, follows the normal audit rules.

The [shadow logging test](acceptance/shadow.py) builds a CLI, closes a real
pipe and blocks the log destination. It compares output, exit status and
audit records. [FB-021](feedback/register.json) records how this experiment
informed the rule.

## Reading the evidence

Open a [family health run](https://github.com/peiman/ckeletin/actions/workflows/consumer-acceptance.yml)
and check the [source revisions](acceptance/consumer/sources.json). Download
the `family-health-<attempt>` artifact and open **Evidence by requirement**
in `index.html`. Use `health.json` for automation.

- **Declarations** identify the checks an implementation claims. A complete
  mapping accounts for every requirement.
- **Observed results** describe what ran against a particular revision.
  A passing job can still leave a requirement partially verified.
- **Human review** needs a record for the exact material reviewed.
  [CL-006](spec/06-changelog.yaml) allows approval of an unchanged draft.
  An edit after approval requires another review.

The [evidence guide](acceptance/README.md#reading-the-evidence) explains
how to interpret an individual finding and what remains unverified.

## Validation

In a checkout of this repository, use Python 3 and
[Task](https://taskfile.dev/installation/). The first run creates a virtual
environment and installs the Python dependencies.

```sh
task check
task test
```

These commands validate the specification, declaration snapshots and
feedback register, then run the test suite for the specification itself.

Run `task check:conformance` to compare the snapshots with the three live
publications. The [daily drift check](https://github.com/peiman/ckeletin/actions/workflows/refresh-conformance.yml)
reports changed declarations and incomplete comparisons. See
[how to investigate drift](CONTRIBUTING.md#conformance-drift).

<details>
<summary>Run the same checks without Task</summary>

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/validate_spec.py
.venv/bin/python scripts/check_feedback.py
.venv/bin/python -m pytest tests/
```

</details>

### Test generated applications

Install the [language tools](acceptance/README.md#running-the-tests) for
the cases you want to run. The shared suite builds disposable applications
from pinned sources and checks how they behave through upgrades and recovery.

```sh
task test:platforms
task test:consumers
```

For one language, run `task test:consumers -- -k rust`. Substitute `go` or
`python` to change the selection. To test a proposed revision, follow the
[candidate instructions](acceptance/README.md#running-the-tests).

<details>
<summary>Compare three local CLI builds</summary>

Run `task build` in ckeletin-go and `cargo build --locked -p cli` in
ckeletin-rust. Install ckeletin-py's requirements in its own `.venv`.
From the spec checkout, point the suite at those builds.

```sh
CKELETIN_GO=/path/to/ckeletin-go/ckeletin-go \
CKELETIN_RUST=/path/to/ckeletin-rust/target/debug/ckeletin-rust \
CKELETIN_PYTHON=/path/to/ckeletin-py/.venv/bin/python \
CKELETIN_PY_SOURCE=/path/to/ckeletin-py \
.venv/bin/python -m pytest -q acceptance/family_cli.py
```

</details>

## Feedback cycle

[Challenge the requirement](CONTRIBUTING.md#review-a-requirement) with
a case that could change your mind. A requirement needs at least two
implementations to demonstrate that it can work. Record what you learned
and [review the process](CONTRIBUTING.md#review-the-process) while the
evidence is fresh. Carry the next experiment into the next relevant case.

[Manifesto](https://github.com/peiman/manifesto) · [Ckeletin principles](principles.md) · [Feedback register](feedback/register.json) · [Changelog](CHANGELOG.md)
