# Design Preflight

**Applies to:** every substantial feature or architecture design, and every Tech Spec, **before design freeze**.
**Owner:** the engineer or agent writing the design. The preflight has no reviewer role and no score. Normal Tech Spec review remains a separate step.

This is one page of questions you answer in your own Tech Spec. It exists because designs fail in repeating ways: frozen from documents rather than from the running system, inheriting mechanisms because they exist, and creating blockers that no product decision ever authorised. It is not a governance system, a gate or a scoring rubric, and it does not select an architecture.

**Authority chain, one direction only:** the project's product principles (if it has them) → the approved PRD → the design / Tech Spec. Historical architecture and earlier investigations are evidence beside that chain, never a parent and never an authority.

Project-specific inputs (principles, PRD location, historical evidence index) are named by the project; where the project has none, say so in the Tech Spec.

## The six items

Answer all six in the Tech Spec's "Design preflight" section before design freeze.

1. **Authority.** State the product principle parent(s), the PRD requirement(s) if product behaviour is affected, and the applicable hard security, data-access or data-integrity boundary. Every constraint, mechanism, task and release-blocking test must trace to an approved PRD outcome or to a hard boundary. If it traces to neither it may still be legitimate as optional, experimental, technical debt or an implementation preference, but it may not silently become a blocker. Say which it is.
2. **Current runtime owner(s).** Identify who owns the responsibility today, from the actual code and deployment wiring. Record each owner you find by kind: live (serves it in the deployed runtime), duplicate (a second thing also doing it), built-but-unwired (present, nothing calls it), fallback (serves it only on some path or on failure), stale or partial (owns part of it or an outdated version), or unknown. No target design is frozen from documents alone. Built is not wired; approved is not deployed; documented is not current runtime.
3. **Relevant historical evidence.** Identify only the relevant earlier decisions, incidents or notes, and follow them only as far as needed. Historical architecture is evidence, never automatic authority. If nothing bears on this responsibility, skip it.
4. **Prior failed or superseded approach.** Name the previous failed, abandoned, superseded or misleading approach to this responsibility and state the lesson in user, product or engineering terms. "None found" is an answer; silence is not.
5. **Why this design does not repeat it.** State why the selected design does not recreate that failure. This is the designer's reasoning; nothing scores it.
6. **Responsibility-boundary test.** For every probabilistic component, is it being asked to reason, or to reconstruct information deterministic code already knows? Deterministic code should reconstruct what it has rather than ask a probabilistic component to rediscover it. Does the boundary create a second semantic authority for the same user-meaning decision? Coherent user meaning has one semantic authority. If the answer to the second question is yes, redesign the boundary or justify it explicitly before freeze.

## Responsibility classification

For each meaningful responsibility, declare exactly one primary class:

| Class | Meaning |
|---|---|
| **REASONING** | Decides something that genuinely requires judgement |
| **RECONSTRUCTION / MECHANICS** | Rebuilds, formats, routes or computes what is already determined |
| **HARD ENFORCEMENT** | Enforces a boundary deterministically; never probabilistic |

This is classification, not a required component count, and no named component is preselected: whether a given component is useful is the design's decision, made against the PRD and the current runtime.

## Historical mechanisms: principles, not incumbency

For each materially relevant historical mechanism, record the useful principle it protected, which approved requirement protects that principle now, a disposition (`REUSE` / `SIMPLIFY` / `REPLACE` / `RETIRE` / `DEFER`), why, and for `DEFER` what evidence would justify promoting it. No mechanism keeps its place merely because it exists, and retiring one must not quietly discard the principle behind it. Authorization is the special case: its topology may change, but hard authorization boundaries may not be weakened, deferred or delegated to a probabilistic component.

## Displaced-owner disposition

Every materially displaced implementation owner receives exactly one disposition:

`KEEP` · `REUSE / MODIFY` · `TEMPORARY BRIDGE` · `REPLACE` · `RETIRE` · `DELETE` · `UNKNOWN`

- `TEMPORARY BRIDGE` needs an explicit removal condition, not "later".
- `UNKNOWN` must be resolved before planning relies on that responsibility.
- A replacement is not complete while its predecessor is still active or ambiguous without an explicit disposition.

The inventory covers whatever is materially relevant: code, agents and orchestrators, routers, fallback paths, endpoints, feature flags, configuration, background jobs, caches and stores, schema, tests, deployment wiring and stale runtime documentation.

## Persistence cleanup

A design that removes persistence must inspect obsolete, duplicate and partial state (tables, columns, indexes, views, triggers, caches, migrations). Before removing anything: resolve the authoritative schema and migration lineage; identify the readers and the writers; determine any retention or migration need; preserve historical applied migrations where required; remove obsolete schema through safe forward migrations. Do not rewrite migration history, and do not drop or delete on the strength of a text search.

## What this page adds

It adds no CI validator, no scoring and no new gate. Its six answers are part of the Tech Spec and are reviewed with it.
