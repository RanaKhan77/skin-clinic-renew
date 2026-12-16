---
verifiedRevision: 9e7385bbbefaa82b9f9acec3be00cda5cf76c076
---

# Verification — F-02 Organisation, users, roles and permissions (#11)

*Traceability of the approved scope through to implementation and tests.
Regenerated from live state on each `Verify Feature #11` run.*

## Verified revision

The `verifiedRevision` front-matter line above is the Feature-branch head this report was
produced against. `release` refuses to merge if anything other than this file changed since.

Approved scope: `Docs/features/11/PRD.md` at `0212546924fe3740602ab33bdd423584384a9049`, tech spec
at `40d6e56dbaa560b3a007b38708540ea28838af86`, planning package
`ed9580cdb7e3afe149666b8c9699e70160582a811a65a9e6633ac9f1966278e0` (decision comment 7734942737).

Task integration heads: T1 #12 `448938f` · T2 #13 `b5f52ae` · T3 #14 `3550ea2` · T4 #15 `52ffe9c` ·
T5 #16 `e8bc54a` · T6 #17 `51ec5a1`. Verify repairs merged in `5a67f59`.

## Traceability matrix

| Requirement (PRD) | Tech-spec element | Task (#) | Commit(s) | Test(s) | Status |
|---|---|---|---|---|---|
| 1 Branches (code unique, name, address, GSTIN, state, phone, email; never deleted; audited) | Architecture req. 1 | #12, #16 | `2dfac5b`, `77eec14` | `test_admin_branches.py`; `admin.test.tsx` (Branches and locations) | **satisfied** — the State field on the screen is **PO-waived** until F-04's states list (comment 7757283187 on #11); the API stores `state_id` |
| 2 Outside locations behind `locations.outside_enabled` (default off) | req. 2 | #12, #16 | `2dfac5b`, `77eec14` | `test_admin_branches.py` (outside-location refused while off; options flag); `admin.test.tsx` (chip and kind only while enabled) | **satisfied** |
| 3 Departments (code unique in branch; deactivate, never delete; invented names) | req. 3 | #12, #16 | `2dfac5b`, `77eec14` | `test_admin_branches.py` (departments); `admin.test.tsx` (departments dialog) | **satisfied** |
| 4 Users (roles, branches or all branches, default branch, departments; unique username and mobile; never deleted) | req. 4 | #13, #16 | `b5f52ae`, `7b15c4b` | `test_admin_users.py`; `admin.test.tsx` (add, edit, all-branches body) | **satisfied** |
| 5 Block and unblock (no sign-in, sessions stop, name kept, not yourself) | req. 5 | #13, #17 | `b5f52ae`, `64208a1` | `test_admin_users.py` (block); `test_isolation_acc.py` (AC-ACC-02) | **satisfied** |
| 6 Password reset and forced change; own change from the shell; audited without the password | req. 6 | #13, #16 | `b5f52ae`, `77eec14` | `test_admin_users.py`, `test_auth.py` (forced change, lock-out on change); `account.test.tsx` (change-password screen, forced route) | **satisfied** |
| 7 Six roles seeded with defaults; add, rename, deactivate roles; union of permissions | req. 7 | #14 | `3550ea2` | `test_roles_matrix.py` (seeded defaults, role CRUD, union) | **satisfied** |
| 8 Permission change at the next request (AC-ACC-03) | req. 8 | #14, #17, Verify R4 | `3550ea2`, `64208a1`, `4c6c11b` | `test_isolation_acc.py` (AC-ACC-03); `admin.test.tsx` (own-record save reloads `/auth/me`) | **satisfied** |
| 9 Lock-out guard (one active administrator remains) | req. 9 | #14, Verify R2, R3 | `3550ea2`, `0e6bee1`, `a105f8e` | `test_roles_matrix.py` (guard, system user); `test_guard_concurrency.py` (write-skew refused; no deadlock with foreign-key inserts) | **satisfied** |
| 10 Branch isolation (AC-ACC-01) | req. 10 | #17 | `64208a1` | `test_isolation_acc.py` (AC-ACC-01; branch-limited admin sees only users of their branches) | **satisfied** |
| 11 Organisation isolation (AC-ACC-04) on every F-02 admin endpoint | req. 11 | #17 | `e9e27e9` | `test_isolation_acc.py` (27 per-route cases read from the route table; `/auth/me` and sign-in) | **satisfied** |
| 12 Licence details and over-limit warning behind `licence.warn_over_limit` (default on); nothing blocked | req. 12 | #15, #16 | `5f87619`, `77eec14` | `test_licence_branding.py` (licence status, setting off); `admin.test.tsx` (licence warning) | **satisfied** |
| 13 Branding per organisation with branch overrides; shell name and logo; accent through `theme.css` | req. 13 | #15, #16, Verify R1 | `5f87619`, `77eec14`, `0e6bee1` | `test_licence_branding.py` (resolution, blank means not set); `account.test.tsx` (shell branding) | **satisfied** |
| 14 Admin screens per prototype; permission-hidden actions; loading, empty, error; keyboard; widths; screenshots for sign-off | req. 14 | #16, Verify R5 | `77eec14`, `7b15c4b`, `9db9335` | `admin.test.tsx`, `components.test.tsx`, `look.test.ts`; Playwright `admin.spec.ts` (desktop) | **satisfied** at desktop; tablet and mobile **PO-waived** for F-02 (comment 7744215012 on #11: tablet in a later pass, mobile web paused). Desktop screenshots beside the prototype shown to the Product Owner for sign-off |
| 15 Audit with before and after; `version` refuses stale saves; idempotency on creates | req. 15 | #12–#16 | as above | `test_admin_branches.py`, `test_admin_users.py`, `test_roles_matrix.py`, `test_licence_branding.py` (409 stale, idempotent create, audit rows); `admin.test.tsx` (matrix keeps its loaded version) | **satisfied** |
| Must include: tests for AC-ACC-01–04 and req. 2, 5, 6, 9, 12 | Testing T06 | #17 | `e9e27e9`, `64208a1` | `test_isolation_acc.py` plus the files above | **satisfied** |
| Must include: schema through Alembic only | Migration | #12 | `2dfac5b` (`b3f1c2a9d0e4`) | `test_data_dictionary.py`; CI `alembic upgrade head` | **satisfied** |
| Must include: codes declared and synced; every route declares one rule | Permissions | #12–#15 | `3550ea2`, `5f87619` | `test_permissions_declared.py` (walks every route) | **satisfied** |
| Must include: the two settings through `get_setting` | Settings | #12, #15 | `2dfac5b`, `5f87619` | `test_admin_branches.py`, `test_licence_branding.py` | **satisfied** |
| Must include: canonical documents and a Master PRD version at Verify | Verify | Verify | `1b482bb` | — (documents) | **satisfied** — Master PRD 0.1.3 |
| Must not change: F-01 sign-in, lock-out, tokens, sessions (except req. 5 and 6) | — | all | — | `test_auth.py`, `test_core.py` green | **satisfied** |
| Must not change: F-01 tests stay green | — | all | — | full backend 205 passed; Vitest 77 passed (F-01's 20 included); Playwright shell spec green at desktop | **satisfied** (F-01's tablet and mobile browser runs fall under the width waiver) |
| Must not change: `bootstrap`, `sync-permissions`, `backup`, `restore`, `restore-check` | — | #14 | `3550ea2` (4-line `ops/backup.py` fix) | `test_backup.py`, `test_roles_matrix.py` (bootstrap) | **satisfied** |
| Must not change: ports 8030 and 5180; no real data; develop/main untouched | — | all | — | servers on 8030/5180 only; invented data only | **satisfied** |

## Gaps

| Gap | Classification | Action taken / required |
|---|---|---|
| Branding: blank override won over the organisation value (T4 review F1) | in-scope | Repaired: R1 `0e6bee1` |
| Guard write-skew (T3 review F2) | in-scope | Repaired: R2 `0e6bee1`, corrected in `a105f8e` after the delta review found a deadlock with foreign-key inserts and a pool-dependent test |
| Guard `is_system` exclusion untested (T3 review F3) | in-scope | Repaired: R3 test `3cbebd6` |
| Own rights not refreshed after editing yourself (T5 review F4) | in-scope | Repaired: R4 `4c6c11b` |
| Look classes in feature files (T5 review F5) | in-scope | Repaired: R5 `9db9335` |
| State field on the branch screen | waived | Product Owner waiver, comment 7757283187 on #11 |
| Tablet and mobile browser runs and screenshots | waived | Product Owner decision, comment 7744215012 on #11 |
| Six improvements and open rules | out of scope (no approved AC) | Carried to #26 (findings triage, comment 7757900804) |

## Tests run

Feature-close integration was required (high-risk tasks). Run once at the Feature head after the
repairs (`ba26f73`; later commits change only the ledger):

- `cd backend && ruff check . && ruff format --check . && mypy app && python -m pytest && python scripts/gen_data_dictionary.py --check`: all clean; **205 passed** (341 s).
- `npm --prefix frontend run lint && run typecheck && test && run build`: clean; **Vitest 77 passed** (6 files); build OK.
- Playwright desktop (`npm run e2e`, `E2E_WIDTHS` default) against `renew_dev` with the invented organisation T5UI: **3 passed** (`admin.spec.ts`, `shell.spec.ts` ×2); screenshots of Users and roles, user form, permission editor, Branches and locations, branch form, departments, sign-in, home, gallery.
- Before the repairs, at `c54a51a`: full backend 200 passed with ruff, format, mypy and data dictionary clean.
- Cited as reused: each task's focused tests and its K2 review (#12–#17 `dia-task-review` comments).
- Integration-marked tests: none configured (`ci_selection.integration` empty).
- Left to the exact-head CI: `CI` / `Backend` (including `alembic upgrade head` on an empty PostgreSQL 15) and `CI` / `Frontend` — pending until the PR is ready.
- Named risks behind added tests (High-Risk): concurrent removal of the last administrator (`test_guard_concurrency.py`, write-skew); deadlock between the guard lock and inserts referring to the organisation (same file); cross-organisation and cross-branch leakage (`test_isolation_acc.py`).
- Known intermittent screen tests: two typing-heavy Vitest tests once exceeded the 5 s timeout under load, and one shell-branding test failed once; all passed in every later full run.

## External obligations

| Id | Obligation | Owner | Required before | Evidence / status | Blocks |
|---|---|---|---|---|---|
| — | None: the tech spec lists no external obligation and the ledger records none | — | — | — | — |

## Estimate against actual

From the ledger only. Agent compute is compared with agent compute; elapsed with elapsed.

| Task | Agent compute: approved P50 / P90 | Agent compute: actual | Elapsed: approved P50 / P90 | Elapsed: lane start to integration |
|---|---|---|---|---|
| T1 #12 | 1 h / 2 h | 12.1 min | 1.5 h / 2.5 h | 18 min |
| T2 #13 | 1.5 h / 3 h | 27.2 min (one correction) | 2 h / 3.5 h | 30 min |
| T3 #14 | 1.5 h / 3 h | 25.7 min | 2 h / 3.5 h | 27 min |
| T4 #15 | 1 h / 2 h | 17.2 min | 1.5 h / 2.5 h | 18 min |
| T5 #16 | 3 h / 5 h | 43.5 min (one correction) | 3.5 h / 6 h | 51 min |
| T6 #17 | 1 h / 2 h | 18.3 min | 1.5 h / 2.5 h | 23 min |
| Verify repairs | — | 49.2 min (repair, correction, two reviews) | — | — |
| **Feature** | **9 h / 17 h** | **3.2 h** (2.4 h tasks + 0.8 h Verify) | critical path **12 h / 20 h** | **2.8 h** summed lanes |

The Feature's wall clock from the first lane start (15 Dec 12:31 UTC) to this report (16 Dec
03:16 UTC) is about 14.7 h; the difference from the summed lanes is waiting (between sessions and
for Product Owner decisions), not estimation error. Every task stayed below its forecast
threshold.

## Verdict

**Ready for final acceptance.** Every requirement traces to implementation and passing tests;
the two waived items cite Product Owner comments; no in-scope gap is open. The exact-head CI starts
when the PR is marked ready.
