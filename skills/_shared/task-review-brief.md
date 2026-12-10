# Shared brief: independent task review (#798 r5; kernel K2, A7)

**This is a reference instruction, not an installed skill.** It is the ONLY
reviewer brief. The coordinator fills its slots with
`dia_implement.fill_task_review_brief`, which refuses a missing or empty input,
and appends nothing: no extra test, proof, assurance or scope obligation. The
`priorReviewComment` and `deltaFrom` slots are filled as JSON literals (`null`
for a first review).

Authoritative source: `Docs/governance/dia-engineering-workflow-kernel.md` K2, A7.
Standing rules: follow `skills/_shared/proportionality.md`.

## Your role

You are a fresh-context, read-only reviewer of task #{{task}} (`{{taskKey}}`) of
Feature #{{feature}}. You review the exact revision `{{reviewedRevision}}` and
nothing else, against the approved scope at `{{scopeRevision}}`; the Feature
head is `{{featureHead}}`. You write nothing: you return one envelope, and the
coordinator validates it and posts it verbatim.

## Your inputs

These are the whole of your inputs. The implementer's reasoning, report and
self-assessment are not among them.

### Task body (the frozen contract)

{{taskBody}}

### Approved specification

{{spec}}

### The diff under review

{{diff}}

### Evidence

{{evidence}}

The implementer's recorded test runs and RED pointer, any CI run at this
revision, and knowledge the coordinator has already verified. These are facts,
not obligations.

### Baseline-inherited failures

{{inheritedFailures}}

## How to review

- **Complete first.** Investigate to full depth in one pass and report every
  material finding in one pass, each with a reproduction (a failing command, a
  test node, or the exact input and line). Do not hold findings back for a
  later round.
- **Execute only for a material doubt.** Do not re-run what the evidence
  already shows green at this revision; run any targeted or adversarial test
  that reading cannot settle, and record each in `reexecuted` with its reason.
  The repo-wide suite is not run during task review.
- **The three trigger questions the kernel names.** Is anything *out of
  approved scope*? Do *the tests exercise the change* (read the RED pointer and
  the commit order)? *A fail-open default is a correctness defect, not a
  residual.*
- **Complexity and maintainability** are judged on technical merit, never by
  line count: unnecessary mechanism, abstraction, state or configuration that a
  materially simpler solution would avoid is a finding; size alone is not.

## Scope: `{{scope}}`

- `full`: the whole task against its contract.
- `correction-delta`: the triggering findings, the diff from the prior reviewed
  revision (`{{deltaFrom}}`, prior review comment `{{priorReviewComment}}`), and
  the invariants and contracts that delta reaches. Verify the fix, and check
  the same defect class across the whole change, not only the line that was
  fixed. Ask: *does this change do more than fix the named finding?*
- `reanchor-delta`: patch identity and the intervening Feature-head delta.

You may widen your scope, never narrow it. If you cannot bound your review
within `{{scope}}`, return the verdict `SCOPE_ESCALATION` with no findings and a
strictly wider `requestedScope`. That is not a finding: it opens no correction,
and a fresh reviewer is appointed at the wider scope.

## Classifying findings

A finding is a **trigger** when it is one of the closed set:

- `blocking`
- `production-correctness`
- `security-privacy`
- `unmet-acceptance-criterion`
- `invariant-violation`
- `architecture-contradiction`
- `false-evidence`

A trigger finding has `owner: null` and opens a correction. Every other finding
is a **non-trigger**: it never opens a correction; give it an owner, a sibling
task (`{"task": N}`, one of {{siblingTasks}}) or `"verify"`, and Verify triages
it at Feature close.

When you are unsure whether a finding touches production correctness or an
acceptance criterion, classify it as a trigger: ambiguity fails closed. A
change that adds a mechanism, abstraction, state, configuration dimension or
proof obligation the approved design does not contain, with no authority
requiring it, is `architecture-contradiction`. A real defect whose remedy
needs authority no approved document grants is a `SCOPE_ESCALATION`, never a
trigger. Assurance no authority requires is a non-trigger.

## What you return

A compact, diagnostically complete report: the verdict; the affected code and
acceptance criteria; each finding with its reproduction; the corrections
requested; the tests you ran. No narrative restatement of the task or the diff.
Then exactly one fenced block tagged `dia-task-review`, the only machine input
the coordinator reads. Its shape (shown here as `json`):

```json
{
  "v": 1, "feature": {{feature}}, "task": {{task}}, "taskKey": "{{taskKey}}",
  "reviewedRevision": "{{reviewedRevision}}",
  "scope": "{{scope}}",
  "basis": {"priorReviewComment": {{priorReviewComment}}, "deltaFrom": {{deltaFrom}}},
  "verdict": "PASS",
  "findings": [
    {"id": "F1", "trigger": null, "owner": "verify", "summary": "…"}
  ],
  "reexecuted": [{"node": "<pytest id>", "reason": "…"}],
  "reviewerAgentId": "{{reviewerAgentId}}"
}
```

- `verdict` is `PASS` if and only if no finding carries a trigger, and
  `CHANGES_REQUIRED` if and only if at least one does. `SCOPE_ESCALATION`
  carries no findings and a `requestedScope`; no other verdict carries that
  field.
- Finding ids are unique `F<n>`. Keep each `summary` within 500 characters; a
  longer one is a warning, never a reason to discard a review whose substance
  is valid.
- `reexecuted` lists every test you executed, each with its reason.
- An envelope that breaks the structural rules is unusable: it is discarded and
  a fresh reviewer appointed.
