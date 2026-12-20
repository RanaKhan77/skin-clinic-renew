# Technical Specification — F-09 Doctor consultation and voice notes, typed (#78)

*Based on the PRD: `Docs/features/78/PRD.md` @ `f1dcb6a`.*

Canonical documents read at `develop` `0deb16f` (this worktree, branch `feature/F-09-consultation` at
`f1dcb6a`): `Docs/Architecture.summary.md` (*Components*: Modules, Screens, Development data; *Request
path*; *Data and integrations*: Settings, Prints, Master data, Patients and visits, Concurrency of
patients, Dates are the branch's, Error shape and logging, Free text, Appointments, Treatment journeys,
Initial assessment; *Runtime owners*), `Docs/invariants.md`, `Docs/glossary.md`,
`Docs/codebase-state.md` (F-06, F-08, F-10, F-07 sections; *Built, not wired*: print header and paper
size "no print to use them until F-09"; *Known gaps*: "the full Doctor queue is F-09", "Completed is
set by F-09", "a journey can be started from the consultation only once F-09 calls the same service
function"). Master PRD read: §3.2 (Consultation row), §6.5 CAP-05, §6.6 CAP-06, BR-CON-016 to 018,
BR-VOI-019 to 022, VR-023 to VR-031, §9.14.3 (`Tbl_TreatmentHistory`) and §9.14.4
(`Tbl_TreatmentPrescription`), §10.1.6, §11 (Consultation row), §12 (4.5, 4.6, 4.10, 4.11 table
names), §17 F-09-T01 to T07.

Code read on the same commit: `patients/models.py` (`Visit`: patient, `visited_at`, `doctor_id`, no
open or closed status), `patients/service.py` (`clinic_patients`, `get_visible`, `details`,
`active_clinic_branch`, `branch_zone`, `branch_today`, `check_open`, `lock_patients`, `_slip` as the
print-data pattern), `appointments/statuses.py` (`completed` reserved for F-09, no writer),
`appointments/service.py` (`arrived_today`, `_arrive_row`, `_notify_doctor`, `Cutoffs`, `SEEN`),
`assessments/reads.py` (`panel`, `detail`), `journeys/access.py` (`own_doctor_id`,
`visible_doctor_ids`, `journeys`, `enabled`, `ensure_writable`), `journeys/service.py` (`start(...,
origin="consultation")`, `_locked`, `_locked_patient`), `journeys/reads.py` (`patient_cards`,
`labels`, `timeline` merging the appointment source), `journeys/rules.py` (`ORIGINS`, `EVENT_KINDS`,
`TimelineItem`, `merge_timeline`, `filter_timeline`, `PLANNED_MAX`, `REASON_MAX`),
`journeys/schemas.py` (`StartIn`), `masters/catalogue.py` (`diagnosis-keywords` simple list with
`masters.view`/`masters.manage`; `clinical-fields` with label, unit, `field_type` number or text,
normal range, order, required; `investigations`; `medicines` with `sale_unit_id`, `default_dosage`,
`default_days`; `treatments` = `ProcedureMaster` "Procedures and pricing"; `doctors` with
`registration_number` and `signature_file_id`), `masters/service.py` (`active_options`, `create`
guarded by `_manageable`, `_validated`, `_flush`), `masters/models/lists.py` (`SimpleList`,
`unique_indexes`), `settings/catalogue.py` (`print.paper.case_sheet`; `consultation.speech_service`
and `consultation.keep_recordings`, Later stage, feature F-25), `settings/printing.py`
(`print_header`, `paper_size`), `core/permissions.py`, `core/idempotency.run_once` (callable
`status_code`; the response body is stored), `core/versioning.check_version`, `core/scoping.scoped`,
`models/base.py` (`CoreColumns`, `BranchScoped`, `LegacyTrace`, `__audit_masked__`),
`audit/activity.py` (`TABLE_LABELS`), `migration/inventory.py` (`Tbl_TreatmentHistory` 9.14.3 and
`Tbl_TreatmentPrescription` 9.14.4 are F-22 data tables, archived whole meanwhile),
`devdata/synthetic.py` (`Synthetic.journeys`, `assessments`); `frontend/src/components/ui/PrintSheet.tsx`
(`PrintSheet`, `SheetHeader`, `SheetSection`), `features/reception/OpSlip.tsx`,
`features/assessments/AssessmentSection.tsx`, `features/journeys/` (`JourneyFormDialog`,
`JourneyListCard`, `JourneyPage`), `components/ui/VersionList.tsx`, `Timeline.tsx`,
`components/layout/menu.ts`, `app/App.tsx`, `features/look.test.ts`; the F-07 and F-10 tech specs and
ledgers (`0deb16f:Docs/features/70/`, `0deb16f:Docs/features/62/`); the prototype
`Renew-Prototype.html` (`PAGES.queue`, `PAGES.consult`, `ACT.cSubmit`, `ACT.cAddDx`, the masters list
`followIntervals`, the menu entry "My patients"). Alembic head on `develop`: **`17952f8a08c1`** (F-07).
No real case sheet was read: the design uses the Master PRD's column names only (inv#8).

Applicable invariants: inv#2, inv#3, inv#4, inv#5, inv#6, inv#8, inv#9, inv#11, inv#13, inv#14,
inv#16, inv#19, inv#21, inv#22, inv#26.

## Architecture

F-09 adds one back-end module, `backend/app/modules/consultations/`, in the existing pattern of one
folder per business area, and screens under `frontend/src/features/consultations/`. It changes F-04 in
one declared place (a narrow inline-add function in `masters/service.py`) and F-10 in two (the journey
timeline reads a third source, consultations; the journey view gains a Consultations section). F-01 to
F-08 and F-21 keep their behaviour; F-09 adds entries to their declaration points (permissions,
activity-history labels, menu, gallery, routers, model registry).

**Request path (unchanged).** Screen → `lib/api.ts` → route with its one declared rule (inv#3) →
service → `scoped(...)` query (inv#2) → PostgreSQL. Each write runs in one transaction with its audit
rows (session hook, inv#6). Every write goes through `core/idempotency.run_once`; a change to an
existing record carries `version` (`core/versioning.check_version`) (inv#11). Write answers carry ids,
numbers, status and `version` only, never clinical text, because `run_once` stores the answer body;
the screen reloads with a read.

**Module layout.**

| File | Responsibility |
|---|---|
| `consultations/models.py` | The twelve tables below |
| `consultations/rules.py` | Pure functions, no database (inv#9, unit-tested directly): `queue_status(status)` (none → `waiting`; `draft`, `reopened` → `in_consultation`; `submitted` → `done`), `queue_order(rows)` (by `visited_at`, then visit id), `check_tags(journey_ids, items, journeys_on)` (every tagged item names a journey of the consultation; with journeys on, every item is tagged; a journey with items cannot be unlinked), `follow_up_due(consulted_on, count, unit)` (days, weeks, calendar months with the day clamped to the month's end), `plan_items(current, payload)` (keep, change, add, deactivate; an item missing from the payload is deactivated), `amend_check(current, plan)` (an acted-on item is never deactivated; only its free-text fields may change: a procedure's instructions, a prescription line's dosage and remarks; its identity fields never change: the procedure or medicine, the journey tag, planned sessions, planned date and time, unit and days, which drive F-12 and F-15), `linkable(journey, patient_id, branch_id)` (the patient's, at the consultation's branch, Active), `submit_problems(draft, journeys_on, required_fields)` (journey required, follow-up decision required, required vitals), `technical caps` |
| `consultations/access.py` | `own_doctor_id` (re-exported from `journeys.access`, one authority), `may_edit(actor, row, own_doctor)` (the author while `draft` or `reopened`; a holder of `consultations.amend_all` while `reopened`), `may_reopen(actor, row, own_doctor)`, `locked_for_write(db, actor, id)` (patient row through `patients.lock_patients`, then the consultation row `FOR UPDATE`, read afresh), `visible(db, actor)` (scoped query of consultations; readers who are not editors see only consultations submitted at least once) |
| `consultations/service.py` | Start, the whole-draft save (vitals, diagnoses, procedures, prescription and its lines, investigations, follow-up, billing comment, allergies), link and unlink a journey, start a journey from the consultation, the diagnosis keyword inline add |
| `consultations/notes.py` | The notes fields with versions and the reviewed mark (typed until the pilot), and their routes (`notes_router`) |
| `consultations/lifecycle.py` | Submit (validation, lock, snapshot, version), reopen with a reason, `snapshot_of(db, row)` (the one builder of a version's content) |
| `consultations/reads.py` | Options, medicine search, the queue, the consultation, one version, the patient's earlier consultations, a journey's consultations, the case sheet print data |
| `consultations/routes.py`, `schemas.py` | The routes below; `extra="forbid"`; free text through `PlainText` and `LinesText` (control characters refused, inv#21) |

The consultations module imports `patients.service`, `journeys.access`, `journeys.service.start`,
`journeys.reads.labels`, `masters.service`, `settings.printing` and, for the queue's "Assessment not
done" count only, the `assessments.models.Assessment` model (no F-07 service: the screen reads the F-07
panel itself). `journeys.reads.timeline` imports `consultations.models` only (models
import nothing but `models.base`), so there is no import loop.

**The consultation on the visit (PRD req. 3; REQ-CON-003; open decision 3).**
- A `consultation` belongs to one visit of the patient (F-06), at the visit's branch (`BranchScoped`,
  `branch_id` = the visit's), with `doctor_id` = the visit's doctor and `consulted_on` = the visit's
  date in the branch's time zone. At most one active consultation per visit (unique partial index
  `uq_consultation_visit`, `WHERE is_active AND visit_id IS NOT NULL`).
- **Start** `POST /consultations {visit_id}`: the actor's active clinic branch
  (`patients.active_clinic_branch`; 409 `outside_location`) → the visit, scoped, at that branch → the
  patient locked and read afresh (`lock_patients`) and `check_open` (409 `patient_closed`,
  `patient_inactive`) → the visit's `visited_at` is today on the branch clock (`branch_today`; 409
  `visit_not_today`) → the visit's doctor is the doctor linked to the actor (403
  `not_your_patient`) → an existing active consultation of the visit is returned with 200; otherwise
  insert (`status = draft`, `origin = clinic`) and answer 201 (the `run_once` callable status code, the
  F-08 arrival pattern). Two simultaneous starts give one consultation: the second waits on the
  patient row and finds the first (the index is the backstop, answered as the same 200). Allergies are
  copied from the patient's latest submitted consultation at the actor's branches (Open architecture
  decision 8).
- A consultation is started only from a visit (an arrival or a walk-in visit opened at reception), not
  from a booked appointment (open decision 3). A draft may be continued and submitted on a later day;
  only the start is limited to today.

**Who writes and who reads (PRD req. 13; open decision 1).** Four permission codes (Contracts). The
**own rule**: a consultation is written and submitted only by its author, the user whose linked doctor
(`app_user.doctor_id`, read through `journeys.access.own_doctor_id`) is the consultation's doctor; a
user with no linked doctor writes none. **Read all**: a holder of `consultations.view` reads every
consultation of a patient at their branches, submitted at least once; a draft that was never submitted
is seen only by its author (404 for others). Reception and the pharmacist hold no consultation code by
default, so every consultation read answers 403 for them. The administrator holds every code; with
`consultations.amend_all` they reopen and edit any consultation at their branches.

**Journeys (PRD req. 5; REQ-CON-004, REQ-CON-010, BR-CON-016, VR-026, D-33, AC-CON-02).**
- `consultation_journey` links the consultation to one or more journeys. The picker offers **every
  Active journey of the patient at the consultation's branch**, whoever its treating doctor is
  (Product Owner, Open architecture decision 6). This deliberately widens F-10's own-journey rule
  (`journeys.access.journeys`) **for linking only**: the picker query is `scoped(TreatmentJourney)` at
  the consultation's branch for the patient and status Active, not `journeys.access.journeys`, and each
  entry carries only the journey's label (category and treatment) and the treating doctor's name. The
  journey's notes, sessions, progress and view stay under F-10's rules; the picker answer is the one
  place another doctor's journey is named to a doctor who cannot see it.
- Link `POST /consultations/{id}/journeys {journey_id}` locks the journey `FOR SHARE` after the
  consultation, through the same scoped query (not F-10's `_locked`, which applies the own-journey
  filter), and checks `rules.linkable`: the patient's, at the consultation's branch and Active (409
  `journey_not_active` for an On hold, Completed or Discontinued journey; 404 for another patient's,
  another branch's or another organisation's). Unlink `POST /consultations/{id}/journeys/{journey_id}/unlink`
  deactivates the link and is refused while any active item is tagged to it (409
  `journey_has_items`).
- **Start a journey** `POST /consultations/{id}/journeys/start` (body as F-10's `StartIn` without
  `patient_id`, which is the consultation's; `doctor_id` defaults to the consultation's doctor): needs
  `journeys.create` as well (403 otherwise; checked in the service, the route rule stays
  `consultations.write`), calls `journeys.service.start(db, actor, body, origin="consultation")` in the
  same transaction and links the new journey. F-10's own refusals (`journeys_disabled`,
  `treatment_required`, start-date bounds) pass through unchanged.
- Each diagnosis, procedure, prescription line, investigation and follow-up carries `journey_id`, which
  must be one of the consultation's active links (`rules.check_tags`; 422 `invalid_value` naming the
  item). A consultation is not submitted without at least one active link (422 `journey_required`,
  AC-CON-02).
- **Journeys switched off at the branch** (`journeys.access.enabled` false; Open architecture decision
  7): the journey section is hidden, no journey is required and items carry no journey; existing links
  stay readable. `journey_id` is therefore nullable on the items, and the service decides, through the
  one switch reader, whether tagging is required.

**Clinical content and the whole-draft save (PRD req. 4, 6 to 9; VR-023 to VR-031).**
`PUT /consultations/{id}` saves the whole editable content in one request with the `version` the screen
loaded, the F-07 one-save pattern: lock order patient row → consultation row (`FOR UPDATE`, read
afresh; `check_version`, 409 `stale_record`) → linked journeys (`FOR SHARE`). `access.may_edit`
(403 `not_your_patient`; 409 `consultation_locked` when submitted). The payload carries every item with
its `id` when it exists; `rules.plan_items` changes items in place, adds new ones and deactivates the
ones left out (inv#5: nothing is deleted); `rules.amend_check` refuses the removal of an item marked
acted on, or a change to its identity fields (409 `item_acted_on` naming the item and the field); its
free-text fields may still be edited, and the next version records the edit. Each item's master value must be
active (inv#19; 422 `invalid_value`); an inactive value already on an item stays and is shown with
"(inactive)".
- *Vitals* (VR-024): one `consultation_vital` per active clinical field filled; a number field takes a
  decimal (`value_number`), a text field up to 60 characters (`value_text`); not tagged to a journey
  (D-33 lists no vitals). Required fields are checked at submit, not at a draft save.
- *Diagnoses* (VR-025, D-09): rows of `consultation_diagnosis`, each a keyword of the Diagnosis
  keywords master with an optional qualifier text, or free text alone (at least one of the two), tagged
  to a journey.
- *Diagnosis keyword inline add* (AC-CON-04): `POST /consultations/diagnosis-keywords {name}`
  (`consultations.write`, Idempotency-Key) calls the new `masters.service.add_inline(db, actor,
  "diagnosis-keywords", {"name": name})`, which runs the master's own `validate_row` and insert without
  the `masters.manage` check (the route checked its own rule). A name equal to an active keyword
  (case-insensitive) returns that keyword with 200; equal to an inactive one answers 409
  `value_inactive` (inv#19: the administrator reactivates it); otherwise 201. The new keyword is in
  every doctor's options at the next read. Audited by the session hook like any master row.
- *Procedure recommendations* (VR-027, REQ-CON-005): rows of `consultation_procedure` with a procedure
  of the Procedures and pricing master, instructions (up to 500 characters), planned sessions (1 to
  `journeys.rules.PLANNED_MAX`, default the procedure's `default_sessions`), planned date (not before
  `consulted_on`) and time, both optional, tagged to a journey. No rate is shown or stored: prices are
  F-12's and F-11's.
- *Prescription* (VR-028, REQ-CON-006): one `prescription` per consultation, made with its first line
  or text, holding the optional prescription text (up to 2000 characters); lines of
  `prescription_line` with a medicine of the Medicines and items master, unit (Units master; default
  the medicine's sale unit), dosage (up to 100 characters; default the medicine's default dosage), days
  (1 to 999; default the medicine's default days) and remarks (up to 500), tagged to a journey. No
  stock is shown (F-14, F-15).
- *Investigations* (VR-029): rows of `investigation_order` with an investigation of the master and
  optional remarks, tagged to a journey.
- *Follow-up* (VR-030, REQ-CON-007; Open architecture decision 5): one `follow_up` per consultation,
  of kind `date` (`due_on` not before `consulted_on`), `interval` (a count and a unit, converted at save
  by `rules.follow_up_due` from `consulted_on`, the branch's date) or `not_required`; a date or interval
  is tagged to one journey. Submit needs the decision (422 `follow_up_required`). F-16 builds lists and
  reminders from these rows.
- *Billing comment* (VR-031, REQ-CON-009): free text up to 500 characters on the consultation.
- *Allergies* (§10.1.6 added field; Open architecture decision 8): free text up to 500 characters on the
  consultation, copied at start from the patient's latest submitted consultation, printed when filled.

**Acted-on items (PRD req. 10).** `consultation_procedure` and `prescription_line` carry
`acted_on_at` and `acted_on_kind` (both set or both empty, a check). F-12 sets them when it confirms a
procedure and F-15 when it dispenses a line; F-09 never sets them outside tests. An amend may add
items and may edit the **free-text fields** of an acted-on item (a procedure's instructions, a
prescription line's dosage and remarks), but may neither remove it nor change its **identity fields**
(the procedure or medicine, the journey tag, planned sessions, planned date and time, unit and days)
(`rules.amend_check`; Product Owner, Open architecture decision 14). The text edit is recorded in the
next version's snapshot and in the audit row (masked); F-12 and F-15 read the current text from the
live row.

**Typed notes with versions (PRD req. 11; REQ-VOI-001 to 004, BR-VOI-019 to 022, AC-VOI-01, AC-VOI-02).**
- Three clinical notes fields per consultation: `complaints` (complaints), `findings` (clinical
  observations, the case sheet's Findings) and `treatment_advised` (treatment advice, printed with the
  procedures) (Open architecture decision 11). Each is a `voice_note` (one per consultation and field)
  with append-only `voice_note_text` versions 1, 2, … holding the text (up to 4000 characters), the
  source (`typed` only in F-09; the check also allows `speech` and `migrated` ahead of the pilot and
  F-22, as F-10 allowed the origin `consultation` ahead of F-09), who and when, and the reviewed mark
  (`reviewed`, `reviewed_by`, `reviewed_at`).
- *Save* `POST /consultations/{id}/notes/{field}` `{text, based_on, reviewed}` (Idempotency-Key):
  patient row → consultation row `FOR SHARE` (two fields save side by side; a submit, which needs the
  row exclusively, waits) → the `voice_note` row `FOR UPDATE`; `based_on` must be the current number
  (409 `stale_record`), the text must differ from it, and the next version is inserted. The current
  value is the highest number (one authority).
- *Mark reviewed* `POST /consultations/{id}/notes/{field}/review {number}`: sets the mark on the
  current version only (409 `stale_record` otherwise); the text is never changed.
- **AC-VOI-01**: the screen's draft lives only in the browser; only an explicit save writes, so leaving
  without saving keeps the saved value. **AC-VOI-02** holds trivially: F-09 records and keeps no audio;
  `consultation.speech_service` and `consultation.keep_recordings` stay Later stage (F-25) and are not
  read (inv#16). The microphone button and the speech adapter come with the pilot.
- Notes are edited only while the consultation is editable (`access.may_edit`), like every other part.

**Submit, lock, reopen and versions (PRD req. 10; BR-CON-018).**
- *Submit* `POST /consultations/{id}/submit {version}` (Idempotency-Key): patient row → consultation row
  `FOR UPDATE` → `check_version` → `access.may_edit` → `rules.submit_problems` (422 `journey_required`,
  `follow_up_required`, `required` naming the vital) → `lifecycle.snapshot_of` builds the full content
  (labels of masters, doctors and journeys as they are now, the items with their ids and journeys, and
  each note field's current version number) → insert `consultation_version` number n+1 with
  `submitted_by`, `submitted_at`, and for n ≥ 1 the reopen's reason, who and when → `status = submitted`,
  `submitted_version = n+1`, the reopen columns cleared. Two simultaneous submits give one version and
  one `stale_record`.
- *Reopen* `POST /consultations/{id}/reopen {version, reason}` (Idempotency-Key): reason 1 to
  `journeys.rules.REASON_MAX` characters (422 `required`); the consultation must be `submitted` (409
  `consultation_not_submitted`); `access.may_reopen` (403 `amend_not_allowed`: the author with
  `consultations.amend`, or a holder of `consultations.amend_all`); sets `status = reopened` with the
  reason, who and when (audited, the reason masked). Two simultaneous reopens give one reopen and one
  `stale_record`.
- *Versions are snapshots* (Open architecture decision 10): `consultation_version.snapshot` is the full
  content at that submit (JSONB, schema version 1), append-only, so every earlier version is readable
  with who, when and why without replaying changes. Note texts are referenced by version number, not
  copied, so each text has one home. The live item rows keep stable ids, which F-12 and F-15 reference.
- *Readers see the last submitted version*: the case sheet print, a journey's consultations, the
  earlier-consultations list and a reader who is not an editor all read the latest snapshot, so a
  reopened consultation shows its last submitted state until it is submitted again.

**The doctor queue (PRD req. 1; REQ-CON-001; open decision 2).** `GET /consultations/queue`
(`consultations.write`): at the actor's active clinic branch, today's visits (`visited_at` on the
branch's date) whose doctor is the actor's linked doctor, of open patients, in arrival order
(`rules.queue_order`), each with the patient, patient number, OP number, arrival time, waiting minutes
(computed by the server for waiting rows), the patient's Active journeys (labels through
`journeys.reads.labels`, under F-10's visibility), "Assessment not done" when the visit has no
assessment (a count query on `assessment`, no content), the consultation id and the status from
`rules.queue_status`. **Later today** (Open architecture decision 2): today's appointments of the
doctor at the branch still Scheduled and not past their cut-off (`appointments.service.Cutoffs`, the
one effective-status authority), shown read-only, not openable. A user with no linked doctor gets an
empty queue and `linked_doctor: null`, which the screen explains. Counts: waiting, in consultation,
seen today, later today.

**The patient profile in the consultation (PRD req. 2; REQ-CON-002, D-06; open decision 4).** The
consultation screen composes the profile from existing reads, so no F-06, F-07 or F-10 code changes for
it: demographics from `GET /patients/{id}` (`patients.view`), the visit's assessment or "Assessment not
done" with **Fill assessment** from F-07's panel (`GET /patients/{id}/assessments`, shown with
`assessments.view`; Fill with `assessments.fill`), the journeys from `GET /patients/{id}/journeys`
(`journeys.view`), and the earlier consultations from the new `GET /patients/{id}/consultations`
(`consultations.view`): every consultation of the patient at the actor's branches submitted at least
once, newest first, paged by `patients.page_size`, optionally filtered by `journey_id`, each with date,
doctor, journeys, diagnoses (labels) and the current version number. Diagnostic reports join with F-17.

**Journey history (AC-CON-03; Open architecture decision 12).**
- `GET /journeys/{journey_id}/consultations` (`consultations.view`; the journey must be visible under
  F-10's rule, else 404): each consultation linked to the journey, submitted at least once, newest first,
  with only the diagnoses, procedures, prescription lines, investigations and follow-up of its latest
  snapshot tagged to that journey. A consultation covering acne and hair loss appears under both, each
  with only its own items.
- The journey **timeline** (`journeys.reads.timeline`) gains a third source beside the journey's own
  events and its appointments' events: `consultation`, one item per `consultation_version` of a linked
  consultation ("Consultation submitted" for version 1, "Consultation amended · version n" after),
  at `submitted_at`, with the doctor and `consultation_id`; ids and labels only, never clinical text
  (the timeline's existing rule). `rules.filter_timeline` drops these items for a user without
  `consultations.view` (a new keyword argument with a default, so existing callers and tests are
  unchanged). No `journey_event` kind is added and F-10's check constraint is untouched.

**Case sheet print (PRD req. 12; REQ-PRT-001, §10.1.6).** `GET /consultations/{id}/print?version=n`
(`consultations.view`; 409 `consultation_not_submitted` before the first submit) renders a version's
snapshot, by default the latest: the header from `settings.printing.print_header` (F-02 branding, the
branch's address and numbers), the paper size `print.paper.case_sheet` (`paper_size`); the patient
block (name, age on `consulted_on`, sex, mobile as the phone, address, patient number, date, doctor and
the doctor's registration number); the clinical block (findings note, treatment advised note with the
procedures, investigations, the follow-up); the medicines table (item, unit, dosage, days, remarks) and
the prescription text; the added fields (journey names, the doctor's registration number, allergies
when filled); the footer (a consultant signature line with the doctor's name, page x of y). The
screen renders it with the shared `PrintSheet` like the OP slip and prints through the browser; page x
of y comes from `@page` margin boxes in `theme.css`. F-11 moves the template onto its PDF engine.

**Audit and privacy (PRD req. 14; inv#6, inv#21).** Every new table is audited by the session hook.
Free text is masked through `__audit_masked__`: `consultation.billing_comment`, `allergies`,
`reopen_reason`; `consultation_version.snapshot` and `reopen_reason`; `consultation_diagnosis.text`;
`consultation_procedure.instructions`; `prescription.text`; `prescription_line.dosage` and `remarks`;
`investigation_order.remarks`; `voice_note_text.text`; `consultation_vital.value_text`. Errors name the
field and never repeat a value; no clinical text is logged or placed in a URL; write answers carry no
clinical text (they are stored by `run_once`). `audit/activity.TABLE_LABELS` gains the twelve labels.

**Screens (PRD req. 15; prototype `PAGES.queue`, `PAGES.consult`).** Every action is rendered only
when the user holds its permission and the server says it is allowed (`can` flags); there are no
disabled buttons. Loading, empty and error states on every data view; labelled, keyboard-reachable
controls (inv#13).
1. **My patients** `/doctor/patients` (menu entry "My patients" in the untitled first group, icon
   `home`, permission `consultations.write`): a count line and four stat cards (Waiting with the
   longest wait, In consultation, Seen today, Later today), then sections **Waiting** (Start
   consultation), **In consultation** (Continue), **Seen today** (Open) and **Later today** (read-only),
   each row with arrival time, patient, OP number, Active journeys, the status badge with waiting
   minutes and "Assessment not done". Empty states as the prototype's.
2. **Consultation** `/doctor/consultations/:consultationId`: the prototype's two columns. Aside:
   patient (demographics), **Initial assessment** (F-07's `AssessmentSection`, reused), **Treatments**
   (`JourneyListCard`, reused), **Previous consultations** (list, filter by journey, open a read-only
   version). Main card: **Journeys** (chips of the linked journeys, Add an Active journey, **Start
   journey** with F-10's `JourneyFormDialog` posting to the consultation route), **Complaints** and
   **Clinical observations** (`NoteField`), **Vitals** from the clinical fields, **Diagnosis** (chips
   from the keywords, "Not in the list? Type and add", free-text rows), **Recommend procedures**,
   **Prescription** (medicine search, unit, dosage, days, remarks; prescription text), **Investigations**,
   **Treatment advised** (`NoteField`), **Follow-up** (date, interval with count and unit, or Not
   required), **Allergies**, **Note for the desk (billing)**. With more than one linked journey each
   item row shows a Journey select; with one it is filled in. Footer: **Save draft**, **Submit
   consultation**. A submitted consultation shows read-only with **Print case sheet**, **Reopen**
   (dialog with a required reason) and the **version history** (`VersionList`, reused; opening a
   version shows its snapshot). A refusal is shown on its field or item.
3. **Case sheet** `/doctor/consultations/:consultationId/print` (and `?version=n`): the A4 sheet with
   **Print**.
4. **Journey view** (F-10's `JourneyPage`): a **Consultations** section listing the journey's
   consultations with only their own items, and the timeline's consultation items linking to the
   consultation; shown with `consultations.view`.

New shared parts, added to the gallery `/dev/ui`, `components.test.tsx` and `look.test.ts` first
(inv#13): `NoteField` (a labelled text area with the current version number, the reviewed mark, "n
earlier versions" opening the list, and the place where the microphone button goes with the pilot)
and `ChipGroup` (toggle chips with `aria-pressed`, from the prototype's `.chips`). `PrintSheet`,
`SheetHeader`, `SheetSection`, `Card`, `Badge`, `Button`, `Dialog`, `Select`, `TextField`,
`DataTable`, `States`, `Detail`, `Note`, `Tabs`, `VersionList`, `Timeline` are reused. The look goes
into `theme.css` only (chips, note field, the case sheet's page counter).

**Differences from the prototype, for the Product Owner's approval with this plan.** The screens F-09
builds: My patients, Consultation (with its read-only, reopen and version views), the case sheet print
page, and the Consultations section and timeline items on F-10's journey view.

| # | Prototype | F-09 | Reason |
|---|---|---|---|
| P1 | Hero "Good morning, Dr. …" with stat cards Waiting, Seen today, Reports to review, Active treatments | Title "My patients", a count line and stat cards Waiting, In consultation, Seen today, Later today | Reports are F-17; the journeys list is Reception › Treatments; In consultation is a status F-09 adds (PRD req. 1) |
| P2 | The queue is built from today's appointments (Arrived, Scheduled, Completed) | Built from today's visits of the doctor in arrival order (walk-in visits included); Later today from Scheduled appointments not past their cut-off | PRD req. 1; a visit is what a consultation belongs to (req. 3) |
| P3 | Sections Waiting, Later today, Seen today | Waiting, In consultation (drafts and reopened), Seen today, Later today | PRD req. 1, 10 |
| P4 | Later and seen rows link to the patient profile | Seen rows open the consultation; Later today rows are not openable | The full profile is F-18; start only after arrival (open decision 3) |
| P5 | One "Treatment journey" select with "+ New treatment…", and "Treatment status after this visit" with outcome notes | One or more linked journeys (chips), Add an Active journey, Start journey (F-10's dialog); each item has a Journey field; journey status changes stay on the journey view | REQ-CON-004, D-33, PRD req. 5; status moves are F-10's |
| P6 | "Doctor's review of the assessment" free-text note | F-07's Assessment section (view, Fill, Update) | F-07 P8; PRD req. 2 |
| P7 | Reports card | Not built | F-17 |
| P8 | Previous consultations timeline with complaint, vitals and notes text | A list with date, doctor, journeys and diagnoses, filterable by journey, opening a read-only version | PRD req. 2; open decision 4 |
| P9 | Four fixed vitals inputs (BP, pulse, weight, height) | The clinic's Clinical fields master (label, unit, number or text, required) | VR-024 |
| P10 | Diagnosis chips with inline add | The same, plus free-text diagnosis rows; each diagnosis tagged to a journey | REQ-CON-003, D-09, D-33 |
| P11 | Procedure picker shows the rate | No rate | No money in F-09; prices at confirmation (F-12) and billing (F-11) |
| P12 | Prescription: medicine, dose, frequency, days, stock badge | Medicine, unit, dosage, days, remarks, journey; prescription text; no stock badge | §10.1.6; stock is F-14 and F-15 |
| P13 | Investigation chips, untagged | Chips, each tagged to a journey | REQ-CON-010 |
| P14 | Follow-up from a "Follow-up interval" master list including "Not required" | Date, interval (count and days, weeks or months) or Not required, tagged to a journey; no interval master | VR-030; the interval is converted to a date by one rule (no list to keep) |
| P15 | Microphone button and draft area on each notes field | Typed `NoteField` with versions and the reviewed mark | BR-VOI-022, PRD req. 11 |
| P16 | "Submit consultation" notifies reception and pharmacy and marks the appointment Completed | Save draft and Submit; no notification; the appointment status is unchanged | F-12 and F-15 build the lists (PRD decision log); Open architecture decision 9 |
| P17 | No reopen, versions or print | Reopen with a reason, version history, Print case sheet | PRD req. 10, 12 |
| P18 | No Treatment advised or Allergies field | Both added | §10.1.6, §9.14.3; Open architecture decisions 8, 11 |
| P19 | "Full profile" link | Not built | F-18 |
| P20 | The journey view has no consultations | Consultations section and timeline items | AC-CON-03 |

All names, numbers, diagnoses, medicines and notes on screens, in tests and in screenshots are
invented (inv#8).

**Deferred and known items (Product Owner decisions of 2026-12-20).**
- **An optional follow-up per linked journey** (at most one per consultation and journey) is a to-do
  after phase 2 (Product Owner, 2026-12-20; decision 5). F-09 keeps one follow-up per consultation; the
  move is a forward migration of the unique index plus the save and submit rules.
- **The appointment's Completed status on submit** is not set by F-09 (decision 9); the Known gap
  "Completed is set by F-09" in `Docs/codebase-state.md` is restated at Verify as open for the feature
  that needs it.

## Reuse

| Need | Reused | Notes |
|---|---|---|
| Organisation and branch scoping | `core/scoping.scoped` | Every new table `BranchScoped` (inv#2) |
| Access rules | `core/permissions.require`, `require_any`; `PERMISSIONS`, `DEFAULT_ROLES`, `MODULE_TITLES`; `sync-permissions` | Four new codes (Contracts) |
| Shared columns, legacy trace | `models/base.CoreColumns`, `BranchScoped`, `LegacyTrace` | inv#14; F-22 loads `Tbl_TreatmentHistory` and `Tbl_TreatmentPrescription` into these tables |
| Repeated submissions, outdated copies | `core/idempotency.run_once` (with the callable status code for start), `core/versioning.check_version` | inv#11 |
| Audit and masking | The session hook; `__audit_masked__` | inv#6, inv#21 |
| Patients and visits | `patients.service.lock_patients`, `check_open`, `active_clinic_branch`, `branch_today`, `branch_zone`, `clinic_patients`, `page_size`; `GET /patients/{id}` on the screen | No rule copied |
| The doctor linked to a user, journey visibility, the switch | `journeys.access.own_doctor_id`, `journeys`, `enabled` | One authority each |
| Starting a journey | `journeys.service.start(..., origin="consultation")` | F-10 allowed the origin ahead of F-09 |
| Journey labels and cards | `journeys.reads.labels`, `patient_cards` (through `GET /patients/{id}/journeys`) | Read only |
| Assessment panel | F-07's `GET /patients/{id}/assessments` and `AssessmentSection` | D-06 with no new code |
| Effective appointment status | `appointments.service.Cutoffs` | Later today shows only appointments not past their cut-off |
| Masters | `masters.service.active_options` (pickers), `masters.framework.validate_row` (inline add) | Diagnosis keywords, clinical fields, investigations, procedures, medicines, units |
| Print | `settings.printing.print_header`, `paper_size("case_sheet")`; `PrintSheet`, `SheetHeader`, `SheetSection` | The OP slip pattern |
| Free text | `patients/schemas.PlainText`, `LinesText` | inv#21 |
| Invented data | `devdata/synthetic.Synthetic` | `Synthetic.consultations(...)` |
| Screens | `Card`, `Badge`, `Button`, `Dialog`, `Select`, `TextField`, `DataTable`, `States`, `Detail`, `Note`, `Tabs`, `VersionList`, `Timeline`, `JourneyFormDialog`, `JourneyListCard`, `AssessmentSection`; `idempotency.ts` | New `NoteField` and `ChipGroup` in the gallery first |

Considered and not built:
- Item rows per version (each version a full set of rows, as F-07 does for answers): rejected, because
  F-12 and F-15 must reference one stable item across amends; a copy per version would give each item a
  new id and need a second key.
- A stored diff per version: rejected; the snapshot is the version.
- Copying note texts into the snapshot: rejected; each text keeps one home (`voice_note_text`).
- Separate routes per item (add, edit, remove a diagnosis, a line, …): rejected for the whole-draft save,
  one lock and one version check per save, as F-07's template save.
- Writing a `journey_event` per consultation: rejected; it would widen F-10's kind check and duplicate
  what `consultation_version` already records. The timeline reads the versions as it reads appointment
  events.
- A Follow-up interval master (the prototype): rejected (P14).
- A rich-text editor for notes: not needed; notes are plain multi-line text.

**Build / Reuse / Buy.** Not applicable. F-09 introduces no nontrivial capability that a third party
provides: consultation records, versions and the print page are domain records built from the existing
modules and the shared `PrintSheet`; notes are plain text in a text area (no editor library is needed);
the one external capability in the area, speech-to-text (INT-002, REQ-VOI-005), is deferred to the
voice pilot and F-25, where the provider comparison belongs (REQ-VOI-006, D-10).

## Contracts / schema / data changes

**Migration** `f_09_consultation` (one Alembic revision, `down_revision = "17952f8a08c1"`, inv#4). No
data is written. Table names follow Master PRD §12 4.5 (`consultation`, `consultation_vital`,
`consultation_diagnosis`, `consultation_journey`, `investigation_order`), 4.6 (`voice_note`,
`voice_note_text`), 4.10 (`follow_up`) and 4.11 (`prescription`, `prescription_line`); F-09 adds
`consultation_version` and `consultation_procedure`, which the Master PRD version at Verify records.
Every table has the shared columns, `version`, `branch_id` and the legacy trace with its unique index
(inv#14); times are UTC; every foreign key is `ON DELETE RESTRICT`.

1. `consultation`: `patient_id` FK not null; `visit_id` FK `visit` (nullable only for `origin =
   'migration'`, check); `doctor_id` FK `doctor` (nullable only for `migration`, check: an unmatched
   name stays in the F-05 archive, §9.14.3); `consulted_on` date not null; `status` varchar(20) check in
   (`draft`, `submitted`, `reopened`); `origin` varchar(20) check in (`clinic`, `migration`);
   `submitted_version` integer not null default 0; `billing_comment` varchar(500); `allergies`
   varchar(500); `reopen_reason` varchar(500), `reopened_by` FK `app_user`, `reopened_at` timestamptz
   (all three set together only while `reopened`, check). Unique partial index `uq_consultation_visit`
   (`visit_id`) `WHERE is_active AND visit_id IS NOT NULL`; indexes (`patient_id`, `consulted_on`),
   (`doctor_id`, `consulted_on`). Source: `Tbl_TreatmentHistory` (9.14.3): `id` → legacy_id, `pid`,
   `treatmentdate` → `consulted_on`, `doctor` → `doctor_id`, `addedby`, `addedon`, `branchid`.
2. `consultation_version`: `consultation_id` FK not null; `number` integer not null check `>= 1`;
   `submitted_by` FK `app_user`; `submitted_at` timestamptz not null; `reopen_reason` varchar(500),
   `reopened_by`, `reopened_at` (empty for number 1); `snapshot` JSONB not null. Unique
   (`consultation_id`, `number`). Append-only.
3. `consultation_journey`: `consultation_id` FK not null; `journey_id` FK `treatment_journey` not
   null; `started_here` boolean not null default false. Unique partial (`consultation_id`, `journey_id`)
   `WHERE is_active`; index (`journey_id`).
4. `consultation_vital`: `consultation_id` FK not null; `clinical_field_id` FK `clinical_field` not
   null; `value_number` numeric(12,3); `value_text` varchar(60); check exactly one is set. Unique partial
   (`consultation_id`, `clinical_field_id`) `WHERE is_active`.
5. `consultation_diagnosis`: `consultation_id` FK not null; `diagnosis_keyword_id` FK
   `diagnosis_keyword`; `text` varchar(500); check at least one is set; `journey_id` FK
   `treatment_journey`; `sort_order` integer. Index (`diagnosis_keyword_id`). Source: `findings,
   diagnosis` → `diagnosis_text` rows (9.14.3, F-22 links keywords where the text matches).
6. `consultation_procedure`: `consultation_id` FK not null; `procedure_master_id` FK `procedure_master`
   not null; `journey_id` FK; `instructions` varchar(500); `planned_sessions` integer check 1 to 999;
   `planned_on` date; `planned_time` time; `acted_on_at` timestamptz, `acted_on_kind` varchar(20) (both
   or neither, check); `sort_order`. Index (`procedure_master_id`), (`journey_id`).
7. `prescription`: `consultation_id` FK not null, unique partial `WHERE is_active`; `patient_id` FK not
   null; `text` varchar(2000). Source: `Tbl_TreatmentHistory.prescription` (9.14.3, legacy prescriptions
   were free text); the pharmacy status column is F-15's.
8. `prescription_line`: `prescription_id` FK not null; `medicine_id` FK `medicine` not null;
   `journey_id` FK; `unit_id` FK `unit`; `dosage` varchar(100); `days` integer check 1 to 999;
   `remarks` varchar(500); `acted_on_at`, `acted_on_kind` (both or neither); `sort_order`. Index
   (`medicine_id`), (`journey_id`). Source: `Tbl_TreatmentPrescription` (9.14.4, F-22); quantity, batch
   and status are F-15's.
9. `investigation_order`: `consultation_id` FK not null; `investigation_id` FK `investigation` not null;
   `journey_id` FK; `remarks` varchar(500). Index (`investigation_id`).
10. `follow_up`: `consultation_id` FK not null, unique partial `WHERE is_active`; `patient_id` FK not
    null; `journey_id` FK; `kind` varchar(20) check in (`date`, `interval`, `not_required`); `due_on`
    date; `interval_count` integer check 1 to 999; `interval_unit` varchar(10) check in (`days`,
    `weeks`, `months`); checks: `not_required` has no date, journey or interval; `date` has `due_on`;
    `interval` has all three. Index (`patient_id`, `due_on`). Source: `nextfollowupdate` → `due_on`
    (9.14.3; 1 Jan 1900 = none); the status, visited date and comment are F-16's.
11. `voice_note`: `consultation_id` FK not null; `field` varchar(30) check in (`complaints`, `findings`,
    `treatment_advised`). Unique (`consultation_id`, `field`). (F-13 adds its procedure notes.)
12. `voice_note_text`: `voice_note_id` FK not null; `number` integer not null check `>= 1`; `text` text
    not null; `source` varchar(20) check in (`typed`, `speech`, `migrated`); `saved_by` FK `app_user`;
    `saved_at` timestamptz not null; `reviewed` boolean not null default false; `reviewed_by`,
    `reviewed_at` (set together with `reviewed`, check). Unique (`voice_note_id`, `number`). Source:
    `findings` and `treatment` (9.14.3) as version 1 with `source = migrated` (F-22).

`Docs/DATA_DICTIONARY.md` is regenerated (`backend/scripts/gen_data_dictionary.py`).

**Settings (inv#16).** None new (PRD req. 16). `consultation.speech_service` and
`consultation.keep_recordings` stay Later stage (F-25) and are not read. The case sheet's paper size
is the existing `print.paper.case_sheet`.

**Permissions (inv#3; module `consultations`, title "Doctor consultation"; Open architecture decision
1).**

| Code | Meaning | Default roles |
|---|---|---|
| `consultations.view` | Read consultations of the user's branches (submitted ones; one's own drafts), their versions, a journey's consultations and the case sheet | admin, manager, doctor, procedure_staff |
| `consultations.write` | See one's own queue; start, edit and submit one's own consultations and their notes; add a diagnosis keyword inline | admin, doctor |
| `consultations.amend` | Reopen one's own submitted consultation with a reason | admin, doctor |
| `consultations.amend_all` | Reopen and edit any consultation of the user's branches | admin |

§3.2's Consultation row (Admin V, Manager V, Reception V status, Doctor F, Procedure staff V, Pharmacist
V Rx) is followed except that the administrator holds every code (PRD req. 13) and reception and the
pharmacist see no clinical content (PRD decision log); F-12 and F-15 give them their lists. The Master
PRD version at Verify records it.

**Routes** (prefix `/api/v1`; every error is `{error: {code, message, field, request_id, details?}}`;
each route has an organisation and a branch isolation case; another organisation's or branch's record
answers 404).

| Method and path | Rule | Purpose and errors |
|---|---|---|
| `GET /consultations/options` | `require("consultations.view")` | Active clinical fields, diagnosis keywords, investigations, procedures (with default sessions), units; `journeys_enabled` at the active branch; today on the branch clock; the user's `can` flags |
| `POST /consultations/medicines/search` | `require("consultations.write")` | `{q}` in the body; up to 20 active medicines with sale unit, default dosage and days |
| `GET /consultations/queue` | `require("consultations.write")` | The queue (above); `linked_doctor` |
| `POST /consultations` | `require("consultations.write")` + `Idempotency-Key` | `{visit_id}`; 201 new, 200 existing; 403 `not_your_patient`; 409 `outside_location`, `patient_closed`, `patient_inactive`, `visit_not_today` |
| `GET /consultations/{id}` | `require("consultations.view")` | Editors: the live content, notes' current versions, links, `linkable_journeys` (every Active journey of the patient at the consultation's branch not yet linked, each with id, label and the treating doctor's name only), `can` flags, the version list; other readers: the latest snapshot; a never-submitted draft of another author 404 |
| `PUT /consultations/{id}` | `require("consultations.write")` + `Idempotency-Key` | `{version, vitals, diagnoses, procedures, prescription: {text, lines}, investigations, follow_up, billing_comment, allergies}`; 200 `{id, version}`; 403 `not_your_patient`; 409 `stale_record`, `consultation_locked`, `item_acted_on`, `patient_closed`; 422 `invalid_value`, `required`, `too_many` |
| `POST /consultations/{id}/journeys` | `require("consultations.write")` + `Idempotency-Key` | `{journey_id, version}`; any Active journey of the patient at the consultation's branch, whoever its treating doctor is; 409 `journey_not_active` (On hold, Completed, Discontinued), `stale_record`, `journeys_disabled`; 404 another patient's, branch's or organisation's journey |
| `POST /consultations/{id}/journeys/start` | `require("consultations.write")` + `Idempotency-Key` | F-10's start body without the patient, plus `version`; 201; 403 without `journeys.create`; F-10's refusals |
| `POST /consultations/{id}/journeys/{journey_id}/unlink` | `require("consultations.write")` + `Idempotency-Key` | `{version}`; 409 `journey_has_items`, `stale_record` |
| `POST /consultations/diagnosis-keywords` | `require("consultations.write")` + `Idempotency-Key` | `{name}`; 201 new, 200 existing active; 409 `value_inactive`; 422 `required`, `invalid_value` |
| `POST /consultations/{id}/notes/{field}` | `require("consultations.write")` + `Idempotency-Key` | `{text, based_on, reviewed}`; 201 `{field, number}`; 409 `stale_record`, `consultation_locked`; 422 `required`, `unchanged`, `invalid_value` |
| `POST /consultations/{id}/notes/{field}/review` | `require("consultations.write")` + `Idempotency-Key` | `{number}`; 409 `stale_record`, `consultation_locked` |
| `GET /consultations/{id}/notes/{field}/versions` | `require("consultations.view")` | Every version newest first with who, when, source and the reviewed mark |
| `POST /consultations/{id}/submit` | `require("consultations.write")` + `Idempotency-Key` | `{version}`; 201 `{id, number}`; 409 `stale_record`, `consultation_locked`, `patient_closed`; 422 `journey_required`, `follow_up_required`, `required` |
| `POST /consultations/{id}/reopen` | `require_any("consultations.amend", "consultations.amend_all")` + `Idempotency-Key` | `{version, reason}`; 403 `amend_not_allowed`; 409 `consultation_not_submitted`, `stale_record`; 422 `required` |
| `GET /consultations/{id}/versions/{number}` | `require("consultations.view")` | One snapshot with who, when and the reopen reason |
| `GET /consultations/{id}/print` | `require("consultations.view")` | `?version=n`; the case sheet data; 409 `consultation_not_submitted` |
| `GET /patients/{patient_id}/consultations` | `require("consultations.view")` | Earlier consultations (above), `?journey_id=&page=` |
| `GET /journeys/{journey_id}/consultations` | `require("consultations.view")` | The journey's consultations with only its own items (AC-CON-03) |

There is no `DELETE` route; a test reads the route table.

**For F-12, F-15, F-16 and F-22 (contracts F-09 leaves).** An item is *issued* when its consultation is
`submitted`; F-12 and F-15 read the live rows of submitted consultations and set `acted_on_at` and
`acted_on_kind` on the rows they act on; from then on an amend may edit only the item's free-text
fields (instructions, dosage, remarks) and may not remove it or change its identity fields; F-12 and
F-15 read the current text from the live row. F-16 reads `follow_up` and adds its
status columns. F-22 loads consultations with `origin = migration` (visit matched by date where it
exists, else none), their links to journeys built by REQ-MIG-113, notes as version 1 `migrated`,
diagnosis text rows, the prescription text and lines, and the follow-up date; one `consultation_version`
number 1 snapshot per migrated case sheet. The legacy `investigations` and `pcomments` columns stay in
the F-05 archive until F-22 gives them a home.

**Changes to F-04 code:** `masters/service.add_inline(db, actor, key, data)` (new; no existing function
changes).

**Changes to F-10 code:** `journeys/rules.py` (`CONSULTATION_SOURCE`, a `consultation_id` field on
`TimelineItem`, the `can_consultations` keyword of `filter_timeline` defaulting to true),
`journeys/reads.timeline` (the consultation source); `frontend/src/features/journeys/JourneyPage.tsx`
(Consultations section, timeline item link), `journeysApi.ts` (types).

## Security implications

- **Isolation.** Every new table is scoped to the organisation and the actor's branches (inv#2); the
  patient through `clinic_patients`, the visit through `scoped(Visit)` and must be the patient's.
  Another organisation's or branch's consultation, version, note or journey answers 404.
- **Linking widens F-10's own-journey rule, for linking only (Product Owner, Open architecture decision
  6).** The consultation's journey picker, link and save checks read journeys through
  `scoped(TreatmentJourney)` at the consultation's branch for the consultation's patient and status
  Active, not through `journeys.access.journeys`, so a doctor may link another doctor's Active journey of
  the same patient. What the doctor sees of such a journey in the picker and on the consultation is its
  id, its label (category and treatment) and the treating doctor's name, nothing else. Everything else
  about the journey still follows F-10: its view, notes, sessions, progress and timeline
  (`journeys.access.journeys`; another doctor's journey stays 404 there for a doctor without
  `journeys.view_all`), the journey's consultations (`GET /journeys/{id}/consultations` checks F-10's
  visibility first) and every journey write (status moves, edits, sessions). Linking writes only a
  `consultation_journey` row; the journey row is locked `FOR SHARE` and never changed. A journey of
  another patient, another branch or another organisation is refused (404), and an On hold, Completed or
  Discontinued one answers 409 `journey_not_active`.
- **Server-side permissions** on every route (inv#3), plus the own rule in the service: writing needs
  the code and authorship (or `amend_all` on a reopened consultation); reopening needs `amend` and
  authorship, or `amend_all`; starting a journey also needs `journeys.create`. Screens hide actions
  without them; the server refuses anyway.
- **Clinical text.** Reception and pharmacy hold no consultation code: every read answers 403. Free text
  is masked in the audit row (inv#6, inv#21), never logged, never in a URL, never in an error body, and
  never in a write answer (the idempotency store keeps only ids and numbers). The queue carries no
  clinical text. The search text for medicines travels in the body.
- **Integrity.** The lock order is patient row → consultation row → journey rows (`FOR SHARE`) →
  `voice_note` row; a journey started from the consultation takes the patient row first (F-10's
  `start`) and the consultation row after. No path takes a consultation lock and then waits for a
  patient lock, and no path takes a journey lock and then waits for a consultation lock, so no cycle
  exists with F-06 (patient), F-07 (patient → assessment → template version), F-08 (appointment →
  patient → journey → doctor-day) or F-10 (patient; journey). `uq_consultation_visit` is the backstop of
  one consultation per visit; `version` refuses outdated copies; idempotency keys replay repeated
  submissions (inv#11). Versions and note texts are append-only; nothing is deleted (inv#5); a closed
  duplicate keeps its consultations and is not consulted (inv#22).
- **Inline keywords.** The narrow inline add runs the master's own validation, cannot deactivate,
  rename or reactivate anything, and is audited; a doctor gains no other master right.
- **No real data** in seeds, tests or screenshots (inv#8).

## Rollback

- **Before real use** (no consultation recorded by the clinic, no migration of real case sheets): revert
  the merge commit, then `alembic downgrade 17952f8a08c1`. The downgrade drops the twelve tables (all
  development and test rows). Diagnosis keywords added inline stay in `diagnosis_keyword` as ordinary
  master values. Permission rows added by `sync-permissions` stay without routes (existing behaviour for
  unknown codes). The F-04 and F-10 changes revert with the commit (the timeline loses its consultation
  source; no stored data depends on it).
- **After the clinic has recorded consultations:** no downgrade, because consultations are clinical
  records (inv#5). Fix forward with a new migration (inv#4). There is no Settings switch (PRD req. 16);
  a wrong case sheet is corrected by reopening it with a reason, which keeps every version.

## Testing

Risk-proportionate. The high-risk parts get direct, adversarial tests: the own rule and read-all rule,
one consultation per visit under two simultaneous starts, the journey tagging rule, the acted-on rule,
submit and reopen under concurrency, versions never changed, notes never replaced by an unconfirmed
draft, masking, and isolation of every route. Pure rules get unit tests without a database (inv#9).
Screens get component tests and one desktop browser journey.

| Task | Focused tests (run while building) |
|---|---|
| T1 | `tests/test_consultation_rules.py` (no database): `queue_status`, `queue_order`, `check_tags` (untagged item with journeys on; tag outside the links; unlink with items; journeys off), `follow_up_due` (days, weeks, months with 31 Jan → 28 or 29 Feb), `plan_items`, `amend_check`, `submit_problems`, caps. `tests/test_consultations.py` (start part): start for today's visit of one's own doctor; another doctor's visit 403; a visit not today, of another branch, of a closed or inactive patient refused; outside location; a repeated start with one key and two simultaneous starts (two sessions) give one consultation (200 for the second); allergies copied from the latest submitted consultation; link, unlink (refused with items), start a journey from the consultation (origin `consultation`, linked; refused without `journeys.create`; `journeys_disabled` passes through); a doctor links another doctor's Active journey of the patient (decision 6) and sees only its label and treating doctor in `linkable_journeys`, while F-10's journey view of it still answers 404 for that doctor; an On hold, Completed or Discontinued journey refused 409 `journey_not_active`; another patient's, another branch's and another organisation's journey refused 404; `rules.linkable` unit cases; inline keyword add (new 201, existing 200, inactive 409, then offered to a second doctor: AC-CON-04). `tests/test_permissions_declared.py`, the role-defaults test with the four codes; migration up and down; data dictionary test; audit labels |
| T2 | `tests/test_consultation_content.py`: the whole-draft save of every part (vitals number and text, keyword and free-text diagnoses, procedures with sessions and dates, prescription lines with defaults and text, investigations, follow-up date, interval converted on the branch's date, not required, billing comment, allergies); every item tagged to a linked journey; inactive master values refused for new items and kept on existing ones; an item left out is deactivated, not deleted; an acted-on procedure or line (marked by the test): removal refused 409 `item_acted_on`; a change of an identity field (procedure, medicine, journey tag, planned sessions, planned date or time, unit, days) refused 409 `item_acted_on` naming the field; an edit of its instructions, dosage or remarks allowed; new items can be added; a stale `version` 409; a submitted consultation refuses a save (`consultation_locked`); another doctor refused; options and the medicine search; the audit row masks every free-text column; a value never appears in an error body or the log (`caplog`) |
| T3 | `tests/test_consultation_notes.py`: save version 1, 2, …; `based_on` stale 409; unchanged text 422; AC-VOI-01 (a save never happens without the explicit request: the saved value stays after a read with no save; a stale draft is refused); the reviewed mark on the current version only; two saves of one field (two sessions) give one version and one `stale_record`; two fields saved side by side both succeed; refused when submitted or not the author; the versions read; text masked in the audit row; no audio setting read (AC-VOI-02 by the registry check) |
| T4 | `tests/test_consultation_lifecycle.py`: AC-CON-02 (submit without a journey 422); follow-up decision and required vitals at submit; submit locks (save and notes refused after); the snapshot holds every item, label and note number; reopen without a reason 422; the consultation's author holding `consultations.amend` reopens their own submitted consultation with a reason and resubmits it as version 2 (the positive author path, planning review S1); reopen by a user without the amend right 403, by another doctor with `consultations.amend` 403, by the administrator with `amend_all` allowed; reopen, edit, submit makes version 2 and version 1 stays readable with who, when and why; two simultaneous submits and two simultaneous reopens each give one result and one `stale_record`; a note save racing a submit (two sessions) either lands before the snapshot or is refused; across a reopen, an acted-on item's instructions or remarks edited and submitted are recorded in version n+1 while version n keeps the old text, and its removal or identity change is still refused; journeys switched off: submit without journeys, items untagged |
| T5 | `tests/test_consultation_reads.py`: the queue (only the doctor's own visits of today at the active branch, arrival order, waiting minutes, statuses waiting, in consultation, done; Later today only Scheduled not past the cut-off; no linked doctor gives an empty queue); the consultation for an editor (live) and a reader (last snapshot; a reopened one shows its last submitted state; another author's never-submitted draft 404); a doctor reads another doctor's consultation; reception and pharmacist 403 on every read; earlier consultations (all at the branches, newest first, journey filter); AC-CON-03 (a consultation covering two journeys appears under both with only its own diagnoses, procedures and lines); the journey timeline shows consultation items and hides them without `consultations.view` (`tests/test_journey_reads.py` extended, existing cases unchanged); the print data has the §10.1.6 blocks, the header and the paper size, and refuses a draft. `tests/test_isolation_consultations.py`: every route from the route table has an organisation and a branch case; 404. `tests/test_synthetic.py` with invented consultations |
| T6 | Vitest `features/consultations/*.test.tsx`: My patients (sections, counts, Start, Continue, Open, Later today not openable, loading, empty, error, no linked doctor); the consultation (journeys chips, Start journey, each section, Journey select with two journeys, inline keyword add, follow-up kinds, refusal on its item, Save draft, Submit, read-only after submit, Reopen with reason, version history); the case sheet page (blocks, Print); the journey view's Consultations section. `NoteField` and `ChipGroup` in `components.test.tsx`, the gallery and `look.test.ts`. Playwright `e2e/consultations.spec.ts` at desktop width: reception arrives an invented patient; the doctor opens My patients, starts the consultation, starts a journey, links a second, records items under each, adds a keyword inline, submits, prints the case sheet, reopens with a reason and submits version 2; screenshots with `E2E_SCREENSHOTS` beside the prototype's queue and consultation screens |

**Deliberate changes to existing tests (the only ones):** the role-defaults matrix (`SPEC_DEFAULTS`)
gains the four codes; `tests/test_journey_reads.py` gains the consultation source cases (its existing
cases are unchanged because `filter_timeline`'s new keyword defaults to true and no consultation exists
in them).

Following the Product Owner's A6 decision, the full backend suite runs once per Feature, after the last
integration, not per task. Vitest and the desktop browser tests run at Feature Verify and in CI.

## Material scope

- `backend/app/modules/consultations/` (new: `__init__.py`, `models.py`, `rules.py`, `access.py`,
  `service.py`, `notes.py`, `lifecycle.py`, `reads.py`, `routes.py`, `schemas.py`)
- `backend/alembic/versions/<date>_<rev>_f_09_consultation.py` (new)
- `backend/app/main.py` (routers), `backend/app/models/registry.py` (models)
- `backend/app/core/permissions.py` (four codes, defaults, module title)
- `backend/app/modules/masters/service.py` (`add_inline`)
- `backend/app/modules/journeys/rules.py`, `journeys/reads.py` (the timeline's consultation source)
- `backend/app/modules/audit/activity.py` (table labels)
- `backend/app/devdata/synthetic.py` (invented consultations, keywords and clinical fields)
- `backend/tests/` (the files above and the two deliberate changes)
- `Docs/DATA_DICTIONARY.md` (regenerated)
- `frontend/src/features/consultations/` (new), `frontend/src/features/journeys/JourneyPage.tsx`,
  `journeysApi.ts`, `frontend/src/app/App.tsx` (routes), `frontend/src/components/layout/menu.ts` (one
  entry), `frontend/src/components/ui/NoteField.tsx`, `ChipGroup.tsx`,
  `frontend/src/features/dev/GalleryPage.tsx`, `frontend/src/components/components.test.tsx`,
  `frontend/src/styles/theme.css` (chips, note field, the case sheet's page counter), `look.test.ts` if
  it lists parts
- `frontend/e2e/consultations.spec.ts` (new)
- At Verify: `Docs/codebase-state.md` (Known gaps: the appointment's Completed status; the follow-up
  per journey to-do after phase 2), `Docs/Architecture.summary.md` (Modules, a Doctor consultation
  data paragraph with the lock order, Runtime owners), `Docs/glossary.md` (Consultation, Case sheet,
  Doctor queue, Consultation version, Reopen, Acted on, Notes field, Reviewed mark, Follow-up),
  `Docs/invariants.md` (a new rule: a submitted consultation version and a note version are never
  changed, and an acted-on item is never removed and its identity fields never change), `Docs/MASTER-PRD.md` (new version: F-09
  task statuses; the handoff decisions: procedures and prescriptions recorded in F-09, lists in F-12
  and F-15; the visibility rule; reopen with versions; typed notes until the pilot; the case sheet as a
  print page until F-11; the four permissions; the tables `consultation_version`,
  `consultation_procedure`; the Product Owner's answers to the decisions below),
  `Docs/features/78/ledger.md`

## Estimate

### Effort

Calibrated on the measured actuals of **F-07 (#70)**, the newest High-Risk feature, and F-10 (#62),
from their ledgers: F-07 agent compute per task about 47, 45, 38, 33 and 36 minutes and elapsed lane
start to integration 50, 53, 43, 36 and 38 minutes against approved P50s of 0.8 to 1.4 h; review
triggers in two of five tasks, each corrected in about 3 minutes; the full backend suite 55.8 min;
Verify agents about 30 min. F-09 has twelve tables (F-07 eleven), more write rules (own rule, tagging,
acted-on, reopen) and a larger consultation screen, but no migration loader. Six tasks instead of five;
the Master PRD's seven tasks map as shown, and F-09-T07 (tests) is carried by each task.

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 6.5 h | 11.5 h |
| Agent compute | 5 h | 9.5 h |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| T1 (F-09-T01, T02 part) Schema and migration (twelve tables), the four permissions, audit labels and masks, `rules.py`, `access.py`, start (one per visit, today, own doctor), journey link (any Active journey of the patient at the branch, decision 6), unlink and start from the consultation, the diagnosis keyword inline add (`masters.service.add_inline`), the test factory, both routers registered | 0.9 / 1.75 | 1.1 / 2.1 |
| T2 (F-09-T02) The whole-draft save: vitals, diagnoses, procedures, prescription and lines, investigations, follow-up, billing comment, allergies; tagging, active masters, caps, the acted-on rule (text edits allowed, no removal or identity change, decision 14); options and the medicine search | 0.8 / 1.5 | 1 / 1.9 |
| T3 (F-09-T04) Typed notes with versions and the reviewed mark (`notes.py`, its routes); AC-VOI-01, AC-VOI-02 | 0.5 / 1 | 0.7 / 1.3 |
| T4 (F-09-T03) Submit, lock, snapshot, versions, reopen with a reason, the amend rights; AC-CON-02; the concurrency cases | 0.8 / 1.5 | 1 / 1.9 |
| T5 (F-09-T02 reads, T05 data) The queue with Later today, the consultation for editors and readers, one version, earlier consultations, a journey's consultations and the timeline source (AC-CON-03), the case sheet print data, route-table isolation, invented consultations | 0.8 / 1.5 | 1 / 1.9 |
| T6 (F-09-T05 page, T06) My patients, Consultation with reopen and versions, the case sheet print page, the journey view's Consultations section; `NoteField`, `ChipGroup` in the gallery; Vitest, desktop browser test and screenshots | 1.1 / 2 | 1.4 / 2.6 |

The critical path runs T1 → (T2 ∥ T3) → T4 → T5 → T6 (5.5 / 10.4 h elapsed) plus the full backend suite
once (about 1 h). On one lane it is about 0.7 h longer. Feature Verify and Release add about 1.5 / 2.5 h
elapsed.

### Proof and validation cardinality

- **Configuration:** one: Python 3.12 with PostgreSQL 15 (CI service and the local machine), Node 22.
- **Focused local tests per task:** as in *Testing*. T1 also runs the permissions, role, masters and
  journeys tests; T5 runs the journeys reads and timeline tests, because it changes F-10's timeline.
- **Concurrency tests:** two real sessions on `renew_test` (threads), not mocks: two starts of one visit,
  two saves of one note, two submits, two reopens, a note save against a submit.
- **Largest expensive node:** the full local backend suite, about 56 min (F-07: 55.8 min), once per
  Feature (A6). The CI `Backend` job takes about 5 min.
- **Intermediate remote proof:** no `dia-ci-full` run is needed.
- **Feature-close integration:** the full backend suite once, with the F-04 and F-10 suites green apart
  from the two listed changes; Vitest; Playwright at desktop width with screenshots beside the
  prototype's queue and consultation screens and the case sheet, shown to the Product Owner before merge
  (tablet in the later pass; mobile web paused).
- **Mandatory selected CI at PR readiness:** `CI` / `Backend` and `CI` / `Frontend` green at the exact
  head.

### Confidence and unknowns

MEDIUM. Unknowns:
- the Product Owner's decisions of 2026-12-20 are folded in; the two changes from the recommendation
  (6: link any Active journey of the patient; 14: text edits of acted-on items) cost under half an hour
  each inside T1 and T2 (a scoped picker query and its tests; an identity-field list in `amend_check`),
  so the bands above are unchanged;
- page x of y on the browser print depends on `@page` margin boxes, which Chromium browsers support;
  other browsers may print without it until F-11's PDF engine (screenshots and tests use Chromium);
- the size of the medicines master (searched, so the options read stays small);
- F-22's matching of legacy case sheets to visits and journeys; the tables allow a consultation without
  a visit only for `migration`.

### Cheaper safe alternative

One task set without versions or the queue's Later today: a consultation saved once and locked, no
reopen (an administrator would correct a case sheet only through a new consultation), notes as plain
columns without versions, no journey timeline items (only the journey's Consultations section), and the
case sheet print. P50 3 h / P90 6 h compute. It is not chosen: it leaves PRD requirements 10 (reopen with
versions) and 11 (notes with versions and the reviewed mark) unmet and part of 1. Buying is not
applicable (Build / Reuse / Buy).

### Actuals and forecast

Not applicable yet: no task is past Ready.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-78-1` | Before go-live the clinic enters its Clinical fields (vitals: label, unit, number or text, required) in Admin › Masters; development data is invented | Product Owner, clinic administrator | open | deployment |
| `EXT-78-2` | Before go-live the clinic reviews the Diagnosis keywords and Investigations loaded by the F-05 migration (or enters them), and links each doctor's user account to their doctor record (Admin › Masters › Doctors), without which a doctor's queue is empty | Product Owner, clinic administrator | open | deployment |
| `EXT-78-3` | The speech-to-text pilot report records each provider's data region and health-data terms, and the clinic decides where patient audio may be processed (REQ-VOI-006, D-10), before F-25 switches dictation on | Product Owner | open | none |

## Execution recommendation

Recommended: two lanes for one stretch, T1 → (T2 ∥ T3) → T4 → T5 → T6. The sequential order
T1 → T2 → T3 → T4 → T5 → T6 is the fallback if the Product Owner prefers one lane.
- T2 and T3 need T1's tables, `access.py` helpers, the test factory and the registered routers.
- T2 and T3 meet the A8 safe class: no ordering dependency between them; disjoint files (T2:
  `consultations/service.py` save, its schemas and `routes.py`; T3: `consultations/notes.py` with its own
  router and schemas); neither adds a schema change or migration (T1 holds the only one); neither changes
  a shared interface, authz or data-access path (both call T1's `access.may_edit` and
  `locked_for_write` unchanged), shared configuration, dependency or test fixture (both use T1's factory
  unchanged); neither is design-determining. Running them in parallel saves about 0.7 h elapsed; the
  trade-off is Feature-close integration at Verify (A8, A11), which the full backend suite once per
  Feature already provides, and a re-anchor delta review for whichever integrates second.
- T4 needs T2's items and T3's notes (the snapshot holds both).
- T5 needs T4's snapshots (readers, print and journey history read them).
- T6 needs the whole API.

```dia-concurrency
{"v": 1, "maxParallelTasks": 2}
```

T1 to T5 get the Opus reviewer: T1 for the schema, permissions, the own rule and the start's
concurrency; T2 for clinical records, tagging and the acted-on rule; T3 for clinical text with versions;
T4 for the lock, versions, reopen rights and concurrency; T5 because it owns the read paths of clinical
records, the visibility rule (reception and pharmacy refused), F-10's timeline change and the isolation
of every route. T6 fits the Sonnet lane under the approved mixed-model rule. Implementation can start once
the planning package is approved: `EXT-78-1` and `EXT-78-2` block only deployment, `EXT-78-3` nothing.

## Open architecture decisions

Items marked **PO** answer the PRD's open product decisions or go beyond the PRD; the Product Owner
decided all of them on 2026-12-20 (two changed from the recommendation: 6 and 14), and the sections above
are written to those decisions. The rows without **PO** are design choices reviewed with the plan.

| Question | Recommendation | Decision |
|---|---|---|
| 1. Permission codes and role defaults, including the junior doctor (PRD open decision 1, req. 13) — **PO** | Four codes: `consultations.view` (admin, manager, doctor, procedure staff), `consultations.write` (admin, doctor; queue, start, edit, submit one's own, inline keyword), `consultations.amend` (admin, doctor; reopen one's own), `consultations.amend_all` (admin; reopen and edit anyone's). The junior doctor (the seeded role "Junior doctor / procedure staff") reads only: writing is tied to the visit's doctor, and F-09 has no "draft for another doctor" step. Alternative: a fifth code `consultations.draft` letting the junior doctor edit the draft of a visit at their branch without submitting it, at the cost of a second edit rule beside the own rule. |  **Decided by the Product Owner (2026-12-20):** as recommended: the four codes and defaults; the junior doctor role reads only. |
| 2. Do today's booked patients who have not arrived show in the queue (PRD open decision 2, req. 1) — **PO** | **Yes, as "Later today", read-only.** Today's Scheduled appointments of the doctor not past their cut-off (F-08's `Cutoffs`), not openable until arrival. It matches the prototype and REQ-CON-001 ("assigned and arrived"). Alternative: arrived visits only. |  **Decided by the Product Owner (2026-12-20):** as recommended: booked patients who have not arrived show as "Later today", read-only. |
| 3. Start only after arrival, or also from a booked appointment (PRD open decision 3, req. 3) — **PO** | **Only after arrival**: a consultation starts from an open visit of today (an arrival or a walk-in visit). A visit carries the OP number, the charges due and the branch; starting from a booking would need a visit made by the doctor, which is reception's step (F-06, F-08). Alternative: starting from a booked appointment opens the visit (arrival) at the same time. |  **Decided by the Product Owner (2026-12-20):** as recommended: a consultation starts only after arrival, from an open visit of today. |
| 4. Which earlier consultations the profile shows (PRD open decision 4, req. 2) — **PO** | **All of the patient's consultations at the user's branches, submitted at least once, newest first, with a journey filter.** A doctor needs the whole history (for example an allergy noted under another concern); the filter narrows it. Alternative: only the consultations of the journeys picked for today. |  **Decided by the Product Owner (2026-12-20):** as recommended: all consultations of the patient at the user's branches, newest first, with a journey filter. |
| 5. Follow-up: one per consultation or one per journey (PRD open decision 5, req. 9) — **PO** | **One per consultation**, required at submit as a date, an interval or "not required"; a date or interval is tagged to one journey. It is what the current application records (one next follow-up date per case sheet, §9.14.3) and what F-16 lists; the schema allows a later move to one per journey by a forward migration (the unique index is the only constraint). Alternative: an optional follow-up per linked journey (at most one per consultation and journey), so acne and hair loss can each have their own date. |  **Decided by the Product Owner (2026-12-20):** as recommended: one follow-up per consultation, required at submit. An optional follow-up per linked journey is a to-do after phase 2 (Deferred and known items). |
| 6. Which journeys a consultation can link — **PO** | **The patient's Active journeys at the branch that the user may see under F-10's rule** (a doctor sees journeys whose doctor is linked to them, unless they hold `journeys.view_all`); otherwise the doctor starts a new journey. One visibility rule, no second authority. Alternative: any Active journey of the patient at the branch, which gives a covering doctor another doctor's journey (co-treating is F-19). |  **Decided by the Product Owner (2026-12-20):** **changed from the recommendation**: any Active journey of the patient at the consultation's branch can be linked by the writing doctor, whoever the treating doctor is. The picker shows the journey's label and treating doctor only; the journey's view, notes, sessions, timeline, its consultations list and every journey write still follow F-10's own-journey rule (Architecture, Journeys; Security implications). |
| 7. Journeys switched off at a branch (`journeys.enabled`) — **PO** | **No journey is required and items carry no journey**, as F-10 decided for appointments when the switch is off; the journey section is hidden; existing links stay readable. Alternative: consultations at such a branch cannot be submitted (AC-CON-02 taken literally), which blocks the doctor. |  **Decided by the Product Owner (2026-12-20):** as recommended: with the switch off no journey is needed and items carry none. |
| 8. Allergies on the case sheet (§10.1.6 "allergies where known") — **PO** | A free-text Allergies field on the consultation, copied at start from the patient's latest submitted consultation at the user's branches, editable, printed when filled. The assessment's questions have no fixed meaning the print could rely on. Alternative: leave allergies off the print until the full patient profile (F-18) gives the patient an allergies field. |  **Decided by the Product Owner (2026-12-20):** as recommended: a free-text Allergies field on the consultation, pre-filled from the patient's latest consultation, printed when filled. |
| 9. The appointment's Completed status on submit (codebase state: "Completed is set by F-09"; prototype) — **PO** | **Not in F-09.** It is not a PRD requirement; the queue's status comes from the consultation; doing it needs a new appointment event kind (a change to F-08's check) and the appointment row locked first in the submit, before the patient row, to keep F-08's lock order. Record it as a Known gap for the feature that needs it (F-16 or reports). Alternative: on the first submit, mark the visit's appointment Completed with a status event, in the same transaction. |  **Decided by the Product Owner (2026-12-20):** as recommended: not in F-09; recorded as a Known gap. |
| 10. The data model | Twelve tables as in Contracts: live item rows with stable ids (F-12 and F-15 reference them; removal is deactivation), a JSONB snapshot per submit as the version (append-only, labels as at submit, note texts referenced by number), notes as `voice_note` with append-only `voice_note_text` versions, nullable `journey_id` on items (the switch and F-22), `acted_on` columns on procedures and prescription lines only. | |
| 11. The notes fields — **PO** (minor) | Three fields with versions: Complaints, Clinical observations (Findings) and Treatment advised. The billing comment, allergies, prescription text and diagnosis text are plain fields (their history is the consultation's versions). Treatment advised is added because the case sheet prints "treatment / procedures" and 11,707 legacy case sheets carry a free-text treatment (§9.14.3). Alternative: only Complaints and Clinical observations. |  **Decided by the Product Owner (2026-12-20):** as recommended: three fields, Complaints, Clinical observations and Treatment advised. |
| 12. How a journey's history shows consultations (AC-CON-03) | A Consultations section on the journey view from `GET /journeys/{id}/consultations` (each consultation with only its own items, from its latest snapshot) and timeline items read from `consultation_version` as a third source, ids and labels only; no `journey_event` kind is added. | |
| 13. Diagnosis keyword inline add: route and right | A narrow route under consultations with `consultations.write`, calling the new `masters.service.add_inline` (the master's own validation, no manage check); an existing active name is returned, an inactive one refused (inv#19). Alternative: give doctors `masters.manage`, far wider than needed. | |
| 14. Items acted on downstream — **PO** (minor) | An acted-on procedure or prescription line is **frozen**: neither changed nor removed by an amend; new items may be added ("only added to", PRD req. 10). F-12 and F-15 set `acted_on_at` and `acted_on_kind`; while a consultation is reopened, F-12 and F-15 list only items of submitted consultations, so unconfirmed changes appear once the doctor submits again. Alternative: allow changing an acted-on item's text fields (instructions, remarks) but not removing it. |  **Decided by the Product Owner (2026-12-20):** **changed from the recommendation**: an amend may still edit the free-text fields of an acted-on item (a procedure's instructions, a prescription line's dosage and remarks), recorded in the next version, but may not remove it or change its identity fields (procedure or medicine, journey tag, planned sessions, planned date and time, unit, days). |
| 15. Editing model | One whole-draft save with `version` (the F-07 pattern), notes saved separately with their own versions, submit and reopen as actions. | |
| 16. Screens and differences from the prototype — **PO** | As listed under *Screens*, with differences P1 to P20 for approval. |  **Decided by the Product Owner (2026-12-20):** as recommended: differences P1 to P20 accepted; final sign-off with the desktop screenshots beside the prototype at Verify. |

## Design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Master PRD CAP-05 (REQ-CON-001 to 010, BR-CON-016 to 018, VR-023 to 031, AC-CON-01 to 04, D-09, D-33), CAP-06 (REQ-VOI-001 to 004, REQ-VOI-006, BR-VOI-019 to 022, AC-VOI-01, AC-VOI-02, D-10), REQ-PRT-001 and §10.1.6, D-06; §3.2 Consultation; the definition decisions in PRD #78. Hard boundaries: inv#2, inv#3, inv#4, inv#5, inv#6, inv#11, inv#14, inv#19, inv#21, inv#22. Implementation preferences, not blockers: the technical caps, the JSONB snapshot form, the two new shared parts (inv#13 requires shared parts), the Later today list (decision 2), the Allergies and Treatment advised fields (decisions 8, 11), the timeline items (decision 12). |
| **2. Current runtime owner(s)** | Consultations, case sheets, the doctor queue, notes: none (no table, route or screen on `develop`). Today's arrivals per doctor: live in F-08's Arrived today (`appointments.service.arrived_today`), reception's list, not a doctor queue (kept). The doctor's assessment view: live in F-07's Reception patient panel ("until F-09"; reused on the consultation screen, kept on the panel). Starting a journey with origin `consultation`: built-but-unwired (`journeys.service.start` accepts it; no caller). The appointment status `completed`: built-but-unwired (constraint only; decision 9). Print header and `print.paper.case_sheet`: built-but-unwired until this feature. Settings `consultation.speech_service` and `keep_recordings`: declared, Later stage, unread (kept). Legacy `Tbl_TreatmentHistory` and `Tbl_TreatmentPrescription`: archived whole by F-05, homes built here, loaded by F-22. The current application: reference only, not read (inv#8). |
| **3. Relevant historical evidence** | F-07's one-save pattern and versions (inv#26) and its review finding F1 (a stale copy overwrote a newer version), which the `version` check on every write prevents here; F-10's own-journey rule and switch; F-08's lock order and the callable status code of `run_once` for "return the existing record"; F-06's OP slip as the browser print pattern (Product Owner: PDF in F-11). |
| **4. Prior failure / superseded approach** | (a) The current application keeps one free-text case sheet per visit with one treatment field and no link to treatment courses, so a patient's acne and hair-loss histories mix (D-33). (b) The prototype's single journey select with a status change on submit mixes a consultation with journey management. (c) The current application's prescriptions were free text (§9.14.3), so the pharmacy could not act on lines. (d) The prototype's submit sends everything at once with no draft, no correction path and no record of what changed. |
| **5. Why this design does not repeat it** | Every item carries its journey and a journey's history shows only its own items. Journey status stays on the journey (F-10). Prescriptions are structured lines from the medicine master, with the free text kept beside them. Drafts, a locked submit, reopen with a reason and append-only versions keep every state readable with who, when and why. |
| **6. Responsibility-boundary test** | There is no probabilistic component in F-09 (speech-to-text is deferred). Each user meaning has one authority: who the user's doctor is (`journeys.access.own_doctor_id`); which journeys a user sees (`journeys.access.journeys`); which journeys a consultation may link (`rules.linkable`: the patient's Active journeys at the branch, a deliberate, linking-only widening decided by the Product Owner, not a second visibility rule: it never grants a view of the journey); whether journeys apply at a branch (`journeys.access.enabled`); queue status (`rules.queue_status`); tagging (`rules.check_tags`); a follow-up's date (`rules.follow_up_due`); what an amend may change (`rules.amend_check`); what a submit needs (`rules.submit_problems`); who may edit or reopen (`access.may_edit`, `may_reopen`); what a version holds (`lifecycle.snapshot_of`); a note's current value (the highest version); an appointment's effective status (`appointments.service.Cutoffs`); access (`require` per route); scoping (`scoped`); change history (audit hook). The screens show and ask; they never recompute. |

**Responsibility classification**

| Responsibility | Class |
|---|---|
| Queue order and status, follow-up date, snapshot building, version history, journey history, case sheet data | RECONSTRUCTION / MECHANICS |
| Diagnosing, choosing journeys, procedures, medicines, investigations and the follow-up, writing notes, deciding to submit or reopen | REASONING (the doctor's judgement) |
| Scoping, permissions, the own rule, one consultation per visit, tagging, active masters only, locked after submit, the acted-on rule (no removal, no identity change), idempotency, stale copies, append-only versions, no deletion, free-text masking | HARD ENFORCEMENT |

**Displaced owners**

| Owner | Disposition |
|---|---|
| F-08 Arrived today as the only per-doctor list of today's patients | KEEP: reception's list; the doctor's queue is new and reads visits |
| F-07 Assessment section in the Reception panel as the doctor's view | KEEP: the same component is reused on the consultation screen |
| `journeys.service.start` origin `consultation` (unwired) | REUSE: called by the consultation |
| `journeys.reads.timeline` with two sources | REUSE / MODIFY: a third source, consultations |
| `masters.service.create` as the only way to add a keyword | KEEP; `add_inline` added beside it for the consultation route |
| Appointment status `completed` (unwired) | KEEP unwired (Product Owner, decision 9); recorded as a Known gap at Verify |
| F-05 archive of `Tbl_TreatmentHistory` and `Tbl_TreatmentPrescription` | KEEP: rows stay archived; F-22 loads them into the new tables |

**Historical mechanisms**

| Mechanism | Principle it protected | Protected now by | Disposition |
|---|---|---|---|
| The current application's one case sheet per visit | A visit has one clinical record | `uq_consultation_visit`, PRD req. 3 | REUSE |
| Free-text prescriptions | The doctor can write anything a line cannot hold | The prescription text beside the structured lines (REQ-CON-006, §10.1.6) | SIMPLIFY |
| The prototype's notifications on submit | Reception and pharmacy learn of the plan without a call (REQ-CON-008) | F-12's and F-15's lists read the submitted records (AC-CON-01 completes there) | DEFER: the evidence that promotes it is F-12's and F-15's design |
| The prototype's microphone on every notes field | Doctors dictate instead of typing (CAP-06) | `NoteField` holds its place; versions and the reviewed mark exist | DEFER: the voice pilot's report (REQ-VOI-006) and F-25 |
| The OP slip's browser print | A print without the PDF engine | `PrintSheet` for the case sheet | REUSE until F-11 |

---

*Frozen revision: <commit SHA, filled in once the planning package that binds this spec is approved
by the one planning `dia-decision`>.*
