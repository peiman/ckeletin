# When can one safeguard replace another?

[ENF-002](../spec/02-enforcement.yaml) recommends the strongest feasible
mechanism. The [previous trial](enforcement-feasibility.md) found ways to
automate three decisions. Could we move each check earlier and retire the
existing one? A developer should be able to change a command without
silently breaking a caller or having to undo a harmless edit.

**Prediction.** A compiler should catch a dependency that is unavailable
to the executable. It may still accept a valid value used for the wrong
purpose. Try a second way to cause the same harm, keep a legitimate case
and observe what reaches an existing project.

## Can a script trust the process exit?

On [Rust d0363b28](https://github.com/peiman/ckeletin-rust/tree/d0363b28),
run `cargo check --locked -p cli --bin ckeletin-rust` and
`cargo test --locked -p cli --test entry_boundary`. Build the binary and
compare `--no-audit --output json ping` with the same invocation using
`--config` and a missing file before `ping`. They exit 0 and 1.

- Referencing `clap::Command` in the executable stopped compilation.
  After adding the dependency and updating the lock, compilation succeeded.
  The dependency test still caught the architectural change.
- Adding one to the command result compiled and changed the exits to 1
  and 2. A prototype returning a typed `ExitCode` prevented that addition.
  Discarding the result and returning `ExitCode::SUCCESS` still compiled.
  The missing file produced an error response with exit 0.
- Removing just the final semicolon preserved the responses and exits.
  Formatting accepted it. The entry test rejected it. The
  [Rust correction](https://github.com/peiman/ckeletin-rust/pull/202)
  accepts either spelling. Existing applications own this test.

Keep the dependency boundary and the entry test. The [shared trial](../acceptance/entry.py)
now checks that the process really reports success for an unchanged
validation error in the deliberately broken program. It separately asks
whether the native check detects that change.

## Can a valid key give the wrong answer?

On [Go c84ed420](https://github.com/peiman/ckeletin-go/tree/c84ed420),
set `CKELETIN_GO_APP_PING_OUTPUT_MESSAGE=DemoXY`. In `cmd/ping.go` read
`config.KeyAppPingOutputColor` in place of `config.KeyAppPingOutputMessage`.
The build and `task validate:constants` passed. The command printed
`Pong! white`. Run `go test -count=1 -run '^TestPingCommandFlags$' ./cmd`
to see the existing test catch the wrong message with its own inputs.

A private prototype with generated key constructors and a private field
rejected misspelled strings but accepted the wrong registered key and an
empty token. It required changing the helper and eight application calls.
A framework-only replacement could deliver the literal check but left
those callers untouched. Keep the command test alongside the validator.

## Can an isolated render replace static analysis?

On [Python dade2761](https://github.com/peiman/ckeletin-py/tree/dade2761),
load `app.logic.greeting` in `framework/output.py` by direct import, a fixed
string or a computed name. Try each on import and in a branch the catalog
does not exercise. Also try a computed name while rendering the catalog.
Compare the static gate with rendering in a separate interpreter containing
only the six runtime files. With the application present, the integrated
preview accepted all seven edits.

| Planted edits | Static gate caught | Isolated catalog caught |
| --- | ---: | ---: |
| On import | 2 of 3 | 3 of 3 |
| In the uncalled branch | 2 of 3 | 0 of 3 |
| During catalog rendering | 0 of 1 | 1 of 1 |

A consumer compatibility check that ran the isolated renderer stopped
the broken catalog update before replacement. A standard-library target
passed. Keep static coverage of uncalled code. Exercise independent use
before replacement where the consumer relies on it.

## Decision and open question

These were targeted macOS trials with Go 1.26.12, Rust 1.96 and Python
3.14.10. They show immediate adoption costs. They cannot establish
long-term maintenance cost or when contributors actually run a check.
Changing a declared level can clear a feedback prompt without changing
the check. The [generator trial](../acceptance/feedback.py) tests that
reporting behavior. A reviewer still owns the feasibility judgment.

[FB-046](../feedback/register.json) proposes the following wording for
discussion. Spec 0.20.0 remains the basis for conformance.

> For each checkable part of a decision, implementations SHOULD prefer
> the earliest reliable enforcement that preserves legitimate use. Prefer
> making violations impossible when feasible. Before replacing a safeguard,
> demonstrate that the alternative protects the same behavior and identify
> any remaining gaps.

**Process review.** Keep the second failure when it tests a different
assumption. The arithmetic example alone made the typed return look
sufficient. Compare timing only for alternatives protecting the same cases.
On the next proposed replacement, ask whether one check can be removed
without losing either refusal or inconveniencing an existing application.
A successful substitution would tell us more than another example of
complementary checks.

## Does an earlier check protect the same behavior?

Codex repeated the [launcher trial](../acceptance/entry.py) on generated
demos from Go c84ed420, Rust 29f2964b and Python dade2761. Run
`go vet .`, Clippy on the demo binary with `--no-deps -- -D warnings`,
or Ruff on the entry file with `--select E9,F,B`. Each caught a missing
function. Each accepted a harmless comment and two harmful changes.
Incrementing a failed command's exit changed 42 to 43. Discarding it
returned 0. The error JSON stayed identical. The existing launcher checks
detected all six changes and accepted restoration. Keep those checks.

A separate Python experiment removed one call from
`find_layer_violations` at a time. With `business_imports` disconnected,
the ARCH-004 command probe rejected the missing diagnostic. With
`import_contracts` disconnected, the static check missed a framework
import of `app.logic.greeting`, while three callers of the same helper
in the full test suite still rejected it. The customized demo retained
customer 456. The ARCH-005 graph still detected both forbidden paths.
That graph establishes a property of the source. It cannot certify
the wiring of a specific command.

For ENF-002, agreement between the numbered text and the schema is
independently testable. Removing `ci` from the schema previously removed
its own test. Duplicating it disappeared in a set. Compare the raw values
with the rule before the generator trials. This leaves both the accuracy
of each label and the strongest feasible mechanism open to review.
[FB-047](../feedback/register.json) records how a retired label passed
local generation despite being rejected at the family boundary.
