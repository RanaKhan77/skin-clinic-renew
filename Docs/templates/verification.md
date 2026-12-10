---
verifiedRevision: <40-hex Feature-branch head that was verified>
---
<!--
Lean workflow — Feature verification-report template (spec §2.5).
Used by the `verify` skill. One concise report per Feature, written to
`<feature_docs_dir>/<id>/verification.md` on the Feature branch.
-->

# Verification — <Feature title> (#<issue-number>)

*Traceability of the approved scope through to implementation and tests.
Regenerated from live state on each `Verify Feature #N` run.*

## Verified revision

The `verifiedRevision` front-matter line above is the Feature-branch head
this report was produced against, written by
`dia_release.apply_verified_revision(text, revision)`. `release`
reads it back with `dia_release.extract_verified_revision` and refuses to
merge if anything other than this file changed since — so a repair landed
after verification means `Verify Feature #N` must run again.

## Traceability matrix

One row per approved PRD requirement / acceptance criterion. Each must trace
to the tech-spec element that designs it, the task that implemented it, the
commit(s) that delivered it, and the test(s) that exercise it.

| Requirement (PRD) | Tech-spec element | Task (#) | Commit(s) | Test(s) | Status |
|---|---|---|---|---|---|
| <requirement> | <spec section> | #<task> | <sha> | <test id> | covered / gap |

## Gaps

For any row marked `gap`, classify it:

- **In-scope gap** — work already required by the approved PRD/spec that was
  missed. Corrected via the shared `implementation-repair` procedure
  (`skills/_shared/implementation-repair.md`) within the verification-repair
  budget, then this report is refreshed.
- **Out-of-scope / contradictory** — stops for human approval (scope-change,
  `skills/_shared/scope-change.md`); never silently implemented.

| Gap | Classification | Action taken / required |
|---|---|---|
| <gap> | in-scope / out-of-scope / contradictory | <repair commit, or "stopped for human"> |

## Tests run

<The focused/risk-proportionate tests executed for this verification, with
exact commands and results — not a claim of "all tests pass" unless the full
suite was genuinely run at the Feature boundary.>

## Verdict

<`Ready for final acceptance` once every requirement traces to passing
implementation + tests with no open in-scope gap; otherwise `Rework
required` (in-scope repair) or `Blocked` (out-of-scope / contradictory,
awaiting human).>
