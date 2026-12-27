# FB-041 · What does a successful compatibility check establish?

**Discussion draft.** [UPD-002](../spec/07-framework-updates.yaml) in 0.20.0
still governs conformance. This proposal changes no requirement or grade.

A maintainer wants to know whether a particular framework revision works
with the project they have now. A successful build can miss a required
generator. Even when preview and update agree, both can have tested the
wrong copy of a policy.

## Proposed addition to UPD-002

> The compatibility check MUST exercise the preparation and validation
> required by the selected update, including the project checks selected
> for it, against one resolved candidate.
>
> In preview and replacement, the updater MUST supply these steps with
> that candidate and the effective project inputs specified by the update
> contract. If a required input is unavailable or cannot be reproduced,
> the updater MUST identify the limitation and withhold success.
>
> The preview MUST leave the project's files, recorded framework revision
> and pending changes as it found them. It MUST report compatibility
> when all required steps succeed on the intended inputs and the original
> state is preserved. The updater MUST NOT report success for either
> operation if a required step fails, is skipped or cannot run.
> It MUST distinguish an incomplete check from a check that ran and
> rejected the candidate.

The existing restrictions on replacing local changes still apply.
A dry run remains a separate operation.

The update contract includes the inputs the implementation promises to
carry and those the project selects through its supported configuration.
A copied input must have the same meaning for the check as at its source.
That can include absence, local edits, staged content or permission to
execute a helper. An optional input may be absent. A supported override
that exists cannot silently disappear. No particular storage system,
directory structure or command is required.

The same initial inputs and the same earlier steps are the comparison
point. A generator may produce files needed by a later check. A project
command that rewrites its own policy can still mislead its reader.
Projects should keep policy inputs separate from generated output. The
updater cannot infer a dependency the project left outside the supported
inputs or establish that arbitrary project code implements the right rule.

A positive result describes the revision checked. Resolve a moving
reference again for a later invocation and apply the result only to the
revision it covers. A change of revision or input calls for fresh evidence.
Preview need not attempt a real write, a commit hook or recovery from an
interrupted installation. A failure during those operations still belongs
in the update result.

## How to challenge the wording

Use a disposable consumer with a working baseline. Select one exact target.
Observe what the check reads, run the preview, then try the actual update.
Compare the original and resulting project state, including pending work.
Change one factor and restore it. A failure for the wrong reason supplies no
evidence for the intended refusal.

| Experiment | Expected interpretation |
| --- | --- |
| The app builds, but preparation lacks a required dependency or a second build target is broken. | Withhold compatibility. A smaller successful build is insufficient. |
| A valid application has no project registrations. | Accept an empty set when supported. Keep rejecting a malformed registration. |
| The selected project check rejects an otherwise buildable candidate. | Respect its veto. Changing only that policy should let the same candidate pass. |
| An input has different pending and committed values. Both happen to allow the update. | If the contract supplies the pending value, substituting the committed one is a defect even with equal exits. |
| A declared executable becomes ordinary data in both copies. | Reject the substitution. Run the reader independently on the original input to expose the shared error. |
| A required input is missing, an optional file is absent, or a project forgot to select an external policy. | Identify the missing requirement. Permit an intentional default. Record an incomplete project declaration separately. |
| A project step changes a policy, another reads it, then a third restores it. | A final file comparison misses the change. Find which step wrote it before attributing the result to the updater. |
| A generator and a consumer share a temporary output. | Preserve the dependency. A fresh copy per command can break a working sequence. |
| A commit hook alone refuses the installation. | Report the update failure separately. It does not invalidate completed compatibility checks. |

## What changed during review

Matching exit codes would have accepted two checks that both lost the
same execute permission. It would also have rejected a valid preview
when a later commit hook failed. Requiring only that a preview avoid
false success would let a tool refuse every candidate. Keep a working
control alongside each refusal.

A project can leave its original files intact while testing changed values.
Compare the input as delivered by the updater with what the check reads.
When those values differ, identify the intervening step. Checking only at
the end misses a project step that writes, reads and restores a policy.

## Evidence and open question

- [Go preparation](https://github.com/peiman/ckeletin-go/pull/308) and
  [optional registrations](https://github.com/peiman/ckeletin-go/pull/310)
  distinguish missing prerequisites from valid absence.
- [Rust workspace validation](https://github.com/peiman/ckeletin-rust/pull/187)
  and [staged inputs](https://github.com/peiman/ckeletin-rust/pull/188)
  distinguish the steps that ran from the values they read.
- [Python executable inputs](https://github.com/peiman/ckeletin-py/pull/56)
  exposed an error common to both copies. The installed updater performs
  the check, so a fix in the incoming revision cannot protect the transition
  that installs it.

The [shared checks](../acceptance/README.md) exercise selected failures.
They cannot by themselves establish that every promised input or every
required command was covered. Before adoption, can a maintainer identify
the supported inputs and required steps from each project's documented
update contract well enough to design a failing control independently?
Keep that review separate from the observed result.
