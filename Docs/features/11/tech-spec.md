# Technical Specification — F-02 Organisation, users, roles and permissions (#11)

*Based on the PRD: `Docs/features/11/PRD.md` @ `0212546924fe3740602ab33bdd423584384a9049`.*

Lane: High-Risk. Canonical documents read at `develop` `fd59321` (the F-01 merge):
`Docs/Architecture.summary.md` (sections *Components*, *Request path*, *Data and integrations*,
*Runtime owners*), `Docs/invariants.md`, `Docs/glossary.md`, `Docs/codebase-state.md`.
Applicable invariants: inv#2, inv#3, inv#4, inv#5, inv#6, inv#7, inv#8, inv#9, inv#11, inv#13,
inv#14.

## Architecture

F-02 adds administration on top of what F-01 built; it does not change the request path
(*Request path*: screen → `lib/api.ts` → route rule → service → `scoped` query → PostgreSQL, writes
audited in the same transaction).

**Backend.** One new module and two extended ones:

- `backend/app/modules/org/` (extended): `Branch` (kind, branding overrides), new `Department`
  (branch-owned), `Organisation` licence and branding columns; new `service.py` and `routes.py`
  for branches, departments, licence and branding under `/api/v1/admin/...`.
- `backend/app/modules/access/` (extended): new `UserDepartment`; new `service.py` and
  `routes.py` for users (create, edit, block, unblock, password reset), roles and the
  permission matrix; `defaults.py` with the six seeded roles; `guard.py` with the lock-out guard.
- `backend/app/modules/auth/` (extended): `POST /auth/change-password`; `/auth/me` returns the
  branding of the active branch; the forced password change is enforced in `deps.get_actor`.
- `backend/app/core/permissions.py` (extended): the new codes, their module titles, and their
  **default roles**; `signed_in(allow_pending_password=True)` for the few routes a user with a
  temporary password may call.
- `backend/app/core/settings_stub.py` (extended): `locations.outside_enabled: False`,
  `licence.warn_over_limit: True`.

**How each requirement is met.**

| PRD req. | Design |
|---|---|
| 1 Branches | `GET/POST /admin/branches`, `GET/PATCH /admin/branches/{id}`; deactivation is `PATCH {is_active:false}` (inv#5). Code unique per organisation (existing constraint). |
| 2 Outside locations | `kind` already exists (`clinic`, `outside_location`); a CHECK constraint now closes the vocabulary. The service refuses `outside_location` with 422 `outside_locations_disabled` while `get_setting("locations.outside_enabled", organisation_id=…)` is false; the screen hides the option from the same flag returned by `GET /admin/branches/options`. |
| 3 Departments | New table `department` (`BranchScoped`, legacy trace, code unique per branch). `GET/POST /admin/branches/{id}/departments`, `PATCH /admin/departments/{id}`. |
| 4 Users | `GET/POST /admin/users`, `GET/PATCH /admin/users/{id}`: roles (`user_role`), branches (`user_branch`, one default) or `all_branches`, departments (new `user_department`, each must belong to one of the user's branches). Username and mobile keep F-01's system-wide unique indexes. |
| 5 Block | `POST /admin/users/{id}/block` and `/unblock`. Block sets `is_blocked` and calls the existing `auth.service.revoke_all_sessions`; `get_actor` already refuses a blocked user's token at the next request (`user_can_sign_in`). Refuses blocking yourself (422 `cannot_block_self`). Past records keep the name because users are never deleted. |
| 6 Password | `POST /admin/users/{id}/reset-password {temporary_password}`: strength rule (`check_password_strength`), Argon2id hash, `must_change_password = true`, sessions revoked. `POST /auth/change-password {current, new}` for the user. While `must_change_password` is set, `get_actor` marks the actor and every `require(...)` and plain `signed_in()` rule refuses with 403 `password_change_required`; only `/auth/me`, `/auth/logout` and `/auth/change-password` use `signed_in(allow_pending_password=True)`. Audit rows mask `password_hash` (existing `__audit_masked__`). |
| 7 Roles and matrix | `GET /admin/roles`, `POST /admin/roles`, `PATCH /admin/roles/{id}` (rename, deactivate); `GET /admin/permissions` (catalogue grouped by module, from `PERMISSIONS`); `PUT /admin/roles/matrix` saves the whole matrix: `[{role_id, version, permission_codes[]}]`, each role's `version` checked (inv#11) and bumped when its grants change; grants are `role_permission` rows activated or deactivated, never deleted (inv#5). |
| 8 No release | Already true: `get_actor` calls `load_permissions` on every request. Kept, and tested. |
| 9 Lock-out guard | `access/guard.py: assert_admin_remains(db, organisation_id)` runs after the flush and before the commit of every user, role and matrix change: at least one active, unblocked, non-system user must hold, through active roles and grants, both `admin.users.manage` and `admin.roles.manage`; otherwise 409 `last_administrator` and the transaction rolls back. |
| 10 Branch isolation | Department and user-branch reads go through `scoped`/`ensure_visible` (NotFound for other branches, inv#2). An administrator without `all_branches` sees and assigns only their branches. |
| 11 Organisation isolation | Every admin query is `scoped` to the actor's organisation; ids of another organisation answer 404. |
| 12 Licence | Columns on `organisation`: `licence_holder`, `licence_users_allowed`, `licence_branches_allowed`, `support_ends_on`. `PUT /admin/organisation/licence` (`admin.settings.manage`). `GET /admin/licence-status` returns counts (active unblocked non-system users; active branches of both kinds) and `over_users`/`over_branches`, each false while `licence.warn_over_limit` is off or no limit is set. |
| 13 Branding | Organisation: existing `logo_file_id` plus `display_name`, `accent_colour` (`#RRGGBB`, validated), `bill_header_lines`; branch: the same four as nullable overrides. `PUT /admin/organisation/branding`, `PUT /admin/branches/{id}/branding` (`admin.settings.manage`). `/auth/me` returns the resolved `branding` (branch value, else organisation) with a signed, expiring logo link (existing `files` service). The shell sets the `--accent` variable that `theme.css` already reads; `theme.css` derives the dark and soft shades with `color-mix`, so no screen sets a colour (inv#13). |
| 14 Screens | `features/admin/BranchesPage.tsx` (route `/admin/locations`), `features/admin/UsersPage.tsx` (route `/admin/users`) with `UserForm`, `BranchForm`, `DepartmentList`, `PermissionMatrix`, `LicenceWarning`; `features/account/ChangePasswordPage.tsx` (route `/account/password`, also the forced screen). Menu group **Setup** in `components/layout/menu.ts` with `admin.users.view` and `admin.branches.view`. New shared components first in the gallery: `DataTable`, `FilterBar` (search + filter chips, the prototype's `dirBar`), `Checkbox`, `Select`, `Dialog`. |
| 15 Audit, version, idempotency | Audit is automatic for every model (session hook). Editable records send `version` (`check_version`); creates (`POST` branches, departments, users, roles) go through `run_once` with `Idempotency-Key`. |

**Permission catalogue added (seeded defaults, §3.2).**

| Code | Module | Default roles |
|---|---|---|
| `admin.branches.view` | Branches, users, roles, settings | admin, manager |
| `admin.branches.manage` | Branches, users, roles, settings | admin |
| `admin.users.view` | Branches, users, roles, settings | admin, manager |
| `admin.users.manage` (exists) | Branches, users, roles, settings | admin |
| `admin.roles.manage` | Branches, users, roles, settings | admin |
| `admin.settings.manage` (exists) | Branches, users, roles, settings | admin |
| `audit.view` (exists) | Activity history | admin, manager |
| `files.upload`, `files.view`, `files.original` (exist) | Files | admin (the features that use files grant their roles) |

Seeded roles per organisation (`access/defaults.py`): `admin` Organisation admin, `manager`
Manager / Owner, `reception` Receptionist, `doctor` Doctor, `procedure_staff` Junior doctor /
procedure staff, `pharmacist` Pharmacist.

**Defaults never overwrite an administrator's choices.** `sync-permissions` (existing command)
now also, per organisation: creates any missing seeded role by code, and grants a code to its
default roles **only in the run that first inserts that code**. A later feature that adds codes
therefore gets its defaults once; an administrator's later removal is never undone. `bootstrap`
creates the six roles and makes the first user `admin`.

## Reuse

- F-01's `scoped` and `ensure_visible` (inv#2), `require`/`signed_in`/`public` (inv#3),
  `check_version` and `run_once` (inv#11), the audit session hook and `record_event` (inv#6),
  `check_password_strength` and `hash_password` (inv#7), `revoke_all_sessions` (written in F-01
  for exactly this use), `load_permissions` on every request, `files` signed links,
  `settings_stub.get_setting`, the synthetic `world` fixtures and `sync_permissions`.
- Existing columns: `Branch.kind`, `AppUser.is_blocked`, `must_change_password`, `all_branches`,
  `Organisation.logo_file_id`, `Role.version`.
- Screens: `AppShell`, `PageHeader`, `Card`, `Badge`, `Note`, `Avatar`, `TextField`, `Button`,
  the loading, empty and error states, `lib/api.ts`, the existing `PasswordNotice` stub in the
  shell (now linked to the change-password screen).
- Rejected: a separate permission service or cache (permissions are already read per request
  and the query is indexed; a cache would break requirement 8); deleting grant rows (inv#5).

**Build / Reuse / Buy.** Not applicable: F-02 extends F-01's in-house role and permission model
and its admin screens; it introduces no new nontrivial capability. An external authorization
engine (for example Casbin or Oso) would add a second authority for "who may do what" beside
`core/permissions.py` for a fixed role × action matrix, so none is considered.

## Contracts / schema / data changes

One Alembic migration `f_02_organisation_access` (inv#4, inv#14):

- `organisation`: add `display_name` varchar(150) null, `accent_colour` varchar(7) null,
  `bill_header_lines` text null, `licence_holder` varchar(150) null, `licence_users_allowed`
  integer null, `licence_branches_allowed` integer null, `support_ends_on` date null.
- `branch`: add `display_name`, `logo_file_id` (FK `stored_file`, RESTRICT), `accent_colour`,
  `bill_header_lines` (all null); CHECK `kind IN ('clinic','outside_location')`.
- New `department`: shared columns, `organisation_id`, `branch_id`, `code`, `name`, legacy
  trace; unique (`branch_id`, `code`); legacy index.
- New `user_department`: shared columns, `organisation_id`, `user_id`, `department_id`; unique
  (`user_id`, `department_id`).
- No data migration; `sync-permissions` inserts the new codes and the default roles.
- `Docs/DATA_DICTIONARY.md` regenerated (`gen_data_dictionary.py`).

API (all under `/api/v1`, JSON, the existing error shape):

| Method and path | Rule |
|---|---|
| `GET /admin/branches`, `GET /admin/branches/{id}`, `GET /admin/branches/options`, `GET /admin/branches/{id}/departments` | `admin.branches.view` |
| `POST /admin/branches`, `PATCH /admin/branches/{id}`, `POST /admin/branches/{id}/departments`, `PATCH /admin/departments/{id}` | `admin.branches.manage` |
| `GET /admin/users`, `GET /admin/users/{id}`, `GET /admin/roles`, `GET /admin/permissions`, `GET /admin/licence-status` | `admin.users.view` |
| `POST /admin/users`, `PATCH /admin/users/{id}`, `POST /admin/users/{id}/block`, `/unblock`, `/reset-password` | `admin.users.manage` |
| `POST /admin/roles`, `PATCH /admin/roles/{id}`, `PUT /admin/roles/matrix` | `admin.roles.manage` |
| `PUT /admin/organisation/licence`, `PUT /admin/organisation/branding`, `PUT /admin/branches/{id}/branding` | `admin.settings.manage` |
| `POST /auth/change-password` | `signed_in(allow_pending_password=True)` |
| `GET /auth/me` (adds `branding`), `POST /auth/logout` | `signed_in(allow_pending_password=True)` |

`GET /admin/licence-status` is also shown on Branches and locations, so a user with
`admin.branches.view` may call it too (the rule accepts either view permission).

## Security implications

- **Authorization:** every new route declares one rule (inv#3; `test_permissions_declared.py`
  covers them). The menu hides entries, the server refuses (403) actions without the code.
- **Tenancy:** all reads and writes scoped to the actor's organisation, and branch-owned rows
  (departments, user branches) to their branches; other ids answer 404, never 403 (inv#2).
- **Privilege escalation:** only `admin.roles.manage` changes grants and only
  `admin.users.manage` changes a user's roles; a role or user of another organisation cannot be
  referenced (ids checked through `ensure_visible`); the lock-out guard prevents removing the
  last administrator; an administrator cannot block themselves.
- **Sessions:** block and password reset revoke every session (refresh tokens); the access
  token fails at its next request because `get_actor` re-reads the user.
- **Secrets:** temporary passwords are hashed and never stored, logged or audited in clear
  (inv#7); the response never echoes them.
- **Branding:** accent colour validated as `#RRGGBB` and applied only as a CSS variable; the logo
  is a stored file reached through a signed, expiring link (inv#12).
- **Licence warning** never blocks (REQ-ACC-009).

## Rollback

Revert the merge commit on `develop`, then `alembic downgrade` one revision: the migration's
downgrade drops `user_department`, `department`, the CHECK constraint and the added columns. Run a
backup first (README order: backup, then migrate; same for downgrade). Granted rows for the new
permission codes stay in `role_permission` and are harmless; `sync-permissions` marks codes that
no longer exist in code inactive.

## Testing

Focused per task (pytest on `renew_test`, Vitest for screens):

- **T01** `tests/test_admin_branches.py`: create, edit, deactivate, code unique, outside
  location refused while the switch is off and allowed when on, departments per branch,
  NotFound across branches and organisations, version conflict, idempotent create, audit rows.
- **T02** `tests/test_admin_users.py`: create with roles, branches, departments; department
  outside the user's branches refused; block revokes sessions and the next request is 401;
  cannot block self; reset-password forces the change and `password_change_required` blocks
  other routes; change-password with a wrong current password refused; no password in audit.
- **T03** `tests/test_roles_matrix.py`: seeded roles and defaults; matrix save with versions;
  a grant change takes effect at the next request (AC-ACC-03); lock-out guard for removing a
  grant, a role from the last admin, deactivating the admin role, and blocking the last admin;
  `sync-permissions` grants defaults only to newly inserted codes.
- **T04** `tests/test_licence_branding.py`: over-limit flags with the switch on and off; branding
  resolution branch → organisation; accent colour validation; `/auth/me` carries branding.
- **T05** Vitest for each page (loading, empty, error states, permission-hidden actions);
  gallery entries for the new components; Playwright `e2e/admin.spec.ts` at three widths with
  `E2E_SCREENSHOTS` for the prototype sign-off.
- **T06** `tests/test_isolation_acc.py`: AC-ACC-01 (receptionist of TVM gets 404 for another
  branch's department and user-branch record, even by id), AC-ACC-02 (blocked user cannot sign
  in, audit and records still show their name), AC-ACC-03, AC-ACC-04 (every F-02 list and
  detail endpoint returns nothing of another organisation).

Adversarial (High-Risk): an administrator of organisation A sending ids of organisation B to
every write endpoint; a user without `admin.roles.manage` calling the matrix save; a token issued
before a block; a temporary-password user calling an admin route.

Full backend suite and screen tests run once at the Feature boundary; CI runs both on the PR.

## Material scope

`backend/app/modules/org/`, `backend/app/modules/access/`, `backend/app/modules/auth/`
(`deps.py`, `routes.py`, `schemas.py`, `service.py`), `backend/app/core/permissions.py`,
`backend/app/core/settings_stub.py`, `backend/app/core/request_context.py` (actor flag),
`backend/app/cli.py` (`bootstrap`, `sync-permissions`), `backend/app/devdata/synthetic.py`,
`backend/app/main.py` (router registration), `backend/alembic/versions/` (one migration),
`backend/tests/`, `Docs/DATA_DICTIONARY.md`; `frontend/src/features/admin/`,
`frontend/src/features/account/`, `frontend/src/components/` (new shared components and the
gallery), `frontend/src/components/layout/` (menu, shell branding, password notice link),
`frontend/src/app/App.tsx`, `frontend/src/lib/` (types), `frontend/src/styles/theme.css`
(derived accent shades), `frontend/e2e/admin.spec.ts`; at Verify the canonical documents and the
Master PRD.

## Estimate

### Effort

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 12 h | 20 h |
| Agent compute | 9 h | 17 h |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| T1 (F-02-T01) Branches, outside-location kind, departments, migration | 1 / 2 | 1.5 / 2.5 |
| T2 (F-02-T02) Users, block, password reset and forced change | 1.5 / 3 | 2 / 3.5 |
| T3 (F-02-T03) Roles, permission matrix, defaults, lock-out guard | 1.5 / 3 | 2 / 3.5 |
| T4 (F-02-T04) Licence details and warning, branding and `/auth/me` | 1 / 2 | 1.5 / 2.5 |
| T5 (F-02-T05) Admin screens, shared components, change-password screen | 3 / 5 | 3.5 / 6 |
| T6 (F-02-T06) Isolation and acceptance tests (AC-ACC-01 to 04) | 1 / 2 | 1.5 / 2.5 |

### Proof and validation cardinality

One configuration: Python 3.12 + PostgreSQL 15 (CI service) and the local Windows machine
(PostgreSQL 15.8); Node 22. Focused local tests per task as in *Testing*. Largest expensive node:
the CI `Backend` job (~2–3 min). No intermediate `dia-ci-full` run is needed. Feature-close
integration: full backend suite, screen tests, Playwright at three widths with screenshots
beside the prototype (Users and roles, Branches and locations) shown to the Product Owner.
Mandatory selected CI at PR readiness: `CI` / `Backend` and `CI` / `Frontend` green at the exact
head.

### Confidence and unknowns

MEDIUM. Unknowns: how many new shared components the screens need before they match the
prototype (estimated five); whether the matrix editor stays usable on mobile (a horizontally
scrolling table inside its card is the planned fallback, to be shown at sign-off).

### Cheaper safe alternative

Backend only (T01–T04, T06) with the screens moved to a later feature: P50 6 h / P90 11 h. It
leaves PRD requirement 14 and the "Done when" line (the administrator manages them) unmet, so it
is not chosen.

### Actuals and forecast

Not applicable yet: no task is past Ready.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|

None: the database login, CI and Actions are already in place from F-01.

## Execution recommendation

Six tasks, run **one at a time** (one lane): T1 → T2 → T3 → T4 → T5 → T6. Dependencies: T2 needs
T1 (departments for user assignment); T3 needs T2 (the lock-out guard covers user roles and
blocking); T5 needs T1–T4 (the API it calls); T6 needs T1–T3. T4 has no dependency on T2 or T3
but shares `organisation` columns and the one migration with T1, and every task changes
`backend/app/core/` or `modules/access` (High-Risk paths), so no pair meets the A8 safe class.
The migration is written in T1 with all F-02 columns, so later tasks add no migration.

Faster option and trade-off: run T4 beside T2 after T1 — saves about 1.5 h elapsed, costs a
likely conflict in `permissions.py`, `settings_stub.py` and the auth schemas, and a second
reviewer context.

## Open architecture decisions

None. Design choices that follow from the PRD and F-01 and need no Product Owner decision:
username and mobile stay unique system-wide (PRD req. 4, corrected); licence and branding live
on `organisation` and `branch` rather than separate tables (one row each); defaults are granted
only when a code is first inserted, so administrator edits are never overwritten.

## Design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Approved PRD `Docs/features/11/PRD.md` req. 1–15 (Master PRD F-02-T01–T06; REQ-ACC-001–006, 008, 009; REQ-LOC-007; AC-ACC-01–04). Hard boundaries: inv#2 (scoping), inv#3 (server-side rules), inv#5 (never delete), inv#6 (audit), inv#7 (hashes only), inv#11 (versions and idempotency), inv#13 (look only in the theme). The two switches trace to the CLAUDE.md rule decided in definition. The derived accent shades and the "either view permission" rule for the licence status are implementation preferences, not blockers. |
| **2. Current runtime owner(s)** | Users, roles, branches: live in the database, written only by `cli bootstrap` and `devdata.synthetic` (development); no API or screen. Permissions: live, `core/permissions.py` + `sync-permissions`; read per request by `auth.deps.load_permissions`. Blocking: `is_blocked` column and `user_can_sign_in` live; nothing sets it. Forced change: `must_change_password` column and the shell's `PasswordNotice` stub are built-but-unwired. Session revocation on block: `revoke_all_sessions` built-but-unwired. Departments, licence, branding (except the organisation logo column): none. |
| **3. Relevant historical evidence** | F-01's decision to read permissions per request (no permissions in the token) is what makes AC-ACC-03 hold; F-01's `bootstrap` gives the first administrator every permission through one `admin` role. |
| **4. Prior failure / superseded approach** | None found in this build. A common failure of role editors elsewhere: re-seeding defaults on every deploy silently undoes an administrator's changes, and an editor that lets the last administrator remove their own rights locks the clinic out. |
| **5. Why this design does not repeat it** | Defaults are granted only when a code is first inserted, so a re-sync never re-grants what an administrator removed; the lock-out guard runs in the same transaction as every change that could remove the last administrator. |
| **6. Responsibility-boundary test** | No probabilistic component. One semantic authority for "who may do what": the `role_permission` rows read by `load_permissions`; `core/permissions.py` is the authority for which codes exist and their defaults only. One authority for "what a user may see": `core/scoping.py`. The menu reads the same permissions from `/auth/me`; it hides, it never decides. |

**Responsibility classification**

| Responsibility | Class |
|---|---|
| Refusing an action without the permission | HARD ENFORCEMENT |
| Limiting rows to organisation and branches | HARD ENFORCEMENT |
| Refusing the change that removes the last administrator | HARD ENFORCEMENT |
| Refusing a blocked user and a pending-password user | HARD ENFORCEMENT |
| Refusing outside locations while switched off | HARD ENFORCEMENT |
| Seeding roles and default grants | RECONSTRUCTION / MECHANICS |
| Counting users and branches against the licence | RECONSTRUCTION / MECHANICS |
| Resolving branding (branch, else organisation) | RECONSTRUCTION / MECHANICS |
| Showing or hiding menu entries and actions | RECONSTRUCTION / MECHANICS |

**Displaced owners**

| Owner | Disposition |
|---|---|
| `cli bootstrap` creating one `admin` role with every permission | REUSE / MODIFY — creates the six seeded roles; the first user gets `admin`, which by default holds every admin code |
| `devdata.synthetic` building roles from explicit permission lists | KEEP — tests still build exact roles; it also calls the default-role seeding for realistic worlds |
| Shell `PasswordNotice` stub | REPLACE — links to the change-password screen; the server enforces the change |
| `settings_stub` defaults | TEMPORARY BRIDGE — the two new keys move into the settings registry in F-03 with the same names |

**Historical mechanisms**

| Mechanism | Principle it protected | Protected now by | Disposition |
|---|---|---|---|
| Permissions read on every request (F-01) | A rights change applies without a new sign-in | PRD req. 8, AC-ACC-03 | REUSE |
| One all-powerful bootstrap role (F-01) | The first administrator can do everything | PRD req. 7 and 9 (seeded admin role, lock-out guard) | REPLACE |

---

*Frozen revision: <commit SHA, filled in once the planning package that binds this spec is
approved by the one planning `dia-decision`>.*
