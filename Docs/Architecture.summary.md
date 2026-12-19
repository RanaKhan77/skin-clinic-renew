# Architecture summary

How the Renew new build is put together today. Read by `tech-spec` before it designs and by
`verify` before it closes a Feature; keep it to what is true of the running system. Requirements
are in `Docs/MASTER-PRD.md`; tables and columns in `Docs/DATA_DICTIONARY.md`.

## Components

| Component | Path | Responsibility |
|---|---|---|
| API | `backend/app` | FastAPI application (`app.main:create_app`), served under `/api/v1`. Python 3.12, SQLAlchemy 2, Pydantic 2. |
| Core | `backend/app/core` | Settings (`config.py`), database session (`db.py`), organisation and branch scoping (`scoping.py`), permission declarations (`permissions.py`), password hashing and tokens (`security.py`), concurrent-edit check (`versioning.py`), repeated-submission guard (`idempotency.py`), sign-in rate limit, request context and logging, error shapes. |
| Modules | `backend/app/modules/<name>` | One folder per business area with `models`, `service` and `routes`: `org` (organisation, branches, departments, licence, branding), `access` (users, roles, the permission matrix, user branches and departments, the lock-out guard), `auth` (sign-in, refresh, sign-out, sessions), `audit` (audit log and the read-only activity history search), `notifications` (in-app bell: kinds, `notify`, the user's list), `files` (private file storage), `settings` (the settings registry and catalogue, setting values per scope, number series, print header and print settings), `masters` (all master data: the master catalogue and its generic service, doctors, treatments and their rates, the Excel import), `patients` (patients, visits, the duplicate check, the charges rule, the OP slip, closing a duplicate), `migration` (the read-only master load from a copy of the current application's database, the master review and its sign-off), `appointments` (appointments and their status events, clinic holidays, doctors' leave, slots, arrival, the missed list and the missed job), `journeys` (treatment journeys, their notes, sessions and events, the progress rules, the booking link check and the journeys switch), `checklists` (the generic checklist template builder: templates with a use, numbered versions, questions and options), `assessments` (initial assessments on a visit, kept as versions against a template version, carry forward and Update), `health`. Later features add their own module. |
| Models | `backend/app/models` | `base.py`: the shared columns and column types every table uses; `registry.py`: imports every model for Alembic, the data dictionary and tests. |
| Migrations | `backend/alembic` | The only way the schema changes. Run explicitly: `alembic upgrade head`. |
| Command line | `backend/app/cli.py` | `bootstrap` (first organisation, branch and administrator), `sync-permissions`, `seed-synthetic` (invented data, development and test only), `migrate` (a trial, dry or final master load, run by an operator), `mark-missed` (stores unarrived appointments as Missed; run every 15 minutes), `backup`, `restore`, `restore-check`. |
| Operations | `backend/app/ops` | `backup.py`: backup sets (`pg_dump` and the counts from one exported snapshot, a copy of the file storage, `manifest.json`), retention by the setting `backup.keep_sets`, restore into an empty target only (refuses the configured database), and the restore check in a scratch database. Restore pipes `pg_restore` to a script run by `psql` in one transaction, because the version 18 client tools emit a setting that a version 15 server rejects. Run by an operator, not through the API. |
| Pipeline | `.github/workflows/ci.yml` | Workflow `CI` on pull requests to `develop` (and pushes to it): job `Backend` (ruff, format, mypy, `alembic upgrade head` on an empty `postgres:15` service, pytest) and job `Frontend` (lint, typecheck, Vitest, build). The jobs are skipped on draft pull requests unless the label `ci-full` is set. Browser tests stay local and run at desktop width by default (`E2E_WIDTHS`). |
| Containers | `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf` | `api` (uvicorn, non-root, no migration on start) and `web` (nginx serving the build and proxying `/api/` to `api`); the database stays outside Docker (`COMPOSE_DATABASE_URI`). Ports are published on IPv4 only (`0.0.0.0`), because Docker Desktop's IPv6 loopback forwarding stalls on the development machine. |
| Development data | `backend/app/devdata` | Generator of invented organisations, branches, users, masters and (F-06) patients with visits; bill and stock generators come with F-11, F-14. |
| Screens | `frontend/src` | React 19, TypeScript, Vite, Tailwind 4. `app/` routes, `features/<area>` screens, `components/` shared layout and UI parts, `lib/` API client and sign-in state, `styles/theme.css` the only place the look is defined. |
| Governance | `scripts/governance`, `skills/`, `.claude/` | The engineering workflow's engine and skills (adopted with PR #1). Not part of the product. |

## Request path

Screen → `lib/api.ts` (access token in memory, refreshed from an httpOnly cookie) → FastAPI route →
the route's declared access rule (`require`, `require_any`, `signed_in`, `public`) → service → `scoped` query →
PostgreSQL. Writes run in one transaction with their audit rows (session hook in
`modules/audit/service.py`).

## Data and integrations

- **PostgreSQL**, outside Docker; one setting `SQLALCHEMY_DATABASE_URI`. Development `renew_dev`,
  tests `renew_test` (`TEST_DATABASE_URI`, rebuilt every test run).
- **Private file storage** behind `FileStorage` (`modules/files/storage.py`): local disk under
  `backend/var/files` now; an object-storage driver for the server comes with F-23.
- **Settings** are declared once in the registry (`modules/settings/catalogue.py`, `SettingDef` in
  `registry.py`) and read only through `app.modules.settings.service.get_setting(key, *,
  organisation_id, branch_id, db, role_ids, user_id)`, which reads the database on every call, so a
  saved change applies at the next read. Each setting has one scope: organisation (its value, else
  the default), branch (the branch's value, else the organisation-wide value, else the default),
  role (the user's roles' values combined by the entry's `role_combine`, `max` being the most
  generous, else the default) or user (the user's value, else the default). Values are rows of
  `setting_value`. Without `organisation_id` the default is returned: such settings are
  **installation-only** (`installation_only` in the catalogue), shown read-only and refused on
  change (409 `setting_installation_only`); the registry check fails a changeable setting read
  without an organisation and any key read that is not declared. Without `db` a short-lived session
  reads the committed values. `journeys.enabled` is the first entry with a branch override: an organisation value that a branch may override, read only through `modules/journeys/access.enabled`.
- **Number series** are issued by `modules/settings/numbering.next_number` inside the caller's
  transaction, locking the series' counter row (`number_series_counter`, one per period), so a
  rolled-back save releases its number and two saves never share one; PostgreSQL sequences are not
  used. Formats live in `number_series`.
- **Prints** take their header (`printing.print_header`: F-02 branding, branch value else
  organisation; address and registration numbers from the branch), paper size
  (`printing.paper_size`, setting `print.paper.<print>`) and footer texts (`printing.footer_texts`)
  from the settings module; nothing is written into a template.
- **Master data** is owned by `modules/masters`. Each master is declared once in `catalogue.py` as
  a `MasterDef` (fields, kind, match key, permissions, locked values) and has its own table with
  real foreign keys. The one declaration drives everything generic: `validate_row` checks every
  create, edit and import row; the generic routes (`/admin/masters/{master}`) list, read, create,
  edit, deactivate and reactivate; the Excel template is built from it; and the screen renders its
  list and form from the field list the API returns. Only doctors (branches, weekly timings, user
  link; `doctors.py`) and treatments (effective-dated rates, required details; `treatments.py`)
  have dedicated code and routes. No master row is ever deleted. "Used in" counts come from the
  foreign keys in the model metadata (`usage.py`). Later features take picker rows from
  `service.active_options` and a treatment's rate on a date from `treatments.rate_on`; a new or
  reactivated branch gets every bill category's series through `billing.ensure_bill_series_for_branch`.
- **Master import** (`masters/excel.py`, openpyxl with defusedxml): template → preview → save.
  Preview and save each receive the file (no state kept between them), check it (`.xlsx` only, no
  macros, size and fixed technical caps), parse it in memory and run the same per-row code in the
  request's transaction, each row in a savepoint; preview rolls everything back, save keeps the
  valid rows. The file is never stored; the audit event holds its name, SHA-256 and counts. Behind
  the setting `masters.excel_import`.
- **Patients and visits** are owned by `modules/patients`. Pure rules (mobile and name normalising,
  similar names, age and date of birth, the charges rule) are in `rules.py` and unit-tested without a
  database; `service.py` holds the queries and writes; `schemas.py` the request shapes. Opening a visit
  takes the OP number from the `visit` series and works the charges out from the doctor master through
  `rules.charges_due`, the one authority for the preview and the visit; the amounts are stored on the
  visit as amounts due and F-11 bills them. A duplicate is closed by setting four columns together on the
  patient (kept patient, time, user, reason); nothing is deleted, and the closed record keeps its visits.
- **Concurrency of patients (Verify R1).** Opening a visit and closing or reopening a patient lock the
  patient row (`SELECT ... FOR UPDATE`, in id order) for the transaction, so two visits racing each other
  are charged one after the other and two closes cannot cross. A registration or an edit that changes the
  mobile first takes a transaction advisory lock on a hash of the organisation and the normalised mobile
  (`patients/service.lock_mobile`), so two saves with the same mobile run their duplicate check and insert
  one after the other; the mobile itself is never sent to the database for the lock.
- **Dates are the branch's.** "Today" for ages, dates of birth, the charges window and the OP slip is the
  date in the branch's time zone (`branch.time_zone`), with the organisation's `org.time_zone` as the
  fallback when a branch has none (`patients/service.branch_today`). Times are still stored in UTC.
- **Error shape and logging.** The error body is `{error: {code, message, field, request_id}}`; an
  `AppError` may add an optional `details` object, present only then (the possible duplicates of a refused
  registration, `core/errors.py`). A database error is logged by its class, the SQLSTATE and where it was
  raised, never by its text or parameters: the server's message can quote a typed value. Every engine is
  created with `hide_parameters=True` (the application, the backup tool and Alembic), so no typed value
  (a name, a mobile) reaches a log or an error.
- **Free text** in request bodies refuses control characters (category `Cc`; line breaks allowed only in
  multi-line fields) with 422 naming the field and never repeating the value (`patients/schemas.py`).
- **Migration** (`modules/migration`, F-05) is the only way real clinic data reaches the database, run by an operator with `python -m app.cli migrate`, never through the API. Safety rules: (1) *the source is read-only*: `SourceReader` sends only a `SELECT` it built itself (the SELECT-only guard; identifiers come from the source's catalogue and are bracket-quoted, no value is placed in the SQL text) and refuses anything else; (2) *the read-only check fails closed*: a source is accepted if the database is `READ_ONLY` or the login's every permission and role, in the source database and at server scope, is on an allow-list of read permissions; a permission not on the list, or one the check cannot read, refuses the run (a `READ_ONLY` copy skips the permission check, an accepted residual); (3) the connection string comes only from `MIGRATION_SOURCE_ODBC` and is never stored, logged or echoed; (4) *secrets are never selected on a trial* and reach no `legacy_record`, report or log; passwords are hashed one-way only on the final run, as they are read; (5) reports, run records and logs hold ids and counts only. A run first checks the table inventory and the column registry and stops before loading on an unmapped table with data or a column without a disposition; loaders call the F-02, F-03 and F-04 rules, find each row by its legacy key (`migration_map`) and so update on a repeat run; a dry run rolls back its work and keeps its run record; a stopped or failed run keeps no counts of rolled-back work.
- **Migration runs and sign-off.** One run per organisation at a time (a PostgreSQL advisory lock held on the run's own connection). *Runs left running:* a run whose process was killed after its run row was committed stays `running`; the next run of the organisation, holding the lock, marks it `failed` with the reason, so no run stays running. *Archive keys* of a source row with no usable key, or of a key that appears more than once, are built from a digest of the row's content (`#<digest>`, `<key>#<digest>`), so they do not depend on the order the source returns rows and a repeat run finds the same rows. *Sign-off of the master review:* one active sign-off per organisation (a unique partial index on `master_review_signoff`); it names a run and a review version (a digest of everything the review shows) and is refused as stale if the review changed; it takes the organisation's run lock as a transaction-level advisory lock, released at the end of the request, so no lock outlives the transaction on a pooled connection; a later run that changes a master clears it. *Questionnaire loader (F-07):* `loaders/questionnaire.py` makes version 1 of the reception intake template from `Tbl_Questionnaire` (found again through `migration_map`, a mapped question never updated on a repeat run) and takes the options of each choice question from the distinct past answers in `Tbl_QuestionnaireAnswers`, through `SourceReader.distinct_for_keys` (a `SELECT` built by the reader that sends the question keys as parameters and returns the key and the value only, so no patient, visit or user column and no free-text question's answer is read); a choice question with no recorded answer is listed and the master review (`review.py`, entry `reception-intake-checklist`) blocks the sign-off until it has options. The loader locks the template row then the version row `FOR UPDATE`, as a template save does. A repeat final run never overwrites a password set in the new system, never re-activates a user an administrator deactivated and applies a reviewed role-template mapping once.
- **Appointments** (`modules/appointments`, F-08). *Booking lock order:* a booking or reschedule takes its locks in one fixed order: the appointment row, the patient row, the doctor-day advisory lock, then the holiday date (shared) and the doctor's leave (shared); an arrival locks the appointment row only; a holiday save or a leave save takes only its own key (exclusive), so a save and a booking cannot wait on each other in a loop. The partial unique index `uq_appointment_doctor_slot` is the backstop: one non-overbooked scheduled or arrived holder per doctor and start; the overbooking cap is counted under the doctor-day lock. *Show on read:* `service.Cutoffs` reads the missed settings and each doctor's timings once and gives the cut-off of an appointment (end of the clinic day, minutes after the slot's end, or the next morning) and its effective status; a Scheduled appointment past its cut-off is shown as Missed by every reader, so the stored status only catches up when the job runs. *Command-line job pattern:* `python -m app.cli mark-missed [--dry-run] [--now <ISO>]` is a command, not an API route; one transaction under a try-advisory lock (an overlapping run does nothing and exits 0), each organisation in its own savepoint, counts only in its output, `--now` refused outside development and test. It is scheduled every 15 minutes from Windows Task Scheduler on the development machine and from cron on the Ubuntu server (`deploy/cron/renew-mark-missed`, `/etc/cron.d` format; the server cron is EXT-55-1, with F-23). `core/idempotency.run_once` now accepts `status_code` as a callable read after the action ran, for an action whose answer depends on what it found (an arrival that only returns the stored visit answers 200, a new one 201).
- **Treatment journeys** (`modules/journeys`, F-10). Four branch-owned, audited tables: `treatment_journey` (patient, category, optional treatment, treating doctor, start date, planned sessions, status Active, On hold, Completed or Discontinued, origin `patient` or `consultation`), `journey_note` (kinds note, outcome, reopen, session_undo; never edited), `journey_session` (status attended, completed or undone; source appointment or manual; at most one per appointment) and `journey_event` (the timeline events, ids and labels only, never free text); `appointment.journey_id` is a foreign key, and `appointment_type` carries `needs_journey` and `counts_as_session` (the link rule is data, not a type name). Pure rules without a database are in `rules.py` (the status moves and the permission and text each needs, `progress`, `number_sessions`, the start-date and planned-session bounds); `access.py` holds the journeys switch and the own-journey filter (a user without `journeys.view_all` sees only journeys whose doctor is linked to their user); `link.py` is the booking check F-08 calls (`check_link`: a journey needed by the type, of the same patient and branch, Active, visible to the user; refused as 409 `journeys_disabled` when the switch is off, in which case the rule is not applied); `sessions.py` writes the attended session from F-08's arrival (`on_arrival`, in the arrival's transaction, never refusing it), complete, record without an appointment and undo; `reads.py` serves the options, the patient's cards, the booking picker, the Treatments list, detail, sessions and the timeline, with note and session items filtered by `journeys.notes.view` and `journeys.sessions.view`. Progress counts completed sessions only. *Lock order:* the booking lock order of F-08 becomes appointment row, patient row, journey row (shared), doctor-day advisory lock, holiday date (shared), doctor's leave (shared); an arrival locks the appointment row, the patient row (the visit work), then the journey row (shared) and inserts the session; complete and undo lock the journey row (shared) then the session row (exclusive); a status move locks the journey row exclusively and no session; a start locks the patient row and inserts. No path takes a journey lock and then waits for a patient, appointment or doctor-day lock. Writes honour the request id (`run_once`) and the record's `version`.
- **Initial assessment** (`modules/checklists` and `modules/assessments`, F-07). *Templates:* `checklist_template` (organisation-owned; a name and a `use`, of which only `reception_intake` is enabled, one active template per organisation and use), `checklist_template_version` (numbered; the highest number is current, there is no draft and no current flag), `checklist_question` (kinds single choice, multiple choice, free text, yes/no; a `question_key` that stays the same across versions) and `checklist_option` (an `option_key` likewise). There is no Publish step: `checklists/service.save_current` saves the whole current version once; a version no assessment uses is changed in place, a used version is never written and the save makes the next version from a copy; removal is deactivation. *Assessments:* `assessment` (branch-owned, on a patient and one of the patient's visits of today in the branch's time zone, at most one active per visit, fixed `template_version_id`, origin new, update, carry_forward or migration), `assessment_version` (append-only full snapshots with the kind, who and when), `assessment_selection` (secondary concerns, treatment interests and areas, each a real foreign key to its master, so Used in counts work), `assessment_answer` and `assessment_answer_option`; the Concerns and Areas of concern masters are two simple lists of the masters catalogue (treatment interests read the treatment categories). Pure rules without a database are in `checklists/rules.py` (`plan_save`, `ready`, `copy_for_next`) and `assessments/rules.py` (`validate_answers`, `carry_answers`, `changed`, `suggest_update`). An assessment is always read with the questions and options of its own template version, deactivated ones included; "what a version changed" is computed on read, not stored. *Lock orders:* an assessment write (fill, carry forward, update) locks the patient row (`patients.lock_patients`), then the assessment row, then the template version row `FOR SHARE`; a template save and the questionnaire loader lock the template row, then the version row `FOR UPDATE`. A fill holds the version shared until it commits, so a template save that waits sees it used and makes the next version instead of editing in place. No path takes a template lock and then waits for a patient or assessment lock. Writes honour the request id (`run_once`) and the record's `version` (a stale save answers 409).
- **Backups** in `BACKUP_DIR` (default `backend/var/backups`, git-ignored); client tools found through `PG_BIN_DIR` (empty means `PATH`).
- No external services yet. WhatsApp (F-24) and hosting (F-23) come later.

## Runtime owners

| Responsibility | Owner |
|---|---|
| Who may call an endpoint | the route's declared rule (`core/permissions.py`), checked server-side |
| Which rows a user may see | `core/scoping.py`; for users, `access/service.py` (a branch-limited administrator sees only users of their branches) |
| Change history | `modules/audit` session hook; read only through `GET /admin/activity` (`audit/activity.py`), never changed or deleted by a route |
| In-app notifications | `modules/notifications` (`notify` called by the feature that owns the event; switch `notifications.in_app_enabled`) |
| Sign-in, lock-out, sessions, password change | `modules/auth` |
| Roles, permissions per role, the last-administrator guard | `modules/access` (`defaults.py`, `guard.py`); codes declared in `core/permissions.py` and synced by `sync-permissions` |
| Branding shown in the shell | `modules/org` (`resolve_branding`: branch value, else organisation), applied through `theme.css` variables |
| File access | `modules/files` (permission check, signed expiring links) |
| Settings: declaration, values per scope, change rules | `modules/settings` (`catalogue.py`, `registry.py`, `service.py`); permissions `admin.settings.view`, `admin.settings.manage`, and a setting's own permission (`admin.settings.billing`, `admin.settings.reports`) |
| Master data: declaration, validation, locked values, import | `modules/masters` (`catalogue.py`, `framework.py`, `service.py`, `excel.py`); permissions `masters.view`, `masters.manage`, `masters.pharmacy.manage`, checked per master in the service |
| Patients, visits, the charges rule, OP slip, closing a duplicate | `modules/patients` (`rules.py`, `service.py`); permissions `patients.view`, `patients.manage`, `patients.close_duplicate`; the switch `registration.close_duplicates` |
| Migration runs, value maps, master review and sign-off | `modules/migration` (`engine.py`, `source.py`, `review.py`); permissions `migration.view`, `migration.manage`; the `migrate` command checks `migration.manage` for its operator |
| Appointments, slots, holidays and leave, arrival, the missed list and job | `modules/appointments` (`rules.py`, `service.py`, `missed.py`); permissions `appointments.view`, `appointments.view_all`, `appointments.manage`, `appointments.overbook`, `appointments.schedule.manage`; settings `appointments.*` |
| Treatment journeys, sessions, progress, the booking link rule, the journeys switch | `modules/journeys` (`rules.py`, `service.py`, `sessions.py`, `link.py`, `reads.py`, `access.py`); permissions `journeys.view`, `journeys.view_all`, `journeys.create`, `journeys.edit`, `journeys.close`, `journeys.cancel`, `journeys.reopen`, `journeys.notes.view`, `journeys.notes.create`, `journeys.sessions.view`, `journeys.sessions.complete`; settings `journeys.enabled` (branch override), `journeys.require_treatment`, `journeys.max_future_start_days` |
| Checklist templates, versions, questions and options | `modules/checklists` (`rules.py`, `service.py`); permission `checklists.manage` (module Checklist templates); the template reads also accept `admin.settings.view` |
| Initial assessments, versions, carry forward, the update hint | `modules/assessments` (`rules.py`, `service.py`, `reads.py`); permissions `assessments.view`, `assessments.fill`, `assessments.update` (module Initial assessment); the Concerns and Areas of concern masters through `modules/masters` |
| Number series (formats, counters, next number) | `modules/settings/numbering.py` |
| Print header, paper size, footer texts | `modules/settings/printing.py` |
| Schema | Alembic migrations |
| Merge evidence | `CI` workflow, jobs `Backend` and `Frontend` (`required_ci`) |
| Backup and restore | `app/ops/backup.py` through the command line; the schedule on the development machine is a Windows scheduled task (README); the server schedule is F-23 |

## Local ports

API 8030, screens 5180 (development servers and the compose defaults `API_PORT`, `WEB_PORT`). The earlier app keeps 8022 and 5175 and is not touched.
