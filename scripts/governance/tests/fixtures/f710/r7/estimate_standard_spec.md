# Technical Specification — Fixture Feature (#9001)

*Based on the approved PRD: `Docs/features/9001/PRD.md` @ `0000000`.*

## Architecture

A fixture specification for fixture (M6, M7). Synthetic; no real Feature.

## Rollback

Revert the merge.

## Estimate

### Effort

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 6 h | 14 h |
| Agent compute | 9 h | 20 h |

### Proof and validation cardinality

1 version × 1 configuration × the governance corpus × local runtime. Largest expensive node:
`test_fixture_slow.py`, about 90 s.

| Proof id / family | Approved requirement / outcome protected | Tier / owner | Subject / proof surface | Cardinality / bounded scope | Expected cost | Release blocking | Evidence consumed at |
|---|---|---|---|---|---|---|---|
| PF-1 Focused fixture module | PRD requirement 1 (fixture) | Tier 2 `dia_validate` / implementer | the fixture validator | 1 module, the governance corpus | about 90 s per run | yes | the task evidence record |

### Confidence and unknowns

MEDIUM. Unknown: host contention.

### Cheaper safe alternative

Ship the text change only: 2 h / 5 h. It leaves the mechanical check unsolved.

### Actuals and forecast

Not started; the forecast is the Effort table.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-9001-1` | A licence review for the bundled driver | Product Owner | open | implementation |
| `EXT-9001-2` | The branch-protection context rename | Repository administrator | met: settings change 2026-09-30 | merge |
| `EXT-9001-3` | The image build includes the worker | Platform | open — tracked in a follow-up | deployment |
| `EXT-9001-4` | The connector redistribution approval | Product Owner | open | distribution |
| `EXT-9001-5` | A courtesy note to the platform team | Coordinator | open | none |

## CF-68 design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Fixture. |
