---
verifiedRevision: 9e4d3bda7a07cb589f7aef90a9ebedd410e43a4a
---

# Verification — F-01 Foundation and delivery pipeline (#2)

Produced by `Verify Feature #2` against the Feature-branch head above. Scope: the approved planning
package `8bdf68b9…26b5` (PRD `2f0a9ac`, tech spec `2c37cdf`, tasks #3–#6), accepted on #2
(review 7725951116, decision 7725982015). PR #7.

Re-run after final-acceptance review 7730606340 (changes-requested, S1: no prototype sign-off
evidence for requirement 8). This run adds that evidence and the Product Owner's sign-off.

## Verified revision

`verifiedRevision` is the Feature-branch head this report was produced against. Its product code
equals that of `0e6ce9b` (after it only `Docs/features/2/ledger.md`, `verification.md` and the
sign-off screenshots under `Docs/features/2/signoff/` changed), where CI run 49496413447 passed
both required jobs; CI run 49497181979 passed again at `a1c8e13`.

## Per-requirement checklist

Every approved requirement of `Docs/features/2/PRD.md` at the scope revision.

| # | Requirement (PRD) | Task / commit | Evidence | Status |
|---|---|---|---|---|
| 1 | API refuses to start without `SQLALCHEMY_DATABASE_URI` | T01 (built) | `tests/test_core.py`; container: api exits with `ConfigError` without it (#4 AC6(d)) | satisfied |
| 2 | Shared columns, UTC, exact decimals, legacy trace unique together | T02 (built) | `tests/test_model_rules.py`, `tests/test_data_dictionary.py`; `gen_data_dictionary.py --check` exit 0 (local, this Verify) | satisfied |
| 3 | Sign-in, Argon2id, strength rule, lock-out, settings, audit | T03 (built) | `tests/test_auth.py` (17 tests) | satisfied |
| 4 | Every route declares one access rule; scoped queries | T04 (built) | `tests/test_permissions_declared.py`, `tests/test_scoping.py` | satisfied |
| 5 | Audit row with before/after in the same transaction | T05 (built) | `tests/test_audit.py` | satisfied |
| 6 | Private files, signed expiring links, viewing copy without location | T06 (built) | `tests/test_files.py` (10 tests) | satisfied |
| 7 | Shared version and idempotency checks exist and are tested | T04/T05 (built) | `tests/test_core.py`, `tests/test_model_rules.py` | satisfied |
| 8 | App shell from the prototype, permission-filtered menu, states, keyboard access, three widths | T07 (built) | Vitest 20/20 (CI); Playwright 6/6 at desktop, tablet, mobile (local); screenshots beside the prototype at the three widths, differences approved by the Product Owner (section **Prototype sign-off** below) | satisfied |
| 9 | Separate test database, invented data, generator | T10 part (built) | `tests/conftest.py` `*_test` guard (refusal shown in #3 AC5); `tests/test_synthetic.py` | satisfied |
| 10 | CI workflow `CI`, jobs `Backend` and `Frontend`, on PRs to `develop` incl. ready-for-review, no secrets | #3 T1: `7e7f171`, `6b0f701` (merge `b4b63c6`) | Runs 49484308054 (`abc484c`) and 49496413447 (`0e6ce9b`) green; every step ran; `alembic upgrade head` on the empty service database; reviews 7726567559, 7726617278 | satisfied |
| 11 | Docker compose: api and screens; database outside; no migration on start | #4 T2: `940de2f` (merge `d9d6abc`) | Live checks on built images and running containers (build, health and sign-in through `web`, no secrets in images or history, non-root, dot-file and listing probes, only two ports, unchanged schema fingerprint); review 7727052200 | satisfied |
| 12 | Backup command, dated set with manifest, daily schedulable, keep 14 by setting, old sets removed only after a complete set | #5 T3: `d76fcf0`, `d0762e6` (merge `b159647`); repair `4b83b97`, `9420928` | `tests/test_backup.py` (backup, failing `pg_dump`, keep sets, snapshot under concurrent writes, no open connection, new set never removed); recorded run below; reviews 7726344889, 7728390168 | satisfied |
| 13 | Restore into an empty database and folder; restore check of the latest set; run and recorded before F-01 is done | #6 T4: `f3031a1`, `c2eabf8` (merge `2a13eed`); repair `4b83b97`, `9420928` | `tests/test_backup.py` (refusals, checksum, part-way failure, pass, altered file, count mismatch, concurrent-write set, close failure); recorded run below; reviews 7727768763, 7728390168 | satisfied |
| 14 | Documented migration order: backup, then `alembic upgrade head` | #5 T3 (README), #4 T2 (README containers) | `README.md` backup and containers sections | satisfied |

**Must include**

| Item | Evidence | Status |
|---|---|---|
| Four canonical documents with this project's content | Filled in definition (`d3ad5cd`); updated at Verify (`a2192b0`, `a8f1d4c`) | satisfied |
| Evidence for the built tasks, not only T08 and T09 | Rows 1–9 above; CI 84 backend and 20 screen tests; Playwright 6 | satisfied |
| Backup sets and scratch databases hold only what the source holds; invented data in development and CI | Backups of `renew_dev` (invented data) and of the test database only; restore check compares counts with the source manifest | satisfied |
| Master PRD 0.1.2 with F-01 task statuses | `a2192b0` (`Docs/MASTER-PRD.md` §16 row 0.1.2, §17 F-01 rows) | satisfied |

**Must not change**

| Item | Evidence | Status |
|---|---|---|
| Behaviour of T01–T07, T10 (57 backend, 20 screen, 6 browser tests) | Those tests unchanged and green: 84 backend (57 + 27 backup and restore) and 20 screen in CI; 6 browser locally | satisfied |
| Ports 8030 and 5180; earlier app 8022 and 5175 untouched | Dev servers on 8030/5180; compose defaults the same; no process of the earlier app touched | satisfied |
| `develop` and `main` only merged or pushed by the PO | No push to either; work on `feature/F-01-foundation` and local task branches | satisfied |
| No real data, no production, no DNS | Invented data only; nothing deployed | satisfied |

## Prototype sign-off (PRD requirement 8, CLAUDE.md UI standard)

Screenshots taken at Verify by the browser tests with `E2E_SCREENSHOTS` set (invented E2E account),
at desktop 1440 px, tablet 1024 px and mobile 390 px, beside the approved prototype
(`Renew-Prototype.html`, approved 10 Dec 2026) rendered at the same widths. Commit `3aa8b6e`:

| Width | Side by side | App | Prototype |
|---|---|---|---|
| Desktop 1440 px | [compare](signoff/compare-desktop-3-home.png) | [home](signoff/app/desktop-3-home.png), [sign-in](signoff/app/desktop-1-sign-in.png), [sign-in errors](signoff/app/desktop-2-sign-in-errors.png), [gallery](signoff/app/desktop-5-gallery.png) | [home](signoff/prototype/desktop-3-home.png) |
| Tablet 1024 px | [compare](signoff/compare-tablet-3-home.png) | [home](signoff/app/tablet-3-home.png), [sign-in](signoff/app/tablet-1-sign-in.png), [sign-in errors](signoff/app/tablet-2-sign-in-errors.png), [gallery](signoff/app/tablet-5-gallery.png) | [home](signoff/prototype/tablet-3-home.png) |
| Mobile 390 px | [compare](signoff/compare-mobile-3-home.png), [menu open](signoff/compare-mobile-4-menu-open.png) | [home](signoff/app/mobile-3-home.png), [menu open](signoff/app/mobile-4-menu-open.png), [sign-in](signoff/app/mobile-1-sign-in.png), [sign-in errors](signoff/app/mobile-2-sign-in-errors.png), [gallery](signoff/app/mobile-5-gallery.png) | [home](signoff/prototype/mobile-3-home.png), [menu open](signoff/prototype/mobile-4-menu-open.png) |

**Matches the prototype:** sidebar (brand mark, name and branch line, active item with its left bar,
section labels); full sidebar on desktop, icon rail on tablet, Menu button on mobile; welcome
banner, cards, colours and type from the shared theme.

**Differences, shown to the Product Owner and approved** (in the Verify session on 2026-12-15, in
the PO's words: "approve all five, continue"):

1. Top bar: the prototype's patient search, notifications and Tour come with later features; its
   "View as" role switch is a prototype demo aid. The app shows the branch picker, the user and
   Sign out, which F-01 requires and the prototype does not draw.
2. Home content: the prototype's "Today" dashboard belongs to a later feature; at F-01 the home
   screen is a welcome banner with the branch and an empty state.
3. Mobile menu: opens as a panel under the top bar over the page (Esc closes it, focus returns to
   the Menu button) instead of inline above the page.
4. Mobile top bar: Menu, branch picker, initials and sign-out on one row instead of three; a long
   branch name is shortened with an ellipsis.
5. Sign-in: the prototype has no sign-in screen; the app's centred card with labelled fields and
   per-field errors is approved as built.

## Recorded backup and restore check (PRD requirement 13)

Run at Verify from the main checkout, against `renew_dev` (invented data), with
`PG_BIN_DIR=C:/Program Files/PostgreSQL/18/bin`:

- `python -m app.cli backup` → exit 0. Set `var\backups\20261215-082215`: `renew_dev` at revision
  `d741c2399f22`, dump sha256 `5146126b…c039fa`, 13 tables, 162 rows, 1 file.
- `python -m app.cli restore-check` → exit 0: **PASS**, 13 tables, 162 rows, 1 file compared with the
  manifest; `restore-check.json` written in the set (`result: pass`, `problems: []`, scratch database
  `renew_dev_restore_check`).
- Afterwards the server's `renew*` databases are only `renew_dev` and `renew_test`: the scratch
  database was dropped. The set is under the git-ignored `backend/var/backups/`.

## Gaps

| Gap | Classification | Action |
|---|---|---|
| Non-trigger defects from the task reviews (#5 F1, F3; #6 F1, F3) | in-scope | Repaired at Verify: RED `4b83b97`, fix `9420928`, merged `893eae7`; fresh delta review PASS (7728390168) |
| Final acceptance S1 (7730606340): prototype sign-off evidence missing for requirement 8 | in-scope (evidence only, no code change) | Screenshots at three widths beside the prototype (`3aa8b6e`); differences 1–5 approved by the Product Owner; recorded above |
| none open | — | — |

## Departures from the tech spec (approved within the task reviews)

- **Restore (T4).** The spec says restore runs `pg_restore --no-owner --no-privileges --exit-on-error`
  into the target. Client tools 18 emit `SET transaction_timeout = 0`, which a PostgreSQL 15 server
  rejects (reproduced by the implementer and the reviewer; CI has the same pairing). Restore
  therefore runs `pg_restore` with the same flags to a script piped into `psql --single-transaction`
  with `ON_ERROR_STOP`, dropping only that preamble line for servers older than 17; `psql` is needed
  in `PG_BIN_DIR`. Reviewed as sound and minimal (7727768763, F2). The approved tech spec is left as
  approved; this record and `Docs/Architecture.summary.md` carry the change.
- **Container ports (T2).** Published as `0.0.0.0:${API_PORT:-8030}:8030` and
  `0.0.0.0:${WEB_PORT:-5180}:80` (IPv4 only) because Docker Desktop's IPv6 loopback forwarding
  stalls on the development machine; variables and defaults unchanged, exposure narrower
  (7727052200, F1).

## Tests run (Feature close)

Close integration is required (High-Risk). `dia_ci_select close` failed closed to the full backend
and frontend commands; within that bound:

- **Left to and proven by CI at the exact code head** (`0e6ce9b`, run 49496413447): ruff check, ruff
  format, mypy, `alembic upgrade head` on an empty database, pytest **84 passed**; frontend lint,
  typecheck, Vitest **20 passed**, build. Not re-run locally.
- **Run locally at Verify**, not covered by CI:
  - `python scripts/gen_data_dictionary.py --check` → exit 0.
  - Playwright, `npx playwright test` against the dev servers (API 8030, screens 5180, started and
    stopped by Verify) with an invented E2E account → **6 passed** (desktop, tablet, mobile × 2). Re-run on
    2026-12-15 with `E2E_SCREENSHOTS` for the prototype sign-off → **6 passed**; servers again
    started and stopped by Verify.
  - Recorded backup and restore check on `renew_dev` → PASS (section above). Named risk: a backup
    that cannot be restored (REQ-NFR-009).
- **Cited as still valid (unchanged files since):** the container checks of #4 (images, history,
  probes, ports, schema fingerprint; files unchanged since `940de2f`); the repair's focused run
  (`tests/test_backup.py` 27 passed) and full local suite (84 passed) at `9420928`.
- The mandatory CI at the exact verified head starts when the PR is marked ready.

## External obligations

| Id | Obligation | Owner | Required before | Evidence / status | Blocks |
|---|---|---|---|---|---|
| EXT-2-1 | GitHub Actions enabled, minutes available | Product Owner | merge | met: repository public (2026-12-14); Actions enabled; CI runs green on PR #7 | merge |
| EXT-2-2 | Local PostgreSQL role may create and drop databases | Product Owner | merge | met: confirmed by the Product Owner in the Release session on 2026-12-15 ("EXT-2-2 confirmed"); observed at Verify: the role in `TEST_DATABASE_URI` and `SQLALCHEMY_DATABASE_URI` is `postgres` (superuser, CREATEDB); restore tests and the recorded restore check created and dropped databases | merge |
| EXT-2-3 | Docker running; local PostgreSQL accepting connections from Docker | Product Owner | — | observed: Docker Engine 29.9.2 running; the api container reached `renew_dev` through `host.docker.internal` (#4 AC2) | none |

## Estimate against actual

From the ledger only (`Docs/features/2/ledger.md`). Compute is the sum of agent durations; elapsed is
lane start to integration. Tasks ran one at a time; no Product Owner waiting inside a task.

| Task | Agent compute: approved P50 / P90 | Actual compute | Elapsed: approved P50 / P90 | Actual elapsed |
|---|---|---|---|---|
| #5 T3 backup | 1 h / 2 h | 10.7 min | 1.5 h / 2.5 h | 13 min |
| #3 T1 CI | 0.75 h / 2 h | 8.3 min (incl. one correction) | 1 h / 3 h | 11 min |
| #4 T2 containers | 0.75 h / 1.5 h | 15.9 min | 1 h / 2 h | 18 min |
| #6 T4 restore | 1.5 h / 2.5 h | 30.0 min | 2.5 h / 3.5 h | 32 min |
| Verify repair | — | 12.4 min | — | — |
| **Feature** | 4 h / 8 h | 77.3 min | 6 h / 11 h (critical path) | 06:35–08:30 UTC, about 2 h including Verify |

All actuals are well below P50; no forecast threshold was reached. Two ledger `integrate` notes
(T1, T2) quote slightly different compute figures; the table above is the sum of the agent rows.

## Verdict

**Ready for final acceptance.** Every approved requirement traces to implementation and passing
evidence; requirement 8 now carries the prototype sign-off that final-acceptance finding S1 asked
for; no in-scope gap is open; carried findings are #8, #9, #10 (triage comment 7728462156).
