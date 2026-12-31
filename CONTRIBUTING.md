# Contributing — the spec feedback cycle

Treat each requirement as a [hypothesis](principles.md#10-feedback-cycle).
A passing check tells us what the implementation did. We still have to ask
whether the rule protects the people who use the software.

## Review a requirement

Before starting, check what the last review of this rule asked us to try.
Record the outcome in the pull request or existing feedback entry.

1. **Predict.** Name the user, the harm the rule should prevent and a
   result that would change your mind. Could an implementation obey the
   rule and still cause harm? Could a simpler approach protect the user
   while breaking the rule?
2. **Try the counterexample.** Use the smallest realistic case. For an
   executable rule, run a working case, introduce a violation, check the
   reason for refusal and restore the working case. For a judgment call,
   compare real examples with the reviewer. For a shared contract, compare
   Go, Rust and Python. Include a downstream application when the impact
   appears there. Record which cases you actually tried.
   When replacing a safeguard, try a second way to cause the same harm
   if it challenges a different assumption. Compare what each check
   catches, which legitimate edits it accepts, when it runs and whether
   existing projects receive it. See the [enforcement trial](research/enforcement-choice.md).
3. **Decide what needs to change.** Separate the rule, the implementation
   and the way we measured it. Explain why the evidence supports keeping,
   revising or retiring the rule, or what remains undecided. Follow the
   [feedback process](#how-feedback-flows) for proposed spec changes.
   Report conformance against the current rule while a proposal is open.
4. **Verify and preserve the lesson.** Link the revision, command, result
   and remaining gap. Make demonstrated regressions executable wherever
   feasible. Keep known violations visible. Pair partial checks with the
   review they need. Record who made each judgment, what they examined
   and why. Leave pending reviews explicit. See [evidence statuses](acceptance/README.md#reading-the-evidence).
5. **[Review the process](#review-the-process)** before closing, even when every check passed.

For example, [OUT-004](README.md#follow-one-rule-from-spec-to-test) protects
the accuracy of the audit log. Blocking the log exposed a competing need.
People still need help to fix a broken configuration. That observation
changed the scope of the rule. A stricter logging check alone would have
made the experience worse.

## Review the process

Compare your prediction with what happened. Which step changed the decision?
What could still slip through? Did we reject a valid solution, repeat work
or spend time on a check that added no information?

Close with a short note in the same record. Say what to **keep, simplify,
remove or add** and why. Keeping the process unchanged is a valid outcome.

If a change looks worthwhile, leave one experiment for the next relevant
case. Say what improvement you expect and which protection must survive.
Link it from the handoff so the next contributor can find it. At that
iteration's close, use the result to adopt, revise or drop the change.
One review per iteration is enough.

For example, [ENF-005](acceptance/completeness.py) checks that the generator
refuses an incomplete mapping. The check recognized a simulated
refusal saying `unmapped requirements: CKSPEC-AGENT-001`. Changing only the
wording to `missing requirement: CKSPEC-AGENT-001` left it inconclusive.
The [rule](spec/02-enforcement.yaml) doesn't prescribe English wording.
Keep the check for a specific cause. On the next diagnostic change, try
both messages and an unrelated tool failure.
A better check would recognize both refusals and give the tool failure no credit.

## How feedback flows

Anyone can report a problem, including downstream users. Link a small
reproduction and the decision in the [feedback register](feedback/register.json).

1. **Intake** — use the existing fields
   `{id, reporter, spec_rule, summary, status, decision, rationale}`.
2. **Triage** — real gap, misunderstanding, or out of scope?
3. **Decide** — choose `update`, `discuss` or `reject` and explain why.
4. **Implement** (if `update`) — edit the spec YAML under `spec/`, bump
   `spec_version`, regenerate `spec/requirements.json` (`task generate:requirements`), and record the change in `CHANGELOG.md`.
5. **Verify** the updated mappings and run the relevant consumer scenarios.
   Record the gap if a check cannot establish a requirement. Keep human
   review separate even when every executable check passes. Finish with
   the [process review](#review-the-process).

## Enforcement

Run `task check` and `task test`. The feedback check rejects undecided
reports and incomplete declarations. Each consumer must publish every ID
from the current manifest with the correct version and content digest.
When an implementation changes a published declaration, include the
[corresponding snapshot update](#conformance-drift) in the same delivery.

Changes to the report contract must keep the declaration and execution
results separate. For a new observation, specify the revision, the check
or review and any uncovered behavior. Add a negative test that removes or
invalidates the evidence. See [family health](acceptance/README.md#qualification-and-family-health).

The optional [muster example](https://github.com/peiman/muster/tree/main/examples/ckeletin-feedback)
shows how to read the same records from a shell check or a readiness view.
People and agents use the same register.

```sh
cargo install --git https://github.com/peiman/muster muster
muster readiness
muster readiness --output json | jq .
```

## Writing a check

When you add a gate or validator (like `scripts/check_feedback.py`), its tests
must cover the **adversarial-input matrix**, not just the happy path:

- malformed input (bad JSON/YAML, truncated), missing input (absent file/key),
  wrong-type input (a scalar where a mapping is expected), and empty/null;
- **the false-pass** — does it stay green when it should go red? For a gate this
  is the load-bearing test: a gate that can't go red is worthless (an empty
  conformance report must NOT read "all met");
- **clean failure** — every bad input emits the check's own diagnostic and a
  non-zero exit, never a raw traceback.

`scripts/check_feedback.py` + `tests/test_check_feedback.py` are the worked
example: every failure mode is tested, and the gate is self-sufficient — it
cross-checks the spec's own requirement IDs rather than trusting an upstream step.

## Conformance drift

Run `task check:conformance` to compare the committed snapshots with the
published declarations on each implementation’s `main`. The [daily check](https://github.com/peiman/ckeletin/actions/workflows/refresh-conformance.yml)
runs the same comparison at 06:00 UTC and on request. It has read access
only. A changed fetch date alone is harmless.

- **Drifted or new.** Inspect the listed requirements and fields. Trace the
  change to the implementation revision. If a declaration is wrong, correct
  it at the source. If the requirement itself looks wrong, use the feedback
  cycle. A change to a declaration alone earns no execution credit.
- **Malformed or unreachable.** Check the published report, its referenced
  files and the availability of the source archive. Resolve the cause and
  repeat the comparison before refreshing anything.

For an intended change, refresh the affected snapshot in the spec checkout.
For example, after checking the Go publication, run
`.venv/bin/python scripts/aggregate_conformance.py --impl ckeletin-go --strict`.
Use `task generate:conformance` when all three updates are intended. Review
the diff and explain it in the spec PR. Check whether the implementation
[pin and qualification](acceptance/README.md#qualification-and-family-health)
also need updating. Run `task check`, `task test`, `task check:conformance`
and the relevant consumer cases.

After merge, run **Conformance drift** on the spec’s `main` and confirm all
three reports match. A passing build alone leaves the drift check unresolved.
