# Which decisions can a tool enforce?

[ENF-001](../spec/02-enforcement.yaml) asks for automation wherever
feasible. [FB-045](../feedback/register.json) raised a practical question.
If a check misses something today, how do we tell whether to build a better
check or leave a decision to a reviewer?

Three agents tried one example per language on the 0.20.0 references.
The family check independently challenges a decision common to all three.
These observations do not constitute a human review of the inventories.

## Go · A command silently ignored a setting

At [d2214a57](https://github.com/peiman/ckeletin-go/blob/d2214a57/cmd/ping.go),
run `ping` with `CKELETIN_GO_APP_PING_OUTPUT_MESSAGE=DemoXY`. In the call
to `getConfigValueWithFlags`, replace `config.KeyAppPingOutputMessage` with
`"app.ping.output_messge"`. The command still exited 0 but the message
was empty. Both `task validate:constants` and `task validate:config-consumption`
accepted the change. Regeneration correctly detected a stale generated file.

A Semgrep prototype rejected an unrelated local function and missed a
parenthesized call. The Go parser distinguished both. The framework's
`task validate:constants` now rejects direct literal keys at the helper
call in production command files. A flag name can still be a literal.
A variable or a different registered constant could select the wrong
setting. Keep a command test that checks the actual override.

## Python · Importing an application from its framework

At [de3fc2e4](https://github.com/peiman/ckeletin-py/blob/de3fc2e4/framework/checks/layers.py),
place `import app.logic.greeting` in a framework module. The static dependency
check rejected it. Calling `importlib.import_module("app.logic.greeting")`
instead reached the same module and passed. For each case, run
`framework.checks.layers.import_contracts(Path.cwd())` and execute the
probe in the project environment. Restore the module between cases.
The full application check ran separately before and after the upgrade.

A syntax check can recognize fixed names in direct calls and imported aliases.
A function parameter named `import_module` might be a different loader.
The checker leaves competing bindings and computed names for review. A
prototype that confused bindings would have rejected legitimate code.

## Rust · Checking the wrong executable

At [a996853a](https://github.com/peiman/ckeletin-rust/blob/a996853a/crates/cli/tests/entry_boundary.rs),
copy `crates/cli/src/main.rs` to `src/application.rs` within the same crate.
Set `autobins = false` under `[package]` and change the binary path to
`src/application.rs`. Keep the old file. Change the status in the selected
file by adding 1 to the result of `commands::run`. Run
`cargo test --locked -p cli --test entry_boundary`, then build and invoke
the executable with `--no-audit ping`. The old test passed while the
binary returned the wrong status. A version request can exit before the
entry forwards the result.

Cargo metadata identifies the selected source. The guard can accept a
legitimate move and reject work added to the active entry. Extending an
arithmetic ban into command code rejected a presentation width calculation
and still missed a delegated tax calculation. Review where that work belongs.

### Existing projects

The Go trial prepared a framework replacement in a generated project.
All 224 project files were preserved and the new validator caught the
mistyped key. This was a rehearsal without a release version change.
The Python updater installed the guard and preserved 59 project files.
The same fixed-name import passed before the update and failed afterward.

Rust's entry test belongs to the application. In a generated project from
a996853a with customer and invoice commands, replacing only
`crates/cli/tests/entry_boundary.rs` caught the relocated status edit.
Reverting the test reproduced the miss. The other 139 files kept their
contents and modes. Customer 123 was still listed. Compare any local
changes to the test before adopting the new target selection.

## What the family check can establish

In a generated project, the [entry trial](../acceptance/entry.py) runs a
real command before, during and after a status change. The native guard
must reject the change, accept the edited expression in a comment and
accept the restored source. Rust also exercises the alternative Cargo path.
Removing the entry check from Python's layer gate left the old trial green
because it called the helper directly. Calling the static gate exposed the
disconnection. In Go the focused entry test missed an extra root file, but
the package validator already rejected it.

Keep testing both a mistake and a legitimate alternative. A tool can verify
a concrete part of a decision even when it cannot decide the whole question.
A reviewer still needs to challenge missing decisions, assess the cost of
stronger checks and confirm which checks developers actually run.
