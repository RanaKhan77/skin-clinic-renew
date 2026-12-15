# PRD — F-01 Foundation and delivery pipeline (#2)

Master PRD feature **F-01** (`Docs/MASTER-PRD.md` §17, MPRD-REN v0.1.1). Lane: **High-Risk** (the
change surface includes `backend/app/core/`, `modules/auth`, `access`, `audit`, `files`,
`backend/alembic/` and `.github/`).

**Canonical documents.** Read at `develop` `f7bed92` (the four neutral templates of the workflow
adoption) and replaced by this Feature with the project's own content, decided in definition:
`Docs/invariants.md` (inv#1–inv#15), `Docs/Architecture.summary.md`, `Docs/glossary.md`,
`Docs/codebase-state.md`. Architecture sections relied on: *Components*, *Request path*,
*Data and integrations*, *Runtime owners*.

## Problem

The new build needs a foundation every later feature stands on: a scoped, permission-checked and
audited backend; a sign-in and an app shell that follow the approved prototype; private file
storage; test tools with invented data; a pipeline that checks every change; and a backup with a
proven restore. Most of it is built on `feature/F-01-foundation`; the pipeline (T08) and the
backup (T09) are not, and no change can be held to "the pipeline runs tests" until T08 exists.

## Who is affected

- Every later feature (F-02 … F-25), which builds on these rules and checks.
- Clinic staff, who sign in and work inside the shell.
- The Product Owner, who merges only when the pipeline is green.
- Whoever restores the clinic's data after a failure.

## Expected outcome

A signed-in user reaches an empty, permission-filtered shell on desktop, tablet and mobile; every
endpoint is scoped and audited; the pipeline runs the backend and frontend checks on every pull
request; and the database and files are backed up daily with a restore that has been run and
checked.

## Product requirements

Built (T01–T07, T10 part) — kept as they are, proven by the existing tests:

1. The API refuses to start without `SQLALCHEMY_DATABASE_URI` (T01; inv#15).
2. Every table carries the shared columns, UTC times and exact decimal types; migrated tables carry the legacy trace, unique together (T02; REQ-DM-002, REQ-DM-003, REQ-DM-005; inv#10, inv#14).
3. A user signs in by username or mobile and password; passwords meet the strength rule and are stored as Argon2id hashes; repeated failures lock the account for a set time; limits are settings; every sign-in, failure and lock-out is audited (T03; REQ-ACC-010, REQ-DM-010; inv#7, inv#9).
4. Every route declares one access rule checked on the server, and a test fails any route without one; every user-facing query is limited to the user's organisation and branches (T04; REQ-NFR-002; inv#2, inv#3).
5. Every write of an audited model leaves an audit row with before and after values in the same transaction (T05; REQ-AUD-001; inv#6).
6. Files are stored privately and opened only through a permission check and a signed, expiring link; images are viewed through a copy without location data (T06; REQ-NFR-003; inv#12).
7. Shared checks exist and are tested for later features to use: an outdated save of a versioned record is refused, and a repeated create with the same idempotency key returns the first result instead of a second record. No F-01 endpoint edits business records yet; each later feature applies them (REQ-NFR-006; inv#11).
8. A signed-in user sees the app shell from the approved prototype, with only the menu entries their permissions allow, and loading, empty and error states and keyboard-accessible, labelled controls, at desktop (≥1280 px), tablet (768–1279 px) and mobile (<768 px) widths (T07; REQ-NFR-001, REQ-NFR-007; inv#13).
9. Tests run on a separate test database with invented data only; a generator creates invented organisations, branches and users (T10 part; inv#8).

To build:

10. **CI (T08).** A GitHub Actions workflow named `CI` at `.github/workflows/ci.yml` runs on every pull request to `develop` (including when a draft is marked ready) with two jobs:
    - `Backend`: lint and format check, type check, and the full backend test suite against a PostgreSQL service with an empty test database; migrations applied by an explicit `alembic upgrade head` step.
    - `Frontend`: lint, type check, screen tests and production build.
    Both jobs must pass for a pull request to be releasable (the workflow's `required_ci`).
    The browser tests (Playwright, three widths) are not part of CI; they stay a local sign-off
    step with screenshots for screen features. No secret and no real data is used; any key the tests need is generated in the job.
11. **Containers (T08).** A Docker compose file runs the API and the screens; the database stays outside Docker and is reached through `SQLALCHEMY_DATABASE_URI`; migrations are a separate command, never run on container start (REQ-NFR-008; inv#4).
12. **Backup (T09).** One command backs up the database (a full PostgreSQL dump) and the private file storage into a dated backup set, with a manifest of what it contains. It can be scheduled to run daily. How many sets are kept is a setting, default 14; older sets
    are removed only after a new set completes (inv#9).
13. **Restore (T09).** One command restores a chosen backup set into an empty database and file folder. A restore check restores the latest set into a scratch database and compares table row counts and file count and checksums with the manifest, and reports pass or fail. The check is run and its result recorded before F-01 is done (REQ-NFR-009).
14. **Migrations after a backup (T09).** The documented order for applying migrations is: backup, then `alembic upgrade head` (REQ-NFR-008).

## Must include

- The four canonical documents with this project's content (decided in definition, option A).
- Evidence for the built tasks (test results) in the Feature's verification, not only for T08 and T09.
- Backup sets and restore scratch databases contain no data other than what is in the database being backed up; in development and CI that is invented data only (inv#8).
- At Verify: a Master PRD version 0.1.2 that marks F-01 task statuses (T06, T07 built; T08, T09 as delivered).

## Must not change

- The behaviour of T01–T07 and T10 as tested today (57 backend, 20 screen, 6 browser tests).
- Ports 8030 (API) and 5180 (screens); the earlier app on 8022 and 5175 and its servers.
- `develop` and `main`: only the Product Owner merges or pushes them (inv#1).
- No migration of real data, no production environment, no DNS (F-22, F-23).

## Product decisions (all resolved in definition, folded into the requirements above)

| Question | Recommendation | Decision |
|---|---|---|
| Should the Feature cover the whole of F-01 or only T08 and T09? | Whole F-01, built tasks recorded with evidence | Whole F-01 (PO, 2026-12-14) |
| Fill the four canonical documents with this project's content in F-01? | Yes, all four, invariants from the CLAUDE.md hard rules | Yes, all four (PO, 2026-12-14) |
| Should CI also run the browser tests (Playwright, three widths)? | No: keep them a local sign-off step for screen features; CI runs Backend and Frontend only, which keeps CI fast and needs no running servers or test account | Local only; CI runs Backend and Frontend (PO, 2026-12-14) |
| How many daily backup sets are kept by default? | 14 (two weeks), as a setting; production keeping off the server is F-23 | 14, as a setting (PO, 2026-12-14) |

## Deferred / out of scope

- HTTPS, the production environment, backups kept off the server, monitoring: F-23 (REQ-NFR-002 transport part, REQ-NFR-011).
- Search and queue response times with 5 years of data: measured with those screens and before go-live (REQ-NFR-005).
- Search-first entry and the current application's keyboard shortcuts: with each entry screen (REQ-NFR-007).
- Masters holding every source field, the legacy archive, migration-made links: F-05, F-22 (REQ-DM-004, REQ-DM-007, REQ-DM-009).
- Patient, bill and stock generators: F-06, F-11, F-14 (rest of T10).

---

*Frozen revision: filled in once the planning package is approved through the one planning
review and the Product Owner's `dia-decision`.*
