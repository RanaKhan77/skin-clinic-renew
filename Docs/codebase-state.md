# Codebase state

What is built and wired today, as opposed to what is planned. `verify` updates it when a Feature
changes it. Last updated at Feature #19 (F-03) Verify, on the F-03 branch.

## Built and live

Nothing is in production yet. Everything below runs in development only (API 8030, screens 5180).

## Built, merged into `develop` (F-01, Feature #2)

- **Foundation (F-01-T01, T02):** FastAPI, SQLAlchemy 2, Alembic, Pydantic 2 backend; React 19,
  Vite, Tailwind 4 screens; shared base columns and decimal column types; refuses to start without
  `SQLALCHEMY_DATABASE_URI`. Migrations `8327d793b8c0` (organisation and access) and
  `d741c2399f22` (stored files).
- **Sign-in (T03):** username or mobile and password, Argon2id hashes, lock-out after repeated
  failures, short access tokens with an httpOnly refresh cookie, idle lock.
- **Scoping and permissions (T04):** `scoped` queries; every route declares an access rule, and a
  test fails any route without one.
- **Audit (T05):** automatic before-and-after audit rows for every write, plus explicit events for
  sign-in, failed sign-in and lock-out.
- **Files (T06):** private storage, viewing copy without location data, signed expiring links.
- **Screens (T07):** sign-in, app shell with permission-filtered menu, home, not-found, and the
  shared UI parts with the gallery at `/dev/ui` (development only).
- **Test tools (T10, part):** pytest harness on `renew_test`, Vitest, Playwright at three widths;
  generator of invented organisations, branches and users.
- **CI (T08 a):** workflow `CI`, jobs `Backend` and `Frontend`, green on draft PR #7.
- **Containers (T08 b):** Docker compose with `api` and `web`; database outside Docker; no migration on start.
- **Backup and restore (T09):** `backup`, `restore`, `restore-check` commands; 14 sets kept by default (setting); daily Windows scheduled task documented for the development machine.
- **Checks at F-01:** 84 backend tests, 20 screen tests, 6 browser tests.

## Built, merged into `develop` (F-02, Feature #11)

- **Branches and departments (F-02-T01):** branches with code, address, GSTIN, phone, email and kind
  (`clinic`, `outside_location`; outside locations only while `locations.outside_enabled` is on);
  departments per branch; deactivate, never delete. Migration `b3f1c2a9d0e4`.
- **Users (T02):** several roles, branches (or all branches) with a default branch, departments;
  block and unblock (sessions stop); administrator's temporary password and the forced change;
  change of one's own password, counted toward lock-out.
- **Roles and permissions (T03):** six roles seeded per organisation with their default codes
  (`access/defaults.py`); roles can be added, renamed and deactivated; `PUT /admin/roles/matrix`
  saves the permission matrix with versions; the lock-out guard (`access/guard.py`) keeps one active
  administrator; permission changes apply at the next request.
- **Licence and branding (T04):** licence details and the over-limit warning (setting
  `licence.warn_over_limit`); organisation branding with branch overrides; `/auth/me` returns the
  resolved branding with a signed logo link. Edited on Admin › Settings › Organisation and print
  since F-03.
- **Admin screens (T05):** Setup › Users & roles (with the permission editor) and Branches &
  locations (with departments); the change-password screen; the shell shows the branding name, logo
  and accent colour. Shared parts `DataTable`, `FilterBar`, `Checkbox`, `ChoiceGroup`, `Select`,
  `Dialog` in the gallery.
- **Isolation tests (T06):** AC-ACC-01 to 04 through the API; every admin route has an organisation
  isolation case, read from the route table.
- **Browser tests:** desktop width by default (`E2E_WIDTHS`); tablet in one later pass; mobile web
  paused (Product Owner decision, issue #11).
- **Checks at F-02:** 200 backend tests, 59 screen tests, 3 desktop browser tests (before the
  Verify repairs).

## Built in F-03 (merged into `develop`)

- **Settings registry and catalogue (F-03-T01, T02):** module `modules/settings`. Every setting is
  declared once in `catalogue.py` (a `SettingDef` in `registry.py`): key, §11 area, label and help,
  scope (organisation, branch, role or user), type, default, range or choices, permission, stage
  (`built` or `later`, with the feature that builds it) and `installation_only`. All §11 settings
  plus those F-01 and F-02 read are registered; settings whose feature is not built are Later
  stage (shown, not changeable, 409 `setting_later_stage`). `settings_stub` is removed:
  `app.modules.settings.service.get_setting` replaces it with the same signature (plus optional
  `db`, `role_ids`, `user_id`).
- **Values per scope with change history (T01):** table `setting_value` (one row per organisation,
  branch, role or user target; JSON value; `version`). Resolution: own value, a branch falls back to
  the organisation-wide value, several roles take the most generous value (`role_combine`), else the
  default. Changes check permission, scope target, visibility, value and version; audited with old
  and new values, a reset also by a `setting_reset` event. `secret` settings cannot be stored until
  encryption exists (F-24). Security defaults follow §11: password at least 8 characters with
  letters and numbers, lock-out after 5 attempts for 15 minutes, 30 minutes idle.
- **Installation-only settings (task #24; Product Owner decision 7760574233 on #19):**
  `security.password_min_length`, `security.sign_in_attempts_per_minute` and `backup.keep_sets`
  are read without an organisation (bootstrap command, per-address sign-in limit, backup job). They
  stay at their catalogue default, are listed with `installation_only` and shown read-only ("Set by
  the server installation"); `PUT` and reset answer 409 `setting_installation_only`. Server
  configuration of them comes with F-23.
- **Registry check (T01, T02):** `tests/test_settings_registry.py` fails on a `get_setting` key
  that is not declared, on an inconsistent entry (default outside its range, unknown area, scope or
  permission), and on a setting read without an organisation that is changeable.
- **Number series engine and administration (T03):** `numbering.py`; tables `number_series`
  (pattern with `{branch}`, `{fy}`, `{number}`, padding, reset rule `never` or `financial_year`, per
  branch or organisation-wide) and `number_series_counter` (last number per period). Series:
  patient (per branch, never reset), bill series per bill category (created by `ensure_series`),
  receipt, purchase entry, item code, employee code. `next_number` takes the counter under a row
  lock in the caller's transaction: no shared numbers, no gaps after a rolled-back save. The
  financial-year label moves on the first day of `numbering.financial_year_start_month` (4 =
  April) in the branch's time zone. An administrator may change the format and raise the next
  number, never lower it (422 `number_cannot_be_lowered`); audited. Counters are where F-05 loads
  the current application's last numbers.
- **Print settings (T04):** `printing.py`. The print header is resolved from one source per field
  (F-02 branding, branch value else organisation; address, phone, email, GSTIN and drug licence
  numbers from the branch); paper size per print `print.paper.<print>` (A4 or A5 for every print of
  §10.1, default A4; Product Owner decision 7761814044 on #19); `print.declaration_text` and
  `print.terms_text`. Print features (F-09, F-11, F-12, F-13, F-15, F-19) call `print_header`,
  `paper_size` and `footer_texts`.
- **Admin › Settings screen (T05 in the Master PRD, task #24):** `features/settings/` at
  `/admin/settings` (permission `admin.settings.view`), one tab per §11 area in the prototype's look,
  saves on change; each setting shows its value, default and last change; Later-stage and
  installation-only badges; branch-, role- and user-scoped settings set per target. Organisation
  and print tab edits F-02 branding (organisation and each branch), the licence details, the print
  settings and shows the print header preview; Numbering tab lists each series with its next
  number. New shared parts in the gallery: `SettingRow`, `SettingText`, `Switch`, `Tabs`,
  `TextArea`.
- **Routes (under `/api/v1/admin`):** `GET /settings/areas`, `GET /settings`, `PUT /settings/{key}`,
  `POST /settings/{key}/reset` (read with `admin.settings.view`; a change also needs the setting's
  own permission or `admin.settings.manage`), `GET /number-series` (`admin.settings.view`),
  `PUT /number-series` (`admin.settings.manage`), `GET /print/header?branch_id=`
  (`admin.settings.view`).
- **Permissions:** `admin.settings.view` (Organisation admin, Manager / Owner),
  `admin.settings.manage`, `admin.settings.billing`, `admin.settings.reports` (Organisation admin;
  the Manager may be given Billing and Reports).
- **Migration:** `471d29e1a728` (`setting_value`, `number_series`, `number_series_counter`; no data)
  follows `b3f1c2a9d0e4`; F-21's `c7e5a1f0b921` follows it.

## Built, on the F-21 branch (not yet merged into `develop`; Product Owner–directed path, issue #29)

- **Notifications (F-21-T01):** table `notification` (organisation- and branch-scoped, one row per
  recipient, not audited); migration `c7e5a1f0b921` (the Alembic head, after F-03's
  `471d29e1a728`). The ten kinds of REQ-NTF-001 and §9 with their target roles and the features
  that raise them (`notifications/kinds.py`); `notify(...)` to users or to a role within a branch
  (only active, unblocked users who can see the branch). Bell API `/api/v1/notifications`: my list
  (unread first, paged), unread count with the refresh interval, mark read, mark all read; both
  marks are safe to repeat. No feature raises a notification yet: F-06/F-08, F-12, F-13, F-14,
  F-15, F-16, F-17 and F-20 call `notify` when they are built.
- **Settings (declared in F-03's catalogue; Product Owner decisions 7761814521 and 7762884052 on
  #29):** Messages tab: `notifications.in_app_enabled` (organisation, on/off, default on),
  `notifications.page_size` (20, 5 to 100), `notifications.poll_seconds` (60, 15 to 600); Reports
  and data tab: `activity.page_size` (50, 10 to 200). Dates use F-03's `org.time_zone` where a
  branch has none. With `notifications.in_app_enabled` off, `notify` stores nothing, the bell API
  answers empty and the top bar hides the bell; the activity history is not affected.
- **Activity history (F-21-T02):** read-only `GET /api/v1/admin/activity` and `/options` with
  `audit.view` (Admin and Manager by default): search of `audit_log` by date range (the branch's
  calendar days), activity type (audit actions and the §10.2.4 types), user, record and branch,
  newest first, paged; branch-limited viewers see only their branches' rows. New index
  `ix_audit_log_org_user_time`. Screen Setup › Activity history with the values before and after.
- **Shared parts:** `NotificationList`, `CountDot`, `Pager`, `ValueChanges`, and a detail row in
  `DataTable`, in the gallery. The top bar's Bell (`layout/NotificationBell.tsx`).
- **Development data:** `Synthetic.notifications` adds invented notifications; `seed-synthetic`
  gives them to the administrator.

## Built, not wired

- Number series are not yet used by any record: patients (F-06), bills and receipts (F-11) and the
  other series take their numbers from `next_number` when their features are built.
- Print header, paper size and footer texts have no print to use them until F-09, F-11 and later
  print features; each provides an A5 layout for the prints it owns.
- Installation-only settings stay at their catalogue default until server configuration (F-23).
- `secret` settings (for example the WhatsApp API key) cannot be stored until encryption (F-24).
- Doctor and state links on users and branches wait for their masters (F-04).
- `notify` has no caller yet; the §10.2.4 types for bills, stock, items and purchase returns name
  the table and action their features will write (`audit/activity.py`) and show no rows until then.
- The branch screen has no State field until the states list of F-04 (Product Owner waiver).
- Open rules from F-02 Verify (issue #26): links to deactivated branches, lock-out after a reset,
  case-insensitive code uniqueness in the database, branches created by a branch-limited
  administrator, editing users with inactive items, PNG logo transparency.
- Sign-in rate limit is per process; a shared store is needed if the API runs as several processes (F-23).
- File storage is local disk; the server's object-storage driver comes with F-23.
- Behind the `web` container the API sees nginx's address, so the per-address sign-in limit and the audit address are shared by all users there (as with the Vite proxy); proxy-header trust comes with F-23.
- The development database login is the `postgres` superuser; a limited application login comes with F-23.

## Known gaps

- Backups stay on the same machine; off-server copies and the server schedule come with F-23.
- HTTPS and the production environment come with F-23.
- Patient, bill and stock generators come with F-06, F-11, F-14.
