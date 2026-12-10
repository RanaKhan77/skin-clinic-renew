# Example Release 1 Capability Baseline

Synthetic fixture. The register identifiers appear in several shapes: table first
cells (`RS-nn`, decision rows `R-n`, work items `W-n`), bold-led list items
(`RM-n`, `Q1a`) and headings (`Q4`).

## 1. Release scope

| Id | Scope item | Status |
|---|---|---|
| RS-12 | Retire the legacy hook | Done once RS-26 ships; the legacy hook is removed earlier in the flow |
| RS-26 | Replacement policy hook | Planned |

## 2. Release milestones

1. **RM-1 - Foundations in place.** The base services run.
2. **RM-2 - First governed answer.** One answer flows end to end.

## 3. Decision register

| Id | Decision |
|---|---|
| **R-4** | Refusals are explained to the reader. |
| **R-5** | Answers cite their source. |
| **R-9** | The register is closed at this release. |

Note: no R-10 exists; the decision register ends at R-9.

Domain rule inv#DR-03 belongs to the invariants document and is unrelated to
any decision in this register.

## 4. Open questions

Questions Q2, Q3, Q5, Q6 are recorded in the discussion log but are not defined
in this document.

**Q1a - Which stores are in scope first?** Answered: the two primary stores.

**Q1b - Which readers are in scope first?** Answered: internal readers.

### Q4 - Is a staged rollout required?

Yes, one cohort at a time.

## 5. Work items

| Id | Work item |
|---|---|
| W-3 | Wire the policy hook |
