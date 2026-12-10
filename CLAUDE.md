# Renew Skin Clinic (new build) — standing rules for every session

## Project
A new patient and treatment platform for Renew Aesthetics (Trivandrum, branch TVM), built
from scratch to replace Medica360 (called "the current application" from here on).
- Requirements: `docs/MASTER-PRD.md` (document MPRD-REN) is the single working requirements
  document. Requirement IDs are `REQ-<AREA>-<NNN>`; features and tasks are in its §17
  (F-01 … F-25, tasks `F-NN-TNN`). Every change cites the requirement and task IDs it delivers.
- Only requirements with status CONFIRMED or PRELIMINARY are in scope. PROPOSED or OPEN items
  are not built until they are approved and the PRD gets a new version (§16 change history).
- New phases or features are added to the same PRD as a new version, never as a separate
  requirements document.
- Workflow, screens and bill formats of the current application are a reference only. It is
  available locally at `http://localhost:8090/` with demo logins only. It holds real patient
  data: never copy names, numbers or clinical text from it into code, tests, seeds, fixtures,
  screenshots, documents or commits. Aggregates and structure only.
- Stack: React 19, TypeScript, Vite, Tailwind 4 · FastAPI, SQLAlchemy 2, Alembic, Pydantic 2 ·
  PostgreSQL · JWT + RBAC, tenant- and branch-scoped.

## Where code comes from
- This branch is a clean build. Do not copy code from the earlier pet-clinic-based app
  (`skin-clinic-app` folder, `main` branch) or from the pet clinic project. They may be read
  to understand a past decision, nothing more.
- The pet clinic project and `D:\skin_clinic\clinic_git` are read-only references.

## Workflow for every feature (4 stages)
1. **Understand** — read the feature in `docs/MASTER-PRD.md` and the code it touches. Change nothing.
2. **Plan** — before changing code, state: (a) the current implementation, (b) the requirements
   and tasks being delivered, (c) the recommended approach, (d) the files that will change,
   including database and API changes, (e) the risks. Then wait for approval.
3. **Implement** — only the approved tasks; preserve existing behaviour.
4. **Verify** — run the feature's tests and checks, inspect the git diff, and show evidence
   for each acceptance criterion (AC-) and the feature's "done when" line.

## Acting
- Inside the approved scope, act: edit files, run migrations, commands and tests, and fix the
  errors you hit.
- When a detail inside scope is unclear, use tools to find the facts before asking.
- Scope expansion, destructive operations, production or real patient data: explain and wait.
- If a requirement looks wrong or infeasible, say so with evidence and propose a PRD change.

## Execution stability
Run dependent steps one at a time (installs, migrations, seeding, server start-up, builds,
test batches). Confirm each finished cleanly before the next. Parallel work only for read-only
inspection.

## Implementation quality
- Implement the real business rule for all valid inputs. Rates, tax, thresholds, statuses and
  formats live in master data, settings or lookups — never hard-coded or special-cased for
  test data.
- Billing totals round to the nearest rupee, half to even.
- Features that the current application does not have get a Settings switch.

## Hard rules
- Tenant/branch scoping and server-side RBAC on every model and endpoint.
- Schema changes through Alembic only — never `create_all` or raw `ALTER`.
- Soft-delete records. Physically delete clinical or financial rows only where the PRD designs it.
- Never commit secrets or `.env` files. Never use real patient data in seeds, tests or logs.
- Passwords are stored only as one-way hashes; API keys only encrypted.
- Real clinic data reaches the database only through the migration features (F-05, F-22).
- No pet, owner or vet wording in code, UI, tests or documents.
- Never deploy to production, migrate real data, change DNS or run a destructive operation
  without explicit approval in that session.

## Tests
Every feature adds tests for its rules. A feature is not done while its tests are red. Run the
affected test files while building and the full suite once at the end of the feature.

## UI standard
Reuse layout and components before creating new ones. Responsive at desktop, tablet and mobile
widths. Loading, empty and error states on every data view. Labelled, keyboard-accessible
controls. No unnecessary dependencies.

## Git
- Repository: GitHub `syamkmr1977/skin-clinic-app`. Pull requests, review and CI run there.
- `skin-clinic-new` is the integration branch of the new build; it always builds.
- One branch per feature, created from an up-to-date `skin-clinic-new`, e.g.
  `feature/F-01-foundation`. Commit messages start with the feature or task ID
  (`F-01-T03: tenant and branch scoping`).
- Run `git status` before every commit. Never stage `.env`, credentials, database dumps or uploads.
- The user pushes and merges — never run `git push` or merge into `skin-clinic-new` or `main`.
- `main` and the earlier branches (`archive/attempt-1`, tag `attempt1-final`) are never
  deleted, rewritten or force-pushed.

## Runtime
- PostgreSQL runs outside Docker. The connection is one setting, `SQLALCHEMY_DATABASE_URI`;
  the app refuses to start without it.
- Migrations are an explicit step (`alembic upgrade head`), never automatic on start-up.
- Ports for this build are set in F-01 and must not clash with the earlier app (8022, 5175),
  which keeps running. Do not stop servers you did not start.

## Output of every feature
The feature's deliverable, its Verify results, and a short completion report: what was built
(task IDs), main files changed, tests run and results, anything blocked or assumed. Then stop.
