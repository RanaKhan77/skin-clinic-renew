# Technical Specification — F-06 Patient registration (#44)

*Based on the PRD: `Docs/features/44/PRD.md` @ `cd86abc18da2078dd89f5f8509d81bcc763e5ba5`.*

Canonical documents read at `develop` `4dc72b9` (this worktree): `Docs/Architecture.summary.md`
(*Components*, *Request path*, *Data and integrations*: settings, number series, prints, private
file storage; *Runtime owners*), `Docs/invariants.md`, `Docs/glossary.md`, `Docs/codebase-state.md`.
F-04 (#25) is not merged yet: its code was read on `origin/feature/F-04-master-data` @ `085233f`
(see `EXT-44-1`). Applicable invariants: inv#1, inv#2, inv#3, inv#4, inv#5, inv#6, inv#8, inv#9,
inv#10, inv#11, inv#12, inv#13, inv#14, inv#16, inv#17, inv#18.

## Architecture

F-06 adds one back-end module, `backend/app/modules/patients/`, in the existing pattern of one
folder per business area (`models`, `service`, `routes`, `schemas`), and one screen folder,
`frontend/src/features/reception/`. Nothing in F-01 to F-04 or F-21 changes behaviour; F-06 only
adds entries to their declaration points (permissions, settings catalogue, number series catalogue,
activity-history table labels, menu).

**Request path (unchanged).** Screen → `lib/api.ts` → route with its declared rule (`require`) →
`patients/service.py` → `scoped(...)` query → PostgreSQL; writes run in one transaction with their
audit rows (session hook in `modules/audit/service.py`, inv#6). Creates go through
`core/idempotency.run_once` (inv#11), edits through `core/versioning.check_version` (inv#11).

**Module layout.**

| File | Responsibility |
|---|---|
| `patients/models.py` | `Patient`, `PatientDocument`, `PatientLedger`, `Visit` (tables below) |
| `patients/rules.py` | Pure functions, no database: mobile normalisation, name normalisation and the "similar name" test, date of birth from age, the charges rule. One semantic authority for each; unit-tested directly |
| `patients/service.py` | search, duplicate check, register (patient + visit), edit, open visit, charges preview, details and visit history, documents list and link, close and reopen a duplicate, registration options |
| `patients/routes.py` | the routes below, each with one declared access rule (inv#3) |
| `patients/schemas.py` | Pydantic request and response shapes |

**Patient search (PRD req. 1).** One box. The service classifies the text, then runs one scoped
query:
- digits only (4 or more after removing spaces, `+` and `-`): the mobile contains the digits, or
  the patient number ends with them;
- otherwise: the patient number starts with the text (case-insensitive), or every word of the text
  occurs in the name (`ILIKE '%word%'`, wildcards in the input escaped).
Ordering: exact patient-number match first, then names starting with the text, then the most
recent visit. Results exclude closed duplicates, inactive patients and patients of outside-location
branches (REQ-LOC-007). A page holds `patients.page_size` rows (new setting, default 20). Each row:
patient number, name, age (from the date of birth) and gender, mobile, last visit date and doctor.
The search is sent in a POST body (`POST /patients/search`), never in the URL, so names and mobiles
do not reach the uvicorn or nginx access logs (the application's own log already records route
templates only, `core/logging.py`).

**Duplicate check (PRD req. 2, AC-REG-01, BR-REG-006).** `find_possible_duplicates(mobile, name,
date_of_birth, dob_is_estimated)` over the organisation's open, active clinic-branch patients the
actor can see:
- *same mobile*: the normalised mobile is equal. This check is always on (Product Owner decision
  on #44, answering planning review S2): F-06 does not read `registration.mobile_duplicate_check`,
  which stays a Later-stage setting, so there is no way to switch the same-mobile check off;
- *similar name with the same date of birth*: candidates are read by date of birth (indexed): the
  same date when both dates are exact, the same birth year when either is estimated from an age.
  Names are then compared in Python by `rules.similar_names`: both names are normalised (lower
  case, letters and spaces only, a leading title such as Mr, Mrs, Ms, Miss, Dr removed, one-letter
  initials removed) and are similar when they share a word of three or more letters, or when a word
  of one and a word of the other begin with the same three letters (for example "Lakshmi" and
  "Laxmi" share "la…" only, so they are not similar; "Anitha Kumari" and "Anita K" share "ani").
The same function serves the live check while typing (`POST /patients/duplicates`) and the save:
`POST /patients` answers 409 `possible_duplicates` with the list unless the request carries
`confirm_new: true`, so a screen cannot skip the check (one semantic authority, server-side). A
save confirmed despite candidates writes the audit event `patient_saved_despite_duplicate` with the
candidate patient ids (no names).

**Registration (PRD req. 3 to 5 and 7, REQ-REG-008, AC-REG-02, AC-REG-03).** `POST /patients`
(Idempotency-Key) takes the patient fields and the visit (doctor, department, visit type) and, in
one transaction: validates the required fields (name, mobile, gender, and age or date of birth;
the first missing field is named, "Gender is required", 422 and nothing saved; VR-005 to VR-011);
refuses an active branch of kind `outside_location` (409 `outside_location`; outside-location
patients are F-19's, REQ-LOC-007); runs the duplicate check; takes the patient number from
`numbering.next_number(key="patient", branch_id=active branch)`; adds the patient; opens the visit
(below); returns patient, visit and the OP slip data. Taking the number before adding the row inside
the same transaction keeps inv#17: a failed save releases it. If the number already belongs to a
patient (the counter was not loaded above the migrated numbers), the unique index refuses it, the
transaction rolls back and the API answers 409 `patient_number_in_use` naming the series, so the
administrator raises the next number in Settings › Numbering; numbers are never skipped silently.
Age given instead of a date of birth stores `date_of_birth` = today (branch time zone) minus the age
in years, with `dob_is_estimated = true` (A.2 `dobvalidstatus`).

**Mobile format (VR-006).** `rules.normalise_mobile`: an Indian number (10 digits, optionally with
`+91`, `91` or `0` before it) is stored as `+91` and the 10 digits; a number starting with `+` and
another country code is stored as `+` and 8 to 15 digits; anything else is refused naming the
field. Migrated values that cannot be normalised are stored as entered (A.2; F-22's concern).

**Edit (PRD req. 6, AC-REG-04).** `PATCH /patients/{id}` with `version`; an outdated copy answers
409 `stale_record`; the required-field and mobile rules apply; a changed mobile that matches another
patient answers 409 `possible_duplicates` unless confirmed. The audit hook records before and after
values, so Admin › Activity history shows the old and the new mobile (the `patient` table gets its
readable label in `audit/activity.TABLE_LABELS`). A closed duplicate cannot be edited (409
`patient_closed`).

**Opening a visit (PRD req. 7, REQ-REG-007, BR-REG-008).** `open_visit(patient, doctor_id,
department_id, appointment_type_id)` is called by registration and by `POST /patients/{id}/visits`
(Idempotency-Key). Checks: the patient is visible, open and active; the active branch is a clinic
branch; the doctor is active and has an active `doctor_branch` link at the active branch; the
department belongs to that branch (default: the doctor's department); the visit type is an active
`appointment_type` (default: the locked value `consultation`). It takes the OP number from a new
per-branch series `visit` ("OP number", added to `numbering.SERIES`, default pattern `OP{number}`,
padding 6, never reset; editable on Settings › Numbering; inv#17), stamps `visited_at` = now, and
stores the charges due from the charges rule. A repeated submission with the same key replays the
first answer: one visit (inv#11).

**Charges rule (one function, `rules.charges_due`; amounts are snapshots, billing is F-11).**
Inputs: the doctor's `consultation_fee`, `free_consultation_days`, `registration_fee`,
`registration_validity_days` (F-04 doctor master, §11 "Registration fee and validity; free revisit
days: per doctor") and the patient's earlier active visits with that doctor (dates in the branch's
time zone).
- *Consultation charge due* = the doctor's consultation fee, or 0 with note `free_revisit` when an
  earlier visit with that doctor carried a consultation charge above 0 within
  `free_consultation_days` days before today. Empty or 0 free days: always charged.
- *Registration fee due* = the doctor's registration fee, or 0 with note `registration_valid` when
  an earlier visit with that doctor carried a registration fee above 0 within
  `registration_validity_days` days before today. Empty or 0 validity: see Open architecture
  decision 3.
- An empty fee is 0. Amounts are `numeric(12,2)` (inv#10); nothing is rounded here (F-11 rounds
  bill totals).
`POST /visits/charges` returns the same computation for the screen before saving, so the screen
never computes a charge itself.

**OP slip (PRD req. 8).** `GET /visits/{id}/slip` returns the print header
(`printing.print_header`), the paper size of the OP ticket / consultation bill print
(`printing.paper_size(..., "consultation_bill")`, §10.1.1) and the slip fields: patient, patient
number, OP number, date and time, doctor, department, visit type, registration fee due and
consultation charge due. The screen renders it with a print stylesheet and `window.print()`; F-11's
PDF engine replaces it.

**History from the search result (PRD req. 9).** `GET /patients/{id}` returns the details, the
opening balance (read-only, from `patient_ledger`), the closed-duplicate link if any and the records
closed into this one; `GET /patients/{id}/visits` returns the visits (date, doctor, branch, visit
type, OP number), newest first, paged. F-09 and F-10 add their rows to the same panel later.

**Patient documents (PRD req. 3, inv#12).** `patient_document` rows point to a `stored_file` (F-01
private storage, `linked_table = "patient_document"`). F-06 lists them in the details panel and
opens one through `GET /patients/{id}/documents/{document_id}/link`, which checks `patients.view`
and the patient's scope, then calls `files.service.issue_link` (signed, expiring link). Upload: see
Open architecture decision 4.

**Close a duplicate (PRD req. 10, REQ-REG-009).** `POST /patients/{id}/close` with
`kept_patient_id`, `reason` and `version`, permission `patients.close_duplicate` and the switch
`registration.close_duplicates` (new; the current application has no such action, CLAUDE.md "a
Settings switch"). Sets `closed_into_id`, `closed_at`, `closed_by`, `closed_reason`; writes the
audit event `patient_closed_as_duplicate`. Refused (409) when: the kept patient is the same record,
is itself closed, is inactive, is not visible, or is at an outside-location branch; the record to
close already has records closed into it (`patient_has_duplicates`: reopen or close those first, so
no chain of closed records forms). Nothing is deleted or moved: visits, documents and the ledger
stay on the closed record (inv#5). A closed record stays readable by id (with "Closed as a
duplicate of …"), is left out of search, duplicate candidates and the default list, and refuses new
visits and edits. `POST /patients/{id}/reopen` (`version`, same permission) clears the four columns
and writes `patient_reopened`.

**Outside locations (REQ-LOC-007).** Every patient query of F-06 joins `branch` and keeps
`branch.kind = 'clinic'`; registration and visits are refused at an outside-location active branch.
Outside-location patients are designed and built by F-19 (§12.1 lists `outside_patient` there);
whichever form F-19 chooses, F-06's queries never include them.

**Screens (PRD req. 11; prototype `Renew-Prototype.html`).** F-06 builds, in the prototype's
untitled first menu group:
1. **Reception › Register / search** (`/reception/register`, prototype page `register`): the search
   card with results and a row panel showing details, past visits, opening balance and documents,
   with "New visit"; the New patient form with the duplicate note under the mobile and the
   possible-duplicates list on save ("New visit for them" / "Different person: save as new"); the
   visit-opening step; the OP slip dialog with Print.
2. **New visit dialog** (prototype action `newVisit`) for an existing patient, with the charges
   preview.
3. **Reception › Patients** (`/reception/patients`, prototype page `patients`): search, filter chips
   All / New in 30 days / Duplicates closed, the patient table, Edit, Close as duplicate (prototype
   action `markDup`), Reopen.
4. **Patient edit dialog** (prototype action `editPatient`).
5. **OP slip print view** (no prototype screen: the prototype only shows a toast).

Differences from the prototype, for the Product Owner's approval with this plan:

| # | Prototype | F-06 | Reason |
|---|---|---|---|
| D1 | New-patient form ends with "Save and start assessment" and has no visit fields | The form has a visit section (doctor, department, visit type, charges due) and ends with "Save and open visit" | PRD req. 7 (decided in definition): registration opens the visit in the same step; assessment is F-07 |
| D2 | Gender select F / M / Other | Genders from the F-04 master | PRD req. 3, VR-007 |
| D3 | "Corporate scheme" and "Place" fields | Not shown; address, country, alternate phone, email, date of birth or age, comments shown | Not in REQ-REG-003; corporate discount belongs to billing (F-11/F-12) |
| D4 | New visit dialog has Treatment and payment mode, and creates a bill | Doctor, department, visit type and the charges due only; no bill | Journeys are F-10, bills and payment F-11 (PRD Deferred) |
| D5 | Search results show treatments | Results show last visit; the row panel shows details and past visits | PRD req. 9 (decided in definition); treatments come with F-10 |
| D6 | Patients list has Place and Treatments columns and an In treatment chip | Not shown | No place field (D3); treatments are F-10 |
| D7 | Close as duplicate on the patient profile page | On the Patients list row and in the details panel; Reopen added | The profile page is F-18; PRD req. 10 requires reversal |
| D8 | OP slip only as a toast | A printable slip view | PRD req. 8 |
| D9 | Search placeholder "Name, mobile or patient ID"; Patients search also by place | Name, mobile or patient number only | REQ-REG-001 |

All names, numbers and mobiles on screens, in tests and in screenshots are invented (inv#8).

## Reuse

| Need | Reused | Notes |
|---|---|---|
| Organisation and branch scoping | `core/scoping.scoped`, `ensure_visible` | Patient, visit, document and ledger are `BranchScoped` (inv#2) |
| Access rules | `core/permissions.require`; `PERMISSIONS`, `DEFAULT_ROLES`, `MODULE_TITLES`; `sync-permissions` | Three new codes, §3.2 defaults |
| Shared columns, legacy trace, money type | `models/base.CoreColumns`, `BranchScoped`, `LegacyTrace`, `Money`, `NAME_LEN`, `NUMBER_LEN` | inv#14, inv#10 |
| Repeated submissions | `core/idempotency.run_once` | Register and open visit |
| Outdated copies | `core/versioning.check_version` and the mapper `version` column | Edit, close, reopen |
| Audit with before and after values | the session hook in `audit/service.py`; `record_event` for close, reopen and confirmed-despite-duplicate | inv#6; `audit/activity.TABLE_LABELS` and activity types get the new names |
| Patient number and OP number | `settings/numbering.next_number`, `ensure_series` (lazy), Settings › Numbering screen | One new `SeriesDef("visit", ...)`; inv#17 |
| Settings | `settings/catalogue.py`, `get_setting` | two new entries (`registration.mobile_duplicate_check` stays Later stage, not read); inv#16 |
| Print header and paper size | `settings/printing.print_header`, `paper_size` | OP slip |
| Private files | `files/service.issue_link`, `StoredFile` | Documents (inv#12) |
| Doctors, genders, enquiry sources, referral agents, countries, document types, appointment types, departments | F-04 models and `masters/service.active_options` (no masters permission needed; F-06's route checks `patients.manage`) | `EXT-44-1` |
| Invented data | `devdata/synthetic.Synthetic` | `Synthetic.patients(...)` added (planned for F-06 in `codebase-state.md`) |
| Screens | `DataTable`, `FilterBar`, `Dialog`, `Select`, `TextField`, `ChoiceGroup`, `Pager`, `States`, `Tabs`, `Card`, `Button` | One new shared part `PrintSheet` (print stylesheet wrapper), added to the gallery `/dev/ui` first (inv#13) |

Considered and not built: a generic "lookup" or a patient-specific number generator (F-03's engine
covers both series); a PostgreSQL sequence for OP numbers (gaps on rollback, refused by F-03's
design); an in-app notification "patient arrived" on visit opening (kind declared for F-06/F-08 in
`notifications/kinds.py`, but not in the F-06 PRD; F-08's arrival raises it).

**Build / Reuse / Buy.** One nontrivial capability is touched: fuzzy name matching and indexed
substring search.

| Option | Fit | Effort | Cost, licence | Deployment and maintenance | Verdict |
|---|---|---|---|---|---|
| Internal: `ILIKE` substring search on name, mobile and number, with btree indexes on mobile, patient number and date of birth; "similar name" as a deterministic word rule in Python on the same-date-of-birth candidates | Meets REQ-REG-001 and BR-REG-006 as written; the date-of-birth filter limits name comparison to a handful of rows | Small | None | No extension, no database privilege; plain SQL | **Recommended** |
| PostgreSQL `pg_trgm` (contrib, shipped with PostgreSQL; GIN trigram index for `ILIKE '%…%'` and `similarity()`) — PostgreSQL 15 documentation, Appendix F.35 "pg_trgm", https://www.postgresql.org/docs/15/pgtrgm.html (cited from memory, not fetched on 2026-12-17; to be re-checked before any adoption): a trusted extension since PostgreSQL 13, so a database owner with CREATE privilege may install it | Better ranking of misspellings, indexed substring search | Small to medium (migration `CREATE EXTENSION`, index, threshold tuning) | PostgreSQL licence, no cost | Needs CREATE on the database for the application login (the limited login comes with F-23), and on any hosted server; a tuned threshold is one more business value | Not now; adopt when measured search time or volume needs it |
| External search service (for example a hosted full-text engine) | Far beyond need | Large | Subscription or hosting | A second store of personal data, sync, a vendor | Rejected |

Volume justifies the internal option: Appendix A.2 counts 4,475 patients; 1,339 were added in 2023,
so the table stays in the low tens of thousands for years. A substring scan of that size is a few
milliseconds in PostgreSQL. The trigger to adopt `pg_trgm` is measured: search answering above
300 ms at the 95th percentile, or more than 100,000 patients. A materially different viable option
(pg_trgm now) exists, so it is Open architecture decision 2.

## Contracts / schema / data changes

**Migration** `f_06_patients_visits` (one Alembic revision, revising F-04's head `fd9f6ab5856b`, or
whichever head `develop` has when `EXT-44-1` is met; inv#4). Four tables, every one with the shared
columns, `organisation_id`, `branch_id` and the legacy trace (inv#14); all audited.

`patient` (source `Tbl_Patient`, A.2 9.14.1)

| Column | Type | Rule / source |
|---|---|---|
| `patient_number` | varchar(30) not null | Unique per organisation (§5.1 "Patient ID: unique per organisation"); `pid` kept exactly (D-04) |
| `title` | varchar(20) | Leading title moved out of `pname` by F-22 |
| `full_name` | varchar(150) not null | `pname` |
| `mobile` | varchar(20) | Normalised (VR-006); required by the API, nullable for migrated rows (A.3: 14 empty or malformed) |
| `alternate_phone` | varchar(20) | `phone` |
| `date_of_birth` | date | `dob`; the API requires it or an age |
| `dob_is_estimated` | boolean not null default false | `dobvalidstatus` |
| `gender_id` | FK `gender` | Required by the API; nullable for migrated rows until mapped |
| `email` | varchar(150) | Format checked |
| `address` | text | |
| `country_id` | FK `country` | |
| `notes` | text | "Comments" (`comments`) |
| `enquiry_source_id` | FK `enquiry_source` | |
| `referral_agent_id` | FK `referral_agent` | |
| `referred_by` | varchar(150) | The referring person as text (`reference` not mapped to an agent) |
| `first_visit_date` | date | `initialvisit` |
| `registered_at` | timestamptz not null default now | `addedon` |
| `closed_into_id` | FK `patient` | Check `closed_into_id <> id` |
| `closed_at`, `closed_by`, `closed_reason` | timestamptz, FK `app_user`, varchar(200) | Set and cleared together (check constraint) |

Indexes: unique `(organisation_id, patient_number)`; `(organisation_id, mobile)`;
`(organisation_id, date_of_birth)`; `(closed_into_id)`; the unique legacy index.

`visit` (source `Tbl_Consultation`, A.2 9.14.2; moved from F-09-T01)

| Column | Type | Rule / source |
|---|---|---|
| `patient_id` | FK `patient` not null | `pid` |
| `visit_number` | varchar(30) not null | OP number; unique `(branch_id, visit_number)`; `opno` kept |
| `visited_at` | timestamptz not null | `consaddedon` |
| `doctor_id` | FK `doctor` not null | `docid` |
| `department_id` | FK `department` | `department` |
| `appointment_type_id` | FK `appointment_type` | Visit type; empty on migrated visits |
| `kind` | varchar(20) | `constype` (Medical or Cosmetic), migrated visits only |
| `reason` | text | `reason` |
| `consultation_fee_due`, `registration_fee_due` | numeric(12,2) not null default 0, check ≥ 0 | Charges rule; F-22 fills them from the migrated bill lines (A.2 says the amounts live on the bill) so the rule sees migrated history |
| `consultation_fee_note`, `registration_fee_note` | varchar(30) | `free_revisit`, `registration_valid` or empty |

Indexes: `(patient_id, visited_at)`, `(branch_id, visited_at)`, `(doctor_id, patient_id)`. F-11
adds the link to the bill (`billid`); F-09 adds the consultation that points to the visit.

`patient_ledger`: `patient_id` not null, `entry_date` date not null, `entry_kind` varchar(20) not
null (check: `opening_balance`; F-11 widens it if it posts entries here), `amount` numeric(12,2) not
null (positive: the patient owes), `note` text. Unique partial index on `patient_id` where
`entry_kind = 'opening_balance'`. Source `Tbl_Patient.outstandingamt` (D-36). No route writes it in
F-06.

`patient_document`: `patient_id` not null, `stored_file_id` FK `stored_file` not null,
`document_type_id` FK `document_type`, `title` varchar(150), `document_date` date, `notes` text.
Source `Tbl_PatientDocument` (document fields; the file part is `stored_file`).

`Docs/DATA_DICTIONARY.md` is regenerated (`backend/scripts/gen_data_dictionary.py`).

**Number series.** New `SeriesDef("visit", "OP number", per_branch=True, "OP{number}", 6, "never")`
in `numbering.SERIES`; it appears on Settings › Numbering. No data migration: series rows are created
lazily by `ensure_series`.

**Settings (catalogue, inv#16).** `registration.mobile_duplicate_check` is not read by F-06 and
stays Later stage (the same-mobile check is always on: Product Owner decision on #44, review S2).
New: `registration.close_duplicates` (organisation, bool, default on, "Close a
duplicate patient record into the kept one"); `patients.page_size` (organisation, int, default 20,
5 to 100, Registration area).

**Permissions (inv#3; §3.2 "Registration and patient profile": Admin F, Manager V, Reception F,
Doctor V, Proc. staff V, Pharmacist V).** Module `patients`, title "Registration and patient
profile".

| Code | Meaning | Default roles |
|---|---|---|
| `patients.view` | Search and read patients, visits, documents, OP slips | admin, manager, reception, doctor, procedure_staff, pharmacist |
| `patients.manage` | Register, edit, open visits | admin, reception |
| `patients.close_duplicate` | Close and reopen a duplicate | admin |

**Routes** (prefix `/api/v1`; every one has an organisation and a branch isolation case).

| Method and path | Rule | Purpose |
|---|---|---|
| `GET /reception/options` | `require("patients.view")` | Genders, enquiry sources, referral agents, countries, appointment types, the active branch's doctors (with department) and departments, the switches |
| `POST /patients/search` | `require("patients.view")` | Search; body `{q, filter: all|new_30_days|closed, page}` |
| `POST /patients/duplicates` | `require("patients.manage")` | Possible duplicates for `{mobile, full_name, date_of_birth | age}` |
| `POST /patients` | `require("patients.manage")` + `Idempotency-Key` | Register and open the visit; 201 `{patient, visit, slip}`; 409 `possible_duplicates`, `patient_number_in_use`, `outside_location`; 422 naming the field |
| `GET /patients/{id}` | `require("patients.view")` | Details, opening balance, closed link, records closed into it, documents |
| `PATCH /patients/{id}` | `require("patients.manage")` | Edit with `version`; 409 `stale_record`, `possible_duplicates`, `patient_closed` |
| `GET /patients/{id}/visits` | `require("patients.view")` | Past visits, paged |
| `POST /patients/{id}/visits` | `require("patients.manage")` + `Idempotency-Key` | Open a visit; 201 `{visit, slip}` |
| `POST /visits/charges` | `require("patients.manage")` | Charges preview for `{patient_id?, doctor_id}` |
| `GET /visits/{id}/slip` | `require("patients.view")` | OP slip data with print header and paper size |
| `GET /patients/{id}/documents/{document_id}/link` | `require("patients.view")` | Signed, expiring link (inv#12) |
| `POST /patients/{id}/close` | `require("patients.close_duplicate")` | Close into `kept_patient_id` with `reason`, `version` |
| `POST /patients/{id}/reopen` | `require("patients.close_duplicate")` | Reverse a close, `version` |

Error shapes are the existing ones (`core/errors.py`): `code`, `message`, `field`.

## Security implications

- **Personal data.** Patient names, mobiles, dates of birth and addresses are personal data. Every
  read and write is scoped to the organisation and the actor's branches (inv#2); a patient, visit or
  document of another organisation or of a branch the actor does not hold answers 404 (not 403), as
  `ensure_visible` does, so ids cannot be probed.
- **Server-side permissions** on every route (inv#3); the menu hides entries only as a convenience.
- **No personal data in logs.** Search and duplicate-check text travel in POST bodies, never in URLs
  (uvicorn and nginx access logs record URLs with query strings); error messages and audit events
  name fields and ids, never values; the application log records route templates only. The audit
  log keeps before and after values by design (inv#6, AC-REG-04) and is read only through the
  activity history with `audit.view` (inv#18).
- **Documents** are opened only through signed, expiring links after `patients.view` and the scope
  check (inv#12).
- **Outside locations** are never searched, matched, listed or closed with clinic patients
  (REQ-LOC-007).
- **Integrity.** Patient and OP numbers are taken under the series lock in the record's transaction
  (inv#17); the unique indexes are the backstop. Repeated creates replay (inv#11); stale edits are
  refused (inv#11). Nothing is deleted (inv#5).
- **No real data** in seeds, tests or screenshots (inv#8).

## Rollback

- Before F-22 loads real patients: revert the merge commit and run `alembic downgrade` to F-04's
  head; the migration's `downgrade` drops the four tables (they hold only invented development and
  test rows). Permission rows added by `sync-permissions` stay in `permission` without routes (the
  existing behaviour for unknown codes); the `visit` series rows in `number_series` are harmless and
  can be deactivated.
- After real data exists (F-22): no downgrade; fix forward with a new migration (inv#4).
- The two settings return to their previous state with the revert; values already stored for
  them stay in `setting_value` and are ignored.

## Testing

Risk-proportionate: the money rule, numbering, duplicates and isolation are the high-risk parts and
get direct tests; screens get component tests and one desktop browser journey.

| Task | Focused tests (run while building) |
|---|---|
| T1 | `tests/test_patient_rules.py` (mobile normalisation, similar names including the stated examples, date of birth from age, charges rule table-driven); `tests/test_patients_search.py` (by name words, mobile digits, number prefix and suffix; closed, inactive and outside-location patients excluded; ordering; page size setting; search text not in the URL); model rules and data dictionary tests |
| T2 | `tests/test_patients_register.py`: AC-REG-01 (same mobile listed, save refused until `confirm_new`; similar name with the same exact or estimated date of birth; the same-mobile check cannot be switched off), AC-REG-02 (each required field named, nothing saved, no number taken), AC-REG-03 (a migrated patient with a legacy trace keeps its number; counter raised; the next new patient gets the next number; collision answers `patient_number_in_use` and saves nothing); visit opening (OP number from the series, doctor not at the branch refused, outside-location branch refused, default visit type); charges (first visit, free revisit inside and outside the window, registration validity, empty fees); repeated submission with the same key gives one patient and one visit; `tests/test_patients_edit.py`: AC-REG-04 (edited mobile shows old and new in `GET /admin/activity`), stale version 409, closed patient refused |
| T3 | `tests/test_patients_close.py` (close, readable by id, out of search and duplicates and default list, visible under the `closed` filter, new visit and edit refused, chain refused, reopen, audit events, switch off refuses, permission); `tests/test_isolation_patients.py` (every route of the module read from the route table must have an organisation case and a branch case; another organisation's and another branch's patient, visit, document and slip answer 404; an outside-location patient never appears in search or duplicates) |
| T4 | Vitest `features/reception/*.test.tsx` (search, duplicate list, required-field messages, charges preview, slip, edit stale message, close dialog; loading, empty and error states); `look.test.ts`; Playwright `e2e/reception.spec.ts` at desktop width: register a new invented patient through the duplicate list, open the visit, print view; edit a mobile; close and reopen a duplicate; screenshots with `E2E_SCREENSHOTS` beside the prototype's Register and Patients screens |

`tests/test_permissions_declared.py` covers the new routes without change. The full backend suite,
Vitest and the desktop browser tests run once at Feature Verify and in CI (no repo-wide suite per
task).

## Material scope

- `backend/app/modules/patients/` (new: `__init__.py`, `models.py`, `rules.py`, `service.py`,
  `routes.py`, `schemas.py`)
- `backend/alembic/versions/<date>_<rev>_f_06_patients_visits.py` (new)
- `backend/app/main.py` (router), `backend/app/models/registry.py` (models)
- `backend/app/core/permissions.py` (three codes, defaults, module title)
- `backend/app/modules/settings/catalogue.py` (one setting turned built, two new),
  `backend/app/modules/settings/numbering.py` (the `visit` series definition)
- `backend/app/modules/audit/activity.py` (table labels and event types)
- `backend/app/devdata/synthetic.py`, `backend/app/cli.py` (`seed-synthetic` invented patients and visits)
- `backend/tests/` (the test files above; `test_number_series.py` only if it enumerates series)
- `Docs/DATA_DICTIONARY.md` (regenerated)
- `frontend/src/features/reception/` (new), `frontend/src/app/App.tsx` (routes),
  `frontend/src/components/layout/menu.ts` (two entries), `frontend/src/components/ui/PrintSheet.tsx`
  and `frontend/src/features/dev/GalleryPage.tsx`, `frontend/src/styles/theme.css` (print styles only),
  `frontend/src/components/components.test.tsx`
- `frontend/e2e/reception.spec.ts` (new)
- At Verify: `Docs/codebase-state.md`, `Docs/Architecture.summary.md`, `Docs/glossary.md`,
  `Docs/invariants.md` if a new rule is stated, `Docs/MASTER-PRD.md` (new version: F-06 task
  statuses, REQ-REG-009 PRELIMINARY, visit table moved from F-09-T01), `Docs/features/44/ledger.md`

## Estimate

### Effort

Calibrated on measured actuals: F-04 tasks took 29 to 114 min agent compute each (T4's Excel import
needed three corrections, 114 min); a clean task took 25 to 40 min compute and 30 to 60 min elapsed
(ledger #25). The Master PRD's six tasks are regrouped into four, as the Product Owner asked:
F-06-T06 (tests) is carried by each task, the patient search and read side go with the schema, and
close-duplicate goes with the route-table isolation sweep.

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 4.75 h | 9 h |
| Agent compute | 3 h | 5.75 h |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| T1 (F-06-T01, T02) Schema and migration (patient, visit, patient_ledger, patient_document), permissions, `rules.py`, search, duplicate check, registration options, details, visits and document link reads, invented patients in `seed-synthetic` | 0.75 / 1.5 | 1 / 2 |
| T2 (F-06-T03) Register with required fields and the patient number, edit with version and audit, open visit with OP series and the charges rule, charges preview, OP slip data, settings; AC-REG-01 to 04 | 0.9 / 1.75 | 1.25 / 2.5 |
| T3 (F-06-T04) Close and reopen a duplicate, switch, audit events; route-table isolation tests for every new route; outside-location exclusion | 0.4 / 0.75 | 0.75 / 1.25 |
| T4 (F-06-T05) Reception › Register / search, New visit dialog, Reception › Patients, edit and close dialogs, OP slip print view, `PrintSheet` in the gallery; Vitest; desktop browser tests and sign-off screenshots | 1 / 1.75 | 1.25 / 2.25 |

Feature Verify and Release add about 0.5 / 1 h elapsed to the critical path above.

### Proof and validation cardinality

One configuration: Python 3.12 with PostgreSQL 15 (CI service and the local machine), Node 22.
Focused local tests per task as in *Testing*. Largest expensive node: the CI `Backend` job (about 3
to 4 min with the added tests). No intermediate `dia-ci-full` run is needed. Feature-close
integration: full backend suite, Vitest, Playwright at desktop width with screenshots beside the
prototype's `register` and `patients` screens, shown to the Product Owner before merge (tablet in
the later pass; mobile web paused). Mandatory selected CI at PR readiness: `CI` / `Backend` and
`CI` / `Frontend` green at the exact head.

### Confidence and unknowns

MEDIUM. Unknowns: F-04's final shape at merge (model and `active_options` signatures are read from
its branch at `085233f`); the answers to Open architecture decisions 1 to 4; the current
application's OP number format and last OP number (A.1's `Tbl_Codes` keys list no OP counter, so
F-05 or F-22 must set the `visit` series' format and next number at cutover; until then the default
`OP{number}` applies); whether `test_number_series.py` enumerates the series exactly (an added
series would need its assertion widened, not changed); how often reviewers ask for further
duplicate-rule variants (the rule is written out above so that review checks it, not invents it).

### Cheaper safe alternative

Client-side duplicate warning only, no charges preview route (the screen shows the doctor's fees),
no reopen, and documents left to F-17/F-18: P50 2.5 h / P90 4.75 h compute. It leaves AC-REG-01
unenforced by the server (a second screen or F-08's booking could skip it), lets the screen and the
server disagree on charges, and leaves REQ-REG-009's approved reversal unmet, so it is not chosen.
Adopting `pg_trgm` (Build / Reuse / Buy) is not cheaper: it adds an extension and a threshold to the
same work.

### Actuals and forecast

Not applicable yet: no task is past Ready.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-44-1` | F-04 (#25) merged into `develop`, and `develop` merged into `feature/F-06-patient-registration`: F-06's migration revises F-04's last migration (`fd9f6ab5856b` on its branch), and T1 to T4 use F-04's `doctor`, `doctor_branch`, `gender`, `enquiry_source`, `referral_agent`, `country`, `document_type`, `appointment_type` and `masters/service.active_options` | Product Owner (merge), coordinator (branch update) | met: F-04 squash-merged into develop as 6036bd1 (PR #42, 2026-12-17); develop merged into feature/F-06-patient-registration as 7576655; Alembic head on develop is F-04's fd9f6ab5856b | implementation |

## Execution recommendation

Four tasks, run one at a time: T1 → T2 → T3 → T4. T2 needs T1's schema and rules; T3 needs T2's
patients and visits to close and isolate; T4 needs the whole API. Implementation starts only after
`EXT-44-1` is met; planning (task plan, review and decision) can proceed now.

## Open architecture decisions

| Question | Recommendation | Decision |
|---|---|---|
| 1. Who sees a patient: the branches of the registering branch only, or every clinic branch of the organisation? | Branch-scoped now: `patient.branch_id` is the registering branch and `scoped()` applies as for every branch-owned table (inv#2). Renew has one clinic branch (TVM); sharing patients across clinic branches is a later PRD change when a second branch opens. The alternative (organisation-wide patients, branch-scoped visits) needs a second scoping rule now for no current user. | |
| 2. Search and similar-name matching: internal `ILIKE` with btree indexes and a deterministic word rule, or PostgreSQL `pg_trgm` now? | Internal now (see Build / Reuse / Buy): no extension or database privilege, a stated rule reviewers can check, ample speed at about 5,000 to 20,000 patients; adopt `pg_trgm` when search exceeds 300 ms at the 95th percentile or 100,000 patients. | |
| 3. Registration fee and free revisit: counted per doctor (the fees, free days and validity live on the doctor) or per patient across doctors; and what an empty or 0 registration validity means | Per doctor: the earlier visit must be with the same doctor. Empty or 0 validity: the registration fee is charged at the patient's first visit to that doctor only (no expiry). Empty or 0 free revisit days: the consultation is always charged. The Product Owner confirms against the current application's practice; the rule lives in one function, so a different answer changes one place. | | Accepted (Product Owner, 2026-12-17, answering planning review S1): counted per doctor; an empty or 0 registration validity means the registration fee is charged only at the patient's first visit to that doctor; empty or 0 free revisit days mean the consultation is always charged |
| 4. Patient documents in F-06: read-only list and open, or also upload? | Read-only list and open now (the table, the signed link, the details panel), with upload left to F-17 (outside reports) and F-18 (profile). The PRD asks that documents be private files and lists no upload screen; F-22 loads the existing documents. Upload at registration would add a multipart route, a size and type check and a screen part (about 0.3 h). | |

## Design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Master PRD CAP-02: REQ-REG-001 to 009 (009 approved in definition, PRD #44), BR-REG-005 to 008, AC-REG-01 to 04, VR-005 to VR-011, D-03, D-04, D-36; REQ-LOC-007 (D-32); §3.2 permissions; §10.1.1 print fields; §11 Registration and Numbering; §12.1 tables; the three Product Owner decisions in PRD #44. Hard boundaries: inv#2, inv#3, inv#5, inv#6, inv#8, inv#11, inv#12, inv#17. The `patients.page_size` setting and the `PrintSheet` part are implementation preferences (inv#9 and inv#13 require them to be data and shared parts); nothing optional is a blocker. |
| **2. Current runtime owner(s)** | Patients and visits: none (no table, route or screen on `develop`). Number series `patient`: built-but-unwired (`numbering.py`, F-03). Setting `registration.mobile_duplicate_check`: declared, Later stage (F-06). Doctor fees, genders, sources, agents, appointment types: built on the F-04 branch, not yet live on `develop` (`EXT-44-1`). Print header and paper size: built-but-unwired (F-03). Private files: live (F-01). Audit hook and activity history: live (F-01, F-21). The visit table was planned in F-09-T01: planned, not built. The current application: reference only. |
| **3. Relevant historical evidence** | Appendix A.2 and A.3: 4,475 patients, 207 shared mobiles, 14 empty or malformed mobiles, one malformed patient number, dates of birth mostly estimated from age; consultation and registration charges stored on the consultation bill, not the visit. F-03 tech spec #19: numbers come from `next_number` in the record's transaction, never sequences. F-04 tech spec #25: masters are separate tables with real foreign keys; `active_options` serves pickers of later features. |
| **4. Prior failure / superseded approach** | (a) The prototype's duplicate rule (same first word and last initial, without date of birth) is superseded by BR-REG-006 (similar name *with the same date of birth*): applied to 4,475 patients it would flag many unrelated people, and staff learn to ignore warnings. (b) The earlier pet-clinic-based app (`skin-clinic-app`) is not a source (CLAUDE.md clean-build rule); lesson: the patient model comes from this PRD and Appendix A, not from an adapted older schema. (c) The Master PRD first placed `visit` in F-09-T01; superseded by the definition decision, because the visit opens at reception. |
| **5. Why this design does not repeat it** | The similar-name rule is written out, is checked only among same-date-of-birth candidates and is unit-tested with stated examples; mobile matches are exact on a normalised value. The schema follows §12.1 and A.2 field by field. The visit table is built once here, with the columns F-09, F-11 and F-22 need named, so F-09 adds the consultation rather than a second visit. |
| **6. Responsibility-boundary test** | No probabilistic component. Each user meaning has one authority: possible duplicates (`service.find_possible_duplicates`, called by the live check and by the save), charges (`rules.charges_due`, called by the preview and by the visit), patient and OP numbers (`numbering.next_number`), access (`require` per route), visibility (`scoped`), change history (audit hook). The screen shows what these return and never recomputes them. |

**Responsibility classification**

| Responsibility | Class |
|---|---|
| Search, details, visit history, slip data | RECONSTRUCTION / MECHANICS |
| Possible-duplicate list | RECONSTRUCTION / MECHANICS (deterministic rule; the person at the desk decides) |
| Choosing an existing patient or confirming a new one; choosing the record to keep | REASONING (the user's judgement, not the system's) |
| Required fields, mobile format, patient and OP numbers, charges due | RECONSTRUCTION / MECHANICS |
| Scoping, permissions, outside-location exclusion, stale-copy and repeated-submission refusal, no deletion | HARD ENFORCEMENT |

**Displaced owners**

| Owner | Disposition |
|---|---|
| F-09-T01's planned `visit` table | REPLACE: built in F-06; the Master PRD version at Verify moves it |
| `numbering` series `patient` (built-but-unwired) | REUSE / MODIFY: wired by registration; one series `visit` added |
| Setting `registration.mobile_duplicate_check` (Later stage) | KEEP: not read by F-06; the same-mobile check is always on (Product Owner decision, review S2) |
| Prototype duplicate rule `possibleDups` | RETIRE: replaced by BR-REG-006's rule |
| Prototype OP-slip toast and visit-opening bill | REPLACE: printable slip now; bill in F-11 |

**Historical mechanisms**

| Mechanism | Principle it protected | Protected now by | Disposition |
|---|---|---|---|
| The current application's patient number per branch (`Tbl_Codes.PatientId`) | Staff and patients recognise the number; no reuse | REQ-REG-002, D-04, inv#17 | REUSE (F-03's series, counter loaded by F-05) |
| Charges stored on the consultation bill (`consultationcharge`, `regfees`) | One place for money | F-11 owns the bill; F-06 stores amounts due only | SIMPLIFY (due amounts on the visit, billed by F-11) |
| Prototype client-side duplicate warning | Do not register the same person twice | BR-REG-006, AC-REG-01, enforced server-side | REPLACE |

---

*Frozen revision: <commit SHA, filled in once the planning package that binds this spec is approved
by the one planning `dia-decision`>.*
