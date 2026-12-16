# Renew Skin Clinic (new build) — standing rules for every session

## Project
A new patient and treatment platform for Renew Aesthetics (Trivandrum, branch TVM), built
from scratch to replace Medica360 (called "the current application" from here on).
- Requirements: `Docs/MASTER-PRD.md` (document MPRD-REN) is the single working requirements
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
- This repository is a clean build. Do not copy code from the earlier pet-clinic-based app
  (`D:\clinic\skin_clinic\skin-clinic-app`, repository `skin-clinic-app`) or from the pet
  clinic project. They may be read
  to understand a past decision, nothing more.
- The pet clinic project and `D:\skin_clinic\clinic_git` are read-only references.

## Workflow for every feature (4 stages)
From the engineering-workflow adoption, a feature runs through that workflow's typed commands
(block at the end of this file); its stages carry out these four steps. A Master PRD feature
(F-NN) becomes one Feature issue, and its scope is the acceptance criteria drawn from the PRD.
1. **Understand** — read the feature in `Docs/MASTER-PRD.md` and the code it touches. Change nothing.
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
- **Screens follow the approved prototype** `D:\skin_clinic\renew_reference\Renew-Prototype.html`
  (approved 10 Dec 2026). Before a screen feature, compare its prototype screens with the PRD,
  correct them and get approval; the feature plan names the screens it builds. Any difference
  from the prototype needs approval. The prototype's names and numbers are invented and stay so.
- The look lives only in `frontend/src/styles/theme.css` and the shared components in
  `frontend/src/components`. Screens use them and never set their own colours, sizes or fonts.
  A new component is added to the UI gallery (`/dev/ui`, development only) first.
- Widths (TR-FE-07): desktop 1280 px and wider, tablet 768 to 1279 px, mobile below 768 px.
- Sign-off: screenshots at desktop width beside the prototype screen
  (`npm run e2e` with `E2E_SCREENSHOTS`), shown to the user before the branch merges. Tablet is
  tested in one later pass (`E2E_WIDTHS=tablet`); mobile web testing is paused because a separate
  mobile app is planned (Product Owner decision, issue #11). Screens stay responsive at all widths.
- Loading, empty and error states on every data view. Labelled, keyboard-accessible controls.
  No unnecessary dependencies.

## Git
- Repository: GitHub `syamkmr1977/skin-clinic-renew` (`origin`). Pull requests, review and CI
  run there.
- `develop` is the integration branch; features merge into it and it always builds. `main`
  holds released code only and moves at a release.
- One branch per feature, created from an up-to-date `develop`, e.g.
  `feature/F-01-foundation`. Commit messages start with the feature or task ID
  (`F-01-T03: tenant and branch scoping`).
- Run `git status` before every commit. Never stage `.env`, credentials, database dumps or uploads.
- Under the engineering workflow (block below), the agent may push feature and task branches to
  `origin` and open draft PRs. Only the Product Owner merges: never merge into, push to,
  force-push, rewrite or delete `develop` or `main`.
- Review is by ChatGPT, integrated in GitHub, through the workflow's ChatGPT playbooks.

## Runtime
- PostgreSQL runs outside Docker. The connection is one setting, `SQLALCHEMY_DATABASE_URI`;
  the app refuses to start without it.
- Migrations are an explicit step (`alembic upgrade head`), never automatic on start-up.
- Ports for this build are set in F-01 and must not clash with the earlier app (8022, 5175),
  which keeps running. Do not stop servers you did not start.

## Output of every feature
The feature's deliverable, its Verify results, and a short completion report: what was built
(task IDs), main files changed, tests run and results, anything blocked or assumed. Then stop.

<!-- engineering-workflow:begin -->
@AGENTS.md

## Engineering workflow: trigger phrases

Seven lean skills cover the full lifecycle: each is a leaf skill invoked directly by its trigger command, not routed through an orchestrator. All seven skills carry `disable-model-invocation: true`: they run only when a human types the exact trigger phrase, never by model inference. No procedure model-invokes a disabled skill, and no workflow skill automatically invokes another workflow stage.

These skills never auto-invoke. When the human gives a request that belongs to one of these phases without invoking it, name the skill as the recommended next action and ask the human to invoke it with their requirement (for example `/feature-define <requirement>`). Do not start the skill, do not read its `SKILL.md` to run it, and create no issue, branch, document or code first. After the human invokes a skill, execute only the explicitly invoked stage. On completion, report the result and, where appropriate, recommend the next human-invoked command without executing it.

| Command | Skill |
|---|---|
| `Define feature` / `Define feature --fast` / `Define feature --release-derived` | `feature-define` |
| `Convert feature #N to release-derived` | `feature-define` |
| `Write tech spec for #N` | `tech-spec` |
| `Plan tasks for #N` | `task-plan` |
| `Implement Feature #N` | `implement` |
| `Verify Feature #N` | `verify` |
| `Release Feature #N` | `release` |
| `Status of #N` | `feature-status` |

## Governance runtime

The skills run the governance engine in `scripts/governance/` and the `gh` CLI. They need Python 3.11 or newer (standard library only) and `gh` 2.48 or newer, as a runtime separate from this project's own. Governance runtime command (how to run Python and `gh` in this project): `py -3` (Windows; Python 3.11 or newer, with `gh` 2.48 or newer on PATH). Run every engine and `gh` step through it.
<!-- engineering-workflow:end -->
