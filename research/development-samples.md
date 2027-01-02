# What does one passing change tell us?

[TEST-001 and TEST-004](../spec/03-testing.yaml) protect two different
moments. Before implementation, a meaningful failure shows the test can
detect the defect. At commit time, a working change should carry its
regression test so a maintainer can bisect the history.

**Prediction.** If the test is relevant, exercising the fixed behavior on
the parent should reveal the intended problem. The same check should
pass at the commit containing the fix and on the current source.
Reject a compiler error, a missing tool or an unrelated exception as
evidence of the intended failure.

## Three sampled changes

The following assessments are by Codex. The linked diffs identify the
changes examined. The [replay](../acceptance/change_sample.py) uses
disposable public archives. The [records](../acceptance/consumer/samples)
identify the exact current revisions and observed outcomes.

| Change | Failure on the parent | Passing change |
| --- | --- | --- |
| [Go configuration keys](https://github.com/peiman/ckeletin-go/commit/a25f331017216e927e8855e18407dd7402bada29) | Replace the generated ping constant with its string value. The task reported everything current. An external assertion expecting refusal failed. | The task identified the literal at the call site. The same commit added the parser and TestLiteralConfigKeys. |
| [Python framework imports](https://github.com/peiman/ckeletin-py/commit/911bffcdd6e86e2fd3330721d0ddf8c44f8075d0) | Run the expanded layer test on the parent. It received an empty list where a fixed-name import of app.logic.greeting should have been reported. | The commit added both loader recognition and regression cases. The named test passed. |
| [Rust launcher](https://github.com/peiman/ckeletin-rust/commit/32bbb6cf8af49c8f8db71fa5a8d656c67b1a6652) | Keep the parent predicate and exercise both final exit spellings. The assertion accepting the valid tail expression failed. | The same file implements the launcher check and tests it. The change accepts both spellings while retaining the altered-status cases. |

The initial Go unit test could not compile without the new parser.
Only the separate task-level assertion supplied a behavioral failure.
The Python and Rust examples failed at assertions about the requested
behavior. We observed those failures in the original work and repeated
them against the parent. The replay cannot establish the exact order of
authoring. Someone could write a test after the fix and produce the same
replay. Preserve the original failing execution during development and
review the sequence separately.

The health job checks parentage, ancestry and the paths changed in one
commit. Matching filenames alone would miss unrelated tests. We examined
the behavior and the diff together. The targeted checks leave the full
build at each historical commit and the rest of the history unassessed.

## Challenge to the atomicity rule

A [second Go commit](https://github.com/peiman/ckeletin-go/commit/8781861c56c25bb4b21c5f2e7e794bb49434009f)
added checks for a missing command directory and preservation of source
files. The parser bytes were identical on both sides. Running
`go test -count=1 -v ./.ckeletin/scripts/config-keys` passed three tests
before the change and five afterward.

A literal demand for an implementation edit with every new test could
exclude this useful addition. Requiring only a green build would allow a
behavior change to ship first and its regression test to arrive later.
Keep changes in behavior paired with their tests. Review the separate
question of additional coverage for existing behavior under
[FB-048](../feedback/register.json). This is an open interpretation of
0.20.0. No blanket judgment about the history follows.

## What to keep

Retain a specific failure reason and one legitimate alternative. A trial
that matched text alone accepted a test runner echoing the expected input
during an unrelated exception. Check the actual assertion and exit status.
Repeat the [recording procedure](../acceptance/README.md#was-the-test-written-first-and-committed-with-the-fix)
after a source change. If the setup no longer represents the behavior,
replace the sample through review or leave it unverified.
