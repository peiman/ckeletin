# Enforcement audit review · 2026-12-30

ENF-004 requires a maintained inventory of decisions, mechanisms, status and gaps.
An accurately marked gap in a guard can satisfy this duty. A missing decision or
an exaggerated claim of enforcement cannot.

Three independent agent reviews started with guides, code, tests and workflows
before reading the inventories. The reviewers compared the decisions with each
table and checked selected claims against the implementation. A fourth agent
examined the corrected candidates. It found an overlooked distinction between
updating an application and updating the reference project in all three, and a
missing Rust release safeguard. The recheck found those issues addressed.
The following links identify the exact source reviewed after corrections.

## Go

[Audit at 5af7b2a3](https://github.com/peiman/ckeletin-go/blob/5af7b2a371102df8b7191e2a8af29649e2d5bb8e/.ckeletin/docs/adr/014-adr-enforcement-policy.md) · [Corrections](https://github.com/peiman/ckeletin-go/pull/325)

18 decisions across the framework and reference project. A mock import check cannot show how dependencies reach a function. ADR-016 describes the updater’s first-line assumption and the different compatibility result. ADR-100 is a reference project deferral.

## Rust

[Audit at 478a0ab2](https://github.com/peiman/ckeletin-rust/blob/478a0ab22ee649e450b245a5358e4dfefc732395/CONFORMANCE.md) · [Corrections](https://github.com/peiman/ckeletin-rust/pull/193)

49 decisions. The violation check compares selected pairs and can miss unmatched files or a second copy. Consumer identity checks cover selected functional files. The updater relies on repository metadata.

## Python

[Audit at bfcb5fbc](https://github.com/peiman/ckeletin-py/blob/bfcb5fbcdc576ede2c3f9def3ec4e748fede1ad7/ENFORCEMENT.md) · [Corrections](https://github.com/peiman/ckeletin-py/pull/63)

13 local decisions and 48 spec rows. The audit distinguishes runtime policy from what checks exercise. The updater relies on the project’s declared identity. Deleting any one local decision from both the table and mapping exposed the limits of checking their agreement.

## What remains open

Removing a named decision and substituting an unrelated one test the inventory
checks. They cannot expose every decision missing from both the inventory and
its source list. The findings above are closed for these revisions. A person
must judge completeness separately before the result can be recorded as
[Reviewed](../acceptance/README.md#reading-the-evidence).

## Process review

Starting from source exposed gaps that matching lists concealed. Reviewing
the corrections across languages caught a shared assumption the first pass
missed. Keep one independent reconstruction and a cross-language comparison.
Recheck changed decisions and their callers before repeating a full inventory.
