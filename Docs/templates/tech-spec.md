<!--
Lean workflow — technical specification template (spec §2.2).
Used by the `tech-spec` skill. One tech spec per Feature, committed to
`<feature_docs_dir>/<id>/tech-spec.md` on the Feature branch, from the drafted PRD.
The PRD, this spec and the task plan are one planning package, approved once by
the one planning `dia-decision`; there is no earlier approval.
-->

# Technical Specification — <Feature title> (#<issue-number>)

*Based on the PRD: `<feature_docs_dir>/<id>/PRD.md` @ `<PRD revision SHA>`.*

## Architecture

<How this Feature fits into the existing system. Reference actual modules,
services, and files inspected in the codebase — not a hypothetical design.>

## Reuse

<Existing project code, modules, patterns and installed dependencies this Feature
reuses, and why nothing equivalent needs to be built from scratch. Note
anything considered and rejected.>

**Build / Reuse / Buy.** <Only when this Feature introduces or
significantly replaces a nontrivial capability; otherwise "not applicable" and
the reason. For each such capability: reuse (the project code and installed
dependencies above), internal build, and at most three credible external
candidates (open-source, free or community, affordable commercial), compared on
capability fit, integration effort, total cost of ownership, licensing,
maintenance, security, deployment and vendor lock-in, with dated, verifiable
sources. Recommend one, and say whether a materially different viable option
exists; if it does, it is a question in Open architecture decisions. A
candidate's surplus capability never widens the approved scope.>

## Contracts / schema / data changes

<Public contracts, API shapes, database schema/migrations, or data-model
changes this Feature introduces. State "none" explicitly if there are none —
do not leave this silently blank.>

## Security implications

<Authorization, tenancy, data-exposure, or other security-relevant effects.
State "none" explicitly if there are none.>

## Rollback

<How this Feature's changes can be reverted if something goes wrong after
merge — e.g. a straightforward revert, or specific steps if migrations are
involved.>

## Testing

<The risk-proportionate test plan for this Feature's tasks — what's focused
per task, what (if anything) requires integration/adversarial coverage, and
when the full suite is warranted (see the frozen technical spec §13.2).>

## Material scope

<The paths/modules this Feature is expected to touch — the boundary that
later `scope-change` checks are measured against.>

## Estimate

<Required in every new Standard-lifecycle and Release-derived planning package.
`dia_definition.validate_estimate_section` checks these headings
and the obligations table, and a missing one stops planning. It checks presence
and shape only: the values are advisory planning bands and never feed a decision.
Line counts, where given, are advisory forecasts: no size limit applies, and the
escalation rule of the r5 operating page compares forecasts with these bands.>

### Effort

<P50 / P90 for the critical path (excluding Product Owner wait) and for agent
compute, for the Feature and per task. `task-plan` copies each task's two bands
into its issue body; actuals are recorded only in the ledger
(`<feature_docs_dir>/<id>/ledger.md`), never here.>

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | <hours> | <hours> |
| Agent compute | <hours> | <hours> |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| <T1> | <h> / <h> | <h> / <h> |

### Proof and validation cardinality

<The proof plan: versions × configurations × corpus × runtime class, the
largest expensive node, the focused local tests per task, any intentional
intermediate remote proof (`dia-ci-full`), the heavy proofs and journeys
Feature-close integration must run, and the mandatory selected CI at PR
readiness. Free text; the task list and its acceptance criteria are the rest of
the proof plan.>

### Confidence and unknowns

<LOW / MEDIUM / HIGH, and the named unknowns.>

### Cheaper safe alternative

<The cheapest alternative that is still safe, with its own P50 / P90, and what it
leaves unsolved. Where the Build / Reuse / Buy comparison applies, say whether
reusing or buying is that alternative.>

### Actuals and forecast

<Required once any task of the Feature is past Ready: the actuals so far and the
forecast to complete.>

### External obligations

<Every obligation outside this Feature's own change (a licence, a deployment, a
distribution, a repository setting). `Blocks` is one of `implementation`,
`merge`, `deployment`, `distribution` or `none`; `Evidence / status` begins with
`met:` and its evidence, or `open`. An `open` obligation that blocks
`implementation` stops `implement` before it starts. A table with no rows is a
lawful "none".>

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-<issue-number>-1` | <obligation> | <owner> | open | <stage> |

## Open architecture decisions

<Filled in during `tech-spec`'s material-decision questions. Remove once
every decision is resolved and folded into the sections above.>

| Question | Recommendation | Decision |
|---|---|---|
| <question> | <recommended answer> | <human's decision> |

## Design preflight

<Required before design freeze. Work through
`Docs/governance/design-preflight.md` and answer its six items here — do not
restate the preflight itself.>

| Item | Answer |
|---|---|
| **1. Authority** | <Product principle parent(s), if the project has them; the PRD requirement(s) if product behaviour is affected; the applicable hard security, data-access or data-integrity boundary. Anything that traces to neither an approved PRD outcome nor a hard boundary is optional, experimental, debt or preference — say which; it may not silently become a blocker.> |
| **2. Current runtime owner(s)** | <Who owns this responsibility TODAY, from actual code and deployment wiring: live / duplicate / built-but-unwired / fallback / stale-partial / unknown. Built != wired; approved != deployed; documented != current runtime.> |
| **3. Relevant historical evidence** | <Only the relevant earlier decisions or incidents, followed only as far as needed. Evidence, never authority.> |
| **4. Prior failure / superseded approach** | <The previous failed, abandoned or superseded approach, and the lesson in user, product or engineering terms. "None found" is an answer; silence is not.> |
| **5. Why this design does not repeat it** | <Designer's reasoning. Nothing scores this.> |
| **6. Responsibility-boundary test** | <Is each probabilistic component reasoning, or reconstructing what deterministic code already knows? Does any boundary create a second semantic authority for the same user-meaning decision? Coherent user meaning has ONE semantic authority.> |

**Responsibility classification** — for each meaningful responsibility, exactly
one primary class: `REASONING` / `RECONSTRUCTION / MECHANICS` /
`HARD ENFORCEMENT`. This is classification, not a required component count, and
no component is preselected.

**Displaced owners** — every materially displaced implementation owner gets one
disposition: `KEEP` / `REUSE / MODIFY` / `TEMPORARY BRIDGE` / `REPLACE` /
`RETIRE` / `DELETE` / `UNKNOWN`. `TEMPORARY BRIDGE` needs an explicit removal
condition; `UNKNOWN` must be resolved before planning relies on it. A
replacement is not complete while its predecessor is still active or ambiguous.

**Historical mechanisms** — no incumbency merely because they exist. Record the
principle each protected, which approved requirement protects it now, and a
disposition (`REUSE`/`SIMPLIFY`/`REPLACE`/`RETIRE`/`DEFER`) with reasoning.
Authorization topology may change; hard authorization boundaries may not be
weakened, deferred, or delegated to a probabilistic component.

---

*Frozen revision: <commit SHA, filled in once the planning package that binds
this spec is approved by the one planning `dia-decision`>.*


---

<!--
Release-derived profile part Everything ABOVE is
the standalone Standard/High-Risk tech spec, written by the `tech-spec` command
after the PRD gate. Everything BELOW replaces it — in full — when the Feature's
`dia-mode` marker is `release-derived`. A Feature uses one part or the other,
never both: a release-derived Feature has no Feature-local PRD to spec against,
and `tech-spec` refuses a release-derived subject.

This part is written ONCE, at definition time, by `Define feature
--release-derived`, which renders it through
`dia_definition.build_derived_profile` and refuses to hand it off unless
`dia_definition.validate_derived_profile` passes. Do not hand-assemble it: the
section set, its order and the two marker blocks are a machine-checked
contract.
-->

# Release-derived implementation profile — <Feature title> (#<issue-number>)

## Subordination

<Emitted verbatim from `dia_definition.SUBORDINATION_STATEMENT` — do not
reword per Feature. It states that the bound Release authorities continue to
govern this Feature's product requirements, Acceptance Journeys,
responsibility ownership and implementation architecture, and that this
profile may narrow scope and resolve local implementation mechanics but may
not restate, weaken, override or supersede any of them.>

## Authority binding

<The `dia-derived` block, built by `dia_definition.build_dia_derived_block`:
release, Release Feature ID, milestone, the SINGLE `authorityEpoch` (one
immutable 40-hex commit SHA — never a branch, a tag or `HEAD`), the authority
paths and what each governs, the consumed identifiers grouped by namespace,
and `escalations`. A non-empty `escalations` list blocks the Feature.>

```dia-derived
{"v":1,"release":"release-1","releaseFeature":"<F-x>","milestone":"<Mn>","authorityEpoch":"<40-hex commit SHA>","authorities":[{"path":"<Docs/...>","governs":["<section>"]}],"implements":{"prd":["<PRD-H0n>"],"aj":["<AJ-nn>"],"ts":["<TS-nn>"],"register":["<RS-nn>"],"baselineDecisions":["<R-n>"],"decisions":["<Qn>"],"workItems":["<W-n>"],"responsibilities":["<Rn>"],"principles":["<PP-nn>"]},"escalations":[]}
```

## Must include

<What this bounded slice must deliver, each item traced to a bound authority
identifier. No upstream requirement text is copied.>

## Must not change

<What this slice must leave exactly as the bound authority has it —
responsibility ownership, invariants, adjacent capability boundaries.>

## Current runtime and code paths

<The exact modules, files and line ranges that own this responsibility TODAY,
read from the codebase. Built != wired; documented != current runtime.>

## Local implementation resolutions

<The implementation mechanics resolved locally for this slice — the decisions
the bound authority deliberately leaves open. Anything that would change what
the authority MEANS belongs in Escalation, not here.>

## Known runtime drift

<Where the running system already differs from the bound authority, stated
plainly. "None observed" is an answer; silence is not.>

## Approved bounded Product-Owner clarifications

<Bounded clarifications the Product Owner approved for this slice, each with
its decision. "None" is an answer.>

## Testing and evidence

<The risk-proportionate test plan and the evidence each acceptance criterion
is proved by (frozen technical spec §13.2).>

## Rollback

<How this slice is reverted after merge.>

## Estimate

<A closed profile section rendered between Rollback and
Escalation. `dia_definition.validate_estimate_section` checks these headings
and the obligations table, and a missing one stops planning. It checks presence
and shape only: the values are advisory planning bands and never feed a decision.
Line counts, where given, are advisory forecasts: no size limit applies.>

### Effort

<P50 / P90 for the critical path (excluding Product Owner wait) and for agent
compute, for the Feature and per task. `task-plan` copies each task's two bands
into its issue body; actuals are recorded only in the ledger
(`<feature_docs_dir>/<id>/ledger.md`), never here.>

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | <hours> | <hours> |
| Agent compute | <hours> | <hours> |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| <T1> | <h> / <h> | <h> / <h> |

### Proof and validation cardinality

<The proof plan: versions × configurations × corpus × runtime class, the
largest expensive node, the focused local tests per task, any intentional
intermediate remote proof (`dia-ci-full`), the heavy proofs and journeys
Feature-close integration must run, and the mandatory selected CI at PR
readiness. Free text; the task list and its acceptance criteria are the rest of
the proof plan.>

### Confidence and unknowns

<LOW / MEDIUM / HIGH, and the named unknowns.>

### Cheaper safe alternative

<The cheapest alternative that is still safe, with its own P50 / P90, and what it
leaves unsolved. Where the Build / Reuse / Buy comparison applies, say whether
reusing or buying is that alternative.>

### Actuals and forecast

<Required once any task of the Feature is past Ready: the actuals so far and the
forecast to complete.>

### External obligations

<Every obligation outside this Feature's own change (a licence, a deployment, a
distribution, a repository setting). `Blocks` is one of `implementation`,
`merge`, `deployment`, `distribution` or `none`; `Evidence / status` begins with
`met:` and its evidence, or `open`. An `open` obligation that blocks
`implementation` stops `implement` before it starts. A table with no rows is a
lawful "none".>

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-<issue-number>-1` | <obligation> | <owner> | open | <stage> |

## Escalation

<The explicit escalation section (FR-8/FR-16). Any local redefinition,
weakening, override or supersession of a bound authority — a master-PRD
requirement, an Acceptance Journey, a frozen Tech-Spec requirement, R1–R7
ownership, an invariant, a Product Principle, a Release capability-baseline
decision, or a retirement/register disposition including its authorising
versus non-authorising meaning — is an UPSTREAM escalation and is named here,
never buried in prose above. These are semantic and are blocked by the
independent Tech-Spec reviewer, not by workflow code. "None required" is an
answer. An escalation recorded in the binding's `escalations` field blocks the
Feature until it is resolved upstream.>

---

*Frozen revision: <commit SHA, filled in once the planning package that binds
this profile is approved by the one planning `dia-decision` — the same decision
a standalone tech spec uses>.*
