<!--
Lean workflow — PRD template (spec §2.1).
Used by the `feature-define` skill. One PRD per Feature, committed to
`<feature_docs_dir>/<id>/PRD.md` on the Feature branch. Standard/High-Risk only —
a `--fast` Feature captures bounded requirements inline on the issue instead
(no PRD is created).
-->

# PRD — <Feature title> (#<issue-number>)

## Problem

<What problem or upgrade is required, and why now.>

## Who is affected

<Users/systems/teams affected by this change.>

## Expected outcome

<The outcome once this Feature ships. State it as an observable result, not
an implementation detail.>

## Product requirements

<Numbered, testable requirements. Each one must be verifiable — avoid vague
language ("should be fast") in favor of a concrete, checkable statement.>

1. <Requirement 1>
2. <Requirement 2>

## Must include

<Explicit inclusions — content that would otherwise be assumed out of scope.>

## Must not change

<Explicit exclusions — behavior, contracts, or surfaces this Feature must
leave untouched.>

## Open product decisions

<Filled in during `feature-define`'s one-question-at-a-time flow. Each entry
records the question asked, the recommended answer offered, and the human's
actual decision. Remove this section once every decision is resolved and
folded into the requirements above.>

| Question | Recommendation | Decision |
|---|---|---|
| <question> | <recommended answer> | <human's decision> |

## Deferred / out of scope

<Anything explicitly deferred rather than included — link the follow-up issue
if one was created.>

---

*Frozen revision: <commit SHA, filled in once the PRD is approved via the
`prd` `dia-decision` gate>.*
