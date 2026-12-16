# Technical Specification — F-03 Settings registry, number series and print settings (#19)

*Based on the PRD: `Docs/features/19/PRD.md` @ `9f9dfe0b1ad187e59a2301b9660008e03edd4df4`.*

Lane: High-Risk. Canonical documents read at `develop` `fd59321` (the F-01 merge):
`Docs/Architecture.summary.md` (sections *Components*, *Request path*, *Data and integrations*,
*Runtime owners*), `Docs/invariants.md`, `Docs/glossary.md`, `Docs/codebase-state.md`. F-02's
approved tech spec and its integrated code on `feature/F-02-organisation-access` were read for the
branding, licence, branch and role model this Feature builds on. Applicable invariants: inv#1,
inv#2, inv#3, inv#4, inv#5, inv#6, inv#7, inv#8, inv#9, inv#11, inv#13, inv#14.

## Architecture

F-03 replaces the settings stub with a real registry and adds two services that later features
call: the number series engine and the print header. It does not change the request path
(*Request path*: screen → `lib/api.ts` → route rule → service → `scoped` query → PostgreSQL,
writes audited in the same transaction).

**Backend.** One new module, `backend/app/modules/settings/`:

- `registry.py`: the `SettingDef` declaration (key, area, label, help, scope, type, default,
  minimum/maximum or choices, permission, `stage` = `built` or `later` with the owning feature,
  `role_combine` = `max` or `min` for role-scoped settings, `secret` flag) and the `AREAS` list
  in §11 order.
- `catalogue.py`: every §11 setting declared once, plus the settings F-01 and F-02 already read
  (table below).
- `models.py`: `SettingValue`, `NumberSeries`, `NumberSeriesCounter`.
- `service.py`: `get_setting`, `set_setting`, `reset_setting`, and the listing for the screen.
- `numbering.py`: the series catalogue and `next_number`, `ensure_series`, `update_series`.
- `printing.py`: `print_header(db, branch_id)` and `paper_size(...)`.
- `routes.py`: the Admin › Settings API.

`backend/app/core/settings_stub.py` is **removed**. `get_setting` moves to
`app.modules.settings.service` with the same positional and keyword arguments (`key`,
`organisation_id`, `branch_id`) plus optional keywords `db`, `role_ids` and `user_id`; the 14
existing callers change only their import line and pass the session they already hold as `db`.
Without `db` (the command line, background jobs) it opens a short-lived session and reads committed
values.

**How each requirement is met.**

| PRD req. | Design |
|---|---|
| 1 Registry | `SettingDef` in `registry.py`, entries in `catalogue.py`. A key is `<area>.<name>`, for example `billing.payment_head_required`. Types: `bool`, `int`, `decimal`, `text`, `choice`, `time`, `secret`. Range and choices are checked on every write. |
| 2 Every §11 setting | `catalogue.py` holds every row of §11 (table below). Settings whose feature is not built have `stage="later"` and the feature id (for example `F-24`). F-01 and F-02 keys keep their names (`security.*`, `files.*`, `backup.keep_sets`, `locations.outside_enabled`, `licence.warn_over_limit`). |
| 3 Scopes | Each `SettingDef` has one `scope`. Values are `setting_value` rows for the organisation (no target), a branch, a role or a user. Resolution in `get_setting`: user scope → the user's row, else default; role scope → rows of the user's roles, combined by `role_combine` (`max` is the most generous for limits such as the discount percentage), else default; branch scope → the branch row, else the organisation row, else default; organisation scope → the organisation row, else default. |
| 4 Reading | `get_setting(key, *, organisation_id=None, branch_id=None, db=None, role_ids=None, user_id=None)`. An unknown key raises `KeyError` (as the stub did). No `organisation_id` returns the default. Each call reads the database, so a saved change applies at the next read (REQ-SET-003); nothing is cached across requests. Records store what they used (bill amounts, numbers), so a later change never rewrites them. |
| 5 Changing | `PUT /admin/settings/{key}` with the target (`branch_id`, `role_id` or `user_id` as the scope needs), `value` and `version` (null for a first value). The service checks, in order: the key exists; `stage` is `built` (else 409 `setting_later_stage`); the actor holds the setting's permission or `admin.settings.manage` (else 403); the target is visible (`ensure_visible`, else 404); the value's type, range and choices (else 422 `setting_invalid`); `check_version` (inv#11). `DELETE`-free reset: `POST /admin/settings/{key}/reset` deactivates the row (inv#5), so the default or the fallback applies again. Every write is audited by the session hook with old and new values (inv#6). Secret settings: see *Security implications*. |
| 6 Registry check | `tests/test_settings_registry.py` scans `backend/app/` for `get_setting("…")` literals and fails on a key not in the catalogue; it also fails an entry whose default is outside its own range or choices, an unknown area or scope, a permission not in `PERMISSIONS`, a role-scoped entry without `role_combine`, and a `secret` entry with `stage="built"` (no secret can be stored until encryption exists). |
| 7 Security defaults | Catalogue defaults: `security.password_min_length` 8, `security.idle_lock_minutes` 30, `security.lockout_attempts` 5, `security.lockout_minutes` 15. `core/security.check_password_strength` is changed to require at least one letter **and** at least one number (symbols stay allowed in addition), as §11 states; until now it also accepted letters with symbols and no number (planning review S1). The rule applies when a password is set or changed; stored passwords are not re-checked. The screen test data (`fakeApi.ts`) follows. |
| 8 Number series | `numbering.py`. Series catalogue in code (keys and default formats, never names of masters): `patient` (branch, never reset, `{branch}{number}`), `receipt` (branch, financial year), `purchase` (branch, financial year), `item_code` (organisation, never), `employee_code` (organisation, never), and the family `bill.<category code>` (branch, financial year) that F-04 creates through `ensure_series` when a bill category is added (decided in tech spec). `next_number(db, *, organisation_id, branch_id, key, at)`: finds the series, works out the period (`""` when never reset; the financial year label such as `2026-27` from `at` in the branch's time zone, with the start month from `numbering.financial_year_start_month`, default 4), takes the `number_series_counter` row for that period with `SELECT … FOR UPDATE` (created with `INSERT … ON CONFLICT DO NOTHING` first), adds one, and formats the pattern. It runs inside the caller's transaction, so a rolled-back save releases its number, and two saves of the same series wait for each other and never share a number. |
| 9 Series administration | `GET /admin/number-series` lists every catalogued series per visible branch (created or not, with its next number). `PUT /admin/number-series` with `{branch_id, key, pattern, padding, reset_rule, next_number, version}` creates or edits it. Pattern tokens: `{branch}`, `{fy}`, `{number}`; `{number}` is required; padding 0–12. `next_number` lower than the current next number of the current period is refused (422 `number_cannot_be_lowered`). Format changes apply to numbers issued afterwards. Edits are audited by the session hook; `number_series_counter` is not audited row by row (one row per issued number would flood the log): a raise is audited through `record_event`. |
| 10 Print header | `printing.print_header(db, *, organisation_id, branch_id)` returns name, logo file id, header lines (F-02 branding: the branch value, else the organisation's), address, phone, email, GSTIN and drug licence numbers (the branch). Settings added: `print.paper.<print>` (choice A4 or A5, default A4, organisation scope) for the prints of §10.1: `consultation_bill`, `procedure_bill`, `pharmacy_bill`, `consolidated_bill`, `receipt`, `case_sheet`, `package_receipt`, `consent_form`, `refund_note`, `day_close`, `outside_note`; `print.declaration_text` and `print.terms_text` (text, organisation scope). `GET /admin/print/header?branch_id=` returns the resolved header for the preview on the screen. |
| 11 Screen | `frontend/src/features/settings/SettingsPage.tsx`, route `/admin/settings?tab=<area>`, menu Setup › Settings (`admin.settings.view`). `GET /admin/settings?area=&branch_id=&role_id=&user_id=` returns the area's entries with value, default, source of the value (own, organisation, default), stage, whether the actor may change it, and the last change (`updated_by` name and `updated_at` of the row). Rows use the prototype's switch, choice, number, time and text rows; a target picker appears for branch-, role- and user-scoped settings; Later-stage rows show the `Badge` "Later stage" and a disabled control. **Organisation and print** adds `BrandingForm` (organisation and each branch; F-02's `PUT …/branding` and the logo upload of `files`), `LicenceForm` (F-02's `PUT /admin/organisation/licence`), the print settings and the header preview. **Numbering** shows `NumberSeriesTable`. New shared components first in the gallery: `SettingRow`, `Switch`, `Tabs` (the prototype's sub-navigation), reusing F-02's `Select`, `DataTable` and `Dialog`. |
| 12 Isolation, audit, concurrency | Every query is `scoped` to the actor's organisation; branch targets through `ensure_visible`; role and user targets of another organisation answer 404 (inv#2). Audit by the session hook (inv#6). `setting_value` and `number_series` carry `version`; the first-value `PUT` and the series `PUT` are idempotent upserts by their natural key, so a repeated click changes nothing twice (inv#11). |

**Settings catalogue (§11; `L` = Later stage, with the feature that builds it).**

| Area | Keys (type, scope; default) |
|---|---|
| Organisation and print | `org.clinic_type` (choice, org; Clinic), `org.time_zone` (choice, org; Asia/Kolkata), `print.paper.*` and `print.declaration_text`, `print.terms_text` (above). Name, logo, header lines, address, phone, email, GSTIN and drug licence numbers are F-02 fields edited on this tab, not settings. |
| Numbering | `numbering.financial_year_start_month` (int 1–12, org; 4), `billing.pharmacy_separate_series` (bool, org; No). The series themselves are `number_series` rows. |
| Security | `security.password_min_length` (int 8–64; 8), `security.require_change_after_migration` (bool; On, L F-05), `security.lockout_attempts` (5), `security.lockout_minutes` (15), `security.idle_lock_minutes` (30), `security.access_token_minutes` (15), `security.refresh_token_hours` (12), `security.sign_in_attempts_per_minute` (10), `security.idempotency_hours` (24), `billing.cancel_window` (choice; same day, L F-11), `billing.refund_limit_days` (int; none, L F-11) |
| Registration | `registration.mobile_duplicate_check` (choice warn/off; warn, L F-06), `registration.intake_checklist_version` (int; 1, L F-06). Registration fee, validity and free revisit days are per doctor in the doctor master (F-04, §11 source Tbl_Doctor), not settings. |
| Appointments | `appointments.slot_minutes` (int; 15, L F-07), `appointments.overbooking` (bool; Off, L F-07), `appointments.missed_cutoff` (time; end of clinic day, L F-07). Doctor timings are in the doctor master (F-04). |
| Consultation | `consultation.speech_service` (choice; none, L F-09), `consultation.keep_recordings` (bool; Off, L F-09) |
| Procedures and packages | `procedures.pay_before_queue` (bool; On, L F-10), `procedures.package_payment` (choice; either, L F-10), `procedures.unused_sessions_at_expiry` (choice; clinic to choose, L F-10), `procedures.discount_limit_percent` (decimal 0–100, role, max; Manager 100, L F-10), `procedures.discount_approver_roles` (L F-10), `procedures.consent_methods`, `procedures.photo_consent` (L F-10), `procedures.deduct_consumables` (bool; Off, L F-10). Corporate discounts are a master (F-04). |
| Follow-ups | `followups.lead_days` (3), `followups.overdue_grace_days` (7) (L F-08) |
| Pharmacy and stock | `pharmacy.gst_enabled` (bool; On), `pharmacy.dead_stock_days` (90), `pharmacy.expiry_alert_days` (90) (L F-15). Sales margin per item is in the item master. |
| Billing and payments | `billing.rounding` (choice; nearest rupee half to even), `billing.payment_head_required` (bool; No), `billing.cess_on_new_bills` (bool; Off), `billing.opening_cash_entry` (L F-11). Payment modes are a master (F-04). Permission `admin.settings.billing`. |
| Messages | `messages.clinic_name`, `messages.front_desk_number`, `messages.sender_email`, `messages.copy_number`, `messages.whatsapp_provider`, `messages.whatsapp_address`, `messages.whatsapp_api_key` (secret), `messages.kinds.*` (L F-24) |
| Outside locations | `locations.outside_enabled` (bool; Off; built in F-02), `locations.outside_billing` (bool; Off, L F-19) |
| Reports and data | `reports.export_formats` (Excel and PDF), `reports.background_rows` (50,000), `data.retention_years` (7), `files.storage_alert_percent` (80), `files.max_upload_mb` (20), `files.link_minutes` (5), `files.preview_max_px` (2048), `backup.keep_sets` (14), `licence.warn_over_limit` (On; built in F-02). Report settings L F-20. Permission `admin.settings.reports`. |
| Migration | `migration.journey_gap_days` (90, L F-05) |

The exact owning feature of each Later-stage entry is checked against Master PRD §17 at
implementation; an entry moves to `built` only in the feature that reads it.

**Permission catalogue added (defaults through F-02's default-roles mechanism).**

| Code | Module | Default roles |
|---|---|---|
| `admin.settings.view` | Branches, users, roles, settings | admin, manager |
| `admin.settings.manage` (exists) | Branches, users, roles, settings | admin |
| `admin.settings.billing` | Branches, users, roles, settings | admin (the Manager may be given it, §11) |
| `admin.settings.reports` | Branches, users, roles, settings | admin (the Manager may be given it, §11) |

A user with `admin.settings.manage` may change every built setting; the two narrower codes allow
only their area.

## Reuse

- F-01: `scoped`/`ensure_visible` (inv#2), `require` (inv#3), `check_version` and the
  `Idempotency-Key` pattern (inv#11), the audit session hook and `record_event` (inv#6),
  `check_password_strength`, the synthetic `world` fixtures, `gen_data_dictionary.py`,
  `LegacyTrace` (F-05 loads setting values and last numbers by legacy key).
- F-02: branding and licence fields and their endpoints, branch address, phone, email, GSTIN,
  drug licence numbers and time zone, roles and user roles for role scope, the default-roles
  mechanism in `core/permissions.py`, the shared `Select`, `DataTable`, `Dialog`, `FilterBar`.
- Screens: `AppShell`, `PageHeader`, `Card`, `Badge`, `Note`, `TextField`, `Button`, the loading,
  empty and error states, `lib/api.ts`.
- PostgreSQL row locks for the series (`SELECT … FOR UPDATE`), `JSONB` for values, and
  `NULLS NOT DISTINCT` unique constraints (PostgreSQL 15).
- Rejected: PostgreSQL sequences for numbers (they leave gaps when a save fails and cannot reset
  per financial year); a settings cache across requests (a change would not apply at once on
  every worker, REQ-SET-003); a separate `print_setting` table (decided in definition).

**Build / Reuse / Buy.** Not applicable: a typed settings registry, a numbering table with row
locks and a header resolver are small, application-specific mechanics on the existing stack.
Configuration libraries (for example Dynaconf or pydantic-settings, both already designed for
process configuration rather than per-organisation, per-branch, audited business settings) would
add a second authority beside the database and are not considered further.

## Contracts / schema / data changes

One Alembic migration `f_03_settings_numbering`, revising F-02's migration
`b3f1c2a9d0e4` (inv#4, inv#14):

- `setting_value`: shared columns, `organisation_id`, `key` varchar(100), `scope` varchar(12)
  CHECK in (`organisation`,`branch`,`role`,`user`), `branch_id`, `role_id`, `user_id` (nullable
  FKs, RESTRICT), `value` JSONB not null, legacy trace; CHECK that exactly the target of the scope
  is set; unique (`organisation_id`, `key`, `branch_id`, `role_id`, `user_id`) NULLS NOT DISTINCT;
  index (`organisation_id`, `key`).
- `number_series`: shared columns, `organisation_id`, `branch_id` (null for organisation-wide
  series), `key` varchar(60), `pattern` varchar(60), `padding` smallint, `reset_rule` varchar(20)
  CHECK in (`never`,`financial_year`), legacy trace; unique (`organisation_id`, `branch_id`,
  `key`) NULLS NOT DISTINCT.
- `number_series_counter`: shared columns, `organisation_id`, `series_id` (FK, RESTRICT),
  `period` varchar(10) (`""` for never), `last_number` bigint not null CHECK ≥ 0; unique
  (`series_id`, `period`); `__audited__ = False` (raises audited by event).
- No data migration; F-05 loads values and last numbers.
- `Docs/DATA_DICTIONARY.md` regenerated.

API (all under `/api/v1`, JSON, the existing error shape):

| Method and path | Rule |
|---|---|
| `GET /admin/settings/areas`, `GET /admin/settings`, `GET /admin/number-series`, `GET /admin/print/header` | `admin.settings.view` |
| `PUT /admin/settings/{key}`, `POST /admin/settings/{key}/reset` | `admin.settings.view` on the route, and the setting's own permission (or `admin.settings.manage`) checked in the service: 403 otherwise |
| `PUT /admin/number-series` | `admin.settings.manage` |
| `GET /auth/me` | unchanged shape; `idle_lock_minutes` now from the registry |

Python contract for later features: `get_setting(...)`, `next_number(...)`, `ensure_series(...)`,
`print_header(...)`, `paper_size(db, organisation_id, print_code)`.

## Security implications

- **Authorization:** every new route declares one rule (inv#3). A setting's own permission is
  checked in the service before any write, so a user with only `admin.settings.billing` cannot
  change a Security setting by calling the API directly.
- **Tenancy:** values, series and counters are organisation-owned; every read and write is
  `scoped`; branch, role and user targets of another organisation or an invisible branch answer
  404 (inv#2).
- **Secrets:** `secret` entries (the WhatsApp API key) are all Later stage; the registry check
  fails a built secret entry, so no secret value can be stored before F-24 builds encryption with
  the key outside the database (inv#7). Listings return `"***"` for secret entries.
- **Password strength:** at least one letter and one number (§11), checked wherever a password
  is set or changed (bootstrap, user create, reset, change).
- **Weakening security settings:** password length, lock-out and token lifetimes have minimums in
  the registry (for example password length at least 8), so a setting cannot switch protection
  off. Changes are audited with the user and time.
- **Number series:** no lowering (prevents duplicate bill and patient numbers); numbers are taken
  under a row lock in the record's own transaction.
- **Print header:** read-only for prints; only stored fields reach a template (no free text is
  rendered as markup).

## Rollback

Revert the merge commit on `develop`, then `alembic downgrade` one revision (backup first, README
order). The downgrade drops `number_series_counter`, `number_series` and `setting_value`. With the
code reverted, `settings_stub` returns and every caller reads its fixed defaults again; settings
changed through the screen are lost with the tables, which is acceptable before go-live (no real
data, inv#8). The new permission codes stay in `permission`, are harmless, and `sync-permissions`
marks codes no longer in code inactive.

## Testing

Focused per task (pytest on `renew_test`, Vitest for screens):

- **T1** `tests/test_settings.py`: resolution for each scope (user; several roles with `max`;
  branch → organisation → default; organisation → default); type, range and choice refusals;
  Later-stage refusal; permission per setting (billing-only user refused on Security);
  version conflict; repeated first-value `PUT` creates one row; reset falls back; audit rows with
  old and new values; another organisation's role, user and branch ids answer 404; a change
  applies at the next request (sign-in lock-out limit changed, then enforced); the §11 security
  defaults; the strength rule refuses letters plus symbols without a number and accepts letters
  plus numbers (with or without symbols); every existing F-01/F-02 test green with `settings_stub` gone (their monkeypatching of
  `DEFAULTS` replaced by a `set_setting` fixture).
  Also `tests/test_settings_registry.py`: the code scan and the consistency checks of req. 6,
  each with a deliberately broken in-memory catalogue proving the check fails (Master PRD
  F-03-T02, carried by T1).
- **T2** `tests/test_number_series.py`: format with tokens and padding; financial-year label and
  reset on the start month in the branch's time zone (31 March vs 1 April); never-reset series;
  a rolled-back save releases its number; two concurrent sessions never get the same number
  (two real connections, `renew_test`); raise accepted, lower refused; continuing after a loaded
  last number; organisation-wide vs branch series; another organisation's series not found.
- **T3** `tests/test_print_settings.py`: header resolution branch → organisation for name, logo
  and header lines; branch fields; paper size per print with A5 accepted only as a choice;
  declaration and terms text.
- **T4** Vitest for `SettingsPage` (each row type, Later-stage disabled, target picker,
  permission-hidden controls, loading, empty and error states), `NumberSeriesTable`,
  `BrandingForm`, `LicenceForm`; gallery entries for the new components; Playwright
  `e2e/settings.spec.ts` at three widths with `E2E_SCREENSHOTS` beside the prototype's Settings
  screen.

Adversarial (High-Risk): a billing-only user calling `PUT` on a Security key; a value outside
range by direct API call; a target id of another organisation; two parallel `next_number` calls;
a `next_number` lower than current; a `PUT` on a Later-stage or secret key.

Full backend suite and screen tests run once at the Feature boundary; CI runs both on the PR.

## Material scope

`backend/app/modules/settings/` (new), `backend/app/core/settings_stub.py` (removed),
`backend/app/core/security.py` (`check_password_strength`),
`backend/app/core/permissions.py`, the 14 existing `get_setting` callers (import line and `db=`
only: `cli.py`, `core/idempotency.py`, `modules/auth/routes.py`, `modules/auth/service.py`,
`modules/files/service.py`, `modules/org/service.py`, `ops/backup.py`, and F-02's callers),
`backend/app/models/registry.py`, `backend/app/main.py`, `backend/alembic/versions/` (one
migration), `backend/tests/` (new tests; fixtures in `conftest.py`; F-01/F-02 tests that
monkeypatch `DEFAULTS`), `Docs/DATA_DICTIONARY.md`; `frontend/src/features/settings/`,
`frontend/src/components/` (new shared components and the gallery), `frontend/src/components/layout/menu.ts`,
`frontend/src/app/App.tsx`, `frontend/src/lib/` (types), `frontend/src/test/fakeApi.ts`,
`frontend/e2e/settings.spec.ts`; at Verify the canonical documents and the Master PRD.

## Estimate

### Effort

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 10 h | 17.5 h |
| Agent compute | 8 h | 14.5 h |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| T1 (F-03-T01, T02) Registry, catalogue, values, `get_setting` replacement, migration, registry check | 2.5 / 4.5 | 3 / 5.5 |
| T2 (F-03-T03) Number series engine and administration | 1.5 / 3 | 2 / 3.5 |
| T3 (F-03-T04) Print settings and the print header | 1 / 2 | 1.5 / 2.5 |
| T4 (F-03-T05) Admin › Settings screen | 3 / 5 | 3.5 / 6 |

### Proof and validation cardinality

One configuration: Python 3.12 + PostgreSQL 15 (CI service) and the local Windows machine
(PostgreSQL 15.8); Node 22. Focused local tests per task as in *Testing*. Largest expensive node:
the CI `Backend` job (about 2–3 min). No intermediate `dia-ci-full` run is needed. The
concurrency test needs two real connections to `renew_test` (no new infrastructure).
Feature-close integration: full backend suite, screen tests, Playwright at three widths with
screenshots beside the prototype's Settings screen shown to the Product Owner. Mandatory
selected CI at PR readiness: `CI` / `Backend` and `CI` / `Frontend` green at the exact head.

### Confidence and unknowns

MEDIUM. Unknowns: the catalogue's size (about 60 entries) and the exact owning feature of each
Later-stage entry; the number of existing tests that monkeypatch the stub (F-02 adds more); the
rows the screen needs for list-valued settings (payment approver roles, message kinds), planned as
a multi-select inside `SettingRow`.

### Cheaper safe alternative

Registry and numbering only (T1–T2), with print settings and the screen moved to a later
feature: P50 4 h / P90 7.5 h. It leaves the "done when" line (print header from settings) and
REQ-SET-002 (the Settings screen) unmet, so it is not chosen.

### Actuals and forecast

Not applicable yet: no task is past Ready.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-19-1` | F-02 (#11) merged into `develop`, and `develop` merged into `feature/F-03-settings-registry`: the F-03 migration revises F-02's, and T1, T3 and T4 use F-02's roles, branding, licence and default-roles mechanism | Product Owner (merge), coordinator (branch update) | met: F-02 squash-merged into `develop` as `db51217` (PR #18, 2026-12-16); `develop` merged into `feature/F-03-settings-registry` as `336f684`; Alembic head on `develop` is F-02's `b3f1c2a9d0e4` | implementation |

## Execution recommendation

Four tasks, run **one at a time** (one lane): T1 → T2 → T3 → T4. The Master PRD's F-03-T02 (the
registry check test) is carried by T1, because it tests T1's catalogue and needs no context of its
own; the Product Owner asked for fewer, larger tasks to cut per-task overhead (2026-12-15).
Dependencies: T2 needs T1 (the migration holds all F-03 schema, and
`numbering.financial_year_start_month`); T3 needs T1 (print settings in the catalogue); T4 needs
T1, T2 and T3 (the API it calls). T2 and T3 do not depend on each other but both add entries to
`catalogue.py` and routes to `modules/settings/routes.py`, so the pair does not meet the A8 safe
class.

Faster option and trade-off: run T3 beside T2 after T1 — saves about 1.5 h elapsed, at the cost of
a second reviewer context and a likely conflict in `catalogue.py` and `routes.py`.

Proof plan: focused local tests per task; no intermediate `dia-ci-full` run (CI runs when the PR
is made ready). Implementation starts only after `EXT-19-1` is met; planning (tasks, review and
decision) can proceed now.

## Open architecture decisions

| Question | Recommendation | Decision |
|---|---|---|
| Bill series per bill category: the categories are a master that F-04 builds | The engine supports a series family `bill.<category code>`; F-04 creates each series through `ensure_series` when a category is added; no category is written into code (inv#9) | Approved (Product Owner, 2026-12-15) |

Design choices that follow from the PRD and need no Product Owner decision: `get_setting` keeps
its arguments and gains optional keywords; values are read from the database on every call (no
cross-request cache); the financial-year start month is itself a setting (inv#9); counters are
audited by event rather than by row; secret settings stay unstorable until F-24.

## Design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Approved PRD `Docs/features/19/PRD.md` req. 1–12 (Master PRD F-03-T01–T05; REQ-SET-001–004, REQ-PRT-002, 003, the texts of REQ-PRT-006, REQ-REG-002; §11). Hard boundaries: inv#2 (scoping), inv#3 (server-side rules), inv#5 (deactivate), inv#6 (audit), inv#7 (secrets), inv#9 (values as data), inv#11 (versions and idempotency), inv#13 (look only in the theme). The financial-year start month as a setting, event-audited counters and the pattern tokens are implementation preferences, not blockers. |
| **2. Current runtime owner(s)** | Settings: `core/settings_stub.py`, live, a fixed dictionary read by 14 callers in F-01 and F-02; no storage, screen or history. Number series: none (no patient or bill is created yet). Print header: the F-02 branding and branch fields are live data with no print consumer; no print exists yet. The Settings menu entry: none. |
| **3. Relevant historical evidence** | F-01 wrote the stub with the registry's signature on purpose ("F-03 replaces this … callers do not change"). The current application keeps counters in `Tbl_Codes` (last number per code and branch) and a financial-year prefix on the hospital record (§9.13.2); migration continues those numbers. |
| **4. Prior failure / superseded approach** | Counters read and incremented outside the record's transaction (a common pattern, and the reason `Tbl_Codes`-style tables produce duplicates or gaps under parallel saves); settings cached per process, so one worker keeps applying an old value. |
| **5. Why this design does not repeat it** | `next_number` locks the counter row inside the caller's own transaction, so a number exists only if its record commits and parallel saves wait; `get_setting` reads the database on every call. |
| **6. Responsibility-boundary test** | No probabilistic component. One semantic authority per meaning: the catalogue says which settings exist and what is allowed; `setting_value` rows hold the clinic's choices; `get_setting` is the only reader. The print header has one source per field (F-02 branding and branch fields), so there is no second copy. Number formats live only in `number_series`. |

**Responsibility classification**

| Responsibility | Class |
|---|---|
| Refusing a change without the setting's permission | HARD ENFORCEMENT |
| Refusing a value of the wrong type or out of range | HARD ENFORCEMENT |
| Refusing a Later-stage or secret setting | HARD ENFORCEMENT |
| Limiting values and series to the organisation and visible branches | HARD ENFORCEMENT |
| Never issuing the same number twice; never lowering a series | HARD ENFORCEMENT |
| Resolving a value across scopes | RECONSTRUCTION / MECHANICS |
| Formatting a number and the financial-year label | RECONSTRUCTION / MECHANICS |
| Resolving the print header | RECONSTRUCTION / MECHANICS |
| Showing settings, defaults and last changes | RECONSTRUCTION / MECHANICS |

**Displaced owners**

| Owner | Disposition |
|---|---|
| `core/settings_stub.py` | DELETE — replaced by `modules/settings`; every caller moved in T1 |
| Tests that monkeypatch `settings_stub.DEFAULTS` | REUSE / MODIFY — use a `set_setting` fixture that writes a `setting_value` row |
| F-02's branding and licence API | KEEP — the Settings screen calls it; no second store |
| Screen test value `idle_lock_minutes: 15` in `fakeApi.ts` | REUSE / MODIFY — follows the §11 default |

**Historical mechanisms**

| Mechanism | Principle it protected | Protected now by | Disposition |
|---|---|---|---|
| The stub's signature (F-01) | Callers do not change when the registry arrives | PRD req. 4 | REUSE |
| The stub's `KeyError` for an unknown key | A setting must be declared before it is read | PRD req. 6 (registry check) | REUSE |
| `Tbl_Codes` last-number counters (current application) | Numbers continue without repeats | PRD req. 8 and 9 | REPLACE |

---

*Frozen revision: <commit SHA, filled in once the planning package that binds this spec is
approved by the one planning `dia-decision`>.*
