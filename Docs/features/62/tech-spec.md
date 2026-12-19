# Technical Specification — F-10 Treatment journeys (#62)

*Based on the PRD: `Docs/features/62/PRD.md` @ `b72d55a`, revised for the Product Owner decisions of
2026-12-19 (completed sessions, visibility, close rights, granular permissions, the read-only
switch).*

Canonical documents read at `develop` `f884a8a` (this worktree, branch
`feature/F-10-treatment-journeys` at `b72d55a`): `Docs/Architecture.summary.md` (*Components*:
Modules, Screens; *Request path*; *Data and integrations*: Settings, Master data, Patients and
visits, Concurrency of patients, Dates are the branch's, Appointments, Error shape and logging, Free
text; *Runtime owners*), `Docs/invariants.md`, `Docs/glossary.md`, `Docs/codebase-state.md`. Code
read on the same commit: `masters/catalogue.py`, `masters/system_values.py`, `masters/models/lists.py`
(`AppointmentType`), `masters/models/treatments.py` (`TreatmentCategory`, `ProcedureMaster` with
`is_clinical`), `masters/service.active_options`; `patients/service.py` (`clinic_patients`,
`get_visible`, `check_open`, `_doctor_at`, `active_clinic_branch`, `branch_zone`, `branch_today`,
`_text_condition`, `page_size`); `appointments/` (`models.py` with the empty `journey_id`,
`service.py`: `options`, `book`, `reschedule`, `arrival`, `_arrive_row`, `_locked`,
`_locked_patient`, `_take_slot`, the lock helpers, `Cutoffs`, `visible_doctor_ids`; `schemas.py`
with `extra="forbid"`; `routes.py`); `core/` (permissions with `require` and `require_any`, scoping,
versioning, idempotency, errors); `audit/service.py` (`__audit_masked__`) and `audit/activity.py`;
`settings/catalogue.py`, `registry.py` (scopes `organisation`, `branch`, `role`, `user`) and
`service.py` (`_resolve_target`: a branch value, else the organisation value, else the default);
`devdata/synthetic.py`; the F-08 migration `e8a4d2c6f1b3`; the F-08 tests that touch the journey
column (`test_appointments_booking.py` lines 93 and 132, `test_appointments_schedule.py` line 228);
`Docs/features/55/tech-spec.md` (the `appointments.view_all` pattern and the settings);
`frontend/src/features/reception` (`PatientSummary.tsx`, `RegisterPage.tsx`, `PatientsPage.tsx`),
`frontend/src/features/appointments` (`BookingDialog.tsx`, `AppointmentDialog.tsx`,
`appointmentsApi.ts`), `frontend/src/components/ui`, `components/layout/menu.ts`, and the prototype
`Renew-Prototype.html` (the `.journey` and `.progress` styles, the patient profile's journey cards
and "All treatments" chips, `treatmentOptions` and `ACT.saveBook` in the booking dialog, the
consultation's Treatments card, the Reports "Treatments" card, the Follow-ups "Sessions not booked"
tab). Alembic head on `develop`: **`e8a4d2c6f1b3`** (F-08).
Applicable invariants: inv#1, inv#2, inv#3, inv#4, inv#5, inv#6, inv#8, inv#9, inv#11, inv#13,
inv#14, inv#16, inv#18, inv#19, inv#21, inv#22, inv#25 (inv#25 is unchanged: the journey check runs
before the doctor-day lock and adds no path that books a slot; arrival books no slot).

## Architecture

F-10 adds one back-end module, `backend/app/modules/journeys/`, in the existing pattern of one folder
per business area, and one screen folder, `frontend/src/features/journeys/`. It changes F-08 in two
places on purpose: booking and rescheduling call the journey link check (AC-APT-03), and arrival
creates an attended session on a linked journey (PRD req. 22). It changes the F-04
appointment-types master by two flag columns, declared in the catalogue, so the generic master form
shows them with no screen code. F-01 to F-08 and F-21 keep their behaviour otherwise. F-10 adds
entries to their declaration points (permissions, settings catalogue, activity-history labels, menu,
gallery).

**Request path (unchanged).** Screen → `lib/api.ts` → route with its one declared rule (inv#3) →
`journeys/service.py` → `scoped(...)` query (inv#2) narrowed by the journey visibility rule →
PostgreSQL. Each write runs in one transaction with its audit rows (session hook, inv#6). Every
write first passes the feature-access check (`journeys.access.ensure_writable`). Creates, status
actions and session actions go through `core/idempotency.run_once`; changes to an existing journey
or session carry `version` (`core/versioning.check_version`) (inv#11).

**Module layout.**

| File | Responsibility |
|---|---|
| `journeys/models.py` | `TreatmentJourney`, `JourneyNote`, `JourneySession`, `JourneyEvent` (tables below) |
| `journeys/rules.py` | Pure functions, no database (inv#9, unit-tested directly): the statuses, their display order and the moves table `MOVES` with the permission each move needs; the session statuses and their moves; `progress(...)` (completed, attended, planned, last and next visit); `number_sessions(...)`; the start-date bound check; the timeline merge, order and permission filter. One semantic authority for each |
| `journeys/access.py` | The two central checks: `enabled(db, organisation_id, branch_id)` and `ensure_writable(db, actor, branch_id)` for the switch (PRD req. 15), and `visible_doctor_ids(db, actor)` with `visible(select, actor)` for which journeys a user sees (PRD req. 23). Imports only `journeys.models`, settings and `core`, so F-08 can import it |
| `journeys/link.py` | `check_link(...)`: the AC-APT-03 rule used by F-08's booking and reschedule. Imports only `journeys.models`, `journeys.access`, masters and settings, never `appointments.service`, so the two modules do not import each other in a loop |
| `journeys/sessions.py` | `on_arrival(...)`, called by F-08's arrival; `complete`, `record`, `undo` and the session list. Same import rule as `link.py` |
| `journeys/service.py` | Reads (options, patient cards, the active-journey picker, the Treatments list, journey detail, timeline) and journey writes (start, edit, hold, resume, complete, discontinue, reopen, add note) |
| `journeys/routes.py` | The routes below, each with one declared access rule |
| `journeys/schemas.py` | Pydantic request and response shapes; free text refuses control characters (`patients/schemas.py` `PlainText`, `LinesText`) |

**The journey record (PRD req. 1, 6; REQ-TRT-001, REQ-TRT-002, BR-TRT-023, VR-032 to VR-034).**
A journey belongs to one patient and one branch (the actor's active clinic branch when it is started,
through `patients.service.active_clinic_branch`, so an outside location answers 409
`outside_location`). It holds the treatment category, the treatment, the doctor (the treating
doctor), the start date, the planned sessions (empty or 1 to 999), the status, the origin and the
close fields. Several journeys of one patient may be Active at once, including two of the same
treatment: there is no uniqueness rule (BR-TRT-023).

**Feature access: the `journeys.enabled` switch (PRD req. 15; decided by the Product Owner,
2026-12-19).** The setting is declared with `scope="branch"`. It is the first branch-scoped entry in
the catalogue: F-06 and F-08 declare organisation settings only. The F-03 registry already supports
it: `SettingDef(scope="branch")` is accepted by `check_catalogue`, `get_setting(...,
branch_id=...)` resolves it through `_resolve_target` (a value stored for the branch, else the
organisation value, else the default), and `set_setting` accepts a branch target that the actor
holds. So the clinic sets it once for the organisation and overrides it per branch.

`journeys.access` is the one authority:
- `enabled(db, organisation_id, branch_id) -> bool` reads `get_setting("journeys.enabled",
  organisation_id=..., branch_id=..., db=db)`.
- `ensure_writable(db, actor, branch_id)` raises 409 `journeys_disabled` ("Treatment journeys are
  switched off at this branch; journeys are read-only.") when it is off.
- The branch is the journey's own branch for a write to an existing journey, the actor's active
  clinic branch for a start, and the appointment's branch for a booking or reschedule.
- Every journey write calls it first: start, edit, hold, resume, complete, discontinue, reopen, add
  note, complete a session, record a session, undo a completion. `check_link` calls it too.
- No read calls it. Options, cards, the Treatments list, detail, sessions, notes and timeline answer
  whatever the switch says, within the permissions. Nothing is ever deleted or hidden by the switch.
- The answers that the screens read carry the flag (`GET /journeys/options` `enabled` for the active
  branch; each journey's `writable`; `GET /appointments/options` `journeys_enabled` for the booking's
  branch), so the screens hide the actions without a second rule.
- Arrival does **not** call it: the attended session is part of recording the arrival, not a change
  a user makes to a journey (see *Sessions*). This is an Open architecture decision (17).

**Visibility: own journeys unless `journeys.view_all` (PRD req. 23; decided by the Product Owner,
2026-12-19).** This mirrors F-08's `appointments.view_all`. `access.visible_doctor_ids(db, actor)`
returns none (no limit) when the actor holds `journeys.view_all`. Otherwise it returns the doctor
linked to the actor's user (`app_user.doctor_id`), or an empty set when none is linked.
`access.visible(stmt, actor)` adds `treatment_journey.doctor_id IN (...)` to a `scoped(...)` query.
- Every journey read and write goes through it: options, patient cards, the booking picker, the
  Treatments list, detail, sessions, notes, timeline, every write route, `check_link` and
  `sessions.on_arrival` excepted (below).
- A journey the actor may not see answers 404, as another branch's does.
- A start or an edit by an actor without `journeys.view_all` may name only the actor's own doctor;
  another doctor answers 422 `doctor_not_own` (field `doctor_id`), so a user cannot create a journey
  they would then not see. The screen fixes the doctor field to the user's doctor.
- `check_link` uses the same filter, so a booking can link only a journey the booking user may see
  (422 `invalid_value`, as for another branch). All default roles that book (reception) hold
  `journeys.view_all`.
- `sessions.on_arrival` is not filtered: the attended session belongs to the appointment's own
  journey, whoever marks the arrival.
- Co-treating, assigned and visiting doctors, time-limited sharing and `journeys.assign_doctor` are
  F-19.

**Start (PRD req. 6; VR-033).** `POST /journeys` (`journeys.create`, Idempotency-Key) runs these
checks in one transaction:
1. *Branch*: the actor's active clinic branch (`active_clinic_branch`; 409 `outside_location`).
2. *Switch*: `ensure_writable` for that branch (409 `journeys_disabled`).
3. *Patient*: visible (`patients.clinic_patients`), read afresh and locked `FOR UPDATE` (the F-08
   `_locked_patient` pattern), then `patients.service.check_open` (409 `patient_closed`,
   `patient_inactive`). So a close as duplicate racing a start is seen before the journey is saved
   (inv#22).
4. *Category*: always required: an active `treatment_category` of the organisation (inv#19; 422
   `invalid_value`, field `treatment_category_id`; missing: 422 `required`).
5. *Treatment*: read `journeys.require_treatment` (PRD req. 21). When on (the default), a missing
   treatment answers 422 `required`, field `treatment_id`. When off, the treatment may be empty.
   Where given, it is an active `procedure_master` of the organisation with `is_clinical` true (the
   F-04 column comment: "Off for entries that record money, not treatment: no journeys") and with
   `treatment_category_id` equal to the chosen category (422 `treatment_not_in_category`, field
   `treatment_id`). A treatment with no category cannot be chosen. The same rule runs on an edit (see
   *Edit*); `rules.treatment_required(setting_on, treatment_id)` is the one test.
6. *Doctor*: active and linked to the branch (`patients.service._doctor_at`, made public as
   `doctor_at_branch` with no behaviour change; 422 `doctor_not_at_branch`). Without
   `journeys.view_all`, it must be the actor's own doctor (422 `doctor_not_own`). The screen
   defaults to the doctor linked to the user (`app_user.doctor_id`).
7. *Start date*: required. It may be in the past without a lower bound. It may be after today on the
   branch clock (`branch_today`) by at most `journeys.max_future_start_days` days (422
   `start_date_too_far`, with `details.max_days`). `rules.start_date_ok(start, today, max_days)` is
   the one test.
8. *Planned sessions*: empty, or a whole number from 1 to 999 (999 is a technical cap against typing
   errors, like the masters' bounds, not a business limit). The screen pre-fills the treatment's
   `default_sessions`, else the category's.
9. *Write*: insert the journey with status `active`, origin `patient`, and a `started` event. The
   origin's check constraint already allows `consultation`, so F-09 calls the same service function
   `start(..., origin="consultation")` without a migration.

**Statuses and moves (PRD req. 2, 3, 3a, 4; REQ-TRT-002, REQ-TRT-006, VR-035, VR-036, D-11 as
changed by the Product Owner on 2026-12-19).**
`rules.STATUSES = (active, on_hold, completed, discontinued)` with labels, and `rules.MOVES`:

| From | To | Route | Permission | Needs |
|---|---|---|---|---|
| active | on_hold | `/hold` | `journeys.edit` | `version` |
| on_hold | active | `/resume` | `journeys.edit` | `version` |
| active, on_hold | completed | `/complete` | `journeys.close` | `version`, outcome notes (1 to 2000 characters) |
| active, on_hold | discontinued | `/discontinue` | `journeys.cancel` | `version`, outcome notes (1 to 2000 characters) |
| completed, discontinued | active | `/reopen` | `journeys.reopen` | `version`, reason (1 to 500 characters) |

- Completed and Discontinued have their own routes, so each route declares one rule (inv#3) and the
  two rights can be granted apart.
- Any other move answers 409 `journey_move_not_allowed`, naming the current status in `details`.
- Each move checks the switch, locks the journey row (`FOR UPDATE`, read afresh, through
  `access.visible`), checks `version` (409 `stale_record`), checks the move, sets the status and
  writes a `journey_event` with the old and new status. The mapper's `version` column moves.
- **Complete and discontinue** write the outcome notes as a `journey_note` of kind `outcome` and
  point the `completed` or `discontinued` event at it (`note_id`). They set `closed_at` and
  `closed_by`. A missing note answers 422 `required` with field `notes`.
- **Closing with Scheduled appointments** (PRD req. 12): the answer is `{journey, scheduled}`, where
  `scheduled` lists the linked appointments still Scheduled whose slot has not ended (id, date,
  time, doctor, type). Nothing is moved, cancelled or messaged. The close dialog shows the same list
  before the user confirms, from the journey detail read. This is F-08's holiday and leave pattern.
- **Attended sessions at close** are kept as they are; the close dialog shows how many are still
  awaiting completion, so the doctor can complete them first. They never count unless completed.
- **Hold** does not touch Scheduled appointments either. They stay in the day view and on the
  timeline. A booking or reschedule into an On hold journey is refused (below), so reception
  decides what to do with them.
- **Reopen** needs a reason (422 `required`, field `reason`). The reason is kept as a note of kind
  `reopen`, and a `reopened` event points at it. `closed_at` and `closed_by` are cleared. The
  earlier outcome note and the close event stay. The start date, the planned sessions and the
  completed sessions are kept (PRD open item 4).
- **The server is the check** (inv#3). `journeys.close`, `journeys.cancel` and `journeys.reopen`
  are held by the Doctor and the Organisation admin roles by default (Product Owner decision,
  2026-12-19, changing D-11 and REQ-TRT-006). Reception, procedure staff and the manager are
  refused unless an administrator grants a code to their role.

**Edit (PRD req. 20; decided by the Product Owner, 2026-12-19).** `PATCH /journeys/{id}`
(`journeys.edit`, `version`) changes the doctor, the start date and the planned sessions of an
Active or On hold journey, with checks 6 to 8 above. A stale `version` answers 409 `stale_record`.
The body is `extra="forbid"` and has no category field, so one is refused. It may carry
`treatment_id`, with these rules: if the journey has no treatment, the value is set after check 5
(active, clinical, of the journey's category); if the journey already has one, a different value
answers 422 `treatment_change_not_allowed` (field `treatment_id`) and the same value is a no-op. While
`journeys.require_treatment` is on, an edit of a journey that has no treatment and gives none answers
422 `required`, field `treatment_id`, so a journey started with the setting off is completed by an
edit. The category and an existing treatment do not change: a different treatment is a new journey,
because moving items between journeys is out of scope (PRD Deferred). A closed journey is not edited
(409 `journey_move_not_allowed` naming the status). An `edited` event records which fields changed
(names only).

**Notes (PRD req. 5).** `POST /journeys/{id}/notes` (`journeys.notes.create`, Idempotency-Key) adds
a note of kind `note` (1 to 2000 characters, line breaks allowed) to an Active or On hold journey,
with a `note_added` event. It locks the journey row `FOR SHARE`, so a close racing the note runs
after it or refuses it. Notes are read only with `journeys.notes.view`: without it the detail answer
leaves out `notes`, the timeline leaves out `note_added` events and every `note_id`, and the close
dialog's outcome text is not sent. There is no edit or delete route for notes, sessions or events
(inv#5). A correction is a new note.

**Sessions (PRD req. 7, 8, 22; decided by the Product Owner, 2026-12-19).** A session is a row of
`journey_session` with a status `attended`, `completed` or `undone`, and a source `appointment` or
`manual` (F-13 adds `procedure`). `rules.SESSION_MOVES` holds the moves:

| From | To | How | Permission | Needs |
|---|---|---|---|---|
| (none) | attended | F-08 arrival of a linked appointment whose type `counts_as_session` | the arrival's own rule (`appointments.manage`) | none |
| attended | completed | `POST /journeys/{id}/sessions/{session_id}/complete` | `journeys.sessions.complete` | `version`; the journey Active |
| (none) | completed | `POST /journeys/{id}/sessions` (no appointment) | `journeys.edit` | `session_date`; the journey Active |
| completed | attended (with an appointment) or undone (without) | `POST /journeys/{id}/sessions/{session_id}/undo` | `journeys.edit` | `version`, reason (1 to 500 characters); the journey Active or On hold |

- **Attended on arrival.** `sessions.on_arrival(db, actor, appointment)` is called by F-08's
  `_arrive_row`, after the `arrived` event, inside the arrival's transaction. It does nothing unless
  the appointment has a `journey_id` and its type has `counts_as_session`. It then takes the journey
  row `FOR SHARE` and inserts one `attended` session (`source = appointment`, `session_date` = the
  appointment's branch date, `attended_at` = the arrival time) and a `session_attended` event. A
  unique partial index on `appointment_id` makes a second insert impossible; F-08's arrival already
  answers a repeated click with the stored visit. It never refuses the arrival: the journey may be On
  hold or closed, and the switch may be off; the session is still recorded and can be completed once
  the journey is Active again. Book and arrive runs the same code.
- **Complete.** The route checks the switch, locks the journey `FOR SHARE` (through
  `access.visible`), refuses a journey that is not Active (409 `journey_not_active`, with
  `details.status`), locks the session `FOR UPDATE`, checks `version` (409 `stale_record`) and the
  move (409 `session_move_not_allowed`), sets `completed`, `completed_at`, `completed_by`, and
  writes a `session_completed` event.
- **Record without an appointment.** A completed session may stand without an appointment, recorded
  by a user with `journeys.edit` (the doctor or the administrator by default), as the Product Owner
  worded it. `session_date` is required and may not be after today on the branch clock (422
  `session_date_in_future`). It writes a `session_completed` event with `source = manual`, and the
  screen labels it "recorded without an appointment". The reasoning is in Open architecture decision
  15: requiring an attended appointment would block sessions done before the new system, at an
  outside camp, or where reception booked a non-counting type, and F-13 will record completions from
  procedures that may have no appointment; the inflation risk is held by the separate right, the
  label, the event and the audit row.
- **Undo.** The route checks the switch, locks the journey `FOR SHARE` (a closed journey answers 409
  `journey_move_not_allowed`: reopen it first, so a closed journey's count stays final), locks the
  session `FOR UPDATE`, checks `version` and the move. A session with an appointment returns to
  `attended`; one without becomes `undone` and never counts again. `completed_at` and
  `completed_by` are cleared. The reason is kept as a `journey_note` of kind `session_undo`, and a
  `session_undone` event points at it and at the session. Nothing is deleted (inv#5).
- **Numbering** is computed on read, not stored. `rules.number_sessions(sessions)` numbers the
  completed sessions 1 to n in order of `session_date`, then `completed_at`, then id. The screen shows
  "Session 3 of 6" (or "Session 3" with no plan). Attended and undone sessions carry no number. A
  stored number would need a renumbering on every undo and on a session recorded later with an
  earlier date; the pure function is one authority.
- **Lock order.** Arrival: appointment row → F-06's visit work (patient row) → journey row (shared)
  → session insert. Complete and undo: journey row (shared) → session row. Journey status moves take
  the journey row exclusively and no session lock. No path takes a session lock and then waits for a
  journey, patient or appointment lock, so no cycle exists.
- **Concurrency (PRD req. 18).** A completion holds the journey `FOR SHARE` until it commits, and a
  close needs `FOR UPDATE`: if the close commits first, the completion reads the journey afresh and
  answers `journey_not_active`; if the completion locks first, the close waits. Two completions of
  one session give one result and one `stale_record` (or an idempotent replay with the same key).

**Journey events (PRD req. 10).** Every start, edit, hold, resume, completion, discontinuation,
reopening, note, and every session attended, completed or undone writes a `journey_event` row: the
kind, the time, the user, the old and new status where relevant, and the note and session ids where
relevant. Events are written in addition to the audit rows (inv#6).

**The AC-APT-03 rule in F-08 (PRD req. 11, 12; REQ-APT-007, VR-020).** `journeys.link.check_link(db,
actor, *, patient_id, branch_id, type_id, journey_id, current_journey_id=None)` is the one
authority. F-08's `book` (including book and arrive, and the rebook of a missed appointment) and
`reschedule` call it. It runs in the booking's own transaction:

1. If `access.enabled` is off for the appointment's branch: a new `journey_id` in the request
   answers 409 `journeys_disabled` (field `journey_id`), and otherwise no rule applies. F-08 then
   behaves exactly as it does today: a needs-journey type books without a journey.
2. The type's flag `appointment_type.needs_journey` (read from the row the booking already
   validated) decides whether a journey is required. A required journey that is missing answers 422
   `journey_required` (field `journey_id`, message "Choose the patient's treatment journey for this
   appointment type.").
3. A given journey is read through `scoped(...)` and `access.visible(...)`, and locked `FOR SHARE`.
   Another organisation's journey, one at a branch the actor does not hold, or another doctor's
   journey for an actor without `journeys.view_all`, answers 422 `invalid_value` (field
   `journey_id`, "Choose a journey from the list."), so ids cannot be probed.
4. A visible journey of another patient answers 422 `journey_other_patient`. One at another branch
   than the appointment's answers 422 `journey_other_branch`.
5. A journey that is not Active answers 409 `journey_not_active`, with `details.status`.
6. For an optional type, a journey may be given or left out. The same checks 3 to 5 apply when it is
   given.
7. A new patient booked in the same request has no journey yet. A type that needs a journey
   therefore answers `journey_required`, and the desk books a Consultation instead.

*Reschedule (PRD req. 12).* `RescheduleIn` gains an optional `journey_id`:
- If the appointment is already linked, the link stays. A different `journey_id` answers 422
  `journey_change_not_allowed`, because moving between journeys is out of scope. The linked journey
  must still be Active when its type needs a journey, so a move of an On hold or closed journey's
  appointment answers `journey_not_active`. Reception can cancel it, or the doctor resumes or
  reopens the journey. While the switch is off, an already linked appointment moves with its link
  untouched and no check, because the move writes nothing to the journey.
- If it is not linked (saved before F-10) and its type needs a journey, a `journey_id` is required,
  as for a new booking, and the link is set with the move. While the switch is off, none is required
  and one given is refused with `journeys_disabled`.
- Cancel, arrival, mark-missed and close-missed never check a journey. Old unlinked appointments stay
  usable for those actions unchanged.

*Where it sits in the existing checks and lock order.*
- **Booking:** after check 4 (the type) and after `_locked_patient`, before the savepoint and
  `_take_slot`.
- **Reschedule:** after `_locked`, `check_version`, `_scheduled_only` and `_not_missed`, before
  `_take_slot`.
- The documented lock order becomes: appointment row → patient row → **journey row (shared)** →
  **session row** → doctor-day → holiday date (shared) → doctor's leave (shared).
- Journey writes take only the journey row (`FOR UPDATE`; `FOR SHARE` for a note or a session
  action) and then, for a session action, the session row. A start takes the patient row and then
  inserts. No path takes a journey lock and then waits for a patient, appointment or doctor-day
  lock, so no cycle exists.

*Concurrency (PRD req. 18).* A booking holds `FOR SHARE` on the journey until it commits, and a close
needs `FOR UPDATE`:
- If the close commits first, the booking reads the row afresh after the wait
  (`populate_existing`) and answers `journey_not_active`.
- If the booking takes the share lock first, the close waits and the booking succeeds against an
  Active journey.
- The check and the booking share one transaction. A test races the two with two sessions.

*Responses.* `GET /appointments/options` adds `needs_journey` and `counts_as_session` to each type
and `journeys_enabled` (for the active branch) to the answer. Appointment answers (`_out`, day view
rows) add `journey` (`{id, label}`, where the label is the treatment name, or the category without
one). These are additive fields.

**Progress (PRD req. 7; REQ-TRT-004, BR-TRT-025; changed by the Product Owner, 2026-12-19).**
Progress is computed on read from stored rows, never kept as a counter.
`rules.progress(planned, sessions, linked, now)` takes the journey's sessions (status, date) and its
linked appointments (id, status, `starts_at`, `ends_at`) as plain values and returns:
- **done**: sessions with status `completed`. Nothing else counts: not a booked appointment, not an
  attended session, not a cancelled, rescheduled or missed appointment.
- **attended**: sessions with status `attended`, shown as "1 attended, awaiting completion".
- **planned**: the journey's value, or none. The card then shows "n sessions done" with no bar. A
  done count above the plan is shown as it is ("7 of 6").
- **last visit**: the latest of the linked appointments with status `arrived` or `completed` (any
  type) and the completed sessions' dates.
- **next visit**: the earliest linked appointment with status `scheduled` whose slot end is after
  now. A slot that has not ended cannot be past its cut-off, whichever of the three modes is set,
  so `Cutoffs` is not needed.

The service reads the sessions and the linked appointments of a page of journeys in two queries
(indexes on `journey_session.journey_id` and `appointment.journey_id`) and calls the function once
per journey. F-13 records completions into the same session table, so the function does not change.
A counter on the journey was rejected: it would be a second authority for the same number and need
a write on every completion and undo. Because the attended session is stored at arrival, a later
change of a type's `counts_as_session` flag does not rewrite past sessions.

**Timeline (PRD req. 9; REQ-TRT-004, D-33, AC-TRT-03).** `GET /journeys/{id}/timeline?page=`
merges, newest first:
- the journey's own `journey_event` rows (session events included);
- the `appointment_status_event` rows of appointments whose `journey_id` is this journey (booked,
  rescheduled, cancelled, arrived, missed, missed_closed).

Each item holds `{source, kind, label, at, user, journey_event_id | appointment_id, note_id?,
session_id?, appointment: {date, time, doctor, type}?}`. Only rows joined to this journey's id are
read, so another journey's items cannot appear (AC-TRT-03). `rules.filter_timeline(items,
can_notes, can_sessions)` drops `note_added` events and every `note_id` without
`journeys.notes.view`, and the `session_*` events without `journeys.sessions.view`. The timeline
never carries a reason or note text. `rules.merge_timeline` orders by time, then by source and id,
so the order is stable.

**Lists (PRD req. 13; REQ-TRT-005, AC-TRT-01).**
- *Patient cards:* `GET /patients/{patient_id}/journeys` returns the journeys of the patient at the
  actor's branches that the actor may see (`access.visible`), ordered by `rules.STATUS_ORDER`
  (Active, On hold, Completed, Discontinued), then by start date, newest first. Each card carries
  category, treatment, doctor, status, start date, closed date, progress, last visit, next visit and
  `writable`.
- *Treatments list:* `POST /journeys/search` (body, so a patient search never travels in a URL, as
  F-06 does) takes status (default Active), category, doctor, `q` (F-06's name, number and mobile
  condition `_text_condition`, made public as `text_condition`) and page. The page size comes from
  `patients.page_size`, whose help text gains "and journeys on Reception › Treatments". It returns
  the visible journeys of the actor's branches, with the patient's name and number only for an actor
  with `patients.view`. For an actor without `journeys.view_all` the doctor filter is fixed to the
  actor's own doctor.
- Opening an appointment from the timeline still goes through F-08's rules: without
  `appointments.view_all`, another doctor's appointment answers 404, and the screen then shows no
  link.

**Screens (PRD req. 14, 19; prototype `.journey`, `.progress`, the patient profile cards, the booking
dialog).** Every action button is rendered only when the user holds its permission and the journey
is `writable`; there are no disabled buttons. When the switch is off for the branch, the journey
screens stay visible and show a `Note`: "Treatment journeys are switched off at this branch.
Journeys can be read but not changed."
1. **Journeys section in the Reception patient details panel** (`PatientSummary`, under the
   details, before Documents; shown with `journeys.view`):
   - one `JourneyCard` per visible journey: treatment (category below it), status badge, progress
     bar with "3 of 6 sessions", doctor, "Since <start>", "Last visit <date>", and "Next <date
     time>" or, for an Active journey, "Next session not booked";
   - a **Start journey** button (`journeys.create`, switch on, not on a closed patient);
   - each card opens the journey view;
   - loading, empty ("No treatment journeys yet") and error states.
2. **Journey view** `/reception/treatments/:journeyId`:
   - a header with patient (linked to Register / search), category, treatment, doctor, start date,
     status and progress (with "n attended, awaiting completion");
   - the actions the user may take: Edit, Put on hold or Resume, Record a session (`journeys.edit`);
     Add note (`journeys.notes.create`); Complete (`journeys.close`); Discontinue
     (`journeys.cancel`); Reopen (`journeys.reopen`);
   - the **Sessions** list (`journeys.sessions.view`): "Session n" for completed ones with date,
     source and who completed it, attended ones with a **Mark completed** button
     (`journeys.sessions.complete`), completed ones with **Undo** (`journeys.edit`), undone ones
     greyed with their reason for `journeys.notes.view`;
   - the Notes list (`journeys.notes.view`: kind, author, time, text);
   - the Timeline, with Load more.
3. **Dialogs** (shared `Dialog`):
   - Start journey: category, treatment filtered by category (marked required, or optional when
     `journeys.require_treatment` is off, read from `GET /journeys/options`), doctor (fixed to the
     user's own without `journeys.view_all`), start date, planned sessions;
   - Edit;
   - Put on hold and Resume (a confirmation);
   - Complete and Discontinue: outcome notes required, the list of Scheduled appointments with the
     warning "These appointments stay booked. Reschedule or cancel them on Appointments.", and the
     count of attended sessions awaiting completion;
   - Reopen: reason required;
   - Add note;
   - Mark session completed (a confirmation), Record a session (date), Undo completion (reason
     required).
4. **Reception › Treatments** `/reception/treatments` (menu entry after Appointments,
   `journeys.view`): a `FilterBar` with status chips and counts, a category select, a doctor select
   (fixed without `journeys.view_all`) and patient search; a `DataTable` with patient, treatment,
   doctor, status, progress, last and next visit; rows open the journey view; a `Pager`.
5. **F-08 dialogs:**
   - Booking dialog: a **Journey** select appears once a patient is chosen. It lists the patient's
     visible Active journeys at the booking's branch ("Treatment · Dr name · since date"). It is
     required when the type needs a journey; otherwise it offers "No journey". It is hidden for a
     new patient and while the switch is off at the booking's branch. A refusal names the field.
   - Reschedule form: for a linked appointment it shows the journey as text; for an unlinked one
     whose type needs a journey, the same select, required (not shown while the switch is off).
   - The appointment dialog's details show the journey.
   - Rebook from the missed list pre-fills the missed appointment's journey.

New shared parts, added to the gallery `/dev/ui` and `look.test.ts` first (inv#13): `ProgressBar`
(`role="progressbar"` with `aria-valuenow`, `aria-valuemax` and a text label), `JourneyCard`
(keyboard-focusable button card), and `Timeline` (an ordered list with a time and a label per item).
The sessions list uses the existing `DataTable`. The look goes into `theme.css` only: the card
border, the selected state and the progress track and fill, from the prototype's `.journey` and
`.progress` styles.

Differences from the prototype, for the Product Owner's approval with this plan:

| # | Prototype | F-10 | Reason |
|---|---|---|---|
| P1 | Journey cards on the patient profile page and the consultation | A Journeys section in the Reception patient details panel; the profile is F-18 and the consultation F-09 | PRD req. 6, 13, 19 (definition decision) |
| P2 | A journey has a free-text name ("Acne") | The card shows the treatment, with its category below; no free-text name | PRD req. 1 (category and treatment from the masters, inv#19) |
| P3 | Journeys are created inside the consultation; planned sessions follow the recommended procedures | A Start journey dialog from the patient panel; planned sessions typed, pre-filled from the treatment | PRD req. 6 (definition decision); F-09 adds the consultation path |
| P4 | Card shows "n of m sessions · doctor" and "Next ..." or the outcome text | Also the status badge, start date and last visit; a closed card shows "Completed on <date>" or "Discontinued on <date>"; the outcome note is on the journey view; a journey with no plan shows "n sessions done" without a bar | PRD req. 7, 13; AC-TRT-01 |
| P5 | "All treatments" and per-journey chips filter the profile's tabs | Opening a card shows the journey view with its header, sessions, notes and timeline | PRD req. 14, 22; AC-TRT-03 |
| P6 | No hold, resume, close, reopen, edit or notes controls | Dialogs for each, shown only to users with the permission | PRD req. 2 to 5, 3a; AC-TRT-02 |
| P7 | Booking "Treatment" lists Active and On hold journeys and "No treatment yet / new concern"; refused only for the type names Follow-up and Treatment session | "Journey" lists Active journeys only; required by the type's **needs a journey** flag; "No journey" offered only for an optional type | PRD req. 8, 11 (inv#9: not by name) |
| P8 | The reschedule menu has no treatment | Journey shown for a linked appointment; required select for an unlinked one whose type needs it | PRD req. 12 |
| P9 | No clinic-wide list; only a Reports card "Treatments" and the Follow-ups "Sessions not booked" tab | Reception › Treatments list with filters; Reports and Follow-ups stay with F-20 and F-16 | PRD req. 13, REQ-TRT-005 |
| P10 | Appointment types are a plain list | Two flags on the appointment-type form: "Needs a journey" and "Counts as a session" | PRD req. 8 |
| P11 | The procedure screen increments the journey's `done` count | Sessions become attended on arrival and are marked completed on the journey view; F-13 adds completion from procedures | PRD req. 7, 22 |

All names, mobiles and numbers on screens, in tests and in screenshots are invented (inv#8).

## Reuse

| Need | Reused | Notes |
|---|---|---|
| Organisation and branch scoping | `core/scoping.scoped` | The four tables are `BranchScoped` (inv#2) |
| Own journeys only | F-08's `visible_doctor_ids` pattern (`app_user.doctor_id`), re-stated in `journeys.access` for `journeys.view_all` | Same rule shape as `appointments.view_all`; no code copied |
| Access rules | `core/permissions.require`, `require_any`; `PERMISSIONS`, `DEFAULT_ROLES`, `MODULE_TITLES`; `sync-permissions` | Eleven new codes (Contracts) |
| Shared columns, legacy trace | `models/base.CoreColumns`, `BranchScoped`, `LegacyTrace` | inv#14; F-22 loads migrated journeys (D-35) into these tables |
| Repeated submissions, outdated copies | `core/idempotency.run_once`, `core/versioning.check_version` | inv#11 |
| Audit and the masking of note text | The session hook; `__audit_masked__ = ("text",)` on `journey_note` (the mechanism `app_user.password_hash` uses) | inv#6, inv#21; PRD req. 17 (no note text in the activity history); `audit/activity.TABLE_LABELS` extended |
| Categories, treatments, doctors at a branch | `masters/models/treatments` (`TreatmentCategory`, `ProcedureMaster.is_clinical`, `default_sessions`), `masters/service.active_options`, `patients/service._doctor_at` (made public as `doctor_at_branch`) | Read only; F-04 is unchanged apart from the two flags |
| Appointment-type flags on the master form | `masters/catalogue.py` `_simple(..., fields=(FieldDef(..., "bool", default=False), ...))`, as treatment categories declare theirs | The generic form, list, Excel template and import show them with no screen code |
| Patients | `patients/service.clinic_patients`, `check_open`, `active_clinic_branch`, `branch_today`, `_text_condition` (made public as `text_condition`), `page_size` | No rule copied |
| Appointments | `Appointment`, `AppointmentStatusEvent` (read for progress and timeline); the booking and reschedule service (one call added); `_arrive_row` (one call added); the F-08 lock helpers and `_locked_patient` pattern | F-08's slot, overbooking, arrival, missed and visit rules are untouched (PRD Must not change) |
| Settings | `settings/catalogue.py` (`SettingDef(scope="branch")` for the switch), `get_setting` with `branch_id`, F-03's branch target on Admin › Settings | inv#16; three new entries |
| Invented data | `devdata/synthetic.Synthetic` | `Synthetic.journeys(...)` with attended and completed sessions, two invented flagged appointment types |
| Screens | `Card`, `Badge`, `Button`, `Dialog`, `Select`, `TextField`, `TextArea`, `ChoiceGroup`, `DataTable`, `FilterBar`, `Pager`, `States`, `Detail`, `Note`; F-06's `receptionApi`, `idempotency.ts`; F-08's `BookingDialog`, `AppointmentDialog`, `appointmentsApi` | New shared parts `ProgressBar`, `JourneyCard`, `Timeline`, added to the gallery first (inv#13) |

Considered and not built:
- A stored session counter on the journey: rejected under *Progress*.
- Stored session numbers: rejected under *Sessions* (renumbering on undo and late records).
- Attended sessions worked out on read from arrived appointments, with only completions stored:
  simpler for F-08, but a later flag change would rewrite past attendance and F-13 needs one place
  to record into; the Product Owner's decision names an attended session created by arrival.
- A journey picker that also offers On hold journeys (the prototype): PRD req. 11 refuses them.
- Matching the type names "Follow-up" and "Treatment session" in code: refused by PRD req. 8 and
  inv#9.
- A separate journey status master: the four statuses and their moves are a fixed rule table, like
  F-08's `rules.MOVES`, because the Master PRD defines them and the moves carry permission rules.
- A notification when a journey changes: not required by the PRD.

**Build / Reuse / Buy.** Not applicable. F-10 introduces no nontrivial capability beyond the
project's own record keeping:
- a journey is a domain record with a fixed status table;
- a session is a domain record with a fixed status table;
- progress is a count over rows the project stores;
- the timeline is a merge of two event tables.

Every part is built from the project's existing modules (above). No library, service or product is
a credible candidate for a patient-specific clinical record inside this application. No external
source is relied on.

## Contracts / schema / data changes

**Migration** `f_10_treatment_journeys` (one Alembic revision, `down_revision = "e8a4d2c6f1b3"`,
inv#4). No data is written apart from the flag defaults. Table names follow Master PRD §12 (4.7:
`treatment_journey`, `journey_note`); F-10 adds `journey_session` and `journey_event`, which the
Master PRD version at Verify records.

1. `appointment_type`: add `needs_journey` boolean not null server default `false` ("Appointments of
   this type must be linked to an Active treatment journey") and `counts_as_session` boolean not null
   server default `false` ("An arrival of an appointment of this type, linked to a journey, creates
   an attended session on that journey").
   - Every existing row gets `false` for both; every other type may be linked optionally. On
     `develop` the only system value is `consultation`. The clinic's own follow-up and session types
     come from the master load (F-05, value maps from the current application's distinct values).
     They are ticked by the administrator in Admin › Masters after that load (`EXT-62-1`), never
     matched by name.
   - `seed-synthetic` adds two invented types with the flags set.
2. `treatment_journey` (source: none; D-35 migrated journeys come with F-22):

| Column | Type | Rule |
|---|---|---|
| `patient_id` | FK `patient` not null | |
| `treatment_category_id` | FK `treatment_category` not null | Active value for a new journey (inv#19) |
| `treatment_id` | FK `procedure_master`, nullable | Active, clinical, of the chosen category. Required by the service while `journeys.require_treatment` is on; empty only when it is off (PRD req. 21) |
| `doctor_id` | FK `doctor` not null | The treating doctor; works at the branch; the visibility rule reads it |
| `start_date` | date not null | The branch's calendar date |
| `planned_sessions` | integer | Check `planned_sessions IS NULL OR planned_sessions BETWEEN 1 AND 999` |
| `status` | varchar(20) not null default `active` | Check in (`active`, `on_hold`, `completed`, `discontinued`) |
| `origin` | varchar(20) not null default `patient` | Check in (`patient`, `consultation`); F-10 writes only `patient` |
| `closed_at` | timestamptz | Set on complete or discontinue, cleared on reopen |
| `closed_by` | FK `app_user` | As `closed_at` |

   Plus the shared columns, `organisation_id`, `branch_id`, `version` and the legacy trace (inv#14).
   Check: `(status IN ('completed','discontinued')) = (closed_at IS NOT NULL)`. Indexes:
   `(patient_id, status)`; `(branch_id, status, start_date)`; `(doctor_id, status)`;
   `(treatment_category_id)`; the legacy unique index.
3. `journey_note` (append-only; no route edits or deactivates it): `journey_id` FK not null, `kind`
   varchar(20) not null check in (`note`, `outcome`, `reopen`, `session_undo`), `text` text not null
   (the service caps it at 2000 characters for `note` and `outcome`, 500 for `reopen` and
   `session_undo`), `author_id` FK `app_user`, `written_at` timestamptz not null. Index
   `(journey_id, written_at)`. `__audit_masked__ = ("text",)`.
4. `journey_session` (no route deletes it):

| Column | Type | Rule |
|---|---|---|
| `journey_id` | FK `treatment_journey` not null | |
| `appointment_id` | FK `appointment`, nullable, `ON DELETE RESTRICT` | Unique where not null: one session per appointment |
| `session_date` | date not null | The appointment's branch date, or the date given for a manual session (not in the future) |
| `status` | varchar(20) not null | Check in (`attended`, `completed`, `undone`) |
| `source` | varchar(20) not null | Check in (`appointment`, `manual`); F-13 adds `procedure` |
| `attended_at` | timestamptz | Set when created by arrival |
| `completed_at` | timestamptz | Set on completion, cleared on undo |
| `completed_by` | FK `app_user` | As `completed_at` |

   Plus the shared columns, `organisation_id`, `branch_id` (the journey's), `version` and the legacy
   trace. Checks: `(status = 'completed') = (completed_at IS NOT NULL)`; `(source = 'appointment')
   = (appointment_id IS NOT NULL)`; `status <> 'attended' OR appointment_id IS NOT NULL`; `status <>
   'undone' OR appointment_id IS NULL`. Indexes: `(journey_id, status, session_date)`; the unique
   partial index `ux_journey_session_appointment_id` (`WHERE appointment_id IS NOT NULL`); the legacy
   unique index.
5. `journey_event` (append-only): `journey_id` FK not null, `kind` varchar(20) not null check in
   (`started`, `edited`, `held`, `resumed`, `completed`, `discontinued`, `reopened`, `note_added`,
   `session_attended`, `session_completed`, `session_undone`), `at` timestamptz not null, `user_id`
   FK `app_user`, `from_status`, `to_status` varchar(20), `note_id` FK `journey_note`, `session_id`
   FK `journey_session`, `fields` varchar(200) (the changed field names of `edited`). Index
   `(journey_id, at)`.
6. `appointment.journey_id`:
   - The migration first counts the rows where it is not empty. On `develop` the count is 0, because
     F-08 never writes it. If any are found, it stops with a message and changes nothing.
   - It then adds the foreign key `fk_appointment_journey_id_treatment_journey` (`ON DELETE
     RESTRICT`) and the partial index `ix_appointment_journey_id` (`WHERE journey_id IS NOT NULL`).
   - The model's `STUB(F-10)` comment is replaced.

`Docs/DATA_DICTIONARY.md` is regenerated (`backend/scripts/gen_data_dictionary.py`).

**Settings (catalogue, inv#16; area `consultation`, the doctor's clinical settings, because §11 has
no Treatments area).**
- `journeys.enabled`: **branch** scope (an organisation value with a per-branch override), bool,
  default on. Declared with `SettingDef(scope="branch", ...)`, the first branch-scoped entry; read
  only through `journeys.access.enabled` with the branch. Label "Treatment journeys"; help "Doctors
  start and close treatment journeys, reception links follow-up and session appointments to them,
  and Reception › Treatments lists them (the current application has no journeys). Set for the
  organisation and override it per branch. When off at a branch, its journeys stay readable but
  cannot be started or changed, and appointments there need no journey. Nothing is deleted."
- `journeys.require_treatment`: organisation, bool, default **on**. Label "Treatment required for a
  journey"; help "On: starting or editing a journey needs a treatment category and a treatment. Off:
  the category is enough and the treatment may be left empty."
- `journeys.max_future_start_days`: organisation, int, default 30, 0 to 365. Label "Journey start
  date: days ahead"; help "How many days after today a new journey's start date may be. 0 allows
  today or earlier only."
- `patients.page_size`: help text extended only.

**Permissions (inv#3; module `journeys`, title "Treatment journeys"; decided by the Product Owner,
2026-12-19).** Eleven codes replace the earlier single `journeys.manage`, which was never declared on
`develop`, so no grant needs moving. Every code is grantable by an administrator.

| Code | Meaning | Default roles |
|---|---|---|
| `journeys.view` | See journeys, status, progress, the timeline and the Treatments list | admin, manager, reception, doctor, procedure_staff |
| `journeys.view_all` | See and act on every journey at the user's branches (without it: only journeys whose doctor is linked to the user) | admin, manager, reception, procedure_staff |
| `journeys.create` | Start a journey | admin, doctor |
| `journeys.edit` | Edit a journey, put it on hold, resume it, record a completed session without an appointment, undo a session completion | admin, doctor |
| `journeys.close` | Mark a journey Completed | admin, doctor (changes D-11, REQ-TRT-006) |
| `journeys.cancel` | Mark a journey Discontinued | admin, doctor (changes D-11, REQ-TRT-006) |
| `journeys.reopen` | Reopen a Completed or Discontinued journey | admin, doctor (changes D-11, REQ-TRT-006) |
| `journeys.notes.view` | Read notes, outcome notes and reasons | admin, manager, doctor, procedure_staff |
| `journeys.notes.create` | Add a note | admin, doctor, procedure_staff |
| `journeys.sessions.view` | See a journey's session records | admin, manager, doctor, procedure_staff |
| `journeys.sessions.complete` | Mark an attended session completed | admin, doctor, procedure_staff |

Deferred to the feature that builds them: session scheduling and creation codes (F-13),
`journeys.photos.*` (F-17, F-18), `journeys.reports.*` (F-20), `journeys.assign_doctor` (F-19).

**Routes** (prefix `/api/v1`; each has an organisation and a branch isolation case, and an
own-journey case for a user without `journeys.view_all`; every error is `{error: {code, message,
field, request_id, details?}}`; every write route answers 409 `journeys_disabled` while the switch is off
at the journey's branch; no read does. The attended session written by F-08's arrival is not a
route of this module and is the one exception of PRD req. 15).

| Method and path | Rule | Purpose and errors |
|---|---|---|
| `GET /journeys/options` | `require("journeys.view")` | Active categories, clinical treatments with their category and default sessions, doctors at the active branch (only the user's own without `view_all`), statuses with labels, `enabled` for the active branch, `require_treatment`, `max_future_start_days`, today on the branch clock, the user's `can` flags for every code, the user's linked doctor |
| `GET /patients/{patient_id}/journeys` | `require("journeys.view")` | The patient's visible cards with progress; 404 for a patient the actor may not see |
| `GET /journeys/active?patient_id=&branch_id=` | `require_any("journeys.view", "appointments.manage")` | The booking picker: the patient's visible Active journeys at the branch (id, label, doctor, start date); empty while the switch is off at the branch; 404 for a patient the actor may not see |
| `POST /journeys/search` | `require("journeys.view")` | Treatments list `{items, total, page, page_size, counts}`; 422 `invalid_value` for an unknown status |
| `GET /journeys/{id}` | `require("journeys.view")` | Header, progress, `writable`, Scheduled linked appointments, allowed actions; `notes` only with `journeys.notes.view` |
| `GET /journeys/{id}/timeline?page=` | `require("journeys.view")` | Merged timeline, newest first, filtered by `journeys.notes.view` and `journeys.sessions.view` |
| `GET /journeys/{id}/sessions` | `require("journeys.sessions.view")` | Sessions with number, date, status, source, appointment, completed by and at, `version` |
| `POST /journeys` | `require("journeys.create")` + `Idempotency-Key` | 201 `{journey}`; 422 `required` (including `treatment_id` while `journeys.require_treatment` is on), `invalid_value`, `treatment_not_in_category`, `doctor_not_at_branch`, `doctor_not_own`, `start_date_too_far`; 409 `outside_location`, `patient_closed`, `patient_inactive`, `journeys_disabled` |
| `PATCH /journeys/{id}` | `require("journeys.edit")` | `{doctor_id?, start_date?, planned_sessions?, treatment_id? (only to fill an empty one), version}`; 200; 409 `stale_record`, `journey_move_not_allowed` (closed), `journeys_disabled`; 422 as start for the changed fields, `treatment_change_not_allowed`; writes an `edited` event |
| `POST /journeys/{id}/hold` | `require("journeys.edit")` + `Idempotency-Key` | `version`; 200; 409 `stale_record`, `journey_move_not_allowed`, `journeys_disabled` |
| `POST /journeys/{id}/resume` | `require("journeys.edit")` + `Idempotency-Key` | As hold |
| `POST /journeys/{id}/complete` | `require("journeys.close")` + `Idempotency-Key` | `{notes, version}`; 200 `{journey, scheduled}`; 422 `required` (`notes`); 409 `stale_record`, `journey_move_not_allowed`, `journeys_disabled` |
| `POST /journeys/{id}/discontinue` | `require("journeys.cancel")` + `Idempotency-Key` | As complete |
| `POST /journeys/{id}/reopen` | `require("journeys.reopen")` + `Idempotency-Key` | `{reason, version}`; 200; 422 `required` (`reason`); 409 `stale_record`, `journey_move_not_allowed`, `journeys_disabled` |
| `POST /journeys/{id}/notes` | `require("journeys.notes.create")` + `Idempotency-Key` | `{text}`; 201; 422 `required` (`text`); 409 `journey_move_not_allowed` (closed journey), `journeys_disabled` |
| `POST /journeys/{id}/sessions/{session_id}/complete` | `require("journeys.sessions.complete")` + `Idempotency-Key` | `{version}`; 200 `{session, progress}`; 409 `stale_record`, `session_move_not_allowed`, `journey_not_active`, `journeys_disabled` |
| `POST /journeys/{id}/sessions` | `require("journeys.edit")` + `Idempotency-Key` | `{session_date}`: a completed session without an appointment; 201 `{session, progress}`; 422 `required`, `session_date_in_future`; 409 `journey_not_active`, `journeys_disabled` |
| `POST /journeys/{id}/sessions/{session_id}/undo` | `require("journeys.edit")` + `Idempotency-Key` | `{reason, version}`; 200 `{session, progress}`; 422 `required` (`reason`); 409 `stale_record`, `session_move_not_allowed`, `journey_move_not_allowed` (closed journey), `journeys_disabled` |

There is no `DELETE` route; a test reads the route table.

**New error codes:** 409 `journeys_disabled`, `journey_move_not_allowed`, `journey_not_active`,
`session_move_not_allowed`; 422 `treatment_not_in_category`, `treatment_change_not_allowed`,
`doctor_not_at_branch` (existing F-06 code, reused), `doctor_not_own`, `start_date_too_far`,
`session_date_in_future`, `journey_required`, `journey_other_patient`, `journey_other_branch`,
`journey_change_not_allowed`.

**Changes to F-08 routes (deliberate, AC-APT-03 and PRD req. 22):**

| Route | Change |
|---|---|
| `GET /appointments/options` | Types gain `needs_journey`, `counts_as_session`; answer gains `journeys_enabled` for the active branch |
| `POST /appointments` | Body gains optional `journey_id`; new answers 422 `journey_required`, `journey_other_patient`, `journey_other_branch`, `invalid_value` (field `journey_id`); 409 `journey_not_active`, `journeys_disabled` (a journey given while the switch is off). Book and arrive also creates the attended session |
| `POST /appointments/{id}/reschedule` | Body gains optional `journey_id`; the same answers, plus 422 `journey_change_not_allowed` |
| `POST /appointments/{id}/arrive` | No new answer; a linked appointment of a counting type also creates an attended session |
| `GET /appointments/{id}`, `GET /appointments/day` | Rows gain `journey` `{id, label}` |

**Changes to F-06 code (no behaviour change):** `_doctor_at` gets a public name
`doctor_at_branch`; `_text_condition` gets a public name `text_condition`. The F-06 tests run
unchanged as the proof.

**Changes to F-04:** two `FieldDef` entries on `appointment-types` in `masters/catalogue.py` and the
two model columns. `check_catalogue` and `tests/test_masters_framework.py` cover them.

## Security implications

- **Isolation.**
  - Every journey, note, session, event and timeline query is scoped to the organisation and the
    actor's branches (inv#2), and narrowed to the actor's own doctor without `journeys.view_all`. A
    journey of another organisation, of a branch the actor does not hold, or of another doctor for an
    own-only user answers 404 on journey routes, and 422 `invalid_value` in the booking link check,
    so ids cannot be probed.
  - The patient behind a journey is read through `clinic_patients`. Patient name and number appear
    only for `patients.view`.
  - The timeline reads only rows joined to the journey's own id (AC-TRT-03).
- **Server-side permissions** on every route (inv#3).
  - Complete, discontinue and reopen require `journeys.close`, `journeys.cancel` and
    `journeys.reopen`, held by the Doctor and the Organisation admin by default (Product Owner
    decision, changing D-11 and REQ-TRT-006). `Actor.can` reads the role grants; reception,
    procedure staff and the manager are refused.
  - Notes, outcome text and reasons are sent only to `journeys.notes.view`; session records only to
    `journeys.sessions.view`. Reception holds neither by default.
  - The screens hide every action without its permission or while the switch is off, but the server
    refuses anyway (AC-TRT-02).
  - `check_link` is enforced in the F-08 service, not only in the dialog (PRD req. 11).
  - The switch is checked on the server by one function for every journey write route and the
    booking link check; it never deletes or hides data. The attended session written by an arrival
    is the one exception (PRD req. 15, Product Owner decision on planning review S1).
- **Audit.**
  - All four tables are audited by the session hook, with before and after values (inv#6).
  - `journey_note.text` is masked in the audit row, so no note, outcome, reopen or undo text reaches
    the activity history (PRD req. 17, inv#21). Events and sessions hold ids, codes, dates and times
    only.
  - Audit rows are read only through Activity history with `audit.view` (inv#18).
- **No personal data in logs or URLs.** Only ids travel in query strings. The Treatments list's
  patient search goes in a POST body. Errors name the field and never repeat a value (inv#21).
- **Integrity.**
  - Row locks make status moves and session moves exclusive. The shared journey lock makes a
    booking, an arrival or a session completion serialise with a close.
  - `version` refuses outdated copies, and idempotency keys replay repeated submissions (inv#11).
  - Notes, sessions and events are never deleted; notes and events are never edited (inv#5). An undo
    keeps the session and its history.
  - Closing a duplicate patient leaves its journeys on it (inv#22).
- **No real data** in seeds, tests or screenshots (inv#8).

## Rollback

- **First line, no deployment:** switch `journeys.enabled` off for the organisation or one branch.
  Journeys become read-only there, F-08 books follow-up and session types without a journey as
  before F-10, and nothing is lost. Arrivals of already linked appointments still record their
  attended session.
- **Before real use** (no journeys typed by the clinic yet): revert the merge commit, then run
  `alembic downgrade e8a4d2c6f1b3`.
  - The downgrade drops the foreign key and the index on `appointment.journey_id`. It sets the
    column back to empty, because development rows would otherwise point at dropped journeys. It
    then drops `journey_event`, `journey_session`, `journey_note` and `treatment_journey`, and the
    two flag columns. All of these hold only invented development and test rows.
  - The permission rows added by `sync-permissions` stay in `permission` without routes, the
    existing behaviour for unknown codes.
  - Values stored for the three new settings, including any branch overrides of
    `journeys.enabled`, stay in `setting_value` and are ignored.
  - The two F-06 renames and the one-line call in F-08's arrival revert with the commit.
- **After the clinic has recorded journeys or sessions:** no downgrade, because journeys and
  sessions are clinical records (inv#5). Switch off if needed, and fix forward with a new migration
  (inv#4).

## Testing

The test plan is risk-proportionate. The high-risk parts get direct, adversarial tests: the
AC-APT-03 rule in booking and reschedule, the attended session written by F-08's arrival, the booking
and close race, the completion and close race, the close, discontinue and reopen rights, the own
journeys rule, the read-only switch with its branch override, and isolation. Pure rules (moves,
session moves, progress, numbering, start-date bound, timeline order and filter) get unit tests
without a database. Screens get component tests and one desktop browser journey.

| Task | Focused tests (run while building) |
|---|---|
| T1 | `tests/test_journey_rules.py` (no database): the moves table (every allowed and refused pair, Completed and Discontinued reach Active only by reopen, each move's permission), status order, the start-date bound at 0, at the limit and one day past it. `tests/test_journeys.py`: start with every check of *Start* (inactive category or treatment refused, treatment of another category, non-clinical treatment, `journeys.require_treatment` on: a start and an edit without a treatment refused 422 naming `treatment_id`; off: accepted while the category stays required and a given treatment is still checked against the category; doctor not at the branch; another doctor named by a user without `journeys.view_all` refused with `doctor_not_own`; closed or inactive patient; outside location; future date past the setting; a past date accepted; planned sessions empty or 1 to 999); several Active journeys at once (BR-TRT-023); repeated start with one `Idempotency-Key` makes one journey; hold, resume, complete, discontinue and reopen with their events; close without notes 422 naming `notes`; reopen without a reason 422 naming `reason`; reopen keeps start date, planned sessions and the earlier outcome note; edit (`PATCH`) as in *Edit* (fields changed, `edited` event naming fields only, category refused, empty treatment filled, existing treatment refused with `treatment_change_not_allowed`, closed journey refused, stale `version` 409); **permissions**: each of the eleven codes on its routes, the role defaults (admin and doctor start, edit, complete, discontinue and reopen; reception, procedure staff and manager refused 403 on complete, discontinue and reopen; procedure staff add notes; reception cannot), a role granted `journeys.close` alone completes but cannot discontinue; **own journeys**: a doctor without `journeys.view_all` gets 404 on another doctor's journey for every read and write route; **switch**: off at one branch, every write route there answers 409 `journeys_disabled` and every read answers, while another branch with the switch on is unaffected, and the organisation value applies to a branch without an override; two simultaneous status changes give one result and one conflict (two sessions); notes append only, refused on a closed journey; no `DELETE` route; the audit row of a note masks its text; migration up and down (two flags, four tables, the foreign key and its guard); data dictionary test; `tests/test_permissions_declared.py`, `tests/test_settings_registry.py` (the branch-scoped entry) and `tests/test_masters_framework.py` green with the new codes, settings and fields |
| T2 | `tests/test_journey_link.py`: AC-APT-03. A type with `needs_journey` cannot be booked, booked and arrived, or rebooked without a journey (422 `journey_required` naming `journey_id`). It books with an Active journey of the patient. A journey of another patient, of another branch, of a branch not held, of another organisation, of another doctor for a user without `journeys.view_all`, On hold, Completed or Discontinued is refused with its code. An optional type books with and without a journey. A new patient with a type that needs a journey answers `journey_required` and takes no patient number. Reschedule: an old unlinked appointment of a needs-journey type requires a journey and is then linked; a linked appointment keeps its link, refuses a different one, and refuses a move while its journey is On hold. Cancel, arrive and close-missed of an old unlinked appointment still work. A booking and a close racing (two sessions, both orders) give either a booked appointment against an Active journey or `journey_not_active`, never a booking on a closed journey. With `journeys.enabled` off at the branch: a needs-journey type books without a journey exactly as F-08 does today, a `journey_id` is refused with 409 `journeys_disabled`, and a linked appointment reschedules with its link untouched. **The F-08 suites** `test_appointments_booking.py`, `test_appointments_arrival.py`, `test_appointments_missed.py`, `test_appointments_schedule.py` and `test_isolation_appointments.py` run and stay green, with only the deliberate changes listed below |
| T3 | `tests/test_journey_rules.py` adds `progress`, `number_sessions` and the session moves (no database): only `completed` sessions count; attended, undone, and booked, cancelled, rescheduled and missed appointments never count; no plan gives the count only; a count above the plan is kept; last visit is the latest arrived appointment or completed session; next visit is the earliest Scheduled whose slot has not ended, and is empty when none; numbering follows date, then completion time, then id, and closes up after an undo. `tests/test_journey_sessions.py`: an arrival (and book and arrive) of a linked counting type creates one attended session and a `session_attended` event and leaves progress unchanged; an unlinked or non-counting arrival creates none; a repeated arrival creates no second session; arrival on an On hold or closed journey, and with the switch off, still succeeds and records the session; complete raises progress, writes `session_completed`, needs an Active journey (409 `journey_not_active`), refuses a stale `version` and a completed session (`session_move_not_allowed`), and replays with one `Idempotency-Key`; record without an appointment needs `journeys.edit` (procedure staff refused 403), a date not in the future, and counts; undo needs `journeys.edit` and a reason, returns an appointment session to attended and a manual one to undone, lowers progress, keeps a `session_undo` note masked in the audit row, and is refused on a closed journey; a completion and a close racing (two sessions, both orders); the switch off refuses complete, record and undo with `journeys_disabled`; **the F-08 suite** `test_appointments_arrival.py` runs and stays green unchanged |
| T4 | `tests/test_journey_reads.py`: AC-TRT-01 (two journeys of one patient give two cards, each with its own completed count and next visit); card order Active, On hold, Completed, Discontinued; AC-TRT-03 (a journey's timeline holds its own events, sessions and its linked appointments' events, never another journey's, never a note text); the timeline without `journeys.notes.view` has no `note_added` event and no `note_id`, and without `journeys.sessions.view` no session event; the detail without `journeys.notes.view` has no notes; the sessions route refused 403 for reception; the Treatments list filters and counts, the patient name only with `patients.view`; a doctor without `journeys.view_all` sees only their own journeys on cards, list and picker, a user with it sees all at their branches; the picker lists Active journeys only and is empty with the switch off; every read answers with the switch off. `tests/test_isolation_journeys.py`: every route of the module from the route table has an organisation case, a branch case and an own-journey case; another organisation's and branch's journeys answer 404 |
| T5 | Vitest `features/journeys/*.test.tsx`: the panel cards (two cards with their own progress and next visit; empty, loading and error states); the journey view (sessions with numbers, notes, timeline, Load more); a receptionist sees no Complete, Discontinue or Reopen button, no notes and no sessions list; the doctor's Start, Edit, Hold, Resume, Complete and Discontinue (outcome required, Scheduled appointments and awaiting sessions listed) and Reopen (reason required) dialogs; Mark completed for procedure staff, Record a session and Undo (reason required) for the doctor; with the switch off, the read-only note and no action buttons; the Treatments list filters. `features/appointments/appointments.test.tsx`: the Journey field (required for a needs-journey type, "No journey" for an optional type, hidden for a new patient and with the switch off; a refusal named on the field); reschedule of an unlinked needs-journey appointment. `ProgressBar`, `JourneyCard` and `Timeline` in `components.test.tsx`, the gallery and `look.test.ts`. Playwright `e2e/journeys.spec.ts` at desktop width: a doctor starts two invented journeys; reception books a needs-journey type with the picker, is refused without it, and marks arrival; the journey shows "1 attended, awaiting completion" and "0 of 6 sessions"; procedure staff mark it completed and it shows "1 of 6 sessions" and "Session 1"; the doctor closes one journey with a Scheduled appointment listed, and reopens it; reception has no Close button. Screenshots with `E2E_SCREENSHOTS` beside the prototype's patient profile journey cards and booking dialog |

**Deliberate changes to F-08 tests (PRD Must include; the only ones):**
1. `test_appointments_schedule.py` line 228, which asserts that `journey_id` has no foreign key,
   becomes an assertion that the key to `treatment_journey` exists.
2. `test_appointments_booking.py::test_a_follow_up_type_without_a_journey_is_accepted` becomes "a
   type without the needs-journey flag books without a journey". Its new counterpart in
   `test_journey_link.py` books a flagged type and is refused without one.
3. `appointments.test.tsx` fixtures gain `journey: null`, `journeys_enabled` and the two type flags.
   The existing assertions are unchanged.

Every other F-08 test stays unchanged, the arrival tests included: their appointments are unlinked,
so arrival writes no session. Following the Product Owner's A6 decision, the full backend suite runs
once per Feature, after the last integration, not per task. Vitest and the desktop browser tests run
at Feature Verify and in CI.

## Material scope

- `backend/app/modules/journeys/` (new: `__init__.py`, `models.py`, `rules.py`, `access.py`,
  `link.py`, `sessions.py`, `service.py`, `routes.py`, `schemas.py`)
- `backend/alembic/versions/<date>_<rev>_f_10_treatment_journeys.py` (new)
- `backend/app/main.py` (router), `backend/app/models/registry.py` (models)
- `backend/app/core/permissions.py` (eleven codes, defaults, module title)
- `backend/app/modules/settings/catalogue.py` (three new entries, one branch-scoped;
  `patients.page_size` help text)
- `backend/app/modules/masters/models/lists.py` and `masters/catalogue.py` (the two flags)
- `backend/app/modules/appointments/models.py` (the foreign key, the index, the comment),
  `service.py` (`check_link` calls in `book` and `reschedule`; the `sessions.on_arrival` call in
  `_arrive_row`; `journey` in answers; type flags and `journeys_enabled` in `options`), `schemas.py`
  (`journey_id` on `AppointmentIn` and `RescheduleIn`)
- `backend/app/modules/patients/service.py` (`doctor_at_branch`, `text_condition`; no behaviour
  change)
- `backend/app/modules/audit/activity.py` (table labels)
- `backend/app/devdata/synthetic.py` (invented journeys with sessions and two flagged appointment
  types)
- `backend/tests/` (the files above; the two deliberate F-08 test changes)
- `Docs/DATA_DICTIONARY.md` (regenerated)
- `frontend/src/features/journeys/` (new), `frontend/src/features/reception/PatientSummary.tsx`
  (the Journeys section), `frontend/src/features/appointments/` (`BookingDialog.tsx`,
  `AppointmentDialog.tsx`, `MissedTab.tsx` rebook pre-fill, `appointmentsApi.ts`,
  `appointments.test.tsx`), `frontend/src/app/App.tsx` (routes),
  `frontend/src/components/layout/menu.ts` (one entry), `frontend/src/components/ui/ProgressBar.tsx`,
  `JourneyCard.tsx`, `Timeline.tsx`, `frontend/src/features/dev/GalleryPage.tsx`,
  `frontend/src/components/components.test.tsx`, `frontend/src/styles/theme.css` (card and
  progress look only), `look.test.ts` if it lists parts
- `frontend/e2e/journeys.spec.ts` (new)
- At Verify: `Docs/codebase-state.md`, `Docs/Architecture.summary.md` (Modules, Treatment journeys
  data paragraph, the lock order with the journey and session rows, the first branch-scoped setting,
  Runtime owners), `Docs/glossary.md` (Treatment journey, Session, Attended, Completed session,
  Progress, Needs a journey), `Docs/invariants.md` if a new rule is stated, `Docs/MASTER-PRD.md` (new
  version: F-10 task statuses, AC-APT-03 delivered here, the creation path from the patient now and
  from the consultation in F-09, the progress rule (completed sessions; F-13 records completions
  from procedures), D-11 and REQ-TRT-006 changed to doctors and administrators, tables
  `journey_session` and `journey_event`, the eleven permissions with their defaults, the settings
  with the branch override of `journeys.enabled`), `Docs/features/62/ledger.md`

## Estimate

### Effort

Calibrated on measured actuals of **F-08 (#55)**, the newest High-Risk feature, from its ledger:
- Each of the four tasks took 43 to 45 min elapsed from lane start to integration, apart from T4's
  usage-limit wait. Agent compute was about 41, 41, 43 and 28 min, about 2.6 h in total, against an
  approved P50 of 4.75 h.
- One correction round, on T2, took about 5.5 min.
- The full backend suite took 37.8 min. Verify agents took about 82.5 min.

F-10 was first sized smaller than F-08 (four tasks, P50 3 h compute). The Product Owner decisions of
2026-12-19 add a fourth table with its own moves and three routes, a second change to merged F-08
code (arrival), eleven permission codes in place of three with an own-journeys rule on every route,
a branch-scoped read-only switch, permission-filtered reads, and more screen states. It is now about
F-08's size. The work is split into five tasks so that the arrival change sits in a task of its own.
Its P50s sit at F-08's actual per-task time plus a margin for one correction round, not at F-08's
approved bands. The Master PRD's five tasks map as shown in the table; T05 (tests) is carried by
each task.

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 6.25 h | 11 h |
| Agent compute | 4 h | 7.5 h |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| T1 (F-10-T01, T02) Schema and migration (two appointment-type flags with the master fields, `treatment_journey`, `journey_note`, `journey_session`, `journey_event`, the `appointment.journey_id` foreign key with its guard), the eleven permissions, the three settings (one branch-scoped), `journeys.access` (switch and own-journey rule), `rules.py` (statuses, moves, start-date bound), the journey service writes (start, edit, hold, resume, complete and discontinue with the Scheduled list, reopen, notes, events), audit masking, invented data | 0.9 / 1.75 | 1.2 / 2.25 |
| T2 (F-10-T02; AC-APT-03) `journeys.link.check_link` in F-08's booking, book and arrive, rebook and reschedule; the shared journey lock in the documented order; the error codes; the own-journey filter; the switch-off path; the booking and close race; the two deliberate F-08 test changes; the F-08 suites green | 0.75 / 1.5 | 1 / 2 |
| T3 (F-10-T03; sessions) `journeys.sessions`: the attended session from F-08's arrival, complete, record without an appointment, undo; session events and the `session_undo` note; `rules.progress` on completed sessions and `number_sessions`; the completion and close race; the F-08 arrival suite green | 0.6 / 1.25 | 0.9 / 1.75 |
| T4 (F-10-T03; reads) The timeline merge and its permission filter; the reads (options, patient cards, picker, Treatments list, journey detail, sessions, timeline) with the own-journey rule; journey and type labels in F-08 answers; route-table isolation and own-journey tests; AC-TRT-01, AC-TRT-03 | 0.7 / 1.25 | 1 / 1.75 |
| T5 (F-10-T04) The Journeys section in the patient panel, the journey view with sessions, the dialogs (start, edit, hold and resume, complete, discontinue, reopen, note, the three session dialogs), the read-only state, Reception › Treatments, the Journey field in F-08's booking and reschedule dialogs; `ProgressBar`, `JourneyCard`, `Timeline` in the gallery; Vitest, desktop browser test and screenshots; AC-TRT-02 | 1 / 1.75 | 1.4 / 2.5 |

The critical path adds the full backend suite once (about 0.65 h) to the task sum (5.5 / 10.25 h).
Feature Verify and Release add about 1.5 / 2.5 h elapsed (F-08's Verify agents took about 82.5 min,
with repairs).

### Proof and validation cardinality

- **Configuration:** one: Python 3.12 with PostgreSQL 15 (the CI service and the local machine),
  Node 22.
- **Focused local tests per task:** as in *Testing*. T2 also runs every F-08 appointment test file,
  because it changes F-08's booking path; T3 runs the F-08 arrival file, because it changes arrival.
- **Concurrency tests:** two real sessions on `renew_test` (threads), not mocks, for two status
  changes, for a booking against a close and for a session completion against a close, as in F-08.
- **Largest expensive node:** the full local backend suite, about 40 min (F-08: 37.8 min), once per
  Feature (A6). The CI `Backend` job takes about 5 min.
- **Intermediate remote proof:** no `dia-ci-full` run is needed.
- **Feature-close integration:**
  - the full backend suite once, with the F-06 and F-08 suites green apart from the two listed
    changes;
  - Vitest;
  - Playwright at desktop width, with screenshots beside the prototype's journey cards and booking
    dialog, shown to the Product Owner before merge (tablet in the later pass; mobile web paused).
- **Mandatory selected CI at PR readiness:** `CI` / `Backend` and `CI` / `Frontend` green at the
  exact head.

### Confidence and unknowns

MEDIUM. Unknowns:
- the Open architecture decision still marked for the Product Owner (16 below: who undoes and
  records a session); decision 17 (arrival while the switch is off) is decided;
- the first branch-scoped setting in the catalogue: the F-03 registry, service and settings screen
  support it, but no feature has used it yet, so the Admin › Settings branch target may need a small
  fix;
- a journey saved without a treatment (setting off) and edited once the setting is on: the edit must
  fill the treatment (decided by the Product Owner), and an existing treatment is never changed;
- whether reviewers want the journey's branch rule (`journey_other_branch`) relaxed for patients
  treated at two branches; only one branch exists today;
- how many F-08 Vitest fixtures need the additive fields.

### Cheaper safe alternative

Journeys, the AC-APT-03 rule and completed sessions, without the clinic-wide Treatments list, the
edit route, the Reopen action, sessions recorded without an appointment and the undo; the timeline
shows journey events only, without the linked appointments' events; the switch hides journeys
instead of keeping them read-only. P50 2.75 h / P90 5 h compute. It is not chosen:
- it leaves PRD requirements 3a, 9, 13 (REQ-TRT-005), 15 and 22 unmet;
- it goes against the Product Owner's reopen, session and switch decisions.

Buying is not applicable (see Build / Reuse / Buy).

### Actuals and forecast

Not applicable yet: no task is past Ready.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-62-1` | After the master load brings the clinic's own appointment types (F-05 run, value maps reviewed), the clinic administrator ticks "Needs a journey" on the follow-up and treatment-session types and "Counts as a session" on the session type in Admin › Masters; until then no real type requires a journey or records a session | Product Owner, clinic administrator | open | deployment |

## Execution recommendation

Run the five tasks one at a time: T1 → T2 → T3 → T4 → T5.
- T2 needs T1's journey table, flags, access checks and status rules to check a link.
- T3 needs linked appointments (T2) for attended sessions, although its unit tests need none.
- T4 needs sessions (T3) for progress and the timeline.
- T5 needs the whole API.

T1, T2 and T3 get the Opus reviewer: T1 for the rights, the own-journey rule and the migration, T2
and T3 because each changes merged F-08 code (booking, then arrival). T4 and T5 fit the Sonnet lane
under the approved mixed-model rule. Implementation can start once the planning package is approved:
`EXT-62-1` blocks only deployment.

## Open architecture decisions

These are recommendations for the planning review. Items marked **PO** go beyond or settle a conflict
inside the PRD and need the Product Owner's explicit decision.

**Decided by the Product Owner at the tech spec (2026-12-19):**
- **Decision 4 (revised):** eleven granular codes replace `journeys.manage` and the earlier
  `journeys.close` meaning: `journeys.view`, `view_all`, `create`, `edit`, `close`, `cancel`,
  `reopen`, `notes.view`, `notes.create`, `sessions.view`, `sessions.complete`, with the defaults of
  the permissions table. Create and edit stay with the Doctor and the Organisation admin.
- **Decision 11:** a minimal `PATCH /journeys/{id}` for the doctor, start date and planned sessions,
  with `version` (stale answers 409) and an `edited` event, now needing `journeys.edit`.
- **Decision 13:** a setting `journeys.require_treatment` (organisation, bool, default on): on,
  starting or editing a journey needs a category and a treatment; off, only the category.

**Decided by the Product Owner after the design proposal was reviewed (2026-12-19):**
- **Decision 14, completed sessions:** a booked appointment never counts; an arrival of a linked
  counting type creates an attended session; the doctor or procedure staff mark it completed; only
  completed sessions count; cancelled, rescheduled and missed appointments never count; sessions are
  numbered per journey; a completed session may be recorded without an appointment by the doctor; an
  undo with a timeline event; F-13 later records completion from procedures. `counts_as_session` now
  means "an arrival creates an attended session on the linked journey".
- **Decision 5, visibility:** `journeys.view_all`, as F-08's `appointments.view_all`; without it a
  user sees and edits only journeys where they are the treating doctor. Defaults: admin, manager,
  reception and procedure staff hold it; doctors do not. Reception does not see notes
  (`journeys.notes.view`). Co-treating, assigned and visiting doctors and time-limited sharing go to
  F-19.
- **Decision 18, close rights:** complete, discontinue and reopen are granted by default to doctors
  and administrators, changing D-11 and REQ-TRT-006; the Master PRD version at Verify records it.
  Reception still has no Close.
- **Decision 3 (revised), the switch:** organisation setting with a branch override; off makes the
  branch's journeys read-only (writes and journey-linked bookings refused with 409
  `journeys_disabled`, the AC-APT-03 rule not applied, nothing deleted), through one central server
  check mirrored on the screens.
- **Decision 1 (confirmed):** keep the two independent flags `needs_journey` and
  `counts_as_session`, both off by default, with an optional link for every other type.

The other decisions below remain recommendations.

| Question | Recommendation | Decision |
|---|---|---|
| 1. How a type is marked "needs a journey" and "counts as a session" (PRD open item 1) | Two boolean columns on `appointment_type`, `needs_journey` and `counts_as_session`, default `false`, declared as `bool` fields on the `appointment-types` master. The generic form, list, Excel template and import show them with no screen code: one migration and two catalogue lines. **Migration defaults:** every existing row gets `false`. `develop` has no "follow-up" or "treatment session" value: the only locked type is `consultation`, and the clinic's types arrive by the F-05 value maps. Nothing is matched by name (inv#9). The administrator ticks the real types after the master load (`EXT-62-1`), and invented data seeds two flagged types. Alternative: declare two new locked system values `follow_up` and `treatment_session` with the flags on. It works on day one without an administrator step, but it fixes two names in code and they could never be renamed or deactivated (inv#19). | **Confirmed by the Product Owner (2026-12-19):** two independent flags, both off by default; `counts_as_session` means an arrival creates an attended session. |
| 2. The "link rule" of F-10-T01 and whether a linked appointment's treatment must match the journey (PRD open item 5) | The rule that an appointment needs a journey is the type flag of decision 1, not a journey column. Master PRD §12 4.7's "link rule" reads as D-35 / REQ-MIG-113's rule for linking **migrated** history (gap, same day, period, General care). F-22 adds it with its own migration, together with an origin `migration`; F-10 adds no `link_rule` column. There is no treatment match: an F-08 appointment carries no treatment, so the journey *is* the appointment's treatment (VR-020, AC-APT-03). | |
| 3. A Settings switch `journeys.enabled` (PRD req. 15) | Needed, under the CLAUDE.md rule, because the current application has no journeys. Default on, organisation value with a branch override (`scope="branch"`), area Consultation. Off: the branch's journeys are read-only; writes and journey-linked bookings answer 409 `journeys_disabled`; `check_link` applies no rule, so F-08 answers as today; nothing is deleted. One central check, `journeys.access.ensure_writable`. It is also the first-line rollback. | **Decided by the Product Owner (2026-12-19):** branch override, read-only when off. |
| 4. Permissions and role defaults (PRD req. 16) — **PO** | The eleven codes and defaults of the permissions table. | **Decided by the Product Owner (2026-12-19):** as in the permissions table; a deliberate difference from §3.2, recorded in the Master PRD version at Verify. |
| 5. Which journeys a doctor sees (PRD open item 3) | Own journeys unless `journeys.view_all`, as F-08. | **Decided by the Product Owner (2026-12-19):** `journeys.view_all`; doctors do not hold it by default; F-19 adds co-treating and sharing. |
| 6. Start-date bounds (PRD open item 2) | Past dates are allowed without a lower bound (care that began before the new system). Future dates are allowed up to `journeys.max_future_start_days` (organisation, default 30, 0 to 365) after today on the branch clock; beyond that, 422 `start_date_too_far`. The bound is one pure function. Alternative: no future start and no setting, which is simpler but stops a doctor planning a course that starts after a test result. | |
| 7. Closing with Scheduled linked appointments (PRD req. 12) | Warn and list, move nothing, as F-08 does for holidays and leave. The close dialog lists the Scheduled appointments (from the journey detail) and the attended sessions awaiting completion before the user confirms, and the close answer repeats the list. The appointments stay and remain visible in the day view and the timeline. A later reschedule of one is refused with `journey_not_active` until the journey is reopened, so reception cancels or asks the doctor. Hold behaves the same. Reopen keeps the start date, planned sessions and completed sessions (PRD open item 4). | |
| 8. The data model | `treatment_journey` (status, origin, close fields, `version`), `journey_note` (append-only, kinds `note`, `outcome`, `reopen`, `session_undo`, text masked in audit), `journey_session` (attended, completed or undone; one per appointment; `version`), `journey_event` (append-only timeline and status history), the foreign key and partial index on `appointment.journey_id` in a migration revising `e8a4d2c6f1b3`, guarded by a count of non-empty values. Progress and session numbers are **computed on read** by pure functions from the stored sessions: no second authority, and F-13 records into the same table. | |
| 9. The AC-APT-03 change to F-08's booking and reschedule | One function `journeys.link.check_link`, called after the type check and the patient lock and before `_take_slot`. It takes the journey row `FOR SHARE`, giving the order appointment → patient → journey → session → doctor-day → holiday → leave. Codes: 422 `journey_required`, `journey_other_patient`, `journey_other_branch`, `journey_change_not_allowed`, `invalid_value` (not visible); 409 `journey_not_active`, `journeys_disabled`. Reschedule keeps an existing link and requires one for an unlinked needs-journey appointment; cancel, arrival and the missed actions never check. Two F-08 tests change on purpose (listed under *Testing*); every other F-08 test stays green. | |
| 10. Screens and differences from the prototype (PRD open item 6) | Journeys section in the Reception patient panel; journey view at `/reception/treatments/:id` with sessions; Start, Edit, Hold/Resume, Complete, Discontinue, Reopen, Add note and the three session dialogs; the read-only state; **Reception › Treatments** as a menu entry after Appointments (`/reception/treatments`, `journeys.view`); the Journey field in F-08's booking and reschedule dialogs. New shared parts `ProgressBar`, `JourneyCard`, `Timeline`. Differences P1 to P11 above, for approval. | |
| 11. An edit route — **PO** | A minimal `PATCH /journeys/{id}` for doctor, start date and planned sessions of an Active or On hold journey, with an `edited` event. | **Decided by the Product Owner (2026-12-19):** minimal edit, as recommended (PRD req. 20), under `journeys.edit`. |
| 12. Branch of a linked journey — **PO** (minor) | The journey must be at the appointment's branch (`journey_other_branch`), reading PRD req. 11's "a journey of ... another branch ... is refused" literally. With one branch today this changes nothing. Alternative: allow any journey of the patient at a branch the user holds. | |
| 13. Is the treatment required when starting a journey? (PRD req. 21) — **PO** | A setting `journeys.require_treatment` (organisation, bool, default on). | **Decided by the Product Owner (2026-12-19):** configurable, default on. |
| 14. The session record (PRD req. 22, open item 7) | `journey_session` as in Contracts. The attended row is written by F-08's arrival in its transaction, never refusing it. Completion, recording and undo are separate routes with `version` and idempotency. Numbers are computed by `rules.number_sessions` (completed sessions in date order), not stored, so an undo or a late record needs no renumbering. | **Decided by the Product Owner (2026-12-19)** in outline (decision 14); the table shape and computed numbering are this spec's design. |
| 15. May a completed session stand without an appointment? | Yes, recorded by the doctor. Requiring an attended appointment would block sessions done before the new system, at an outside camp, or where the wrong type was booked, and F-13 will record completions from procedures that may have no appointment. The risk of an inflated count is held by a separate right (`journeys.edit`, not held by procedure staff), the "recorded without an appointment" label, the `session_completed` event with `source = manual`, the audit row, and the undo. Alternative: always link to an attended appointment, which is stricter but sends every such case to a back-dated booking. | |
| 16. Who records a session without an appointment and who undoes a completion — **PO** | `journeys.edit` (doctor and administrator by default), reading the Product Owner's "recorded by the doctor" and "undo ... a doctor"; procedure staff complete attended sessions but ask the doctor to record or undo. Alternatives: let `journeys.sessions.complete` also undo a completion the same user made; or add a separate code now (the Product Owner deferred session creation codes to F-13, which may move recording to its own code). | |
| 17. Attended session while the switch is off — **PO** (minor) | Arrival records the attended session even while the switch is off at the branch: it is part of recording the arrival, not a user's change to a journey, it never counts by itself, and skipping it would lose the fact for when the switch is back on. Completing it still needs the switch on. Alternative: write nothing while off, keeping "read-only" absolute. | **Decided by the Product Owner (2026-12-19, planning review S1):** record it. PRD requirement 15 names this as the one exception to the read-only rule. |

## Design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Master PRD CAP-07: REQ-TRT-001 to 006, BR-TRT-023 to 025, VR-032 to 036, AC-TRT-01 to 03, D-11 (changed by the Product Owner on 2026-12-19), D-33; REQ-APT-007, VR-020 and AC-APT-03 (moved from F-08); §3.2 Treatment journeys permissions (changed by the Product Owner); the definition and 2026-12-19 decisions in PRD #62. Hard boundaries: inv#2, inv#3, inv#4, inv#5, inv#6, inv#11, inv#14, inv#16, inv#19, inv#21, inv#22, inv#25. These are implementation preferences, not blockers: the 999 cap on planned sessions, the 30-day default of the start-date setting, the three new shared parts (inv#13 requires shared parts), computed session numbers, and decisions 16 and 17 (for the Product Owner). |
| **2. Current runtime owner(s)** | Journeys and sessions: none (no table, route or screen on `develop`). `appointment.journey_id`: built-but-unwired (a plain id, always empty, no foreign key; `STUB(F-10)`). The REQ-APT-007 rule: no owner; F-08 accepts any type without a journey (`test_a_follow_up_type_without_a_journey_is_accepted`). Arrival: live in F-08 (`_arrive_row`), writes nothing to a journey. Appointment types: live in F-04, with no flags. Treatment categories and treatments: live in F-04, read by nobody for journeys. The patient panel: live in F-06, with a comment that treatments join it with F-10. Branch-scoped settings: supported by F-03, used by no entry yet. The setting `migration.journey_gap_days`: declared, Later stage (F-22). The current application: reference only, not read (inv#8). |
| **3. Relevant historical evidence** | F-08 tech spec: AC-APT-03 deferred here, the lock order, the shared-lock pattern for holidays and leave, "warn and list, move nothing" for clashes, and `appointments.view_all` with `visible_doctor_ids` for own-column visibility. F-06 Verify R1: lock the patient row before writes that depend on its open state. F-04: locked values cannot be renamed or deactivated (inv#19), which argues against locking follow-up and session types. D-35 / REQ-MIG-113: migrated journeys are formed by a linking rule, which explains §12's "link rule". |
| **4. Prior failure / superseded approach** | (a) The prototype refuses follow-ups and sessions by comparing the type's **name** with "Follow-up" and "Treatment session", and lets On hold journeys be picked: a renamed or migrated type silently escapes the rule. (b) The prototype stores `done` on the journey and increments it in the procedure screen: a second count that drifts from the records. (c) F-08 kept the journey link optional and accepted follow-ups without one, which this feature supersedes. (d) This spec's first version counted an Arrived appointment as a done session, which the Product Owner replaced: arrival is attendance, not a completed treatment. |
| **5. Why this design does not repeat it** | The rule reads a master flag, so a renamed type keeps its rule and a migrated type gets it when the administrator ticks it. The picker and the server both refuse non-Active journeys. Progress is computed on read from stored session rows by one function, so there is no counter to drift, an arrival never counts by itself, and F-13 records into the same table. F-08's optional link is replaced by `check_link` in the same transaction as the booking, under a shared row lock. |
| **6. Responsibility-boundary test** | There is no probabilistic component. Each user meaning has one authority: allowed moves and who may make them (`journeys.rules.MOVES`, `SESSION_MOVES`); whether journeys may be changed at a branch (`journeys.access.ensure_writable`); which journeys a user sees (`journeys.access.visible`); whether an appointment needs and has a valid journey (`journeys.link.check_link`); attended sessions from arrival (`journeys.sessions.on_arrival`); progress, last and next visit (`journeys.rules.progress`); session numbers (`journeys.rules.number_sessions`); timeline order and filter (`journeys.rules.merge_timeline`, `filter_timeline`); the start-date bound (`journeys.rules.start_date_ok` with the setting); slots and booking (F-08, unchanged); access (`require` per route); scoping (`scoped`); change history (audit hook). The screens show and ask; they never recompute. |

**Responsibility classification**

| Responsibility | Class |
|---|---|
| Progress, session numbers, last and next visit, cards, Treatments list, timeline | RECONSTRUCTION / MECHANICS |
| The attended session written on arrival | MECHANICS |
| Starting a journey, choosing its treatment and plan, holding, closing with an outcome, reopening, writing notes, completing, recording and undoing sessions, picking the journey for a booking | REASONING (the doctor's, procedure staff's or receptionist's judgement) |
| Scoping, permissions (close, discontinue and reopen rights; own journeys), the read-only switch, the AC-APT-03 link rule, status and session moves, idempotency, stale copies, no deletion, note-text masking | HARD ENFORCEMENT |

**Displaced owners**

| Owner | Disposition |
|---|---|
| `appointment.journey_id` (plain id, `STUB(F-10)`) | REUSE / MODIFY: gains its foreign key and index; F-08 now writes it |
| F-08's "a follow-up type without a journey is accepted" behaviour | REPLACE: by the needs-journey flag; the test is renamed to the unflagged case |
| F-08's `book` and `reschedule` | REUSE / MODIFY: one call to `check_link`; slot, overbooking and arrival rules unchanged |
| F-08's `_arrive_row` | REUSE / MODIFY: one call to `sessions.on_arrival`; its answers and refusals unchanged |
| `AppointmentType` master (no flags) | REUSE / MODIFY: two flag columns and fields |
| `patients/service._doctor_at`, `_text_condition` | REUSE: given public names, behaviour unchanged |
| The patient panel's "Treatments join this panel with F-10" comment | REPLACE: by the Journeys section |
| Prototype name-matched follow-up rule and stored `done` count | RETIRE |
| This spec's earlier "an Arrived appointment counts as done" rule | RETIRE: replaced by completed sessions (Product Owner, 2026-12-19) |

**Historical mechanisms**

| Mechanism | Principle it protected | Protected now by | Disposition |
|---|---|---|---|
| Prototype rule "Follow-ups and sessions must be linked to a treatment" | No follow-up or session without a course of care | REQ-APT-007, AC-APT-03, `check_link` | REPLACE (flag-driven, server-enforced) |
| Prototype `done` count incremented in the procedure screen | A session counts once it is carried out | `journey_session` completed rows, `rules.progress` | REPLACE (stored sessions, computed count) |
| F-08's warn-and-list for holiday clashes | Staff, not the system, decide what happens to booked patients | PRD req. 12, the close answer's `scheduled` list | REUSE |
| F-08's `appointments.view_all` own-column rule | A doctor sees their own work unless granted more | `journeys.view_all`, `journeys.access.visible` | REUSE (same shape) |
| D-35 linking rule for migrated history | Migrated sessions land in sensible journeys | REQ-MIG-113 (F-22) | DEFER: F-22 adds `link_rule` and the origin `migration` when it loads history; the evidence that promotes it is F-22's load design |

---

*Frozen revision: <commit SHA, filled in once the planning package that binds this spec is approved
by the one planning `dia-decision`>.*
