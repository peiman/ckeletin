# Consumer acceptance

A real `demo` application starts in a disposable repository. Each adapter calls
the public initializer and updater for its language. The same Python assertions
exercise the resulting program as a process. They never import the application.

| Consumer | Initial source | Upgrade exercised |
| --- | --- | --- |
| Go, direct update | `framework-v0.2.20`, `framework-v0.2.21`, `framework-v0.2.22` | Install the candidate in a two-revision fixture. Exercise the full lifecycle from 0.2.21 and build a fresh candidate separately |
| Go, release history | The same three tags plus each last same-version revision | Verify the old updater stops, then test an explicitly reviewed migration in a pristine demo and replay the update |
| Go, previous release | `framework-v0.2.23` in `v0.14.0` | Install the candidate without discarding changes and repeat the update |
| Go, current release | `framework-v0.2.24` in `v0.14.1` | Verify same-version refusal, install a prepared patch and replay it. Check the first replay on a fresh candidate separately |
| Rust | `v0.4.0` with framework `0.2.42` and candidate | Verify the imported revision and tree, replay the update and run the shared cases with the updater's full `just check` |
| Rust, migration | Application tag `v0.3.0` with framework `0.2.28` | Reproduce an incompatible upgrade, restore the application, migrate it and upgrade |
| Rust, compatibility | Application tag `v0.2.0`, ioguard and Muster | Compile the locked workspace, migrate the application explicitly and compile with the candidate. Tag `v0.1.0` predates the framework |
| Python | `v0.1.0`, earlier source and candidate | Verify the imported revision and tree, replay the update and run the first check and shared cases on a fresh application |

## Qualification and family health

The native matrix initializes and builds each current source on Linux, macOS and
Windows. It adds the same demo commands and checks persistence, the catalog,
defaults, flag overrides, JSON errors and exit 42. Run it with
`python -m pytest -sv acceptance/platforms.py`. The shared implementation
action accepts `suite: native` to run only this journey for the submitted head.
Its default remains the full Linux suite.

Linux also exercises each updater, including preview, failure, replay and
interruption. To check [CKSPEC-UPD-002](../spec/07-framework-updates.yaml),
the suite commits the same framework edit in a consumer and upstream before
upstream bumps the version. An update must protect that committed local edit.
After the demo restores the original framework, the same update must succeed
without discarding changes. This checks both ways a mistaken baseline can fail.

For [CKSPEC-UPD-005](../spec/07-framework-updates.yaml), the first update of
a fresh Go project against its own source must leave HEAD, the index, file
contents and permissions unchanged. Checking only the second run can miss a
one-time migration. The suite also retains the safe same-version refusal and
runs the patch command in a disposable repository with no remotes. The consumer on
0.2.24 must accept the prepared framework and leave the project intact on replay.
When the two framework trees are identical, the fixture adds one changelog
entry to the disposable copy. A changed framework has to supply its own notes.
Python's reference release gate must check its mappings. Initializing from a
local version tag must record the exact revision. Neither case publishes a tag.
The Rust 0.3.0 application needs an explicit catalog and CI migration. The old
updater regenerates its lockfile on failure, so the rehearsal restores the
saved file before checking the rollback.

The downstream job builds historical ioguard and Muster sources before and
after migration. It also checks each pinned adoption separately. The import
record and the vendored framework must match the pinned Rust revision.
Locked builds must still accept ordinary input in ioguard and return both the
Muster catalog and a JSON string error for missing configuration. The pins
identify tested source trees. They carry no assertion about release or merge.

The Monday, manual and relevant pull request runs write HTML, JSON and a job
summary. Each link identifies the tested source or job. The report checks
the conformance publication at each pinned revision against the current
manifest. Release labels are read separately from GitHub. Results from other
attempts, missing jobs and ambiguous matches stay unknown. Run the entire
workflow again for a complete new attempt.

### Reading the evidence

Each row refers to one `next` revision in [sources.json](consumer/sources.json).
`latest` remains the released upgrade baseline. The report checks a source archive
against the published declarations and the spec digest, then inspects that
source and the workflow attempt. The workflow head must select exactly the same
pins. A malformed publication, unavailable source,
stale manifest or failed observation fails the health job. Incomplete evidence
stays visible even when the jobs pass.

| Result | What the evidence establishes |
|---|---|
| Verified | A named check observed the required property at this revision. |
| Partial | The stated part was checked. Read the remaining gap before relying on it. |
| Reviewed | A review record identifies the person, the review and the exact artifact. |
| Unverified | No current result establishes this property. |
| Failed | A check found a concrete violation. |

The lifecycle job checks the test results for a unique passing update and
replay case. A skipped case or an unrelated successful job cannot verify
`UPD-005`. Demo commands give partial evidence about the command catalog and output.

### Published conformance reports

Use `task test:consumers -- -k test_publication` for all three languages or
`python -m acceptance.publication go` for one (`python` and `rust` also work).
For AGENT-001 the [source check](../scripts/evidence.py) looks for a
nonblank `AGENTS.md` at the project root. A missing or blank guide fails.
If the checker cannot read the text as UTF-8, the result is unverified.
A nonblank guide earns partial evidence. The [native trial](provider_guides.py)
removes the guide, tries empty and whitespace-only files, renames common
headings when present and restores the original. Each refusal must identify
the guide and the relevant check. Selecting zero tests cannot pass.

A guide with the right headings and an invented command passed the presence
checks. See [FB-034](../feedback/register.json). For review, pick a common
task such as running the tests. In a disposable checkout, follow the guide,
compare the described layout and conventions with the code and try the
troubleshooting advice on a known failure. Check all six areas in
[AGENT-001](../spec/05-agent-readiness.yaml). Record the reviewer, revision,
task, expected and actual results, gaps and whether the guide alone was
enough for that task (AGENT-004). A single successful command cannot settle
either judgment.

For AGENT-004, try **running the full test suite from a fresh checkout**.
Before looking at the solution, give the reviewer the pinned source,
a shell and the stated prerequisites. Ask them to use only AGENTS.md for
project instructions. Withhold one helper from the initial environment
(`gotestsum`, `just` or `pytest`). Record what they tried, elapsed time,
where they needed help and how they knew which tests ran. Keep the
reader's judgment separate from the command results.

Once the tools work, compare the guide with the fixed commands in
[guide_task.py](guide_task.py). From the spec root, run the matching
rehearsal with Python 3.11+ and the project's tools on PATH. For Python,
use the interpreter with the implementation's test dependencies installed.

```sh
python -m acceptance.guide_task go
python -m acceptance.guide_task rust
python -m acceptance.guide_task py
```

Each run downloads the pinned `next` archive into a disposable directory
and executes its tests. It never interprets Markdown as shell input.
With a failing test outside a plausible subset, the subset should pass,
the full command should fail with `GUIDE_TRIAL_004` and the restored
suite should pass. Stop and investigate any other result. This comparison
demonstrates scope for one task. A run alone earns no credit. To retain
evidence, add `--record acceptance/consumer/samples/go-guide.json` (use
`rust` or `py` in the filename for the other implementations). Check
the exact guide instruction and the diagnostics before submitting.
The recorded trial must match the pin, guide bytes, command line,
subset, probe path and contents. Each runner has its own expected failure
status and diagnostic. This earns **Partial** for the test instruction.
It leaves setup, recovery and other tasks for a fresh reader. See
[FB-036](../feedback/register.json).

### Was the test written first and committed with the fix?

Use a [bounded replay](change_sample.py) for TEST-001 and TEST-004.
With the same tools as the implementation, run these from the spec root.
For Python, set `CKELETIN_PYTHON` to an interpreter with the project's
test dependencies installed.

```sh
python -m acceptance.change_sample go --record acceptance/consumer/samples/go-change.json
python -m acceptance.change_sample rust --record acceptance/consumer/samples/rust-change.json
python -m acceptance.change_sample py --record acceptance/consumer/samples/py-change.json
```

The [sample review](../research/development-samples.md) explains why the
failure matters and what was checked in the commit. The recorder requires
the specific behavior on the parent, the correction in a single commit
and the same protection on the current pin. The health job checks the
record, current files, GitHub commit paths, parent and ancestry. It never
executes commands from a record. If the pin, probe or tested files change,
repeat the trial and inspect the results before replacing the record.

These are reviewed samples maintained by the spec project. A passing
replay supplies **Partial** evidence of a meaningful regression and
an atomic change. It cannot reconstruct when a developer wrote the
test, prove that all commits build independently or establish a
history-wide practice. Review the original development records for
chronology and the actual diff for whether the test addresses the change.

For AGENT-005, give a new reader a disposable, built demo, its generated
AGENTS.md and a shell. Start with customer 123. Ask them to add customer
456, get a machine-readable result and confirm it was saved. Ask them to
try an incomplete command and recover. Withhold the example commands until
they finish. Record the revision, reader, commands, help needed and any
operation that required a different interface. Compare against the project's
supported operations, including any exposed only through other interfaces.
The CLI cannot tell you what it omits.

The [machine-mode check](machine.py) reuses the built demo and its
catalog. Run `task test:consumers -- -k test_machine_mode` for all three.
It checks root and command help, a missing ID, a rejected nonnumeric ID
(exit 42) and a corrected add. It compares the stored records with the
expected sequence and checks a new listing in a separate process. A
success envelope alone can hide a lost write. See [FB-037](../feedback/register.json).

Missing arguments may yield a native usage diagnostic or a JSON error.
The demo checks its own exits and records. They do not prescribe a common
usage code or storage format. Positional metadata is optional under
AGENT-006, so help matters even when the catalog lists the command.
Only a successful run with the dedicated observation earns partial
AGENT-005 credit. Fixed commands cannot establish guide usefulness
(AGENT-004), independent discovery or complete shell access.

For AGENT-006, start a new reader with a built demo, the generated guide
and the task of validating invoice 456. Give them the JSON catalog before
showing the command sequence. Record what they can determine from the
catalog, when they need help and whether they can distinguish incomplete
input from an invalid invoice ID.

Run `task test:consumers -- -k test_machine_mode` for the
[automated caller](inventory.py). It knows the intended operation and
named value. It binds that value using the nested catalog and checks the
output selector without reading help. It only constructs the allowed
invoice validation call. The [runner](machine.py) checks the result, omits
the ID to exercise the parser and tries a nonnumeric ID to exercise the
business rule. Customer records must stay unchanged.

The demos require this example to keep working. The published spec still
allows an absent `positional_args` field. Treat absence as unknown. The
older Go and Python demo catalogs listed the command without enough
information to bind the ID. See [FB-038](../feedback/register.json).
A fixed list of safe calls can miss an omitted command. After those
calls, the runner adds a read-only `invoice inspect` command, rebuilds
the demo and invokes it directly with ID `123`. The catalog must list
that exact path once. A missing or ambiguous path fails AGENT-006 only
after the command works and customer records stay unchanged. A setup
failure leaves discovery inconclusive. The runner never executes an
unknown command just because the catalog lists it.

The same rebuild adds `--label` to both `customer validate` and
`invoice validate`. On each path the runner checks that validation
succeeds with and without `--label trial` and rejects a bare `--label`.
The corresponding command must list the flag once with `long: label`,
`required: false` and `takes_value: true`. A global flag or the other
command's flag cannot stand in for a missing local flag. The diagnostic
names the path and the mismatched field.

### AGENT-006 · Can a caller trust every published flag?

The demo tests exercise additions. A separate [comparison](catalog_fidelity.py)
checks the reference at each pinned revision. Readers inspect the parser
without calling the catalog writer. Compare both directions. A missing
option hides a working call. An invented one leads the caller to a dead end.

| Reference | Independent source | What the executable accepts |
| --- | --- | --- |
| [Go](go_catalog.py) | [Cobra flag sets](consumer/reference/catalog.go) and flag ownership | The trial root option works with `--version`. Cobra rejects it on either side of `ping`. There is no dispatched `version` command. |
| [Rust](catalog_fidelity.py) | [clap definitions](consumer/reference/catalog.rs) compiled against the same library | The trial option works before `ping` and fails after it. Both `--version` at the root and a `version` command exist. |
| [Python](python_catalog.py) | [argparse actions](consumer/reference/catalog.py) and options shared by every child | The trial option works before `hello` and fails after it. Both global flags work before and after commands. Use `version` because `--version` is unavailable. |

For each reference, start with the unchanged CLI, add an option only to
the parser and restore the original source. Check paths, descriptions,
ownership, requiredness, value consumption and parser exits each time.
Reject extra entries and false constraints, including an invented default.
These checks cover the pinned reference and selected generated calls.
They do not certify every custom parser or downstream application.

The three references list early exits such as help in `parser_exits`
and non-inherited root options in `root_flags` when present. These
optional extensions describe ownership. A caller still needs to know
where that parser accepts a root option. The [FB-044 review](../feedback/register.json)
keeps the existing core. A tolerant Go reader retained all five commands.
A strict decoder rejected the added field. Existing projects own their
command code and tests. Review client decoding before adopting the change.
Use full option names in scripts. Python's undocumented abbreviation
`update --c` became ambiguous once `--config` was accepted after a command.
The published `update --check` spelling still selects the preview.

Verification needs successful machine and lifecycle observations in the
same workflow attempt, a unique verification marker and no competing partial
or violation marker. A mismatch fails AGENT-006. A build or setup error
cannot produce a verification marker.

**AGENT-006 experiment · Does one argument mean one value?**

A caller has two invoice IDs, `456` and `789`. Can it safely submit both
in one call? Run the [comparison](catalog_arity.py) after `task setup`
with the native tools for the chosen language.

```sh
.venv/bin/python -m acceptance.catalog_arity go
.venv/bin/python -m acceptance.catalog_arity rust
.venv/bin/python -m acceptance.catalog_arity python
```

Each disposable project starts with the existing single-ID check. A
second version accepts one or more IDs. Before each version's first
invoice call, a fresh [reader](arity_reader.py) gets only the catalog.
Its predictions cover zero, one and two IDs in that order. A required
ID rules out zero. The reader also tests the stronger assumption that
one listed argument accepts exactly one value. `null` means unknown.

| Demo | Catalog comparison | What happened with two IDs |
| --- | --- | --- |
| Rust `68809bc3` | Identical. Both list one required `id` with type `ID`. | Rejected, then accepted |
| Python `6556a46d` | Identical. Both list one required `id`. | Rejected, then accepted |
| Go `21902c10` | The single-ID helper lists `id`. Plain Cobra validators omit it for **both** counts. | Both single-ID forms rejected the pair. The repeated form accepted it. |

In Go the extra single-ID control matters. Losing the field tells us
which registration path was used. It cannot tell us whether two IDs
will parse. In Python the trial extends the demo's declaration and
parser to accept repeated values. In Rust the parser already exposes
the range. All three catalog emitters are unchanged.

The first three exits correspond to zero, one and two numeric IDs.
The next three cover `bad`, `456 bad` and `bad 789`. A count error must
identify missing or extra input. A parsed invalid ID must produce a
validation error and exit 42. A handler that reads only the first ID
would wrongly accept `456 bad`. Customer records must stay unchanged.

This is an opt-in experiment. It compares the **whole** catalog and
reports differences so a better serializer can change the result.
It provides no human discovery evidence or extra conformance credit.
See [FB-038](../feedback/register.json).

**AGENT-006 experiment · Can I send a third invoice ID?**

The [bounds trial](catalog_bounds.py) first gives two isolated readers
the same command with different metadata. One sees the optional `value_count`
with `min` and `max`. The other sees only a `repeatable` bit derived
from that range. Neither sees help, earlier results or the selected
parser rule. Only the disposable demos emit these fields.

```sh
.venv/bin/python -m acceptance.catalog_bounds go
.venv/bin/python -m acceptance.catalog_bounds rust
.venv/bin/python -m acceptance.catalog_bounds python
```

The three forms below accept one ID and contiguous counts. The trial
records predictions for zero through three IDs before any call. A missing
range means unknown. Within an explicit range, `"max": null` means no
declared upper limit. A missing maximum cannot make that claim.

| Parser rule | Zero | One | Two | Three | Can the bit decide three? |
| --- | --- | --- | --- | --- | --- |
| Exactly one | Reject | Accept | Reject | Reject | Yes |
| One or two | Reject | Accept | Accept | Reject | No |
| One or more | Reject | Accept | Accept | Accept | No |

Across Go `21902c10`, Rust `68809bc3` and Python `6556a46d`, the bit
catalogs for the last two rows were identical within each language.
The [reader](bounds_reader.py) left six of 36 predictions unknown.
Explicit totals resolved all 36. A maximum of three would also pass
the unbounded examples, so the trial checks the declaration separately.

Go uses one declaration for the Cobra validator and catalog annotation.
Python uses the same range in an argparse action and the serializer.
Their usage strings can still suggest more IDs than the parser accepts.
Rust reads the range from a required clap positional with the `Set`
action. With `Append` and one value per occurrence, the parser accepted
three IDs. The control omits the total and both readers abstain.

Four additional calls per form check invalid IDs, including a bad third
ID. Excess input must fail during parsing. An accepted count with a bad
ID must reach business validation and exit 42. Every call preserves
customer records.

The result supports describing a **total upper bound** where it is
known. Every minimum here was one. The next comparison tests whether
requiredness alone conveys the lower bound. See [FB-038](../feedback/register.json).

**AGENT-006 experiment · Is one ID enough?**

Run the same [bounds trial](catalog_bounds.py) to vary only the minimum.
Keep the argument required and cap it at two values. Before any invoice
calls, one fresh reader gets the full range. Another gets a copy with
`max_values` in place of the range. Neither sees help or previous calls.

| Metadata for a required ID | Zero | One | Two | Three |
| --- | --- | --- | --- | --- |
| Maximum two | Reject | Unknown | Accept | Reject |
| One or two | Reject | Accept | Accept | Reject |
| Exactly two | Reject | Reject | Accept | Reject |

The smaller catalogs were identical within each language. Of 24 count
predictions across the two forms and three demos, the maximum alone
resolved 18 and left six unknown. The complete range resolved all 24.
The one-or-two form also appears in the preceding experiment. Count its
calls only once when combining results.

A lone `bad` ID reaches business validation and exits 42 in the
one-or-two form. The exactly-two parser rejects it for missing input.
Both forms accept the count for `456 bad` and reject the invalid ID
with exit 42. Swapping the two catalogs gives the wrong answer for
one ID in both directions. The [tests](../tests/test_catalog_bounds.py)
exercise this stale-catalog case.

The experiments support describing both ends of a contiguous total
range when a single required positional argument has a reliable
declaration. They leave interactions between multiple positional
arguments and noncontiguous counts outside the scope of the rule.

**AGENT-006 compatibility · Does the invoice range reach the next reader?**

Run the [compatibility trial](catalog_compat.py) with Go and the
producer's native tools. Each command includes the bounds experiment,
so one run covers both.

```sh
.venv/bin/python -m acceptance.catalog_compat --counts go
.venv/bin/python -m acceptance.catalog_compat --counts rust
.venv/bin/python -m acceptance.catalog_compat --counts python
```

The [harness](consumer/catalog_reader.go) uses the unchanged Go catalog
types at `21902c10` in a separate checkout. It reads a copy without
`value_count` and the complete catalog from the same binary. A strict
decoder also reads a catalog already written by those types, first
unchanged and then with only the range added. This isolates an unknown
field even when another extension would fail first.

| Producer | Strict without range | Strict with range | Strict with only the range added to a known catalog |
| --- | --- | --- | --- |
| Go `21902c10` | Accepted | Rejected `value_count` | Rejected `value_count` |
| Rust `68809bc3` | Rejected `value_type` | Rejected `value_type` | Rejected `value_count` |
| Python `6556a46d` | Accepted | Rejected `value_count` | Rejected `value_count` |

Across four forms in each language, default decoding preserved the
command tree, core flag fields and the arguments constructed for
`invoice validate 456`. Writing the typed tree back to JSON discarded
all 12 ranges. The next reader reported unknown in every case. The
existing planner can still construct that call for a command requiring
two IDs. The parser rejects it. A caller that needs a guaranteed count
cannot rely on the ability to bind one value.

In forwarding mode the harness decodes the same typed tree and sends
the original JSON value onward. It preserved the complete catalog and
all 48 count predictions, including the explicit unbounded maximum.
The extra Rust `Append` control kept the total unknown in both modes.
This comparison measures one reader and its settings. It supplies
no human discovery evidence or additional conformance credit.

**AGENT-006 in 0.19.0 · Optional positional counts**

The [standard](../spec/05-agent-readiness.yaml) permits `value_count`
only for a command with exactly one positional argument, itself
required, and a known contiguous range of accepted totals. Both
`min` and `max` come from the command definition. Omit the field
when either bound is unknown. A known unbounded maximum is `null`.

Run `task test:consumers -- -k test_machine_mode` to check the
generated catalogs. The [inventory check](inventory.py) visits nested
commands. A malformed total fails AGENT-006. An absent range adds
no evidence and leaves the total unknown. The catalog remains a SHOULD.

One visible argument can hide a second slot. One required argument
can coexist with an optional one. Neither qualifies. A count describes
parser input only. It cannot guarantee that an ID is valid.

The [opt-in trial](catalog_bounds.py) uses the same structural check
before making predictions. The [tests](../tests/test_catalog_bounds.py) distinguish
an absent range from a missing maximum, reject booleans and inverted
bounds, and allow unrelated fields. They also plant a plausible but
false total on a copy of the Rust `Append` catalog. The range
`{"min": 1, "max": 1}` passes the structural check. It predicts that
two IDs will fail, yet the parser accepts both. Keep the actual calls
and review the source of each bound. A per-occurrence limit alone
cannot establish a total.

Before enabling emission, check strict clients and any intermediate
tools that rewrite the catalog. A relay that promises to preserve
constraints needs to keep unknown fields or report that it cannot
forward them.

**AGENT-006 experiment · Can a caller predict which flags work together?**

Run this [opt-in comparison](catalog_alternatives.py) after `task setup`
with the native tools for the selected language. It builds two versions
of one disposable consumer and leaves the published score alone.

```sh
.venv/bin/python -m acceptance.catalog_alternatives go
.venv/bin/python -m acceptance.catalog_alternatives python
.venv/bin/python -m acceptance.catalog_alternatives rust
```

For a fresh reader, give them the catalog and ask them to look up
customer 456. Offer a file containing a different ID. Record their
predictions for the four combinations before they use help or run the
command. Keep any hints and observed outcomes separate.

The first run used Go `0551ed2e`, Python `1ecbf540` and Rust `735d271e`.
Each pair had identical catalog data. Both flags took a value and
reported `required: false`. Only the parser's group rule changed.

| Inputs to `lookup` | Independent flags | Exactly one required |
| --- | --- | --- |
| Neither | Empty list | Usage error |
| `--id 456` | 456 | 456 |
| `--file ids.txt` | 789 | 789 |
| Both | 456 and 789 | Usage error |

The trial checks returned IDs, rejection diagnostics and unchanged
input files. It repeats the single-ID invoice check in both versions.
Rust and Python showed the group in command help. Go's help was
identical across the two versions. This comparison uses known, safe
arguments. It supplies no independent reader assessment.

A caller can succeed with one input without knowing the relationship.
Treat an absent relationship as unknown. [FB-039](../feedback/register.json)
asks how to expose parser-declared groups. A future difference between
the catalogs warrants inspection. The trial does not require the gap to persist.

**AGENT-006 prototype · Can a caller predict a change in the group rule?**

The [follow-up](catalog_groups.py) changes only disposable consumers.
Spec 0.18.0 makes this field optional. Run after `task setup` with
the same toolchains as the comparison above.

```sh
.venv/bin/python -m acceptance.catalog_groups go
.venv/bin/python -m acceptance.catalog_groups python
.venv/bin/python -m acceptance.catalog_groups rust
```

The optional command field describes mutually exclusive local flags by
long name. The group’s `required` bit governs whether zero members may
be supplied. Each member stays individually optional.

```json
{"exclusive_groups": [{"flags": ["file", "id"], "required": true}]}
```

| Group | Neither | ID | File | Both |
| --- | --- | --- | --- | --- |
| Required | Reject | Accept | Accept | Reject |
| Optional | Accept | Accept | Accept | Reject |
| Absent | Unknown | Unknown | Unknown | Unknown |

The prototype adds an unrelated local `--show-source` switch. The table
must hold with the switch both off and on. With it on, the returned ID
must carry its source, such as `id=456` or `file=789`. The switch alone
cannot satisfy a required group or conflict with either input.

A fresh [reader process](group_reader.py) receives the JSON catalog on
standard input before each lookup series. It knows the optional group format
and the operation. It gets no language, parser rule, help or exit codes.
For each declaration the trial compares eight predictions with exits,
returned data, rejection diagnostics and unchanged files. It also checks
the positional invoice exercise. After changing exactly one to at most
one, the stale rule must mispredict just the two cases without an input.
The trial checks the original fields after removing the new metadata
and switch. Restoring the rule must reproduce the first grouped catalog.

All 48 predictions matched in the three disposable demos. The earlier
Python prototype grouped every local flag. It accepted the switch alone
and rejected it with either input. Its parser and catalog agreed on that
mistake. The independent expectations above protect against a repeat.

| Parser | How the prototype derives the group | Limit |
| --- | --- | --- |
| Rust · clap | Read the native group and resolve argument IDs to long names. | Skip a group if a member cannot be resolved to a local long flag. |
| Go · Cobra | One helper registers the native rules and records the group on the command. | Direct registrations outside the helper stay unknown. |
| Python · argparse | Mark each input as a group member in the shared flag declaration. Register all other flags on the command. | The fixture represents one group per command. |

The reader handles one pair and at most one independent switch. It does
not infer relationships from an absent group, or predict repeated
arguments, hidden validation or human discovery. The builds stay opt-in
and receive no conformance credit. See [FB-039](../feedback/register.json).

**AGENT-006 compatibility · What survives an older reader?**

Run the [replay](catalog_compat.py) with Go installed. Each invocation
includes the group experiment above, so run just this set for both.

```sh
.venv/bin/python -m acceptance.catalog_compat go
.venv/bin/python -m acceptance.catalog_compat python
.venv/bin/python -m acceptance.catalog_compat rust
```

For each rule, remove only `exclusive_groups` from a copy of the emitted
catalog. Both views describe the **same binary** with the same three flags.
A [small harness](consumer/catalog_reader.go) decodes both views into the
unchanged Go catalog types from a separate copy of the Go `next` pin.
It then writes the data back out. This tests one typed reader and two
decoder settings. It cannot establish compatibility with every client.

| Catalog | Default decoding, both rules | Strict without groups | Strict with groups |
| --- | --- | --- | --- |
| Go | Core preserved | Accepted | Rejected `exclusive_groups` |
| Python | Core preserved | Accepted | Rejected `exclusive_groups` |
| Rust | Core preserved | Rejected `value_type` | Rejected `exclusive_groups` |

Default decoding preserved the recursive command tree and every core
flag field in all six pairs. The existing invoice planner produced the
same arguments. After checking and removing the independent switch, the
two-input lookup planner also produced the same combinations. **The group
was lost on re-encoding.** The group-aware reader returned unknown both
on the copy without the field and after the round trip. A forwarding tool
that needs to retain constraints must preserve unfamiliar fields.

Strict mode reports the first unknown field. Rust already had an
unsupported optional field, so its refusal alone cannot demonstrate a new
break. Report these diagnostics separately from the core checks.

**AGENT-006 in 0.18.0 · Optional flag groups**

The [standard](../spec/05-agent-readiness.yaml) permits one complete
pair of local, individually optional value flags. Older catalogs can
omit the field. Omission leaves the relationship unknown.

Run `task test:consumers -- -k test_machine_mode` to check the catalog
of each generated demo. The [inventory check](inventory.py) visits nested
commands and rejects malformed groups, dangling or duplicate names,
switches and individually required members. A confirmed violation is
reported against AGENT-006. Passing this check establishes the shape of
any groups encountered. It cannot prove the parser enforces them. The
disposable demos above exercise that distinction. They remain opt-in.

**Counterexample · A hidden alternative**

The same [trial](catalog_groups.py) now hides `--file` from the catalog
under each rule. Go already filtered hidden flags. The Rust and Python
fixtures explicitly choose to omit them. The earlier group emitters in
all three demos still named `file` after the flag disappeared. Filtering
the group down to `id` would also mislead a caller. The parser still
accepts `--file ids.txt` alone and returns customer 789.

The revised demos omit the entire group and keep `--id` individually
optional. The isolated reader sees only the current catalog and returns
unknown for both policies. The test harness keeps the previous visible
inputs so it can still exercise all eight combinations per policy.
All 48 hidden-member calls across the three languages matched the
expected exits, results and unchanged files. Restoring visibility and
the original rule restored the original grouped catalog.

Catalog omission concerns discovery. It does not guarantee secrecy.
With the required group, Python usage showed only `--id` as required,
while Rust usage still named both members. Help text and diagnostics
remain separate observations.

For AGENT-002 the [trial](provider_guides.py) checks the original guide,
a link and ordinary uses of product names, cursor keys and an identifier.
It then puts a direct instruction alone, after a reference and before a
different reference. A refusal must identify the added line. The original
must pass again. Only a successful trial on the selected source with the
AGENT-002 evidence step and a readable, nonblank guide earns partial credit.

Read [FB-035](../feedback/register.json) before interpreting this result.
The published note restricts names to cross-references. The trial probes
the instruction ban and deliberately permits neutral prose. This leaves
the interpretation of the note open. Review each mention in context,
including examples quoted as warnings. Look for indirect rules such as
“Only the assistant described in CLAUDE.md may skip tests.” Record the
revision, reviewer, passages, decisions and reasons. A passing trial alone
cannot establish that every provider receives the same instructions.

For AGENT-003 the [source check](../scripts/evidence.py) reads Markdown
links, including reference definitions, and standalone imports in
`CLAUDE.md`, `GEMINI.md`, `.cursorrules` and `.github/copilot-instructions.md`.
It resolves local destinations relative to each guide. A working import
cannot hide a second link labelled `AGENTS.md` that points at a retired
file. Examples in code blocks and HTML comments earn no credit. No known
provider files, a plain mention alone or an unsupported citation leaves
the result unverified. Only the file destination is checked. Review the
instructions, provider guidance and possible duplication separately.

The same trial runs the native pointer check against the original
provider guide, a Markdown reference,
a wrong destination, a mixed pair of good and bad pointers and the
restored original. It requires the intended check to run and a refusal
to identify the damaged guide. This guards against regressions in the
local checks. The independent family observation remains partial even
when every control passes.

The [ENF-010 check](publication.py) removes the published JSON in a clean
copy of each pin. The native generator must reproduce its exact bytes,
project a change to one mapping's evidence, and reproduce the original
bytes when the mapping is restored.

The native check must accept a synchronized report and reject a valid
JSON report with one stale evidence string, leaving it untouched. Only
this drift control substitutes inexpensive Go and Rust commands and
serves the pinned manifest locally. The spec consumer also rejects
execution claims in the report, summary and requirement rows before
aggregation. Current declarations use the schema fields, with `checks`
in place of `tests`, `summary` and optional `feedback` in place of
the snapshot date. Unknown fields fail validation. A declaration gives
no execution credit for the requirements it lists.

### Generator, release and scaffold checks

The [ENF-003 check](gaps.py) inspects the mechanism and gap columns of
partial and honor-system decisions in each reference audit. It includes
both Python tables. A decision with no automation can say so explicitly.
The check rejects blank fields, comments alone and standalone placeholders
such as `TBD`. These table layouts are specific to the three references.

Run `task test:consumers -- -k test_gaps`. In each disposable copy the
native gate must accept the original, refuse a blank and `TBD` in each
sampled field for the expected reason, then accept the restored source.
Python changes the mapping and runs the generator. Editing its generated
table alone would test drift. A missing published field records a failure.
A broken control stops the job and leaves the requirement unverified.

This earns **Partial**. Check the named tool against a real change, identify
what someone must still inspect and ask why the tool cannot decide it.

| Sample | What the check sees | What a reviewer should challenge |
| --- | --- | --- |
| Go ADR-005 | `validate:constants` checks generated keys and direct literal arguments in command code. | An existing constant can still select the wrong setting. Does the command honor the documented override? |
| Rust entry point | `entry_boundary.rs` checks the source Cargo selects for the executable. | Follow the delegated call. Does the code belong in that layer? |
| Python ARCH-005 | Import Linter checks static dependencies. A syntax check covers selected fixed-name imports. | Which targets come from runtime data? Could another binding change what the loader does? |

A circular explanation can survive every structural check. Compare the
decision with its implementation before accepting a claim that further
automation is infeasible. See [FB-045](../feedback/register.json).

The [ENF-004 check](audit.py) follows one decision in each reference project.
Go checks ADR-001, Rust checks license and advisory scanning, and Python
checks the command length limit. In disposable copies, the native gate must
accept the original audit, reject a deleted row and reject a different
decision in its place. Restoring the original bytes must pass again.
Run `task test:consumers -- -k test_audit` for all three.

This gives partial evidence. A mapping and its table can omit the same
decision. A row can cover only one part of a broader policy. Compare the
decision with the tool and the documented gaps before relying on its
coverage. For example, a task naming check cannot establish that CI and
developers run the same commands.

For a complete ENF-004 review, first reconstruct the decisions from the
guides, dependencies, update paths, tests and workflows without reading the
audit. Then trace those decisions to the table. Check the real scope of each
mechanism, status and gap. Keep a counterexample and the restored control.
A documented limitation of a check can be consistent with an accurate audit.

A person who has reviewed that comparison can record a judgment under
`enforcement_audit` in [the register](../feedback/register.json), keyed by
`go`, `rust` or `py`. Use `kind` set to `human`, `reviewer`, `reviewed_on`
(YYYY-MM-DD), a `reference` to the actual findings, the full `pin` and the
SHA-256 of the entire audit file in `sha256`. The file is Go's
`.ckeletin/docs/adr/014-adr-enforcement-policy.md`, Rust's `CONFORMANCE.md`
or Python's `ENFORCEMENT.md`. Record `complete` as a boolean. False records
a finding of failure. True earns Reviewed only with the current passing
native controls. A different source revision or changed file invalidates the
judgment. Agent observations can inform the comparison. They cannot supply
the person's judgment.

The [ENF-005 check](completeness.py) runs each native generator on a
clean copy and checks its IDs, spec version and digest against the family
manifest. It removes one requirement, replaces another with an unknown ID
without changing the count, then removes two requirements with no previous
report on disk. Refusals must identify the missing IDs and leave the output
untouched. Restoring the mapping must reproduce the clean result. A setup
error or unrelated failure earns no additional credit.

The [ENF-006 and ENF-008 checks](proof.py) keep the checks on ARCH-001
and remove violation proof, substitute whitespace, name a missing file,
then name a missing symbol in a real file. Each refusal must identify the
claim and the defect, preserve published files and allow clean regeneration.
The probes run independently. A passing control earns partial evidence.
A named test can still exercise the wrong behavior. Where feasible, plant
a violation, weaken the guard and restore it to check that the test
distinguishes all three states. For written evidence, inspect the cited
artifact and document why a negative test is infeasible.

**Example from [FB-023](../feedback/register.json).** A detector can find a
private path while the workspace check ignores its result. In a disposable
Rust checkout, run `cargo test --locked -p cli --test package_location`.
In `sources_belong_to_workspace_members`, change only the private-path
`panic!` to `eprintln!`. Run the same command again. The diagnostic is
unchanged, but the workspace check now succeeds. The violation test
`workspace_gate_rejects_private_paths_and_loose_sources` must fail.
Restore the original line and confirm the tests pass.

The Rust fixture runs the workspace check and requires a failing status
and the specific diagnostic. The [family trial](package_location.py)
independently exercises a compiled caller. Generating the report checks
that the named test exists. It cannot establish how that test behaves.
This example covers one enforcement mechanism. ENF-006 remains partial.

**Check the connection.** On Rust `10bf1ed5`, the launcher example still
passed when the real dependency assertion ignored its predicate. In a
disposable application, add an unused `domain` path dependency to the CLI.
Cargo accepts it. The launcher check must reject it in production and
accept it under `[dev-dependencies]`. Run
`cargo test --locked -p cli --test entry_boundary` after refreshing the
lockfile. The revised `rejects_direct_domain_dependency` runs the actual
launcher check on both manifests. Replacing only the assertion condition
with `{ let _ = only_commands(deps); true }` must now fail the example.
Restore the assertion and manifest and rerun the tests.

The [business dependency controls](business.py) exposed the same problem
in Go and Python. To repeat the experiment on disposable copies, bypass
the linter invocation in the Go layering task or remove the call to
`business_imports` from Python's `find_layer_violations`. Each command
will then accept the planted peer import even though the helper still
rejects it. The shared check must stop, then pass after restoration.
These controls test specific connections. Other claims, including
written alternatives, need their own evidence.

The [ENF-009 check](release_gate.py) reads the release workflows at the
pins and checks that publication requires a successful conformance job.
It runs the reference commands in disposable copies with a controlled
spec endpoint. A clean run must identify the reference. A changed or
unavailable manifest and a stale report must stop the gate. It then
marks OUT-002 unmet and regenerates the report. The gate must still
refuse the release even though the report matches the mapping.

The ordinary command must identify a derived project and announce the
skip. Automation that needs reference evidence runs the same command
with `CKELETIN_REQUIRE_REFERENCE=1`. The skip must then fail. Missing
identity must fail even in ordinary mode. Restoring the reference must
restore success. See [FB-031](../feedback/register.json) for why an
ordinary skip can exit successfully. These implementations share the
same environment variable. Other implementations may choose a different
mechanism.

Go and Rust use inexpensive mapped commands to isolate
the gate from the tools it normally invokes. The Go framework script has
a separate fixture for tag creation and refusal. Verification also needs
AGENT-007 evidence for derived projects in the same attempt. No publisher
is run. This checks the supported release paths, not repository permissions
or direct manual uploads.

The [ENF-007 check](feedback.py) runs each pinned reference generator in
a disposable copy. It changes one automated requirement (ARCH-001) and
checks the published feedback by ID. Each generator must round-trip every
enforcement level in the [schema](../spec/_schema.yaml). First compare the
numbered ENF-002 labels against the raw enum. Missing or duplicate values
must stop the probe before a missing value can remove its own test. A
successful current attempt with both markers earns **Partial** for the
vocabulary clause of ENF-002. This exercises the report vocabulary. It cannot establish that the label matches the mechanism
or that a stronger one is feasible. An empty check list triggers
`missing-check`. Below the equally strong structural and compile-time
levels, `review-enforcement` asks whether stronger enforcement is feasible.
That decision still needs judgment. Above honor-system, a missing test
triggers `missing-violation-test` even when written proof satisfies ENF-006.
The check restores the control and checks that unrelated feedback stays
unchanged. This tests the generators, without grading the synthetic claims.

The [AGENT-007 check](ownership.py) compares the pinned archive with
a fresh application. It accounts for framework and application trees,
checks the removal of reference evidence and development files, and
checks the new project identity. It edits the guides and changelog, then
applies a local framework replacement. The edited files must survive.
Before and after that update, reference checks must declare their subject
without writing evidence, and project checks must reject a misplaced
source file. The probe inspects release wiring without publishing a release.
An unclassified path blocks the check and earns no credit.

The [ENF-011 check](nested_checkouts.py) creates a Git repository, a linked
worktree and an independent module inside a generated application. Each
contains broken code. Go runs package checks and the formatter. Rust
runs both the scaffold guard and the package placement test. A loose
Rust source in an owned member must still be detected beside an independent
Cargo workspace. Python runs its check command and separately selects an
owned package below a project manifest from the parent directory.

The named Python trial checks the exact module inventory before interpreting
the dependency result. An indirect public-to-private import in that package
must produce the expected path. The same edit in an independent copy must
have no effect. Removing the owned violation must restore the clean result,
with the nested sources unchanged. These cases give partial evidence for
the tested tools and layouts. An unrelated tool error blocks the check and
leaves the requirement unverified.

### Framework update notice

Use `task test:consumers -- -k update_notice` for all three languages or
`python -m acceptance.update_notice go` for one (`python` and `rust` also work).

The [UPD-001 check](update_notice.py) runs `task check`, `just check` and
`python -m app check`. Go and Rust use the small passing packages from
[TEST-002](coverage_boundary.py) with the pinned quality gates. Python
uses a generated project. The fixtures change the framework version while
keeping the application version fixed.

A disposable Git server records attempts to fetch its default branch.
The tests turn off the notice cache so each comparison uses the selected
version. A newer minor version with build metadata and a release following
a prerelease must show both versions and the apply command. Equal or older
versions, build metadata alone, a prerelease behind its release and two
prereleases of the same core must stay quiet.

The server must see no requests with `CI=true`, `CI=1` or the project's
opt-out. The offline case makes the server reject a real request. The
last case removes the remote. Both checks must still pass quietly.
Verification also requires the lifecycle cases in the same workflow attempt.

### Framework updates

Run `task test:consumers -- -k update_contract` for all three languages or
`python -m acceptance.updater go` for one (`python` and `rust` also work).
The [UPD-002 check](updater.py) leaves `main` at the original version.
First, a copy of the reference implementation and a generated project
request the same explicit commit. A release tag makes the original Python
baseline resolvable. The reference must identify itself and stay unchanged.
A comment crediting the template in the consumer manifest must survive the
update. The test checks protected files and index entries, the installed
`0.9.0` marker and the exact revision in the result. A successful exit alone
cannot pass. The reference is a control for the family harness. A missing
optional revision leaves the exact installation unverified. A contradictory
revision fails the check. This exercises the installed updater at the current pin.
Recovery from an older, blocked updater is tested in the Rust repository.

The upstream default branch is `stable`. Its tag `v8.7.6` selects framework
`0.9.1`, while the tip carries `0.9.2`. Both versions are synthetic.

The test compares the installed tree and reported versions, checks that
dry runs show local edits, and verifies that explicit discard can remove a
committed edit while uncommitted work remains protected.

With a healthy candidate, the test changes only the application's working
copy. Go and Rust receive a compile error. Python raises an error when the
preview invokes the catalog, leaving the updater itself runnable. The
preview must identify the planted consumer error. After restoring the
application, the same candidate must install. A separate broken default
candidate must produce its own diagnostic. This distinguishes a preview
that ignores local edits from one that ignores the candidate. A tool
failure unrelated to either defect gives no credit.

A passing CLI build can miss an installation failure. A Go generator can
need a dependency the application never imports. A Rust project may check
only the CLI while installation compiles the entire workspace. Python
compiles even modules outside the catalog's import path. See the [FB-041 discussion draft](../research/compatibility-verdict.md)
for the proposed boundary of a positive compatibility result.

A separate control uses a candidate that builds. A project rule reads a
file found only in that candidate and refuses it using a diagnostic found
only in the current working policy. Changing just the policy must make the
same preview pass.

| Language | Consumer gate in the fixture |
| --- | --- |
| Go | The application's Taskfile selects a task with `PREVIEW_TASK`. |
| Rust | The application's `just check` recipe runs the policy in the copy. |
| Python | An additional module in `compatibility.gates` reads a selected project input. |

The Python implementation also tests a gate with inputs beside a nested
project. Go and Python exercise refusal before replacement in native tests.
The shared result covers the selected gate in preview. An unselected rule
can still fail after installation. These fixtures leave the choice of
commands, inputs and project layout to each implementation.

A project can retain every file and index entry while the gate reads the
wrong policy. The Rust `update_mechanism` tests distinguish a committed
decision, a staged decision and a working draft. They also check that an
exported `GIT_DIR` cannot redirect the preview into the original index.
This is native evidence. The shared policy case reads a working file and
does not establish which Git metadata a project gate can see.

The check compares project files, index and HEAD before and after each
preview or refusal. Verification also requires the lifecycle cases in
the same workflow attempt, including the intervening edit described above.

### Machine-readable update status

Run `task test:consumers -- -k update_status` for all three languages or
`python -m acceptance.update_status go` for one (`python` and `rust` also work).
The [UPD-003 check](update_status.py) compares the public JSON with the
installed version and a disposable upstream. First both versions match.
Then the upstream switches its default to `stable` and advances to `0.9.2`
while `main` stays behind.

A missing ref, changes to a supporting file, and uncommitted or committed
framework edits must stop the update and preserve the project. Python puts
the stopped result in `error.details`. Go and Rust report the installed
version in `from` and a null `to` when no replacement took place.
The check then authorizes discard, verifies the retained files and replays
the exact import. Changing the upstream files again at the same version
must leave the newer-version flag false. Go protects the ambiguous
difference and stops. Python and Rust have import records and can
replace files at that version.

Finally the check selects a branch, moves the default branch and applies
the selected branch without committing. Go uses a newer version for this
step. The other two keep the same version. The reported target must match
the selected commit, and the marker on disk must come from that commit.

The three Git implementations report `upstream_revision` for the
comparison and `target_revision` for a completed update or replay.
[FB-032](../feedback/register.json) discusses this distinction. Losing a
field breaks the family regression check and withholds verification.
Reporting a false revision contradicts the observed result. The field
names are conventions for these fixtures. Spec 0.17.1 leaves extensions
optional. Verification also requires the lifecycle cases in the same
workflow attempt.

### Project defaults

Run `task test:consumers -- -k project_defaults` for all three languages or
`python -m acceptance.defaults go` for one (`python` and `rust` also work).
The [UPD-004 check](defaults.py) creates a disposable app from each `next`
pin. It runs `customer list` before and after applying a synthetic framework
revision through the real updater. The project file must live outside the
framework, keep its contents and still select JSON. The check exercises
file, environment and flag overrides individually and in conflict.

Removing the project setting and rebuilding must restore text output.
Adding an unknown key must let the CLI build and report the key at
configuration load. A crash or unrelated error stops the check without
earning credit. The lifecycle smoke test alone cannot verify UPD-004.

### Pre-merge consumer checks

[TEST-005](../spec/03-testing.yaml) requires both a passing lifecycle on the
current pin and evidence from **before the merge**. Family health checks
the implementation PR, its exact head, the shared action and the required
GitHub Actions check. The merge must have the same tree as the tested head.
The recorded rule evaluation must have passed under an active rule requiring
that check. A later successful run alone earns partial credit.

When advancing a `next` pin, use an account with read access to that
repository's job logs and rule evaluations. Run
`python -m scripts.record_qualification go 279` with the appropriate language
(`go`, `rust` or `py`) and merged PR number. Review the
[record](consumer/qualification/) alongside the pin. The command keeps a log
digest, selected case output and the relevant rule evaluation. It checks out
no code and publishes nothing. Capture while GitHub still retains the records.

If GitHub returns multiple checks for the same head, the final check must
have started after all others finished. Capture stops on an incomplete list,
an unfinished or overlapping final check, or a failed final check. The
selected job must still have passed before the merge.

Public CI rechecks the PR, job, run, check, source trees, rule configuration
and latest release tag against that record. It relies on the saved excerpts
for the original log and rule evaluation. They can be reproduced with the
same command while available. Missing or inconsistent evidence leaves the
result partial. Each result applies to one merge.

Go uses the latest `framework-v*` tag. The test exercises a disposable patch
on the released updater, the same-version refusal and replay on a fresh
candidate. The disposable patch must request and pass conformance against
the manifest from the exact spec revision running the rehearsal. It has
no remote and cannot publish. This lets a proposed spec and a proposed
implementation qualify together. Using the candidate's own manifest
would miss a stale pin. Real releases still require the published spec
on main. The [release gate check](release_gate.py) also exercises changed
and unavailable manifests. Python and Rust
exercise an upgrade from their latest stable release to the exact candidate.

### Statement coverage

Run `task test:consumers -- -k coverage_gate` for [TEST-002](../spec/03-testing.yaml).
Every gate must reject 849 of 1,000 covered statements and accept 850.
A broken build or an unrelated test failure cannot establish the boundary.

| Implementation | Standard validation and scope |
|---|---|
| Go | Run both fixtures through `task check` with the original Taskfiles and shell scripts. The small application includes framework code and paths formerly skipped by name, including a demo, terminal code and the check executor. The updater tests run in their own process against the intact pinned source so the generators stay outside the measured fixture. Require the exact statement counts. |
| Rust | Run `just check` with the project's coverage tool, recipes and a two-crate fixture. Pack the missed statements into one line per crate. Both runs exceed 99% line coverage. Only the second may pass. The implementation documents its source scope, development tools and test exclusions. |
| Python | Require the exact-count test to pass once on a generated project. Run `python -m app check` before and after adding an untested module. Verify the raw coverage report includes every Python file under `app` and `framework` with zero excluded lines. |

These are fixture results for the pinned gates. They do not measure the
coverage of a user's project. Older Go and Python jobs with only the
boundary test provide partial evidence.

### Dependency injection

Run `task test:consumers -- -k dependency_injection` for [TEST-003](../spec/03-testing.yaml).
Each probe calls the pinned JSON renderer with a recording writer, a writer
that fails and a second recording writer. It checks both envelopes, the
failure and recovery. A temporary edit that discards output must trigger
the specific missing-writer diagnostic. The same probe must pass again
after restoration. A build failure cannot satisfy the control.

The native gates enforce stricter local policies than the family **SHOULD**.

| Implementation | Signal | Planted control |
| --- | --- | --- |
| Go | Selected imports in `_test.go` files | Aliased mockery import |
| Rust | Selected package names anywhere in `Cargo.lock` | Locked mockall package |
| Python | Selected absolute imports under `tests/` | Aliased unittest.mock import beside a relative import |

A clean pin and a detected control earn **partial** evidence together with
the writer probe. When the pin itself triggers the local policy, the job
still stops. Family health links the finding and leaves TEST-003
**unverified** for review. A broken tool or missed control earns no credit
and cannot establish a policy finding. A comment grants no exemption.

For review, identify the dependency and the failure a user would notice.
Show that the test fails when that behavior breaks and passes after repair.
Could a simple injected fake cover the same case? For a proposed exception,
record the exact revision and test, the trade-off, reviewer and decision.
Check whether a dependency is actually used, especially for transitive
packages. The project still decides whether to change its own gate.

In the [FB-029 trial](../feedback/register.json), a hand-written sink
returned success without observing any output. A permissive mock missed
the same defect. A mock expecting a device error and the hand-written
[writer probes](writers/) both detected it. Keep the simpler probe here.
Other dependency boundaries and the suitability of exceptions remain open.

### Four-layer architecture

Run `task test:consumers -- -k layer_roles` for [ARCH-001](../spec/01-architecture.yaml).
The check maps application packages to distinct layers using the graphs
described below. It checks that any public libraries have no path into the
application. In a disposable copy, it traces Go and Rust `ping` and Python
`hello` from entry through command and business logic to the JSON renderer.
The separate `catalog` command must reach the same renderer. Both results
must match the original CLI.

The control replaces the business call with a value in the command layer.
The dependency graph must stay identical while the trace loses the business
step and the CLI returns the replacement value. Only a successful job with
both traces and this control verifies the structure of the pinned examples.
It does not establish the responsibility of every function. A different
layout, including a valid empty layer under FB-003, needs its own evidence.
Missing witnesses or tool failures leave the rule unverified.

### Infrastructure independence

For [ARCH-005](../spec/01-architecture.yaml), the Linux jobs follow static
local dependencies from infrastructure through any intermediate packages
to business logic or commands. Run `python -m acceptance.infrastructure go`
from the spec root, substituting `rust` or `python` for the other pins.

| Implementation | Graph and layer boundaries |
|---|---|
| Go | `go list -tags=dev` with project and framework packages. The check protects the shared renderer as infrastructure and treats the output adapter as command code. On older revisions it protects the combined output package as infrastructure. Unclassified production packages block verification. |
| Rust | Cargo targets and the project's `[layers]` paths identify the application crates. The runtime belongs to infrastructure and the catalog adapter belongs to the command layer. The graph includes renamed, build, development and target-specific dependencies. |
| Python | Grimp, the import graph behind import-linter, follows imports from `framework` to `app.logic` and `app.commands`. |

A forbidden path in the original source fails the rule. A clean graph earns
credit only after the check detects both kinds of forbidden dependency
in disposable copies. The job log names each edge. Tool errors, missing
layers and missed controls leave the result unverified and fail the job.
This tests the pinned source. Runtime loading and enforcement on implementation
pull requests remain outside the scope of the graph checks.

### Directed dependencies

Run `python -m acceptance.infrastructure go --directed` for
[ARCH-002](../spec/01-architecture.yaml). Use `python` or `rust` in place
of `go` to check the other implementations. Each run follows direct and
indirect paths on the original source before injecting a dependency in
each forbidden direction. It must identify the exact pair of packages
for every injection. The ARCH-005 result alone cannot verify ARCH-002.

| Starting layer | Layers it must never reach |
|---|---|
| Infrastructure | Business logic, command, entry |
| Business logic | Command, entry |
| Command | Entry |

Verification also requires a path from entry to command. The Go check
includes the root program even when an attempted import creates a cycle.
Python follows package initialization and recognizes both `app.__main__`
and `__main__` when running `python -m app`.

In Rust, the `cli` binary must declare a normal, unconditional dependency
on the `commands` library. The probe checks the Cargo targets and tests
all six reverse directions, including dependencies on the executable.
For older revisions where one package handles both roles, Cargo exposes
three directions and can earn **partial** evidence. A forbidden dependency
on either layout fails. The report takes the scope from the run's result
steps. Missing or conflicting steps leave the requirement unverified.

### CLI framework isolation

For [ARCH-003](../spec/01-architecture.yaml), run
`python -m acceptance.cli_isolation go` from the spec root, or substitute
`python` or `rust`. The check prints each observed parser import or Cargo
dependency. It also follows local paths from business logic and shared
services. Entry can reach the parser through commands. A direct parser
import in a separately identifiable entry package fails the check.

| Implementation | What the graph can establish |
|---|---|
| Go | Only `cmd` and its `.ckeletin/pkg/output` command adapter may import Cobra and pflag. Only commands and entry may call the adapter. Older revisions that combine CLI wiring and JSON rendering can earn **partial** evidence. |
| Rust | Only `crates/commands` and `.ckeletin/catalog-clap` may depend on clap. The executable reaches the adapter through the command library. Older revisions with a combined CLI can earn **partial** evidence. |
| Python | The graph must locate argparse in commands. The check injects imports in the entry point, business logic, framework and public modules. Only a clean graph with all controls detected earns **verified** evidence. |

For Go, the adapter and each presentation package must import the separate
`.ckeletin/pkg/render` package. Its entire dependency graph must use the
standard library. The check injects both parsers into the renderer and
tests paths through the adapter from business logic, UI and rendering.
A [consumer test](renderer_test.go) runs against the same source revision.
It calls both JSON APIs and checks for one error document, one audit
record, the expected exit code and empty stderr. Upgraded applications
can keep older imports. This result covers the pinned reference project.

For Rust, the probe adds renamed, target-specific dependencies on clap
and checks paths through the adapter. It also builds the unchanged
executable with `cargo check --locked`, adds a direct clap import to
the entry file in a temporary copy and requires the compiler to report
an unresolved clap import (E0432) in that file. An unrelated compilation
failure cannot establish isolation.

The [probe](cli_isolation.py) names the parser libraries it recognizes.
It checks static imports and local dependencies at the tested revisions.
It cannot identify every possible parser or runtime import. Viper and
figment provide configuration and are allowed. A missing expected parser,
changed adapter, tool error or missed control blocks the job and leaves
the result unverified. Only a forbidden path on the original source
records a failure. The family report requires the matching result step
from this workflow attempt.

### Business logic isolation

Run `task test:consumers -- -k business_isolation` or
`python -m acceptance.business go` (also `python` or `rust`).
The [ARCH-004 check](business.py) inspects the business dependencies in
the pinned source, then plants a peer import and an external dependency
in disposable copies. Each control must identify the exact source and
target. The two controls run separately. Go and Python must also
pass their native checks before injection and after restoration.

| Implementation | What the check observes |
| --- | --- |
| Go | Read packages with the `dev` build tag and compare external imports against `go list std`. Inject imports from ping to dev and to Viper. Require `task validate:layering` to fail and name the injected file and dependency. |
| Python | Inspect static imports with Grimp. Each direct child of `app.logic` owns its submodules. Permit parent package initialization, framework services and the standard library. Run `python -m app --output json check` with nested coverage disabled. Require a failing exit and the exact diagnostic for each import. |
| Rust | Read production and build dependencies from Cargo, including aliases and target conditions. Exclude test-only dependencies. Introduce a second domain crate in a temporary workspace and detect a renamed peer and a renamed external crate under a Windows target condition. |

The Rust reference has one domain crate. The probe compiles a module
import inside it and confirms Cargo reports no new edge. This demonstrates
the limit of the crate check. The graph also cannot distinguish Serde
derives from behavioral use of Serde.

A forbidden dependency in the original source fails ARCH-004. An incomplete
graph, tool error or missed control stops the run without attributing a
violation. A clean run earns **partial** evidence in that workflow attempt.
The graph cannot establish whether features duplicate logic that belongs
in infrastructure. That decision needs design review. Runtime imports
and untested build configurations remain outside this check.

### Entry point minimality

Run `task test:consumers -- -k entry_bootstrap` or
`python -m acceptance.entry go` (also `python` or `rust`).
The [ARCH-006 check](entry.py) generates a project, adds customer and invoice
commands and checks that the entry file stays byte-for-byte unchanged.
Both commands must return 0 for a valid identifier and 42 for an invalid one.

The Go and Rust entry tests and Python's static quality gate inspect the
syntax of their own scaffold. Each must accept the original and reject
four separate edits. Two add a calculation or read an environment variable.
One changes the observed exit from 42 to 43. The last discards the result.
The process must then exit 0 with the original validation error still in
the JSON response and no diagnostic on stderr. The check restores the
source after each trial. The [enforcement comparison](../research/enforcement-choice.md)
explains why both status edits matter.

The result is **partial**. A reviewer still needs to trace what the startup
calls do and judge whether the entry is small enough to exclude from coverage.
A changed bootstrap can be legitimate. An unexpected shape, broken tool or
missed control stops the check and leaves the requirement unverified.

### Automated enforcement

The same trial challenges one decision under [ENF-001](../spec/02-enforcement.yaml).
If a guard rejects a changed exit expression, does it also reject an example
of that expression in a comment? Can the application still return 42 after
the source is restored? Both checks must pass. Python invokes the static
quality gate so removing the layer check from that gate cannot leave the
trial green. Rust also selects another binary source in Cargo while leaving
the original entry intact. The relocated exit call without a trailing
semicolon must pass and still return 42. Editing its status must change
the running program and trigger the entry diagnostic.

Only a successful current lifecycle job with both observation markers and
confirmed cases earns **Partial**. This establishes that a generated project
has an effective check for one decision. It does not show that every workflow
calls the check. Review the [three examples](../research/enforcement-feasibility.md)
and identify decisions missing from the audit, tools a project can reasonably
run and cases that still require design judgment. A passing trial alone cannot
give a Verified or Reviewed result for ENF-001.

### Package locations and public imports

Run `task test:consumers -- -k package_location` or
`python -m acceptance.package_location go` (also `python` or `rust`).
The [ARCH-007 check](package_location.py) walks the original source archive
before installing dependencies or building it. It compares exact directory
names, including files outside the build graph. Each native check must
pass on clean code and identify a planted root file, a lookalike directory
and a forbidden dependency in separate trials. After removing the controls,
run the native placement check again. A checker that keeps rejecting clean
code after restoration cannot verify the pin.

| Pin | What the check covers |
| --- | --- |
| Go | Allow framework tests under `.ckeletin/test/upgradecheck/`. Check root files and public paths into `internal/` in the dev graph. Plant a grouped raw-string import. Require the native validator to accept a clean progress helper before and after the graph and validator both identify its path to `internal/xdg`. Run the public printer with a caller-owned writer using only `pkg/` and module files. |
| Python | Check root files and static paths into logic, commands and the entry. Plant absolute and relative imports and a loose module. Call `surface()` with the full tree, then with just the app initializer and public package in an isolated interpreter. |
| Rust | Check Cargo member paths and framework fixtures. This pin has no public crate. Use temporary crates for both checks below. |
| Rust workspace | Run a public caller with an allowed helper, then route the helper through a renamed domain dependency. All three builds must run. The native workspace check must report `archsurface -> archhelper -> domain` only in the middle trial. This covers host dependencies within the workspace. |
| Rust manifests | Declare two temporary peers. The locked framework test must permit their relationship, reject a renamed Windows-only domain dependency in the provider and recover after removal. A separate checkout keeps that dependency throughout. Run the restored pair offline with a caller-supplied function. |

A misplaced file or a demonstrated private dependency in the original fails
the rule. A missed control, tool failure or inconclusive public call leaves
it unverified. For example, if the Python call succeeds in the full app
and fails in isolation because it needs `app.logic`, the result identifies
that dependency. A missing third-party module cannot establish it.
Run `python -m pytest tests/test_consumer_package_location.py` for both cases.

**Why exercise a caller?** [ARCH-001](../spec/01-architecture.yaml) describes
a reusable public library. A helper can hide a dependency from a checker
that inspects only its caller's imports. A runtime import can also evade a
static graph. Removing the CLI tests whether the example still works.
Keep the static checks too. A successful call can miss an unused import,
an unexecuted branch or another target platform. These examples do not
establish independence for every downstream library. See
[FB-033](../feedback/register.json) for the decision.

### Three-stream output separation

Run `task test:consumers -- -k shadow_logging` and look for `OUT-001`.
The [stream checks](streams.py) exercise every executable path in each
generated CLI in text and JSON modes. The [inventory](inventory.py)
assigns safe inputs to each path. Missing, duplicate or unfamiliar commands
stop the run. The runner never executes arbitrary catalog entries.

The fixture checks stdout and stderr **before** comparing the audit log.
A log can faithfully copy progress mixed into a result. Known results and
diagnostics have separate expectations. For dynamic text such as a catalog
or version, the fixture renders the expected text from the JSON response.
Each JSON invocation must produce one result on stdout, including failures.
Go shell completion delivers a native script in both modes.

| Demo | What the check separates |
| --- | --- |
| All three | Catalog and seeded customer list results go to stdout. Adding or validating `456` succeeds. Passing `bad` to customer add, customer validate or invoice validate exits 42 with a text diagnostic on stderr and empty stdout. |
| Go | `ping` sends progress to stderr. A readable configuration produces a report on stdout, including warnings or validation errors. The failure diagnostic goes to stderr in text mode. A missing file has no report. |
| Go artifacts | Compare inline Markdown with the saved document and check the save receipt. Compare Bash, Zsh, Fish and PowerShell scripts byte for byte with [direct Cobra output](consumer/reference/completion.go) without executing them. |
| Rust | Separate the first-run notice on stderr from each result, including `ping` and `version`. Match the notice to its own audit event. |
| Python | Check `hello`, `version`, `check`, `conform`, the local `release` verdict and an `update` dry run against a disposable checkout. |

A proven stream leak fails [OUT-001](../spec/04-output.yaml). A mismatch
with the audit file fails [OUT-004](#shadow-logging). An unfamiliar warning,
fixture change or interrupted run leaves the check unverified. Family health
requires a separate verification marker for each rule in the same workflow
attempt. Earlier samples of four record commands earn no catalog verification.
Coverage applies to these inputs at the pinned revisions. Other argument
combinations and optional diagnostics remain untested.

### Machine-readable output

Run `task test:consumers -- -k machine_mode` or, for one generated project,
`python -m acceptance.machine rust`. The [OUT-002 check](machine.py) reads
the command catalog and compares its executable paths with [explicit test
cases](inventory.py). A missing, duplicate or unfamiliar command stops the check. The
runner never turns an arbitrary catalog entry into a shell command.

Every demo includes `catalog`, `customer add`, `customer list`,
`customer validate` and `invoice validate`. The commands that accept an ID
run with both a valid ID and a rejected one. A rejected ID must exit 42.

| Demo | Additional JSON commands | Special handling |
| --- | --- | --- |
| Go | `ping`, `docs config`, `config validate` | Check the declared `completion` exception and inspect the Bash artifact without executing it. |
| Rust | `ping`, `version` | Use the environment prefix assigned by the initializer. |
| Python | `hello`, `version`, `check`, `conform`, `release`, `update` | The release gate only reports its local subject. The updater runs a dry run against a disposable checkout. |

The check requires one JSON result and compares its status with the actual
process exit. It rebuilds each demo with text and JSON defaults. With both
a successful list and a failing validation, it checks the default, file,
environment and explicit flag individually and in conflict. A malformed
configuration file exercises the error path with a known environment
preference and with explicit flags in both directions.

Verification covers these catalog paths at the tested revisions. It does
not certify every argument combination or application built from the
scaffolds. Pre-command parser exits follow the [parser boundary](../spec/04-output.yaml).
A new diagnostic on stderr stops the check for investigation. Silence in
machine mode is a SHOULD. A build failure or an unexpected fixture response
leaves OUT-002 unverified. A demonstrated mode, status or exit violation
marks it failed. Envelope schema coverage is tracked separately under OUT-003.

### Standardized output envelope

The same invocation runs the [OUT-003 check](envelope.py) on every JSON
response above, including catalog discovery and failures after dispatch.
It compares `command` with the full path invoked, so `customer validate`
and `invoice validate` cannot both report `validate`. The path excludes
the program name and arguments. Parser exits before dispatch and the Go
completion script are outside this check.

Every envelope must include `status`, `command`, `data` and `error`.
Success requires `"error": null`. Failure requires `"data": null`.
The check leaves payloads and extra fields open. Structured errors need a
nonblank `message` and an explicit `code`, which may be null. The check
compares codes when the same failure repeats across mode settings.

Family health credits OUT-003 separately from OUT-002. A complete run with
structured errors earns verification. A permitted bare error string limits
the result to partial evidence. An observed envelope violation fails OUT-003.
An interrupted run or ambiguous evidence leaves it unverified. These results
cover the generated commands at the pinned revisions. Code stability across
releases and the quality of error messages still need separate review.

### Shadow logging

The [OUT-004 check](shadow.py) uses the [same inventory](inventory.py)
as machine mode. It includes every executable path in the generated catalog,
including Go shell completion. Run `task test:consumers -- -k shadow_logging`
or, on Unix, `python -m acceptance.shadow go`. Replace `go` with `rust` or
`python` for the other CLIs. Search the Linux consumer job log for `OUT-004`.

Each invocation gets a fresh audit destination. The Go and Python demos
set an explicit file outside the project. Rust uses an isolated config
directory. This tests delivery and startup failure. Test the default
location separately with overrides removed and a read-only caller directory.

The check compares delivered
text and JSON with timestamped, levelled records for the invoked command.
It matches diagnostics to failure records and tests exit 42. A pipe with
no reader forces a write to fail. The log must never claim that write
succeeded. Output delivered to the other stream still needs its own record.
Blocking the log destination must produce a structured error and a normal
nonzero exit on every command path.

| Demo | Additional observations |
| --- | --- |
| Go | Match the `ping` status and result separately. Reassemble long output at UTF-8 byte offsets. Check valid, warning, invalid and missing files with `config validate`, including reports under `error.details`. |
| Go artifacts | Compare the destination, format, byte count and SHA-256 digest with inline and saved Markdown and with Bash, Zsh, Fish and PowerShell scripts. The shell scripts are never executed. |
| Rust | Match the first-run status notice to its own event, including the `ping` and `version` commands. |
| Python | The caller's log must contain only the result of `check`, even when that command runs nested CLI tests. The local release verdict and updater dry run use disposable sources. |

[FB-021](../feedback/register.json) distinguishes parser exits from command
execution. In both output modes, the suite runs built-in help, an invalid
flag and the Go and Rust version flags. It checks that no log appears at a
fresh destination, that an existing command log stays byte-for-byte intact
and that blocking the destination leaves stdout, stderr and exit status
unchanged. The Rust and Python `version` subcommands take the command path.
Their output must match the audit data and a blocked log must produce an
error. Search the consumer job log for `FB-021` to see each case.

Family health requires the completed catalog check and its own verification
marker. An observed mismatch fails OUT-004. Incomplete runs, earlier samples
and ambiguous evidence earn no verification. The result covers the generated
commands and cases at the pinned revisions. It leaves other argument
combinations, optional notices and downstream applications untested.

### Output isolation from business logic

Run `task test:consumers -- -k output_isolation` or
`python -m acceptance.output_isolation go` (also `rust` or `python`).
The [OUT-005 check](output_isolation.py) builds a disposable project from
each candidate pin. Small [drivers](consumer/isolation) call the business
functions without dispatching a command. They check return values and
rejected inputs. The process must finish successfully with empty stdout
and stderr. Build output is captured separately.

| Demo | Direct calls | Native check |
| --- | --- | --- |
| Go | Run ping with valid and invalid colors, record progress through an injected reporter, then add, list and validate customer records. Send the logger to a separate discard sink. | `task validate:output` |
| Rust | Call domain ping, format its result and a customer record in memory, and validate good and bad IDs. | `cargo clippy --locked -p domain --lib` with the crate’s print lints |
| Python | Call the greeting and add, list and validate records using the generated environment. | `framework.checks.layers.direct_writes` |

The runner injects a stdout write on success and a stderr write on invalid
input, one at a time. Each control must produce the exact expected line
on just that stream and trigger a native diagnostic at the inserted file
and line. The runner restores the original file after each control.

Only output from a successful, unmodified business run fails OUT-005.
A build error, unexpected return value, missed control or unrelated lint
failure stops verification. Family health also requires the same job’s
verification of stream separation, mode selection and audit delivery
(OUT-001, OUT-002 and OUT-004). Those checks exercise the CLI with its
renderer in place.

Evidence covers the listed calls and native rules at the tested revisions.
It cannot rule out every indirect write, renamed function, conditional
path or future application. Go’s allowlist includes terminal detection and
the default progress handler. The ping driver checks the reporting boundary
with an in-memory recorder.

### Build identity

For [CKSPEC-OUT-006](../spec/04-output.yaml), the Linux consumer job compares
the generated CLI's text and JSON with independent inputs. Go uses a local
version tag and the UTC time window around `task build`. Rust and Python use
the package version and commit date. Each case checks the actual commit,
including the abbreviated identifier in Rust, and the reported tree state.

The same project runs clean, with an untracked file, with an edit to a tracked
file, and after restoring the file. Keeping build artifacts between runs
exposes stale metadata. Removing Git metadata must leave explicit unknowns
for unavailable fields. Python also runs without its version file.
These observations cover the generated demo at the pinned revision. They
do not qualify release binaries or other platforms.

Run one case with `python -m acceptance.build_identity go`, replacing `go`
with `rust` or `python` as needed. Only an observed mismatch records a
violation. A setup or build failure leaves the requirement unverified.

### Changelog review

**CL-001 · Which history governs corrections?** Family health checks for a
readable, nonempty root `CHANGELOG.md`. A missing, unreadable or blank file
fails even if another directory contains a copy. Success verifies presence.
The overall result stays partial until someone traces the maintenance
practice, for example by following a correction through to the root file.
A generated history can qualify. Compare the records when they disagree.
A release page can add instructions and a tag can predate a correction.

To record that judgment, use the optional top-level `changelog_authority`
object in the [feedback register](../feedback/register.json). Under `go`,
`rust` or `py`, use the four fields below for the authority review,
plus `pin` (the full implementation commit) and `authoritative` (a boolean).
The reference should show which record takes precedence. A matching true
decision gives reviewed and false gives failed. A stale or incomplete
decision leaves authority unverified. A change to the pin or file requires
fresh evidence. This review gives no credit for wording.

**CL-006 · Who reviewed the release text?** For a readable draft without
current review, the HTML links to the file at the tested pin. The JSON
includes its SHA-256 digest so a reviewer can identify the exact bytes.
Neither counts as approval. Before releasing, have a person read the final `CHANGELOG.md`. They may
approve it without edits. To include that review in family health, record
it in `changelog-review.json` at the implementation root. Supply these
fields only after the actual review.

| Field | Value |
|---|---|
| `reviewer` | Human reviewer’s name or account |
| `reference` | Link or identifier for the actual review record |
| `reviewed_on` | Calendar date in YYYY-MM-DD format |
| `sha256` | Lowercase SHA-256 of the entire reviewed `CHANGELOG.md` file |

Use `shasum -a 256 CHANGELOG.md` to identify the reviewed bytes. After any
change, get fresh review. The checker validates the record and digest.
If the file is missing, blank or unreadable as UTF-8, CL-006 stays
unverified even when the digest matches. CL-001 reports the file problem.
It cannot authenticate the reviewer or judge whether the review was thorough.

## Running the tests

Use a Unix environment with Git, curl, rsync, Python 3.14 and the language tools
for the selected cases. The workflow pins Go 1.26.12, Task 3.51.1, yq 4.44.6, goimports 0.45.0,
Semgrep 1.161.0 for the Go patch gate, gotestsum 1.13.0, gocovmerge b5bfa59ec0ad, Rust 1.96.0 (with Clippy,
rustfmt and llvm-tools-preview), just 1.52.0, cargo-deny 0.19.8 and
cargo-llvm-cov 0.8.7.
The generated applications install dependencies and Rust runs its complete
project checks in multiple clean builds. Allow time and disk space for these.

```sh
task test:consumers
task test:consumers -- -k go
task test:consumers -- -k rust
task test:consumers -- -k python
```

The [source pins](consumer/sources.json) are full GitHub commit IDs. The runner
fetches the corresponding source archives. Set `CKELETIN_ARCHIVES` to a trusted
local directory to reuse files named `<commit>.tar.gz`. The runner checks each
archive's commit label and root directory. Set `CKELETIN_PYTHON` to choose the
interpreter that creates the generated Python application's environment.

The [spec workflow](../.github/workflows/consumer-acceptance.yml) runs the pinned
matrix when the suite or the relevant requirements change. Advance `latest`
to the commit of a published release and `next` to the qualified candidate.
The two can coincide. The Rust and Python fixtures then import a distinct
local commit of the same tree and verify both the tree and recorded revision.
Keep the older pins as migration cases.

For implementation PRs the [composite action](../.github/actions/consumer/action.yml)
archives the exact checked-out head. The runner rejects a different commit and
overrides only the selected implementation's `next` pin for this process. To
reproduce a run locally from the spec directory, use the full commit ID.

```sh
python -m acceptance.candidate peiman/ckeletin-go "$HEAD_SHA" /path/to/ckeletin-go
```

The full candidate suite includes build identity, stream separation, machine mode, output envelopes and shadow logging. Native mode only runs the
platform demo. Upstream workflows select the action by commit. Applications do
not need to run the family matrix.

## What must survive

The demo saves customer `123`, lists it from a new process and exposes
`customer validate` and `invoice validate`. The catalog and envelopes must
identify both full paths. An invalid ID must return one error envelope on
stdout, leave stderr empty and exit with code 42. A project default selects
JSON without a flag.

The runner adds staged and unstaged versions of one file and an untracked
draft. It compares HEAD, index entries, file contents, modes and symlink targets
through dry run, compatibility check, refused updates, installation, replay and
failure recovery. It excludes Git internals, Cargo build output and the Python
virtual environment. A successful update may change only the adapter's listed
paths. The test checks the actual commit for unrelated changes, including files
already staged. The Python consumer explicitly commits the reviewed update.

The temporary upstream creates three synthetic versions. Before `0.9.1`, both
repositories commit a development marker. `0.9.1` replaces it upstream. Only
when the consumer restores the original framework may the update install the
new marker.
During `0.9.2` the test stops the updater after framework replacement and before
the commit or import record. It verifies all unrelated work before restoring
only the affected framework from the previous commit (Go and Rust) or the
saved `previous` directory (Python). It checks the original index, files, HEAD
and running application again. This exercises one precise interruption point.

Version `0.9.3` deliberately fails to compile. Preview and installation
request the same commit and must fail with the planted diagnostic. A signal
or an installation receipt for another revision gives no credit. Go must
stop before replacement. Rust must roll back the framework and lockfile.
Python must stop in its compatibility check. Each project must retain its
files, index entries and HEAD and pass the same customer checks again.

## Released consumers

The Go same-version test preserves the refusal and the application files.
The direct update tests isolate whether a candidate builds against an old app.
They omit the intervening upstream commits, which matter to the old updater.

In public history, Go frameworks 0.2.20 through 0.2.22 each changed after
their tag but before the next version bump. The old updater compares against
the last upstream commit carrying the installed version. Even a fresh scaffold
from the tag can therefore stop with `local_difference`. The history tests
insert those commits using the `before_021`, `before_022` and `before_023` pins.
They require both compatibility and apply to stop without changing the app.

Only the disposable history demos opt into replacement. The test verifies
the entire framework tree against the initialization commit and checks that
the working tree and index are clean. It then verifies the migration, the
saved customer and a second update without an override. A clean working
tree alone cannot rule out committed changes. For an existing application,
read the [v0.14.0 migration notes](https://github.com/peiman/ckeletin-go/releases/tag/v0.14.0)
before deciding whether to replace the framework.

The Rust v0.3.0 application constructs catalog and logging structs whose fields
changed. The old updater reports a rollback but can regenerate `Cargo.lock`.
The [migration test](released.py) verifies the framework rollback, restores
the saved lockfile when needed, and builds the old application with `--locked`.
It then explicitly updates the application's struct initializers, CI temp
prefix, workflow checks and checksum file before retrying. These changes are
specific to the stock demo. Review your own application code and CI policies
when adapting the example.

The [downstream tests](downstream.py) compile each pinned Rust workspace
with its original lockfile. The v0.2.0 example needs a configuration prefix,
an explicit file logging policy and project defaults. The ioguard fixture
needs a project defaults file. Muster needs the newer catalog fields and
logging policy. The tests apply these changes to copies, snapshot application
files, install the candidate and verify a second build with the resulting
lockfile frozen. These are build checks. The demo covers runtime behavior.

To check another project privately, start with a disposable copy and run
`cargo check --workspace --locked`. Record the original commit and lockfile.
Apply any necessary migrations explicitly in the copy, then replace only
`.ckeletin/` with the candidate. Review changes to the lockfile after
`cargo check --workspace` and rerun with `--locked --all-targets`. Keep
project sources and build logs local.

These are consumer tests. They do not issue releases, change specification
requirements or register an implementation as conformant.
