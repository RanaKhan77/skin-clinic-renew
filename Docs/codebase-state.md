# Codebase state

What is built and wired today, as opposed to what is planned. `verify` updates it when a Feature
changes it. Last updated at Feature #95 (F-11) Verify, on the Feature branch `feature/F-11-billing`.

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

## Built in F-21 (merged into `develop`; Product Owner–directed path, issue #29)

- **Notifications (F-21-T01):** table `notification` (organisation- and branch-scoped, one row per
  recipient, not audited); migration `c7e5a1f0b921` (after F-03's `471d29e1a728`; F-04's
  migrations follow it). The ten kinds of REQ-NTF-001 and §9 with their target roles and the features
  that raise them (`notifications/kinds.py`); `notify(...)` to users or to a role within a branch
  (only active, unblocked users who can see the branch). Bell API `/api/v1/notifications`: my list
  (unread first, paged), unread count with the refresh interval, mark read, mark all read; both
  marks are safe to repeat. No feature raises a notification yet: F-06/F-08, F-12, F-13, F-14,
  F-15, F-17 and F-20 call `notify` when they are built (F-16 raises `follow_up_overdue`).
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

## Built in F-04 (merged into `develop` as `6036bd1`; Feature #25)

- **Masters framework (F-04-T08 rules; PRD #25 req. 1):** module `modules/masters`. Every master
  is declared once in `catalogue.py` as a `MasterDef` (`framework.py`): key, title, group, model,
  kind (`simple` list with inline add, or `rich` with an edit form), its `FieldDef` fields (type,
  required, length, range, choices, referenced master, unique, immutable, importable), match key,
  search fields, read and write permissions and locked values. `validate_row` applies the same
  rules to the screen, the API and the import; `check_catalogue` (tested) keeps the catalogue in
  step with the models and permissions. The catalogue holds 29 masters in six groups (Billing,
  Front desk, Clinical, Pharmacy, Places, Doctors and treatments); with doctor branches, weekly
  timings, treatment rates and required details they make 33 tables, one table per master, each
  with the shared columns and legacy trace.
- **Shared rules:** add, edit, deactivate and reactivate; **no delete** (no `DELETE` route under
  `/admin/masters`, tested; a delete request answers 405). A reference accepts only an active row
  of the organisation, except that an edit keeps the value the record already holds, so a
  deactivated value stays on its records and is not offered for new ones. **Locked values**
  (`system_code`): `payment_mode` Cash and `appointment_type` Consultation, created per
  organisation by `system_values.ensure_system_values` (called by `bootstrap`, `seed-synthetic`
  and `sync-permissions`); they cannot be deactivated or renamed (409 `locked_value`). **Used in**
  (`usage.py`): per row, the count of referencing rows per table, found from the foreign keys in
  the model metadata, so later features' tables are counted when they exist. Names (and codes)
  unique per organisation, case-insensitive. Creates take an `Idempotency-Key`, edits and status
  changes a `version`; every change is audited by the session hook.
- **Billing-side lists (T03, T04):** payment modes, bill categories, GST rates, tax rates (CGST,
  SGST, IGST, cess flag, valid from / to; a cess rate is offered for new records only while
  `billing.cess_on_new_bills` is on), referral agents (commission by percent or amount), corporate
  discounts, enquiry sources; appointment types, genders and purchase types as simple lists.
- **Bill series per branch (T03; tech spec decision 5):** creating or reactivating a bill category
  calls F-03's `ensure_series` for `bill.<code>` on every active branch (`billing.py`); the bill
  category code is immutable. F-02's branch service (`org/service.py`) gives a new branch, and a
  reactivated branch, every active category's series (`ensure_bill_series_for_branch`).
- **Clinical and pharmacy masters (T05, T06):** clinical fields, diagnosis keywords, document
  types, investigation categories and investigations; medicines and items (an empty item code takes
  F-03's `item_code` series), item categories, brands, units, shelves, generic names; suppliers;
  countries, states (GST state code), places and cities. `branch.state_id` is now a foreign key to
  `state`; the branch service refuses another organisation's state and a newly chosen inactive one.
- **Doctors (T01):** profile (department, fees, free revisit days, registration fee and validity,
  commissions, registration number, qualification, photo and signature as private files of the new
  categories `doctor_photo` and `doctor_signature`); the branches where they work (replaced only
  within the actor's branches); weekly timings per branch (day, start, end, slot length, break,
  valid from / to; overlapping rows refused, 422 `schedule_overlap`); the linked user:
  `app_user.doctor_id` is now a foreign key to `doctor` with a partial unique index (one user per
  doctor), set from the doctor form.
- **Treatments (T02):** treatment categories (defaults copied to a new treatment) and the procedure
  master with every §9.13.6 field. **Effective-dated rates:** a rate is added, never edited, and
  may not be dated in the past; `treatments.rate_on(db, procedure_id, on_date)` returns the rate in
  force on a date; a rate not yet in force may be withdrawn, one in force may not (409
  `rate_in_use`); adding a later rate changes no saved row. **Required details** per treatment
  (label, type text / number / choice / photo, required, order) in `procedure_requirement`.
- **Excel import (REQ-MST-007, D-26; `excel.py`):** for every master and for doctor timings:
  template (sheet "Data" plus "Allowed values"; text that could run as a formula is escaped),
  preview (per-row action `add` / `update` / `unchanged` and errors, nothing saved) and save (the
  same file again with an `Idempotency-Key`; valid rows saved, rows with errors skipped). Preview
  and save run the same code, each row in a savepoint, with the same rules as the screen. Rows match
  on code before name (medicines without an item code by name; several matches refused). Behind the
  setting `masters.excel_import` (organisation, default on, area Reports and data, permission
  `admin.settings.reports`); off answers 409 `import_disabled` and hides Import. **File guards:**
  `.xlsx` only (a zip with a workbook part; macro parts and `.xlsm` refused), at most
  `files.max_upload_mb`, fixed technical caps on unpacked size, parts, rows and columns, openpyxl in
  read-only mode with defusedxml (no entity declarations), formula cells refused as row errors; the
  file is never stored, only its name, SHA-256 and counts reach the audit event `masters.import`.
  Whole numbers are read by one bounded parse (`framework.bounded_whole`: ASCII digits, within the
  column's integer or id range) shared by the screen and the import.
- **Admin › Masters screens (T07):** `features/masters/` at `/admin/masters?m=<key>`, menu Setup ›
  Masters & pricing (shown with `masters.view` or `masters.pharmacy.manage`), loaded on first open.
  Master picker and side list with counts; simple-list table with search, status filter, Used in,
  rename, deactivate / activate, locked values marked, inline add; generic form for the rich
  masters; doctor form (branches, weekly timings, photo, signature, linked user); treatment form
  (rate history, add a rate from a date, required details); import dialog. No Delete button.
  Desktop browser test `e2e/masters.spec.ts` with sign-off screenshots; tablet in the later pass.
- **Shared parts:** `SideList` (in the gallery), `SubText` `narrow` variant, a `tag` icon; the
  menu's `permission` accepts a list meaning any of them, through the helper `allowed()` in
  `layout/menu.ts`, also used by `RequirePermission`.
- **Routes (under `/api/v1/admin/masters`, rule `require_any("masters.view",
  "masters.pharmacy.manage")` on each, the master's own read or write rule checked in the
  service):** `GET ""` (catalogue the actor may see), `GET /{master}`, `GET /{master}/{id}`,
  `POST /{master}`, `PATCH /{master}/{id}`, `POST /{master}/{id}/deactivate` and `/reactivate`;
  `GET /{master}/import/template`, `POST /{master}/import/preview`, `POST /{master}/import/save`;
  `GET`, `PUT /doctors/{id}/branches`, `/doctors/{id}/schedule?branch_id=`, `/doctors/{id}/user`;
  `GET`, `POST /treatments/{id}/rates`, `POST /treatments/{id}/rates/{rate_id}/deactivate`;
  `GET`, `PUT /treatments/{id}/requirements`. Each has an organisation isolation case in
  `tests/test_isolation_acc.py`.
- **Permissions (module `masters`):** `masters.view` (Organisation admin, Manager / Owner),
  `masters.manage` (Organisation admin), `masters.pharmacy.manage` (Organisation admin,
  Pharmacist: pharmacy masters and purchase types; reads the GST rates and places they use).
- **Migrations:** `a4c7e2f91b35` (billing-side and simple lists; follows F-21's `c7e5a1f0b921`),
  `750b07c3d450` (clinical, pharmacy, places; `branch.state_id` foreign key), `fd9f6ab5856b`
  (doctors and treatments; `app_user.doctor_id` foreign key). Alembic head: **`fd9f6ab5856b`**. No
  data beyond the two locked values per organisation.
- **New dependencies (backend):** `openpyxl==3.1.5`, `defusedxml==0.7.1`.

## Built in F-06 (merged into `develop` as `e98f4a8`; Feature #44)

- **Patients module (F-06-T01 to T04):** `modules/patients` (`models.py`, `rules.py`, `schemas.py`,
  `service.py`, `routes.py`). Tables `patient` (organisation and branch scoped; patient number unique
  per organisation; normalised mobile; date of birth or an estimate from an age; gender, country,
  enquiry source and referral agent as foreign keys to the F-04 masters; four close columns
  `closed_into_id`, `closed_at`, `closed_by`, `closed_reason`, set together or empty together by the
  check `ck_patient_closed_together`), `visit` (patient, OP number, date and time, doctor, department,
  visit type, `consultation_fee_due`, `registration_fee_due` with a note each; moved here from F-09-T01),
  `patient_ledger` (the opening balance the migration loads, read-only here) and `patient_document`
  (private files). All carry the legacy trace; every change is audited by the session hook.
- **Rules (`rules.py`, no database):** the mobile is normalised to `+91` and 10 digits (another country
  code kept as `+` and 8 to 15 digits); names are compared without titles and one-letter initials, and
  are similar when they share a word of three or more letters or two words begin with the same three
  letters; a date of birth is worked out from an age and marked estimated (the same year matches an
  estimated date); `charges_due` is the one authority for the charges. Fees are counted per doctor. A
  revisit with the same doctor is free when an earlier visit that charged the consultation lies within
  the doctor's free revisit days (the day N itself included; 0 or empty days: always charged). The
  registration fee is not due while an earlier visit that charged it lies within the registration
  validity days (day N included; 0 or empty: only at the first visit to that doctor). Days are counted
  on the branch's local calendar (`branch.time_zone`, else `org.time_zone`).
- **Service:** `search` (name, mobile or patient number; filters all, new in 30 days, closed; closed
  duplicates only under the closed filter), `find_possible_duplicates` (the same mobile, or a similar
  name with the same birth date; a registration with possible duplicates answers 409
  `possible_duplicates` with the list in the error's `details` until the caller confirms), `register`
  (required fields, patient number from the branch's `patient` series, visit opened in the same
  transaction), `edit` (version check; the mobile re-checked), `open_visit`, `charges_preview`, `slip`,
  `close` and `reopen`. Opening a visit locks the patient row; a save that changes a mobile takes an
  advisory lock on organisation and mobile. A repeated create or visit submission with the same
  `Idempotency-Key` returns the first result. Outside-location branches' patients are never searched,
  matched or closed into clinic patients. Events `patient_saved_despite_duplicate`,
  `patient_closed_as_duplicate` and `patient_reopened` hold ids only (never a name or the reason text)
  and are searchable in Activity history by activity type.
- **Routes (under `/api/v1`):** `GET /reception/options` (`patients.view`), `POST /patients/search`
  (`patients.view`), `POST /patients/duplicates` (`patients.manage`), `GET /patients/{id}`,
  `GET /patients/{id}/visits`, `GET /patients/{id}/documents/{doc}/link` (`patients.view`),
  `POST /patients` (201), `PATCH /patients/{id}`, `POST /patients/{id}/visits` (201),
  `POST /visits/charges` (`patients.manage`), `GET /visits/{id}/slip` (`patients.view`),
  `POST /patients/{id}/close` and `/reopen` (`patients.close_duplicate`). Search text travels in
  request bodies, never in a URL. Free text refuses control characters (422 naming the field).
- **Permissions (module `patients`):** `patients.view` (Organisation admin, Manager / Owner,
  Receptionist, Doctor, Procedure staff, Pharmacist), `patients.manage` (Organisation admin,
  Receptionist), `patients.close_duplicate` (Organisation admin).
- **Number series:** a new series `visit` (the OP number, `OP{number}`, 6 digits, per branch, never
  reset) beside `patient`.
- **Settings (area Registration):** `registration.close_duplicates` (organisation, default on; off
  hides and refuses closing, reopening still allowed) and `patients.page_size` (default 20, 5 to 100).
  `registration.mobile_duplicate_check` stays Later stage and is not read: the same-mobile check is
  always on. `registration.intake_checklist_version` was a Later-stage entry; F-07 removed it (the reception intake is the checklist template, not a setting).
- **Reception screens (F-06-T05):** `features/reception/`, menu entries Register / search
  (`/reception/register`) and Patients (`/reception/patients`), both behind `patients.view`:
  search first, the duplicate list, the registration form with the visit-opening step and the charges
  preview, patient summary with details and past visits, edit, open a new visit, the OP slip (shown
  and printed through the browser, in the branch's date and time), and the close-duplicate dialog with
  a neutral wording when the kept record is not shown. Desktop browser test `e2e/reception.spec.ts`
  with sign-off screenshots; tablet in the later pass.
- **Shared parts (in the gallery):** `Detail` and `DetailList` (a labelled value), `AmountList`,
  `AmountRow` and `SummaryBox` (amounts due), `PrintSheet`, `SheetHeader` and `SheetSection` (a sheet
  shown on screen and printed through the browser; paper A4 or A5), a `Note` tone and `FilterBar`
  chips with counts.
- **Cross-cutting changes made for F-06:** `AppError` may carry an optional `details` object
  (`core/errors.py`); a database error is logged by class and SQLSTATE only, and every engine
  (application, backup tool, Alembic) is created with `hide_parameters=True`.
- **Development data:** `Synthetic.patients` (run by `seed-synthetic` after the masters) adds invented
  patients with past visits.
- **Migrations:** `3c9e4b7a1d52` (patient, visit, patient ledger, patient document; follows F-04's
  `fd9f6ab5856b`) and `8e2d5c1f7a43` (the close columns set together or empty together). No data. (F-05's
  migrations follow `8e2d5c1f7a43`; see F-05.)
- **Checks at F-06:** full backend suite 985 passed at Feature head `aa8ac4f` (before the Verify
  repairs R1 to R10, each with its own tests); 237 screen tests; desktop reception browser test passed.

## Built in F-05 (merged into `develop` as `6521746`; Feature #36)

Real clinic data reaches the database only through this module. It is built and tested with invented
data only; no real source has been read yet (see Known gaps).

- **Migration module (F-05-T01 to T06):** `modules/migration`. A run reads a restored copy of the
  current application's SQL Server database and loads the masters and settings of Master PRD
  Appendix A.1 into their F-02, F-03 and F-04 homes through those modules' own rules.
  - **Source reader (`source.py`):** `SourceReader` offers only what a run needs (table list with row
    counts, a table's columns and rows, distinct values) and sends only a `SELECT` it built itself
    (`_BuiltSelect`); identifiers come from the source's catalogue and are bracket-quoted, no value is
    ever placed in the SQL text, and anything else is refused (`ReaderRefused`). `OdbcReader` (pyodbc,
    imported only there) reads one schema, every table named schema-qualified. `check_read_only`
    accepts a `READ_ONLY` database, or a login whose every permission and role, in the source database
    and at server scope, is on an allow-list of read permissions; it fails closed (Technical Lead
    record on #38, option O1). A grant `WITH GRANT OPTION` is reported and refused. The permission
    statement sets `COLLATE DATABASE_DEFAULT` on its text columns. `SqliteReader` serves the tests'
    invented source only.
  - **Inventory and column registry (`inventory.py`, `columns.py`):** every table of the source is
    checked against Appendix A.4 and every column of a table with data against its disposition
    (mapped, derived, archived, protected secret); an unmapped table with rows, or a column without a
    disposition, stops the run before anything is loaded. The history columns that value maps read are
    registered, and one that is not listed is refused.
  - **Run engine (`engine.py`, `command.py`):** `python -m app.cli migrate --kind dry|trial|final
    --organisation <code> --operator <user> [--source-label] [--confirm-final]`; the connection string
    is read from `MIGRATION_SOURCE_ODBC` (never logged); the operator must hold `migration.manage`.
    One run per organisation at a time (a PostgreSQL advisory lock); a new run marks an earlier run
    left `running` as `failed` with a reason. A dry run does everything and rolls it back, keeping its
    run record. A stopped or failed run keeps no counts of rolled-back work. Archive keys of a row
    without a usable key, or of a key that repeats, come from a digest of the row's content
    (`#<digest>`, `<key>#<digest>`), so they do not depend on the order the source returns rows.
  - **Loaders (`loaders/`):** organisation and branch, access (departments, users, role templates),
    doctors, billing and tax, lists, pharmacy, treatments, numbers and archive-only tables. Each row
    is found by its legacy key and updated on a repeat run, never added twice; inactive source values
    load inactive, a value that breaks a rule (for example a GST rate outside `masters.valid_gst_rates`)
    loads inactive and is listed; a missing linked master becomes an inactive legacy master;
    value-map masters are built through F-04's `validate_row`; a same-day treatment rate is corrected
    in place only when a run created it, never one the clinic added; a treatment keeps its consent,
    photo and session values when its category changes; a category from a reviewed map counts as
    filled. A repeat final run never overwrites a password set in the new system and never
    re-activates a user an administrator deactivated; a reviewed role-template mapping is applied once.
  - **Value maps (`value_maps.py`):** payment mode, gender, bill category, appointment type, purchase
    type, referral source, bill series, role template and treatment category, each old value mapped
    to a new master value in `migration_value_map` and reviewed by the clinic. "Not a value" is
    refused for `bill_series` and `role_template` (an entry left so keeps the review open); the
    role-template choices are every active role, and a role whose template holds no active grant is
    listed.
  - **Starting values (`starting_values.py`):** lists seeded only for masters the current application
    does not have (§9.13.13), with a proposed treatment category from the treatment name; each seeded
    list is shown on the review.
  - **Last numbers:** the current application's last numbers are loaded into F-03's number series
    through `numbering.load_last_number`, which never lowers a counter.
  - **Secrets:** passwords are hashed one-way (Argon2id) only on the final run, as they are read, and
    the user must change it at first sign-in while `security.require_change_after_migration` is on; a
    trial brings users in with no usable password; secret columns are never selected or archived on a
    trial and reach no `legacy_record`, report or log.
- **Tables (migration `2683f83be5f8`):** `migration_run` (kind trial, dry or final; status; operator;
  counts and issues as ids and codes only), `migration_map` (legacy table and key to the new record),
  `migration_value_map`, `legacy_record` (source row without its secret columns, read-only) and
  `master_review_signoff`. `5b2e9c41d7a3` adds `department.is_payment_head`. `c7e1a9d4b2f6` adds a
  unique partial index so an organisation has one active sign-off.
- **Master review and sign-off API (`review.py`, `routes.py`, under `/api/v1/admin/migration`):**
  `GET /runs`, `GET /runs/{id}`, `GET /review`, `GET /value-maps?kind=` (`migration.view`),
  `PATCH /value-maps/{id}` and `POST /review/sign-off` (`migration.manage`; the sign-off takes an
  `Idempotency-Key`). The review carries counts, values loaded inactive and why, the fields the clinic
  must fill, the value maps, the seeded lists, list totals and a truncated flag for a capped list. The
  sign-off names a run and a review version (a digest of everything the review shows) and is refused
  with `stale_record` if the review changed; it takes the organisation's run lock for its transaction
  only, so no lock stays held on a pooled connection; one active sign-off per organisation; a later run
  that changes a master clears it.
- **Screen (F-05-T07):** `features/migration/` at Admin › Migration › Master review
  (`MasterReviewPage.tsx`, `ValueMapTable.tsx`): counts, inactive values and why, fields to fill, value
  maps with a change dialog, seeded lists, the sign-off dialog; loading, empty and error states. Desktop
  browser test `e2e/migration.spec.ts` with sign-off screenshots; tablet in the later pass.
- **Permissions:** `migration.view` (Organisation admin, Manager / Owner), `migration.manage`
  (Organisation admin).
- **Settings:** `masters.valid_gst_rates` (organisation, area Billing; the GST percentages a rate may
  have) and `security.require_change_after_migration` (organisation, default on).
- **Dependency:** `backend/requirements-migration.txt` holds `pyodbc==5.5.0`, installed only on the
  machine that runs a real migration; the API, CI and tests never import it.
- **Migrations:** `2683f83be5f8` (follows F-06's `8e2d5c1f7a43`), `5b2e9c41d7a3`, `c7e1a9d4b2f6`.
  Alembic head after F-05: `c7e1a9d4b2f6` (F-08 follows it). No data. The README (Migration run) gives the runbook and the
  rollback order.
- **Checks at F-05:** full backend suite 1001 passed at Feature head `46a9464`, before the Verify
  repairs R1 to R19 (each with its own tests).

## Built in F-08 (on the F-08 branch `feature/F-08-appointments`, not yet merged into `develop`; Feature #55)

Reception books, moves, cancels and arrives appointments, and unarrived ones become Missed. Built and
tested with invented data only; real appointments arrive through F-22.

- **Appointments module (F-08-T01 to T04):** `modules/appointments` (`models.py`, `rules.py`,
  `service.py`, `missed.py`, `routes.py`, `schemas.py`).
  - **Models:** `appointment` (patient, doctor, branch, appointment type, start and end, local date,
    status, `overbooked`, optional journey link (a foreign key to `treatment_journey` since F-10), `visit_id` once arrived,
    `rebooked_from_id`, booking source, walk-in and unregistered-caller details), `appointment_status_event`
    (append-only history: booked, rescheduled, cancelled, arrived, missed, missed_closed),
    `holiday` (one branch, one date) and `doctor_leave` (whole days or part of one day). All are branch
    owned with the shared columns, `version` and the legacy trace. The partial unique index
    `uq_appointment_doctor_slot` (one non-overbooked scheduled or arrived holder per doctor and start)
    is the double-booking backstop; `uq_appointment_visit_id` keeps one appointment per visit;
    `uq_holiday_branch_date_active` allows one active holiday per branch and date.
  - **Rules (`rules.py`, no database):** slots from timing and slot length (timing, then doctor, then
    the setting), holiday and leave blocks, past slots, the allowed status moves, leave overlap, and the
    missed cut-off (`missed_cutoff`, `is_missed`).
  - **Service (`service.py`):** the day view (one column per doctor), slots, options, Arrived today,
    Needs attention (clashes and missed), holidays and leave (add, edit, deactivate, reactivate; saved
    over bookings with the clashes listed), booking (new or existing patient, walk-in, overbooking with
    the permission and the cap, rebook from the missed list), reschedule, cancel, arrival (opens the F-06
    visit and notifies the doctor), the missed list and Close missed. A booking takes the locks in one
    order: appointment, patient, doctor-day, holiday (shared), leave (shared); a holiday or leave save
    takes its own key. `Cutoffs` reads the settings and each doctor's timings once and is the one
    place that gives the cut-off and the effective status (a Scheduled appointment past its cut-off
    shows as Missed on read), so screens, writes and the job agree.
  - **Missed job (F-08-T03):** `missed.py` stores Missed in one transaction under a PostgreSQL try-advisory lock, each
    organisation in its own savepoint, with the status event; a second overlapping run does nothing.
  - **Routes (`/api/v1/appointments`):** `GET /day`, `/options`, `/slots`, `/attention`, `/arrived`,
    `/missed`, `/{id}`; `GET`, `POST`, `PATCH` and `POST .../deactivate` and `.../reactivate` on
    `/holidays` and `/leave`; `POST /` (book), `/{id}/reschedule`, `/{id}/cancel`, `/{id}/arrive` and
    `/{id}/close-missed`. Writes need a request id (`run_once`) and the record's `version`.
- **Permissions:** `appointments.view` (admin, manager, reception, doctor, procedure staff),
  `appointments.view_all` (all of those but doctor; a doctor sees only their own column without it),
  `appointments.manage` (admin, reception), `appointments.overbook` (admin, manager) and
  `appointments.schedule.manage` (admin, manager; holidays and leave).
- **Settings:** `appointments.slot_minutes`, `appointments.overbooking`, `appointments.overbook_max_per_slot`
  (default 1, 1 to 5), `appointments.missed_cutoff` (choice: `end_of_day`, `minutes_after_slot`,
  `next_morning`), `appointments.missed_after_minutes` (default 30) and `appointments.missed_morning_time`
  (default 09:00), all organisation scope.
- **Command `mark-missed`:** `python -m app.cli mark-missed [--dry-run] [--now <ISO time>]`; `--now` is
  refused outside development and test. It prints counts only and exits 0 when done or when another run is
  in progress. Run every 15 minutes: `deploy/cron/renew-mark-missed` is the sample for Ubuntu cron
  (`/etc/cron.d` format, host or `docker compose exec`); on Windows, Task Scheduler (README, Missed appointments job).
- **Screens (F-08-T05, day view only):** `features/appointments` at Reception › Appointments
  (`/reception/appointments`, permission `appointments.view`) with tabs Day, Arrived today, Missed,
  Needs attention and Schedule (holidays and leave), the booking and appointment dialogs, and the shared
  `DayGrid` component (`components/ui/DayGrid.tsx`, in the UI gallery). No week view.
- **Migration:** `e8a4d2c6f1b3` (follows F-05's `c7e1a9d4b2f6`). Alembic head: **`e8a4d2c6f1b3`**. No data.
- **Checks at F-08:** full backend suite 1518 passed at Feature head `6d6f178` (code as `88240cc`), before
  the Verify repairs R1 to R14 (each with its own tests); 340 screen tests; desktop browser test passed.

## Built in F-10 (on the Feature branch `feature/F-10-treatment-journeys`, not yet merged into `develop`; Feature #62)

Doctors start and manage treatment journeys, sessions are recorded and completed, and follow-up and session appointments need a journey. Built and tested with invented data only.

- **Journeys module (F-10-T01 to T04):** `modules/journeys` (`models.py`, `rules.py`, `service.py`, `sessions.py`,
  `link.py`, `reads.py`, `access.py`, `routes.py`, `schemas.py`).
  - **Models:** `treatment_journey`, `journey_note`, `journey_session` and `journey_event`, all branch owned with the
    shared columns, `version` and the legacy trace, and audited. `appointment.journey_id` is now a foreign key
    (restrict) to `treatment_journey`; `appointment_type` has the flags `needs_journey` and `counts_as_session`
    (default false). Check constraints hold the status, origin, note kind, session status and source, and the
    attended, undone and completed column rules.
  - **Rules (`rules.py`, no database):** the status moves with the permission and text each needs, the start-date
    and planned-session bounds, the treatment-required rule, `progress` (completed sessions only, last and next
    visit), `number_sessions` and the session moves.
  - **Service:** start (patient row locked), edit (doctor, start date, planned sessions; a treatment only when none),
    hold, resume, complete and discontinue (outcome notes), reopen (reason), notes. Sessions: attended on
    arrival (`on_arrival`, called by F-08's arrival in its own transaction, never refusing it, also with the
    switch off), complete, record without an appointment, undo with a reason. Every write makes a journey event and
    honours the request id and `version`.
  - **F-08 changes:** booking, book and arrive, rebook and reschedule call `check_link` (AC-APT-03; the journey row
    locked shared after the patient and before the slot); the lock order is appointment, patient, journey, doctor-day,
    holiday, leave; arrival calls `on_arrival`; F-08 answers carry the journey label and the types' two flags; the
    options answer carries `journeys_enabled`.
  - **Routes (`/api/v1`):** `GET /journeys/options`, `/journeys/active`, `/journeys/{id}`, `/journeys/{id}/timeline`,
    `/journeys/{id}/sessions`, `/patients/{id}/journeys`; `POST /journeys/search`, `POST /journeys`, `PATCH
    /journeys/{id}`, `POST /journeys/{id}/hold`, `/resume`, `/complete`, `/discontinue`, `/reopen`, `/notes`,
    `POST /journeys/{id}/sessions` (record) and `POST /journeys/{id}/sessions/{session_id}/complete` and `/undo`.
- **Permissions (eleven):** `journeys.view` (admin, manager, reception, doctor, procedure staff), `journeys.view_all`
  (all of those but doctor), `journeys.create`, `journeys.edit`, `journeys.close`, `journeys.cancel` and
  `journeys.reopen` (admin, doctor), `journeys.notes.view` and `journeys.sessions.view` (admin, manager, doctor,
  procedure staff), `journeys.notes.create` and `journeys.sessions.complete` (admin, doctor, procedure staff).
- **Settings:** `journeys.enabled` (organisation value with a branch override; the first branch-scoped entry),
  `journeys.require_treatment` (default on) and `journeys.max_future_start_days` (default 30, 0 to 365).
- **Screens (F-10-T05):** `features/journeys`: the Journeys section in the Reception patient details panel (cards,
  Start journey), the journey view `/reception/treatments/:journeyId`, Reception › Treatments
  `/reception/treatments` (permission `journeys.view`), the dialogs, and the Journey field of the F-08 booking and
  reschedule dialogs. Desktop width only; the tablet pass is later.
- **Migration:** `a3f7c9e1d5b8` (follows F-08's `e8a4d2c6f1b3`). Alembic head: **`a3f7c9e1d5b8`**. No data.
- **Tests:** `tests/test_journeys.py`, `test_journey_rules.py`, `test_journey_link.py`, `test_journey_sessions.py`,
  `test_journey_reads.py`, `test_isolation_journeys.py`, plus changes to the F-08 booking, arrival and options tests
  and the permission and role tests; Vitest `features/journeys/journeys.test.tsx` and the Playwright journeys spec.
  The task runs recorded in `Docs/features/62/ledger.md`; the full-suite result is recorded in the Verify report.

## Built in F-07 (on the Feature branch `feature/F-07-initial-assessment`, not yet merged into `develop`; Feature #70)

Reception fills an initial assessment for a patient's visit of today; the clinic builds the checklist itself. Built and tested with invented data only.

- **Checklists module (F-07-T01):** `modules/checklists` (`models.py`, `rules.py`, `service.py`, `routes.py`, `schemas.py`).
  - **Models:** `checklist_template` (organisation owned; name, use; one active per organisation and use),
    `checklist_template_version` (numbered, the highest is current), `checklist_question` and `checklist_option`
    (stable `question_key` and `option_key` across versions); shared columns, `version`, legacy trace, audited.
  - **Rules (`rules.py`, no database):** the uses (only `reception_intake` enabled), the four question kinds,
    `plan_save` (edit in place or make the next version; removal only by deactivation), `ready` (every active
    choice question has an active option), `copy_for_next`, the technical caps.
  - **Service:** list, detail, a past version, create, rename, and `save_current`, the one whole-version save: the
    template row then the version row locked `FOR UPDATE`; a used version is never written, the save makes the next
    version (no Publish step); a version that is not ready is accepted and listed, and cannot be filled.
  - **Routes (`/api/v1`):** `GET /checklists`, `/checklists/{id}`, `/checklists/{id}/versions/{number}` (read with
    `checklists.manage` or `admin.settings.view`); `POST /checklists`, `PATCH /checklists/{id}` and `PUT
    /checklists/{id}/versions/current` (`checklists.manage`).
- **Masters:** Concerns (`concern`) and Areas of concern (`area_of_concern`), two simple lists of the F-04 catalogue
  (group Clinical, `masters.view` and `masters.manage`); no starting values are seeded.
- **Assessments module (F-07-T02):** `modules/assessments` (`models.py`, `rules.py`, `service.py`, `reads.py`,
  `routes.py`, `schemas.py`).
  - **Models:** `assessment` (branch owned, patient and visit, fixed template version, origin new, update,
    carry_forward or migration; one active per visit), `assessment_version` (append-only full snapshots with kind,
    who and when), `assessment_selection`, `assessment_answer` and `assessment_answer_option`; audited, free text
    masked in the audit row.
  - **Rules (`rules.py`, no database):** `validate_answers`, `carry_answers` (dropped and new questions), `changed`
    (what a version changed, computed on read) and `suggest_update` (an Active journey started after the last
    assessment).
  - **Service:** fill (new, or Update pre-filled), carry forward (No change; refused when a carried value has since
    been deactivated) and add a version (update). The visit must be the patient's, at the user's active clinic branch
    and today in the branch's time zone; a closed or inactive patient is refused. Lock order: patient row
    (`patients.lock_patients`, new in `patients/service.py`), assessment row, template version row `FOR SHARE`.
    Every write honours the request id and `version`.
  - **Routes (`/api/v1`):** `GET /assessments/options`, `/patients/{id}/assessments`, `/assessments/{id}`,
    `/assessments/{id}/versions/{number}` (`assessments.view`), `/assessments/{id}/prefill` (`assessments.fill`);
    `POST /assessments`, `POST /assessments/carry-forward` (`assessments.fill`) and `POST
    /assessments/{id}/versions` (`assessments.update`).
- **Permissions (four):** `assessments.view` (admin, manager, reception, doctor, procedure staff), `assessments.fill`
  (admin, reception, doctor), `assessments.update` (admin, doctor) in the module Initial assessment, and
  `checklists.manage` (admin) in the module Checklist templates.
- **Settings:** `registration.intake_checklist_version` removed from the catalogue.
- **Migration loader (F-07-T03):** `migration/loaders/questionnaire.py` makes version 1 of the reception intake
  template from `Tbl_Questionnaire`, with the options of the choice questions from the distinct past answers of
  `Tbl_QuestionnaireAnswers` read through `SourceReader.distinct_for_keys` (question key and value only; no patient,
  visit or user column, no free-text answer). A choice question without options is listed and the master review
  (entry `reception-intake-checklist`, in `review.py`) blocks the sign-off. `columns.py` maps `Tbl_Questionnaire`
  and the two columns read of `Tbl_QuestionnaireAnswers`; `Tbl_Questionnaire` is removed from `archive_only.WAITING`.
  The past answers themselves are F-22's.
- **Screens (F-07-T04):** `features/checklists` (Settings › Checklists `/admin/settings/checklists` and the template
  page: builder with reorder and deactivate, preview, read-only past versions; permission `checklists.manage` or
  `admin.settings.view`) and `features/assessments` (the Assessment section of the Reception patient details panel,
  the fill and update screen `/reception/patients/:patientId/assessment`, the view and history screen
  `/reception/assessments/:assessmentId`; permission `assessments.view`). The doctor sees and updates the assessment
  in this panel until F-09. Desktop width only; the tablet pass is later.
- **Development data:** `seed-synthetic` adds invented concerns, areas, a template and assessments.
- **Migration:** `17952f8a08c1` (follows F-10's `a3f7c9e1d5b8`). Alembic head: **`17952f8a08c1`**. No data. The 11
  tables are `concern`, `area_of_concern`, `checklist_template`, `checklist_template_version`, `checklist_question`,
  `checklist_option`, `assessment`, `assessment_version`, `assessment_selection`, `assessment_answer` and
  `assessment_answer_option`.
- **Tests:** `tests/test_checklists.py`, `test_checklist_rules.py`, `test_assessments.py`, `test_assessment_rules.py`,
  `test_assessment_reads.py`, `test_isolation_assessments.py`, `test_migration_questionnaire.py`, plus changes to the
  permission, role, masters, settings and migration-inventory tests; Vitest `features/assessments/assessments.test.tsx`
  and `features/checklists/checklists.test.tsx`, and the Playwright `e2e/assessments.spec.ts`. The task runs are
  recorded in `Docs/features/70/ledger.md`; the full-suite result is recorded in the Verify report.

## Built in F-09 (on the Feature branch `feature/F-09-consultation`, not yet merged into `develop`; Feature #78)

The doctor sees today's patients, records the consultation under one or more journeys and prints the case sheet. Built and tested with invented data only. The consultation branch is built on `develop` at F-07, so it holds F-07, F-08 and F-10.

- **Consultations module (F-09-T01 to T05):** `modules/consultations` (`models.py`, `rules.py`, `access.py`, `service.py`,
  `notes.py`, `lifecycle.py`, `reads.py`, `routes.py`, `schemas.py`).
  - **Models (twelve tables):** `consultation`, `consultation_version`, `consultation_journey`, `consultation_vital`,
    `consultation_diagnosis`, `consultation_procedure`, `prescription`, `prescription_line`, `investigation_order`,
    `follow_up`, `voice_note`, `voice_note_text`; branch owned, audited; the snapshot, the notes text and the reopen
    reason are masked in the audit row.
  - **Rules (`rules.py`, no database):** statuses, queue status and order, the tag check, the unlink check, the
    follow-up interval turned into a date, the whole-draft save plan (keep, change, add, deactivate), the acted-on
    check, the linkable-journey rule and the submit problems.
  - **Access (`access.py`):** the own rule (the linked doctor writes; `consultations.amend_all` also edits a reopened
    one), read all within the organisation and branches, the write lock order (patient, then consultation).
  - **Service, notes and lifecycle:** start (from today's visit of an arrived patient), the whole-draft save, link,
    start from the consultation (F-10's `journeys.start`, origin `consultation`; 409 `branch_mismatch` when the active
    branch is not the consultation's), unlink, submit, reopen with a reason; notes with versions and the Reviewed mark
    (typed). Lock order: patient row, consultation row, linked journeys `FOR SHARE`, note row. Every write honours the
    request id and `version`.
  - **Reads (`reads.py`):** options, the queue, the detail (editors the live content, other readers the latest submitted
    snapshot), versions, the patient's earlier consultations, a journey's consultations, and the case sheet print data.
  - **Routes (`/api/v1`):** `GET /consultations/options`, `/consultations/queue`, `/consultations/{id}`,
    `/consultations/{id}/versions/{number}`, `/consultations/{id}/print`, `/patients/{id}/consultations` and
    `/journeys/{id}/consultations`; `POST /consultations`, `/consultations/medicines/search`,
    `/consultations/diagnosis-keywords`, `/consultations/{id}/journeys`, `/journeys/start`, `/journeys/{journey_id}/unlink`,
    `/submit` and `/reopen`; `PUT /consultations/{id}`; and the notes routes on `notes.notes_router`.
- **Other modules touched:** `masters/service.add_inline` (a diagnosis keyword added from the consultation);
  `journeys/rules.py` and `journeys/reads.py` (a third timeline source, the submitted versions of consultations linking the
  journey, with `can_consultations`); `patients/service` (`lock_patients` reused).
- **Permissions (four):** `consultations.view` (admin, manager, doctor, procedure staff), `consultations.write` (admin,
  doctor), `consultations.amend` (admin, doctor) and `consultations.amend_all` (admin), module Doctor consultation.
- **Settings:** none new. `consultation.speech_service` and `consultation.keep_recordings` stay Later stage (F-25) and are not read.
- **Screens (F-09-T06):** `features/consultations` (Doctor › My patients (the queue) `/doctor/patients`, the Consultation screen
  `/doctor/consultations/:consultationId` with the editor, the profile beside it with the F-07 assessment, notes fields
  with their versions and the reopen dialog, and the case sheet print page `/doctor/consultations/:consultationId/print`);
  the Consultations section of the journey view; shared `NoteField` and `ChipGroup` components in the UI gallery. Desktop
  width only; the tablet pass is later.
- **Development data:** `seed-synthetic` adds an invented doctor user and consultations (one submitted with a linked
  Active journey).
- **Migration:** `5b2e9c7d4a1f` (follows F-07's `17952f8a08c1`). Alembic head: **`5b2e9c7d4a1f`**. No data. The 12 tables are
  listed above.
- **Tests:** `tests/test_consultations.py`, `test_consultation_content.py`, `test_consultation_notes.py`,
  `test_consultation_lifecycle.py`, `test_consultation_reads.py`, `test_consultation_rules.py`,
  `test_isolation_consultations.py` (with `consultations_support.py`), plus changes to the permission, role, masters and
  journey tests; Vitest `features/consultations/consultations.test.tsx` and the Playwright `e2e/consultations.spec.ts`.
  The task runs are recorded in `Docs/features/78/ledger.md`; the full-suite result is recorded in the Verify report.

## Built in F-14 (on the Feature branch `feature/F-14-pharmacy-stock`, not yet merged into `develop`; Feature #86)

The pharmacist enters supplier invoices into batches, returns stock to suppliers, pays suppliers, adjusts stock with a reason and watches the expiry, reorder and dead-stock lists, per clinic branch. Built and tested with invented data only. The branch is built on `develop` at F-09.

- **Pharmacy module (F-14-T01 to T05):** `modules/pharmacy` (`models.py`, `rules.py`, `stock.py`, `purchases.py`, `returns.py`,
  `payments.py`, `ledger.py`, `adjustments.py`, `reads.py`, `snapshot.py`, `routes/`, and the request shapes in
  `purchase_schemas.py`, `return_schemas.py`, `payment_schemas.py`, `adjustment_schemas.py`).
  - **Models (eleven tables):** `medicine_batch`, `stock_movement`, `stock_adjustment`, `stock_adjustment_reason`,
    `stock_snapshot`, `supplier_invoice`, `supplier_invoice_line`, `purchase_return`, `supplier_payment`,
    `supplier_payment_allocation`, `supplier_ledger`; audited, branch owned (the reasons master organisation owned).
  - **Rules (`rules.py`, no database):** the GST split by state, line and invoice amounts and rounding, return amounts
    (exact to the paisa), expiry and near expiry, the sale order (earliest expiry first), the quantity from movements,
    payment allocation, outstanding and due date, the snapshot catch-up days.
  - **Stock (`stock.py`):** the one stock writer `apply_movement` (inv#28), `lock_batches`, `find_or_create_batch`,
    `sellable_batches` (for F-15). F-14 writes no `sale`, `sale_return` or `opening` movement.
  - **Routes (`/api/v1/pharmacy`):** `GET /options`, `/purchases`, `/purchases/{id}`, `/purchases/previous`, `/stock`,
    `/stock/batches/{id}`, `/stock/expiry`, `/stock/reorder`, `/stock/dead`, `/adjustments`, `/returns`, `/suppliers`,
    `/suppliers/{id}/ledger`, `/supplier-payments`; `POST /purchases/preview`, `/purchases`, `/purchases/{id}/cancel`,
    `/adjustments`, `/returns`, `/supplier-payments`, `/supplier-payments/{id}/allocations`,
    `/supplier-payments/{id}/cancel`. No delete route.
- **Other modules touched:** `masters` (the Stock adjustment reasons master, none seeded), `settings` (the two pharmacy settings
  built; series `purchase_return` and `supplier_payment`), `audit/activity.py` (labels; `stock_edited` now reads
  `stock_adjustment`), `org` branch form (State field).
- **Permissions (five):** `pharmacy.view` (admin, manager, pharmacist), `pharmacy.purchases.manage`,
  `pharmacy.purchases.cancel`, `pharmacy.stock.adjust`, `pharmacy.suppliers.pay` (each admin, pharmacist), module Pharmacy and
  stock. Reception has none by default.
- **Settings:** `pharmacy.expiry_alert_days` and `pharmacy.dead_stock_days` (default 90, 1 to 3650) built. No new switch.
  `pharmacy.gst_enabled` stays Later stage (F-15).
- **Command `stock-snapshot`:** `python -m app.cli stock-snapshot [--date YYYY-MM-DD] [--dry-run]`, daily at 00:30; records the
  closing stock of every batch, catches up missed days (up to 31), raises the `low_stock` notice once per branch per day to the
  pharmacist role. `deploy/cron/renew-stock-snapshot` is the Ubuntu sample; the Windows Task Scheduler steps are in the README.
- **Screens (F-14-T06):** `features/pharmacy` (Pharmacy › Purchases `/pharmacy/purchases` and the invoice page, Stock
  `/pharmacy/stock` with the tabs Stock, Expiry, Reorder, Dead stock and Adjustments, Suppliers `/pharmacy/suppliers` and the
  supplier page with ledger, payments and returns); shared `LineGrid`, `TotalsPanel` and `MoneyText` components in the UI
  gallery; amounts handled as exact paise, never floats. Desktop width only; the tablet pass is later.
- **Development data:** `seed-synthetic` adds invented invoices, batches (one near expiry, one expired by count), a return,
  a payment and adjustments.
- **Migration:** `332107916db9` (follows F-09's `5b2e9c7d4a1f`). Alembic head: **`332107916db9`**. No data.
- **Tests:** `tests/test_stock_core.py`, `test_stock_expiry.py`, `test_stock_adjustments.py`, `test_stock_reads.py`,
  `test_stock_snapshot.py`, `test_purchases.py`, `test_purchase_rules.py`, `test_purchase_returns.py`,
  `test_supplier_payments.py`, `test_supplier_ledger.py`, `test_pharmacy_rules.py`, `test_isolation_pharmacy.py` (with
  `pharmacy_support.py`, `supplier_support.py`), plus changes to the permission, settings and masters tests; Vitest
  `features/pharmacy/*.test.tsx` and the Playwright `e2e/pharmacy.spec.ts`. The task runs are in `Docs/features/86/ledger.md`.

## Built in F-11 (on the Feature branch `feature/F-11-billing`, not yet merged into `develop`; Feature #95)

Reception bills a visit, takes payments, prints bills and receipts, refunds, cancels and edits a bill, and closes the branch's day. Built and tested with invented data only. The branch is built on `develop` at F-09 and merged with `develop` at F-14 at Verify.

- **Billing module (F-11-T01 to T06):** `modules/billing` (`models.py`, `rules.py`, `access.py`, `daylock.py`, `ledger.py`,
  `bills.py`, `changes.py`, `payments.py`, `refunds.py`, `dayclose.py`, `prints.py`, `printlog.py`, `routes.py`, `schemas.py`).
  - **Models (eleven tables):** `bill`, `bill_line`, `bill_version`, `payment`, `payment_mode_line`, `payment_allocation`,
    `refund`, `expense_head` (organisation owned), `expense`, `day_close`, `document_print`; audited, branch owned. A bill has a
    checked consistency (`total = net + round_off`, `refunded_amount <= allocated_amount`, a cancel needs its reason, who and
    when together) and one non-cancelled consultation bill per visit (a partial unique index). `patient_ledger` is widened
    (kinds `bill`, `bill_adjust`, `bill_cancel`, `payment`, `refund`, with their links) and `payment_mode` has `needs_reference`.
  - **Rules (`rules.py`, no database):** line amounts in paise half to even (exclusive and inclusive entry, CGST and SGST from
    the master's two percentages, cess, IGST), the bill total to the rupee half to even with the round-off, the discount
    check against the role limit, the status of a bill, the allocation, refund, cancel and edit checks, expected cash and the
    amount in words in Indian numbering.
  - **Routes (`/api/v1/billing`):** `GET /options`, `/visits`, `/bills`, `/bills/{id}`, `/bills/{id}/versions/{number}`,
    `/outstanding`, `/payments`, `/payments/{id}`, `/patients/{patient_id}/history`, `/day-close`; `POST /bills/consultation`,
    `/bills/procedure`, `/bills/preview`, `/bills/{id}/preview` (what an edit would store, at the bill's own date), `/bills/{id}/cancel`,
    `/bills/{id}/refunds`, `/payments`, `/payments/{id}/allocations`, `/expenses`, `/expenses/{id}/deactivate`, `/day-close`,
    `/day-close/{id}/reopen`, `/prints`; `PUT /bills/{id}` (edit while unpaid) and `/expenses/{id}`. No delete route. Every write
    takes an `Idempotency-Key` (a preview takes none).
  - **The patient's branch decides** (Product Owner decision 7917306639): a visit to bill, a bill, a payment, a refund and a
    print are the user's only when the user holds the document's branch and the clinic branch where its patient is registered
    (`access.patient_scoped`, 404 otherwise). The day's figures count all the branch's money and name no patient the user may
    not see.
  - **Day lock and close:** every money write takes the shared day lock and is refused 409 `day_closed` for a closed day; a
    close or a reopen takes it exclusive. A close is refused while an earlier day of the branch has money made here and no
    active close (409 `earlier_day_open`); migrated payments and rows with a legacy id count in a day's figures but do not keep
    an earlier day open. An earlier day may be reopened while a later one is closed, and closing it again with a different
    counted cash leaves the later close's stored opening cash as stored (the screen says so).
  - **Prints (F-11-T06):** `prints.py` builds the print data of the consultation bill, procedure bill, consolidated bill,
    receipt, refund note and day close from stored values; `POST /billing/prints` records the copy (`printlog.py`, an advisory
    lock on the document; copy 1 original, later copies DUPLICATE; `no-store`), with a signed logo link issued by the server.
    Browser print pages, not a server PDF (REQ-PRT-001 deferred until the engine is decided after phase 2).
- **Patient ledger and its reconciliation:** the ledger is a posting of the bills, payments and refunds in the same transaction (a bill
  +total, an edit plus or minus the difference, a cancel minus the total, a payment minus the amount, a refund plus the amount), never their
  authority. The patient's balance is computed from the bills and payments. The reconciliation is: the sum of the ledger's entries other than
  `opening_balance` equals the outstanding of the patient's bills minus the on-account balance; with an opening balance (loaded by F-22 as a
  ledger entry), the sum of all the entries equals the opening balance plus that. Counting the opening balance on both sides would count it
  twice. The acceptance test uses no opening balance, because none exists until F-22.
- **Other modules touched:** `core` (permissions; `idempotency.run_once` stores a `Decimal` as its exact string), `settings`
  (the `master_ref` setting type and its select on Admin › Settings; stages; four new settings), `masters` (the locked bill
  categories `consultation` and `procedure`, `needs_reference` on payment modes, the Expense heads master, `ensure_system_values`
  sets a locked value's code and runs its `on_activate`), `patients` (the ledger kinds and links), `audit/activity.py`
  (labels, "Document printed"), `devdata/synthetic.py` (invented billing), the reception slip dialog (a bill action).
- **Permissions (ten):** `billing.view` (admin, manager, reception), `billing.print` (the same), `billing.create` (admin,
  reception), `billing.edit` (admin, manager, reception), `billing.collect` (admin, reception), `billing.cancel` (admin,
  manager), `billing.refunds.approve` (admin, manager), `billing.expenses` (admin, manager, reception), `billing.dayclose`
  (admin, manager, reception), `billing.dayclose.reopen` (admin); module Billing and payments.
- **Settings built:** `billing.cancel_window`, `billing.refund_limit_days`, `billing.rounding`, `billing.opening_cash_entry`,
  `billing.cess_on_new_bills`, `billing.payment_head_required`, `org.clinic_type`; `procedures.discount_limit_percent` is read
  per role (the highest of the user's roles; none means 0; Manager and Admin 100 are stored values written once, never
  overwritten by a later sync); new `billing.consultation_fee_tax_rate`, `billing.consultation_fee_sac`,
  `billing.registration_fee_tax_rate`, `billing.registration_fee_sac` (empty tax rate: no GST on that fee).
  `procedures.discount_approver_roles` stays F-12's. No new Settings switch.
- **Screens (F-11-T07):** `features/billing` (Reception › Billing `/reception/billing` with To bill, Today, Outstanding and All,
  New procedure bill, Bill with its edit, cancel and refund dialogs, Payments `/reception/payments`, Patient bills, Day close
  `/reception/day-close`) and `features/billing/prints` (the six print pages), under a Money menu group; shared `MoneyInput`,
  `TotalsBox`, `PrintActions` and `PrintMark` in the UI gallery, and `rupees` in `lib/money` (a no-break space). The reception
  slip dialog offers the consultation bill. Desktop width only; the tablet pass is later.
- **Development data:** `seed-synthetic` adds invented bills of each status, a payment in two modes over two bills, money on
  account, a refund, expenses and a day closed, reopened and closed again.
- **Migration:** `45f05bdadd35` (`f_11_billing`, follows F-14's `332107916db9`, re-pointed at Verify). Alembic head:
  **`45f05bdadd35`**. No data.
- **Tests:** `tests/test_billing_rules.py`, `test_billing_foundation.py`, `test_billing_core.py`, `test_billing_daylock.py`,
  `test_billing_bills.py`, `test_billing_prints.py`, `test_billing_payments.py`, `test_billing_refunds.py`,
  `test_billing_changes.py`, `test_billing_dayclose.py`, `test_billing_interleaved.py`, `test_billing_concurrency.py`,
  `test_billing_acceptance.py`, `test_isolation_billing.py`, `test_masters_billing.py` (with `billing_factory.py`), plus changes
  to the permission, settings, masters, synthetic and print settings tests; Vitest `features/billing/billing.test.tsx` and
  `features/billing/prints/*.test.tsx`; Playwright `e2e/billing.spec.ts`. The task runs are in `Docs/features/95/ledger.md`.

## Built in F-16 (on the Feature branch `feature/F-16-followups`, not yet merged into `develop`; Feature #106, Product Owner–directed path)

Reception works follow-ups from one page: due and overdue follow-ups, missed appointments and sessions not booked, with calls, booking, close and reopen; doctors and procedure staff add one from the journey page. Built and tested with invented data only. The branch is built on `develop` at F-11.

- **Follow-ups module:** `modules/followups` (`statuses.py`, `rules.py` (no database: due and overdue days, the moves, the
  notice window, sessions left), `models.py` (`FollowUpCall`), `schemas.py`, `service.py`, `hooks.py`, `routes.py`,
  `overdue.py`).
  - **Models:** F-09's `follow_up` gains `source`, `purpose`, `note`, `state`, `list_due_on`, `list_journey_id`,
    `appointment_id` (unique), `booked_at`/`booked_by`, `done_at`, `closed_at`/`closed_by`/`close_reason`,
    `reopened_at`/`reopened_by`/`reopen_reason`; `consultation_id` optional for one added by hand. New `follow_up_call`
    (append-only) and `call_outcome` (simple list).
  - **Routes (`/api/v1/followups`):** `GET /options`, `GET ?tab=due|overdue|missed|sessions|closed`, `GET /{id}`,
    `GET /calls`, `GET /journeys/{journey_id}`, `GET /patients/{patient_id}/coming`; `POST ` (add by hand),
    `/{id}/book`, `/{id}/close`, `/{id}/reopen`, `/calls`. No delete, put or patch route. Follow-up rows carry
    `closed_by_name` and `reopened_by_name`.
- **Other modules touched:** `consultations` (the model's columns; `lifecycle.submit` calls `followups.hooks.on_submitted`),
  `appointments` (hooks after cancel, close of a missed appointment, rebook and arrival; appointment rows carry
  `follow_up_id`), `patients` (visit rows carry `follow_up_id`), `masters` (the Call outcomes master and its five starting
  values; `MasterDef.starting_values`), `audit/activity.py` (labels).
- **Permissions (three):** `followups.view` (admin, manager, reception), `followups.manage` (admin, reception),
  `followups.create` (admin, reception, doctor, procedure staff), module Follow-ups. Booking also needs `appointments.manage`.
- **Settings:** `followups.lead_days` (3) and `followups.overdue_grace_days` (7) built. No new switch.
- **Command `followups-overdue`:** `python -m app.cli followups-overdue [--dry-run] [--now ISO]`, daily at 07:00 server time;
  one `follow_up_overdue` notice per branch per day to reception, none when none, safe to run twice, catch-up up to 31 days.
  `deploy/cron/renew-followups-overdue` is the Ubuntu sample; the Windows steps are in the README.
- **Screens:** `features/followups` (Reception › Follow-ups `/reception/followups` with the five tabs, Log call, Book with the
  patient's coming appointments, Close, Reopen, Add follow-up, call history; the journey page's follow-ups). Desktop width
  only; the tablet pass is later.
- **Development data:** `seed-synthetic` adds an invented due and an overdue follow-up with a call.
- **Migration:** `7c4e1a9b2d60` (`f_16_followups`, follows F-11's `45f05bdadd35`). Alembic head: **`7c4e1a9b2d60`**. Existing
  follow-ups of submitted consultations are put on the list (development data only).
- **Tests:** `tests/test_followup_rules.py`, `test_followups.py`, `test_followups_lists.py`, `test_followups_booking.py`,
  `test_followups_calls.py`, `test_followups_close.py`, `test_followups_overdue.py`, `test_followups_concurrency.py`,
  `test_isolation_followups.py` (with `followups_support.py`), plus changes to the permission, settings and synthetic
  tests; Vitest `features/followups/followups.test.tsx` and the Playwright `e2e/followups.spec.ts`.

## Built, not wired

- Number series: `patient` and `visit` (the OP number) are used by F-06; the bill series of the consultation and
  procedure categories and the receipt series (receipts and refund notes) are used by F-11; the other series take their
  numbers from `next_number` when their features are built.
- Print header, paper size and footer texts are used by the OP slip (F-06), the case sheet (F-09) and the F-11 prints; later
  print features use them for the prints they own.
- Installation-only settings stay at their catalogue default until server configuration (F-23).
- `secret` settings (for example the WhatsApp API key) cannot be stored until encryption (F-24).
- Masters have no record using them yet: `service.active_options(db, actor, key)` gives the
  active rows a later feature's picker offers (tax validity and cess rules applied);
  `treatments.rate_on` is the rate billing (F-11) uses and stores on the bill (an edit uses the rate on the bill's date); doctor timings
  are used by F-08 for slots; Used in counts grow as later tables reference the masters.
- `consent_form_id` on treatment categories and treatments is a plain id, `STUB(F-13)`, until the
  consent form exists.
- Masters moved to the features that use them: slots, holidays and leave (F-08), notification templates (F-24). (Expense heads are built, in F-11.) (Checklists, concerns and areas of concern are built, in F-07.)
- `notify` has no caller yet; the §10.2.4 types for bills, stock, items and purchase returns name
  the table and action their features will write (`audit/activity.py`); stock edits and purchase returns show rows since F-14, the bill types since F-11.
- Open rules from F-02 Verify (issue #26): links to deactivated branches, lock-out after a reset,
  case-insensitive code uniqueness in the database, branches created by a branch-limited
  administrator, editing users with inactive items, PNG logo transparency.
- Sign-in rate limit is per process; a shared store is needed if the API runs as several processes (F-23).
- File storage is local disk; the server's object-storage driver comes with F-23.
- Behind the `web` container the API sees nginx's address, so the per-address sign-in limit and the audit address are shared by all users there (as with the Vite proxy); proxy-header trust comes with F-23.
- The development database login is the `postgres` superuser; a limited application login comes with F-23.

## Known gaps

- The server cron for `mark-missed` (EXT-55-1) comes with F-23. The Windows Task Scheduler entry on the
  development machine (EXT-55-2) is approved and is created after release; until then Missed still shows
  on read and the job can be run by hand.
- The consultation screen shows the F-07 assessment; the consultation use of the checklist builder stays disabled; the
  past answers are loaded by F-22. The week view is not built. Co-treating and visiting doctors are F-19; completion of a
  session from an executed procedure is F-13.
- **F-09 (Feature #78):** the appointment's Completed status is still not set: F-09 does not mark the appointment
  Completed when the consultation is submitted (the status stays reserved; a decision for a later feature).
- One follow-up per consultation; an optional follow-up per journey is a to-do after phase 2.
- The case sheet reads the patient through the patient's home branch: a user who holds only the consultation's branch
  cannot print a patient registered at another branch.
- The case sheet reprints an earlier version with the patient's current demographics, not those of the submit.
- Reception's Procedures to confirm list is F-12 and the pharmacy queue is F-15; until then the recommendations and
  prescription lines are recorded and printed only (AC-CON-01 completes then). The case sheet is a browser print page
  until F-11's PDF engine.

- **F-14 (Feature #86):** opening stock and past purchases are loaded by F-22; dispensing, walk-in sales and sales returns are
  F-15 (the batches' `sale` movements and `sellable_batches` are ready for it); the day close counting supplier payments is still to do (F-11's day close counts the clinic's own payments, refunds and expenses only).
- A return's on-account credit cannot be allocated to an invoice later; only payments allocate. After a full return an invoice's
  own round-off can stay outstanding until a small payment is recorded, or sit on the supplier's account.
- An invoice with a total of 0 posts no ledger entry. A supplier without a credit period has no due date and is never Overdue.
- `low_stock`: a notice that reached nobody leaves no marker, so one late notice can follow when a pharmacist is added to a
  long-empty branch; `stock-snapshot --date` for a recent day moves the catch-up start forward (use it only for days before the
  last snapshot).
- Two simultaneous invoices creating the same new batches in opposite line order can deadlock; one answers 500 and nothing is
  wrongly saved.
- The purchase return dialog lists only the first page of a supplier's invoices; the invoice page has a Return button per line.
- A branch whose State is now inactive shows a dash in the branch form's State select; the held value is kept.

- **F-11 (Feature #95):** closed days and the lock. A payment dated yesterday and still uncommitted at midnight is not seen by a close of the
  new day made at that moment (one short transaction wide); two simultaneous closes with one `Idempotency-Key` give the second caller
  409 `day_already_closed` instead of the stored answer (no second record is made).
- A receipt reprinted after on-account money is applied later shows the current on-account remainder beside the historical bill
  balances, without saying why it differs from the first copy.
- An edit rebuilds the lines with today's fee tax and SAC settings, the procedure's tax rate, HSN/SAC and clinical type and the
  doctor-master fee; only the rate and the tax rate's validity are taken at the bill's date. The "Bill edited" activity type also shows the
  update rows written by a cancel or a payment.
- The journey name on a print is read at print time (a role with `billing.print` but without `journeys.view_all` prints none, and a
  category rename changes a reprint); the procedure bill's Rate column shows rate times quantity and no quantity; drug licence numbers print
  on every bill, not on pharmacy bills only.
- A logo request that hangs holds back the automatic print dialog (the Print button on the page still works); `PrintHead` sets `max-h-14`,
  a size outside `theme.css`.
- Wide bill tables on an A5 print use 7.5 px type so every column fits; check a real A5 print for legibility before a clinic chooses A5.
- The activity history shows a bill's internal `patient_id` to a user who holds the bill's branch but not the patient's (no name, mobile or patient number): a known limit, carried for the Product Owner.
- Not built in F-11: moving or refunding on-account money that is on no bill, a payment cancel, the session number and package reference
  on procedure lines (F-12, F-13), the WhatsApp share (F-24), the server PDF.

- The first real SQL Server trial of the migration is still to come. The permission statement, the
  collation and the schema are unproven on a real server, so prove them first in a scratch-database
  login matrix. Real data is not loaded.
- The `schema=` option of `OdbcReader` is not wired to the `migrate` command: it reads the login's
  default schema.
- A `READ_ONLY` source copy skips the permission check (residual R1, not adopted); the operating
  instruction in the README covers a login with extra rights.

- Backups stay on the same machine; off-server copies and the server schedule come with F-23.
- HTTPS and the production environment come with F-23.
- A migrated patient with an empty mobile or gender cannot be edited until the field is filled (an edit re-checks the required fields): follow-up issue #51, for F-22.
- The OP slip is a simple browser print and stays for a visit with nothing to bill; a visit with charges prints the consultation bill. The server PDF engine (REQ-PRT-001) is decided after phase 2; every F-11 print is a browser print page until then, and WhatsApp sharing of a bill (REQ-BIL-007) waits for it (F-24).
