# Changelog

All notable changes to the ckeletin specification.

Format: [Keep a Changelog](https://keepachangelog.com/)
Versioning: [Semantic Versioning](https://semver.org/)

## [Unreleased]

### Changed

- Family health can now show partial evidence for a documented test command, a replayed regression, an atomic change and the enforcement vocabulary. [Sample limits](research/development-samples.md) explain what still needs review. The human changelog decision remains separate.

- The ARCH-004 controls now run the Go layering task and Python check command on clean, forbidden and restored imports. A disconnected check stops the trial even when its helper detects the import. [FB-023](feedback/register.json) records the limits of this evidence for ENF-006.

- The family checks exercise every declared enforcement level and catch a launcher that reports success after a failed command. [FB-046](research/enforcement-choice.md) proposes how to compare safeguards. ENF-002 still requires review under 0.20.0.

- Consumer qualification can now record a passing replacement check after an earlier run ended. Overlapping final checks and stale passes still stop capture.

- The Go upgrade trial now requires the candidate updater to reject a planted build error before replacement and identify the requested revision. It tests recovery separately by interrupting an update. [FB-041](feedback/register.json) records the remaining question about preview scope.

- Spec 0.20.0 keeps [CL-001](spec/06-changelog.yaml) mandatory. A readable, nonempty root changelog now earns partial credit until a reviewer establishes which history governs corrections. A conflicting decision fails. [Authority and wording](acceptance/README.md#changelog-review) have separate evidence. See [FB-040](feedback/register.json).

- Spec 0.19.0 lets a command with exactly one required positional and no other positional describe the total number of values it accepts. [AGENT-006](spec/05-agent-readiness.yaml) keeps `value_count` optional. Omission leaves the count unknown. The [shared check](acceptance/inventory.py) rejects malformed ranges. The [parser trial](acceptance/catalog_bounds.py) shows why limits per occurrence can mislead callers. Strict readers may reject the new field. See [FB-038](feedback/register.json).

- Spec 0.18.0 allows a command to describe one mutually exclusive flag pair in [AGENT-006](spec/05-agent-readiness.yaml). Omit the group when either member is absent. Existing catalogs remain valid. Strict readers may reject new fields. The [shared check](acceptance/README.md) rejects malformed groups and the [behavior trial](acceptance/catalog_groups.py) covers hidden alternatives. See [FB-039](feedback/register.json).

- The [AGENT-006 trial](acceptance/README.md#reading-the-evidence) now constructs an invoice validation call from the generated catalog in all three languages. Missing and invalid IDs exercise separate failure paths. Positional metadata remains optional in the published spec.

- Family reports now distinguish [one demonstrated CLI task](acceptance/README.md#reading-the-evidence) from a full AGENT-005 review. The customer demo checks error recovery, the saved record and a fresh listing.

- Family reports now explain the manual review for AGENT-004. An [optional rehearsal](acceptance/README.md#reading-the-evidence) shows how a passing test subset can hide a regression in each implementation.

- The [daily conformance check](CONTRIBUTING.md#conformance-drift) now reports drift without pushing a branch or opening a PR. It and `task check:conformance` fail on changed or missing snapshots and invalid or unreachable publications. Plain `--check` retains its listing behavior.

- [AGENT-002](acceptance/provider_guides.py) now checks whether a reference hides a direct provider instruction. The family report requires a successful native trial for partial evidence. [FB-035](feedback/register.json) records the open question about neutral mentions.

- [UPD-003](acceptance/update_status.py) now checks which revision the comparison read and which commit an update selected. It covers changed files at the same version, exact replay and a moving default branch.

- [ENF-009](acceptance/release_gate.py) now distinguishes an ordinary consumer skip from a required reference check. It tests a missing subject, a synchronized unmet declaration and recovery.

- [UPD-002](acceptance/updater.py) now exercises an application gate against a buildable candidate. The same candidate must pass after changing only the working policy.

- [TEST-003](acceptance/injection.py) now repeats the writer probe after restoration. Family health distinguishes a finding under a local mock policy from a judgment about the family recommendation.

- [ENF-011](acceptance/nested_checkouts.py) now checks whether Rust package placement ignores independent workspaces and whether Python can inspect a selected package from a parent directory. [ARCH-007](acceptance/package_location.py) keeps a separate copy of the forbidden Rust dependency present during the test.

- [UPD-002](acceptance/updater.py) now checks whether a compatibility preview sees an uncommitted application edit. The existing broken candidate check still runs separately.

- [AGENT-003](acceptance/provider_guides.py) now exercises the native checks and reads Markdown reference links. A correct pointer no longer hides a broken one in the same file.

- [AGENT-003](scripts/evidence.py) checks direct provider links to the project guide. A working pointer gives partial evidence pending review of the content.

- [ENF-006 and ENF-008](acceptance/proof.py) exercise native report generators with missing proof and dangling violation tests. Family health distinguishes these controls from review of each test's relevance.

- [ENF-010](acceptance/publication.py) compares published reports with fresh native output and tests drift detection. The shared consumer rejects undeclared fields that could hide execution claims.
- [ENF-005](acceptance/completeness.py) checks that each report generator refuses omissions and same-count substitutions before writing output.

- [ENF-009](acceptance/release_gate.py) now checks the publication dependency and exercises reference release gates against spec drift, fetch failure, stale evidence and the wrong subject.

- The [ENF-007 check](acceptance/feedback.py) changes one declaration at a time to verify automatic feedback in Go, Rust and Python conformance reports.

- The [AGENT-007 check](acceptance/ownership.py) compares scaffold exports with their source archives. It checks project edits and distinguishes consumer enforcement from upstream conformance before and after a framework update.

- Spec 0.17.1 corrects the [ENF-011 notes](spec/02-enforcement.yaml). A fixed search depth can include a foreign checkout. The requirement and its partial verification level are unchanged. See [FB-022](feedback/register.json).

- [OUT-004](spec/04-output.yaml) in spec 0.17.0 keeps early parser help, version flags and usage errors independent of audit storage. Dispatched commands still require shadow logging. See [FB-021](feedback/register.json).

- The Rust consumer suite adds commands to either the released binary layout or a separate command library. Both routes run the same application checks.

- [CL-006](spec/06-changelog.yaml) requires human review of the final changelog before release. Anyone can draft it, and the reviewer can approve it unchanged. An edit after review requires fresh review.
- [ENF-010](spec/02-enforcement.yaml) separates published declarations from observed results. Consumers of the 0.16.0 report should read `scope`, `spec_sha256` and `summary.declared`. The old `summary.met` and `summary.passed` fields no longer describe the publication.

### Added

- The [catalog compatibility trial](acceptance/catalog_compat.py) now checks whether a reader preserves experimental invoice counts when forwarding JSON. It isolates strict decoder failures from earlier unknown fields.

- A [follow-up invoice trial](acceptance/catalog_bounds.py) tests whether the catalog can distinguish an upper limit of two IDs from unbounded input. It also compares one or two IDs with exactly two and checks a Rust case where a limit per occurrence would mislead callers about the total.

- An [optional invoice trial](acceptance/catalog_arity.py) compares catalog predictions for zero, one and two IDs with the actual parsers in Go, Rust and Python. It catches handlers that silently ignore an invalid second ID.

- Family health compares generated [shadow logs](acceptance/README.md#shadow-logging) with text and JSON output and tests failures during delivery and audit startup. Passing cases earn partial evidence for OUT-004.
- Family health checks [build identity](acceptance/README.md#build-identity) in generated Go, Rust and Python applications, including tracked edits, restored files and missing Git metadata.
- Family health checks [CLI framework isolation](acceptance/README.md#cli-framework-isolation) on all three implementations. Go must demonstrate a separate standard-library renderer and pass a consumer test using both JSON APIs. Rust must show that its executable compiles and rejects a direct clap import.
- Family health checks [directed dependencies](acceptance/README.md#directed-dependencies) independently of ARCH-005. Verification requires all six reverse directions. Rust revisions with a combined CLI can earn partial evidence for both architecture checks.
- Family health checks [infrastructure independence](acceptance/README.md#infrastructure-independence) in Go, Rust and Python. Each run must detect injected dependencies on both business logic and commands before it can verify ARCH-005.
- [Family health](acceptance/README.md#qualification-and-family-health) shows verification, partial results, human reviews, unknowns and failures by requirement, source revision and obligation level. A passing job alone earns no credit for a skipped case.
- The aggregator checks reported totals, requirement IDs, evidence and named references in one source archive before replacing a snapshot. The shared suite tests the 85% statement coverage boundary in Go and Python. Rust currently measures lines.

## [0.15.0] - 2026-12-14

### Added

- [CKSPEC-TEST-005](spec/03-testing.yaml) requires the exact proposed framework revision to pass acceptance tests in a generated application before merge. The checks include the latest released upgrade path when available.
- [CKSPEC-UPD-005](spec/07-framework-updates.yaml) requires updates to preserve staged, unstaged and untracked work. Repeating an accepted update must leave files and the index unchanged. Applications must remain recoverable after a failed or interrupted update.
- The [shared suite](acceptance/README.md) runs customized Go, Rust and Python applications on Linux, macOS and Windows. It verifies saved data, project defaults, nested commands, exit codes, JSON errors and audit output.
- Upgrade tests protect a committed edit even when it matches unreleased upstream work. They also verify that a fresh Go project's first repeated update preserves permissions.
- The suite covers Go framework 0.2.24, Rust v0.4.0 and Python v0.1.0. It retains direct upgrades from Go 0.2.23 and earlier versions, reproduces the older updater's `local_difference` stops, and rehearses Go and Python releases in disposable projects.
- Public ioguard and Muster checks compare the recorded Rust revision with the vendored framework and exercise both CLIs. A weekly family report lists native checks, upgrade results, conformance at the tested revisions and public releases separately.

### Changed

- Python joins Go and Rust as a reference implementation. The spec checks its conformance report on every refresh and keeps its earlier source as an upgrade case.
- The requirements manifest now includes a digest of the complete requirements, including descriptions and notes.
- Validation checks report identities, evidence for met requirements and unique feedback IDs. A malformed report leaves the last valid snapshot intact.

## [0.14.0] - 2026-11-22

### Changed

- CKSPEC-OUT-003: the command identifier is the full command path without the program name, unique per command within one CLI. A nested command is `check model`. A failure before the command resolves may leave `command` null or use the deepest path that resolved.
- CKSPEC-OUT-002: in machine-readable mode the envelope status and the process exit code agree. Success exits 0. An error exits with the non-zero code the command chose. A CLI should document what its exit codes mean.

## [0.13.1] - 2026-11-07

### Changed

- CKSPEC-ARCH-003: the requirement no longer names Cobra, Click, or clap. Only the Command layer imports the CLI framework. Those libraries are examples in the notes.
- CKSPEC-TEST-003: the requirement no longer names gomock, mockery, or unittest.mock. Tests inject dependencies rather than using a mock generator. Those libraries are examples in the notes.

The obligation of each requirement is unchanged.

## [0.13.0] - 2026-10-17

### Added

- CKSPEC-UPD-004: a derived project can replace the default of a framework option from project-owned configuration outside the framework tree. A framework update leaves that default in effect. An unknown option name fails when configuration is loaded.

### Changed

- CKSPEC-UPD-002: the update command stops when the framework tree has uncommitted changes or a committed local difference, shows that difference, and does not replace or commit it. Discarding a committed difference takes an explicit request, which does not discard uncommitted changes. The dry run shows a local difference and changes nothing. The compatibility check leaves a local difference in place.
- CKSPEC-UPD-003: when the command stops or discards a local difference, the machine-readable result says which happened and whether the replacement was kept.

## [0.12.0] - 2026-10-16

### Added

- CKSPEC-UPD-001: a derived project, during its ordinary quality gate, is told when the upstream framework version is a newer semantic version than its own. The notice does not fail the build, does not run in continuous integration, can be turned off, and does not fail offline or without an upstream remote. The upstream repository is exempt. The comparison is the framework version, not a commit count and not the application version.
- CKSPEC-UPD-002: one command replaces only the framework tree. It accepts an explicit upstream ref, defaults to the upstream default branch, has a dry run and a compatibility check that discards its result, and reports the framework version before and after. A git tag is only a pin.
- CKSPEC-UPD-003: the check and the update result are machine-readable, so an agent can poll and apply an update without scraping prose.

## [0.11.0] - 2026-06-27

### Changed

- CKSPEC-ENF-008: an anchor on a met claim must resolve. The file must exist and the symbol must be present. A generator must fail on a dangling anchor.
- CKSPEC-AGENT-002: the reference check is a provider-name grep with cross-references excluded. The residual gap is why this stays `verification: partial`.
- CKSPEC-OUT-002: completion scripts, man pages, and dev-only commands may skip JSON mode only when the exemption is declared.
- CKSPEC-OUT-003: the error field should be a structured object with `code` and `message`. The total schema still applies.
- CKSPEC-OUT-004: an audit-stream init failure is a returned error, not a panic. The writer stays alive through error rendering, and a shadow event is not recorded before the write. Generated artifacts may log metadata (type, destination, size, hash) instead of full content when the bytes are reproducible from versioned inputs.

## [0.10.0] - 2026-06-26

### Added

- CKSPEC-ENF-011: a tool that walks the tree must stay inside the project's own sources. It must not descend into a nested checkout, and it must not pass or fail because of one.

### Changed

- The boolean `checkable` field is replaced by `verification`: `automated`, `partial`, or `manual`. Manual covers a human judgment or an analytical argument.
- CKSPEC-ENF-002: the enforcement ladder adds `structural` and retires the overloaded `design` level. The ladder and the schema enum are the same list.
- CKSPEC-OUT-002: flag over config is the blessed precedence.
- CKSPEC-ARCH-004: a module boundary the compiler cannot see is not compile-time enforcement. The conformance report must say so.

## [0.9.0] - 2026-06-25

### Added

- CKSPEC-AGENT-007: a scaffold must not present the reference implementation's files as the derived project's own. Ownership is framework-owned, consumer-owned, generated evidence, or upstream-only.

### Changed

- CKSPEC-ENF-009: a conformance gate must name its subject. A no-op must not count as a pass.
- CKSPEC-OUT-003: the JSON envelope is a total schema. Absent values are null, not omitted keys.
- CKSPEC-OUT-002: argument-parser errors emitted before the command is resolved may follow the CLI framework's own convention. The envelope is required from configuration load onward. The same requirement recommends `--output text|json`.
- CKSPEC-ARCH-001: a layer may be empty or absent. The conformance report says which layers are populated.
- The word "audit" in the README means the CKSPEC-ENF-004 table. Conformance reports are evidence retrospectives.
- Spec validation is derived from the schema. `enforcement_level` is enforced, and principle citations are checked.

## [0.8.0] - 2026-06-05

### Added

- CKSPEC-AGENT-006: a machine-readable command catalog, so an agent can discover commands without parsing help text.
- Scheduled conformance refresh. A daily job compares each implementation's published `conformance-report.json` with the committed snapshot, ignoring `report_date`, and opens a pull request when the content has drifted. The spec repository polls. Implementations do not need a cross-repo token.

## [0.7.0] - 2026-06-04

### Added

- CKSPEC-ENF-010: a published machine-readable conformance report. The spec aggregates those reports instead of hand-authoring the snapshots.

## [0.6.0] - 2026-06-04

### Added

- CKSPEC-ENF-008: every met claim must be anchored to an automated check or to an analysis entry that names its evidence.
- CKSPEC-ENF-009: conformance is verified continuously, and a release is gated on that verification.

## [0.5.0] - 2026-06-03

### Added

- CKSPEC-OUT-006: version output must surface version, commit, date, and dirty state. A field that is unavailable degrades to `unknown`.

## [0.4.0] - 2026-04-14

### Added

- `spec/requirements.json`, generated from the spec YAML. `task check` regenerates it in memory and fails if the committed file has drifted.
- `violation_evidence` on a conformance entry, for structural and tooling-enforced claims where a violation test is not feasible. The entry must name a file.

### Changed

- CKSPEC-ENF-006: `violation_evidence` is an alternative to `violation_test` for structural and tooling-enforced enforcement only. The wider set of categories was narrowed after ckeletin-go showed the self-referential case could be tested.

## [0.3.0] - 2026-04-13

### Added

- CKSPEC-ENF-005 to CKSPEC-ENF-007: mapping completeness, violation tests for enforcement claims, and automatic feedback when a checkable requirement has no signal.
- `enforcement_level` and `violation_test` on a conformance entry, so the enforcement ladder and its proof are visible in the report.

### Changed

- CKSPEC-ARCH-004: serialization annotations from the language's usual framework are allowed on business-logic types. They describe data. They are not an import of the infrastructure layer.

## [0.2.0] - 2026-04-13

### Added

- Output domain (CKSPEC-OUT-001 to CKSPEC-OUT-005): three streams, JSON mode, shadow logging, and output kept out of business logic.
- Agent Readiness domain (CKSPEC-AGENT-001 to CKSPEC-AGENT-005): a universal agent guide, provider guides, and the CLI as the agent interface.

### Changed

- Principles now derive from the [Manifesto](https://github.com/peiman/manifesto). Curiosity Over Certainty, Good Will, and Partnership are included. Framework Independence is folded into Separation of Concerns. The Two-Implementation Rule is folded into the Feedback Cycle. The tiers are Foundation, Method, Design, and Process.
- The changelog domain moved from `04` to `06`. Spec domains follow the platform dependency chain.

## [0.1.2] - 2026-04-13

### Added
- Changelog domain (CKSPEC-CL-001 to 007) — Keep a Changelog, SemVer,
  ISO 8601, Unreleased section, human curation, comparison links
- Research directory with changelog best practices source material
- ckeletin-go conformance for changelog requirements (7/7 met)

## [0.1.1] - 2026-04-13

### Added
- Principle 9: Single Source of Truth (SSOT)
- Spec validation script (scripts/validate_spec.py) — TDD, 23 tests
- 7 failure fixture files for validation testing
- Taskfile with venv-based task check / task test / task setup
- Numbered spec files to encode reading order (01-, 02-, 03-)

### Changed
- Removed Go-specific implementation details from spec YAML notes
  (implementation details belong in conformance reports, not the spec)

## [0.1.0] - 2026-04-12

### Added
- Requirement format schema (spec/_schema.yaml)
- Principles document (8 principles)
- Architecture domain (CKSPEC-ARCH-001 to 007)
- Enforcement domain (CKSPEC-ENF-001 to 004)
- Testing domain (CKSPEC-TEST-001 to 004)
- ckeletin-go conformance report (15 requirements verified)

### Notes
- Lean start: 3 core domains. More added when ckeletin-rust needs them.
- No gate zero yet — deferred until second implementation exists.

[Unreleased]: https://github.com/peiman/ckeletin/compare/v0.15.0...HEAD
[0.15.0]: https://github.com/peiman/ckeletin/compare/24c7be7e6969d3b83225f9356b5c534dbeb79392...v0.15.0
[0.14.0]: https://github.com/peiman/ckeletin/compare/82df0eff2f74dccb460192d9d46a05f467ef0df1...24c7be7e6969d3b83225f9356b5c534dbeb79392
[0.13.1]: https://github.com/peiman/ckeletin/compare/8937f375ad2f77371aba239e5690bbe901cf9d8e...82df0eff2f74dccb460192d9d46a05f467ef0df1
[0.13.0]: https://github.com/peiman/ckeletin/compare/8d06a2384850322906e03b5cc9d4bf81797bc499...8937f375ad2f77371aba239e5690bbe901cf9d8e
[0.12.0]: https://github.com/peiman/ckeletin/compare/b063c5fc65db5d18172c91881a9642bc349a3317...8d06a2384850322906e03b5cc9d4bf81797bc499
[0.11.0]: https://github.com/peiman/ckeletin/compare/940a335f40005972b1120a5f144a35ab1926887d...b063c5fc65db5d18172c91881a9642bc349a3317
[0.10.0]: https://github.com/peiman/ckeletin/compare/cf645df4f75e3f7778dcc23f982b9a0e64b55630...940a335f40005972b1120a5f144a35ab1926887d
[0.9.0]: https://github.com/peiman/ckeletin/compare/33078a6754f0ad8bc3ac13b65204420601f11e58...cf645df4f75e3f7778dcc23f982b9a0e64b55630
[0.8.0]: https://github.com/peiman/ckeletin/compare/c1a25674af3cb4d389b65581c946b156fc25eb2a...33078a6754f0ad8bc3ac13b65204420601f11e58
[0.7.0]: https://github.com/peiman/ckeletin/compare/d8188e39f86aa4ccd134c22d5df4de30076afe4f...c1a25674af3cb4d389b65581c946b156fc25eb2a
[0.6.0]: https://github.com/peiman/ckeletin/compare/b3184b4a6a2107b37e30b31de3046615080dd9f9...d8188e39f86aa4ccd134c22d5df4de30076afe4f
[0.5.0]: https://github.com/peiman/ckeletin/compare/b0e1cc39fbd7edadf177e4451ae37ae1550c222f...b3184b4a6a2107b37e30b31de3046615080dd9f9
[0.4.0]: https://github.com/peiman/ckeletin/compare/74ddb050250010797806b12e333da55ecbe4257e...b0e1cc39fbd7edadf177e4451ae37ae1550c222f
[0.3.0]: https://github.com/peiman/ckeletin/compare/v0.2.0...74ddb050250010797806b12e333da55ecbe4257e
[0.2.0]: https://github.com/peiman/ckeletin/compare/v0.1.2...v0.2.0
[0.1.2]: https://github.com/peiman/ckeletin/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/peiman/ckeletin/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/peiman/ckeletin/releases/tag/v0.1.0
