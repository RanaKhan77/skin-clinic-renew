# Technical Specification — F-08 Appointments (#55)

*Based on the PRD: `Docs/features/55/PRD.md` @ `de2a119`.*

Canonical documents read at `develop` `6521746` (this worktree, branch `feature/F-08-appointments`):
`Docs/Architecture.summary.md` (*Components*: Modules, Command line, Operations, Screens; *Request
path*; *Data and integrations*: Settings, Number series, Master data, Patients and visits,
Concurrency of patients, Dates are the branch's, Error shape and logging, Free text; *Runtime
owners*), `Docs/invariants.md`, `Docs/glossary.md`, `Docs/codebase-state.md`. Code read on the same
commit: `masters/doctors.py` and `masters/models/doctors.py`, `masters/models/lists.py`
(`AppointmentType`), `patients/` (all five files), `settings/catalogue.py` and `registry.py`,
`core/` (permissions, scoping, versioning, idempotency, errors, request context),
`notifications/kinds.py` and `service.py`, `audit/service.py` and `activity.py`, `cli.py`,
`ops/backup.py`, the root `README.md` (backup schedule), `docker-compose.yml`,
`frontend/src/features/reception`, `frontend/src/components/ui`, the gallery, and the prototype
`Renew-Prototype.html` (`PAGES.appointments`, `ACT.book`, `ACT.apptMenu`, `ACT.apptSet`, the
Follow-ups missed tab). Alembic head on `develop`: **`c7e1a9d4b2f6`** (F-05).
Applicable invariants: inv#1, inv#2, inv#3, inv#4, inv#5, inv#6, inv#7, inv#8, inv#9, inv#11,
inv#13, inv#14, inv#15, inv#16, inv#17, inv#18, inv#19, inv#21, inv#22 (inv#22: a closed duplicate
cannot be booked or arrived; its appointments stay on it).

## Architecture

F-08 adds one back-end module, `backend/app/modules/appointments/`, in the existing pattern of one
folder per business area, one command-line command (`mark-missed`), one scheduler sample file per
platform, and one screen folder, `frontend/src/features/appointments/`. F-01 to F-06 and F-21 keep
their behaviour. F-08 adds entries to their declaration points (permissions, settings catalogue,
activity-history labels, menu, gallery). It makes one refactor inside `patients/service.py` that
does not change behaviour: `register` is split into reusable steps (Open architecture decision 1).

**Request path (unchanged).** Screen → `lib/api.ts` → route with its one declared rule (inv#3) →
`appointments/service.py` → `scoped(...)` query (inv#2) → PostgreSQL. Each write runs in one
transaction with its audit rows (session hook, inv#6). Creates and status actions go through
`core/idempotency.run_once` (inv#11). Changes to an existing row also carry `version`
(`core/versioning.check_version`, inv#11).

**Module layout.**

| File | Responsibility |
|---|---|
| `appointments/models.py` | `Appointment`, `AppointmentEvent`, `BranchHoliday`, `DoctorLeave` (tables below) |
| `appointments/rules.py` | Pure functions, no database (inv#9 unit-tested directly): the slot grid from timings, slot length resolution, blocked periods (holiday, leave), "slot is past", the status moves table, and the missed cut-off for each mode. One semantic authority for each |
| `appointments/service.py` | Reads (options, day view, slots, appointment with events, arrived today, missed list, needs attention, holidays, leave), writes (book, book and arrive, reschedule, cancel, arrive, close a missed appointment, holiday and leave add, edit, deactivate, reactivate), `effective_status` |
| `appointments/missed.py` | The `mark-missed` job: lock, candidates, cut-off, status move, events; called only by the command line |
| `appointments/routes.py` | The routes below, each with one declared access rule |
| `appointments/schemas.py` | Pydantic request and response shapes (free text refuses control characters, as `patients/schemas.py`) |

**Slots from weekly timings (PRD req. 1; REQ-APT-001, REQ-APT-009, D-07).**
`rules.slots_for(timings, date, default_minutes)` takes the doctor's active `doctor_schedule` rows at
the branch and returns the slot list for that date:
- A timing applies on a date when `weekday` equals the date's weekday (0 Monday, F-04's convention).
  It must also lie within `valid_from` and `valid_to`, where an empty bound is open. F-04 refuses
  overlapping rows (422 `schedule_overlap`), so the timings that apply never overlap.
- The slot length for a timing is `doctor_schedule.slot_minutes`, else `doctor.slot_minutes`, else
  the setting `appointments.slot_minutes` (default 15). This is the F-04 column comment's chain, in
  one function, `rules.slot_length`.
- Without a break, slots start at the timing's start and step by the slot length. A slot `[s, s+L)`
  is offered only if `s+L <= end`. With a break, the grid runs from the start up to the break, then
  restarts at `break_end`. A slot that would overlap the break is not offered. So a date outside
  every timing, inside a break or past the last slot has no slot.
- Slot times are local times of the branch's time zone. A slot's UTC moment is the local date and
  time in `branch.time_zone`, else `org.time_zone`, through the same zone resolution as
  `patients/service.branch_today` (stored in UTC, inv#14).
- Each slot comes back with a state for the day view: `free`, `taken` (holds a Scheduled or Arrived
  appointment of the doctor), `past` (its end is at or before now on the branch clock), `holiday`, or
  `leave`. Taken and blocked slots still list the appointments in them.

**Holidays and leave (PRD req. 2 to 4).**
- A `holiday` is one date of one branch, with a name. It blocks every slot of every doctor at
  that branch that day.
- A `doctor_leave` is a doctor at a branch from `date_from` to `date_to`. It is for whole days, or,
  when `from_time` and `to_time` are given, for that part of the day. Part-day leave covers one date
  only (`date_from = date_to`). Leave blocks every slot that overlaps it.
- Both are added, edited (with `version`), deactivated and reactivated. Neither is ever deleted
  (inv#5): there is no `DELETE` route, and a test reads the route table.
- One active holiday per branch and date (partial unique index). Overlapping active leave for one
  doctor and branch is refused (422 `leave_overlap`, checked in the service under the doctor-day
  lock below).
- **Clashes.** A save that covers days holding Scheduled appointments still succeeds. The response
  lists the clashing appointments (id, patient, doctor, date, time) and nothing changes on them.
  `rules.blocked_by(appointment, holidays, leave)` is the one test of "this appointment falls in a
  blocked period". It serves the save response, the day view's clash mark and the **Needs
  attention** list. Each appointment stays on that list until it is rescheduled, cancelled or
  arrived, or the holiday or leave is deactivated. Nothing is moved, cancelled or messaged
  automatically.

**Booking (PRD req. 5, 10, 11, 13, 16, 17, 18; AC-APT-01).** `POST /appointments`
(Idempotency-Key) runs these checks in one transaction:
1. *Branch*: `branch_id` (default the active branch) is an active branch the actor holds. Another
   organisation's branch, or one the actor does not hold, answers 404. A branch of kind
   `outside_location` answers 409 `outside_location`, with the message "Appointments are made only at
   clinic branches." (REQ-LOC-007).
2. *Patient*: either `patient_id` or `new_patient`, exactly one of them.
   - `patient_id`: the patient must be visible (`patients.service.get_visible`), open and active (the
     F-06 check, made public as `patients.service.check_open`): 409 `patient_closed` or
     `patient_inactive`.
   - `new_patient`: the patient fields of F-06. They go through `patients.service.prepare_patient`
     and `insert_patient` (Open architecture decision 1), so the required fields, the mobile rule,
     the duplicate check (409 `possible_duplicates` with the list until `confirm_new`) and the
     `patient` number series (inv#17) are F-06's own code. Registering a patient also needs
     `patients.manage`; without it the service answers 403.
3. *Doctor*: active, with an active `doctor_branch` link at the branch (422 `doctor_not_at_branch`,
   F-06's message).
4. *Type*: `appointment_type_id` is an active appointment type of the organisation (inv#19). An
   inactive value is refused with 422 naming the field.
5. *Source*: one of `walk_in`, `phone`, `website`, `whatsapp`, `other` (Open architecture
   decision 9). *Note*: optional, at most 500 characters.
6. *Slot*: under the doctor-day lock (below), `date` and `start_time` must be the start of a slot
   that `rules.slots_for` offers that day (422 `not_a_slot`, field `start_time`).
   - The slot must not be past: refused when the slot's end is at or before now on the branch clock
     (422 `time_past`). So the current slot can still be booked, which is the walk-in case of PRD
     req. 10.
   - The slot must not be blocked: 422 `slot_blocked`, with the holiday's or the leave's kind.
   - The slot must not be taken. A slot holding a Scheduled or Arrived appointment of the doctor
     answers 409 `slot_taken`, message "Slot taken", with `details.can_overbook`.
   - `can_overbook` is true when the setting `appointments.overbooking` is on **and** the actor holds
     `appointments.overbook`. A request with `overbook: true` then books the extra patient. With the
     setting off, or without the permission, `overbook: true` still answers `slot_taken`, and
     `can_overbook` is false. This covers each of the four combinations of AC-APT-01.
   - An overbooked appointment stores `overbooked = true`. Its `booked` event notes it. A dedicated
     audit event `appointment_overbooked` records the appointment, doctor, slot and the ids of the
     appointments already in it (inv#6, ids only).
   - **Cap.** The extra patients in one slot (rows with `overbooked = true` that are Scheduled or
     Arrived, same doctor and `starts_at`) are counted under the same doctor-day lock. When the count
     has reached `appointments.overbook_max_per_slot` (default 1, 1 to 5), the answer is 409
     `overbook_limit`, message "No more patients can be added to this slot", with `details.limit`.
     `can_overbook` is false once the cap is reached.
7. *Write*: insert the appointment with status `scheduled`, `starts_at`, `ends_at = starts_at +
   slot length`, `local_date` (the branch date), and an empty `journey_id` (PRD req. 18). Add the
   `booked` event.
8. *Book and arrive* (`arrive: true`, walk-in): allowed only when `date` is today on the branch
   clock (422 `arrive_today_only`). It runs the arrival below in the same transaction.

**Double booking under concurrency (PRD req. 11 and 23; inv#11).**
- Every booking and every reschedule takes a transaction advisory lock on a hash of `(organisation,
  doctor, local date)`. The key is worked out as in `patients/service.lock_mobile`, so no value goes
  to the database as text. The lock is taken before the slot check, so two requests for the last
  free slot run one after the other: the second one sees the first booking and answers `slot_taken`.
- A partial unique index on `(doctor_id, starts_at) WHERE status IN ('scheduled','arrived') AND NOT
  overbooked` is the backstop. A race past the lock fails on the index, and `_flush` (F-06 pattern)
  maps it to 409 `slot_taken`, never to the database's message (inv#21).
- An exclusion constraint (`btree_gist`) was considered and rejected: it needs an extension and
  CREATE rights (see Build / Reuse / Buy). The overlap check runs under the lock instead. It also
  covers slots of different lengths after a timing change.

**Statuses and moves (PRD req. 6; REQ-APT-008, BR-APT-015).**
- `rules.MOVES` lists the allowed moves: `scheduled → arrived | cancelled | missed`. No other move
  exists.
- `completed` is accepted by the column's check constraint so that F-09 can set it. No F-08 code
  path writes it, and a test asserts that F-08's code never assigns `completed`.
- A refused move answers 409 `appointment_not_scheduled`, naming the current status.
- Reschedule is an event, not a status.
- A missed appointment is rebooked as a new appointment with `rebooked_from_id` set to the missed
  one.

**Show on read and the cut-off (PRD req. 15; AC-APT-04; Product Owner "Job + show on read").**
`rules.missed_cutoff(mode, minutes, morning_time, appointment, last_timing_end, zone)` returns the
cut-off moment (UTC) of one appointment:
- `end_of_day` (default): the end of the doctor's last timing that applies on the appointment's date
  at its branch (`rules.slots_for`'s timings). If the appointment ends later (an overbooked
  appointment, or timings changed after booking), the cut-off is the appointment's end. With no
  timing that day, it is also the appointment's end. "The end of the clinic day" is defined per
  doctor and branch, never as a clinic-wide closing time.
- `minutes_after_slot`: the appointment's `ends_at` plus `appointments.missed_after_minutes`
  (default 30; 0 means the slot's end).
- `next_morning`: the next calendar day after `local_date`, at `appointments.missed_morning_time`
  (default 09:00) on the branch clock.

`service.effective_status(appointment, now)` returns `missed` for a stored `scheduled` appointment
whose cut-off has passed, and the stored status otherwise. Every read (day view, appointment
details, missed list, arrived today, needs attention) shows the effective status, with
`missed_pending: true` while the job has not stored it yet. Writes use the same function:
- arrival, reschedule and cancel of a Scheduled appointment past its cut-off are refused with 409
  `appointment_missed`;
- a missed appointment is rebooked instead.

The screen, the job and the write rules therefore share one cut-off rule (one semantic authority).

**The missed job (PRD req. 15; REQ-APT-011, BR-APT-014, D-31).** `python -m app.cli mark-missed`
(plain Python, the same on Windows and Ubuntu, no external service) calls `missed.run(now=None)`:
1. It opens one session and transaction and takes `pg_try_advisory_xact_lock(<ns "MM">, 0)`.
   - If another run holds the lock, it prints "Another mark-missed run is in progress; nothing done."
     and exits 0. Overlapping runs never both work.
   - The lock is transaction-level, so PostgreSQL releases it at commit or rollback. No lock outlives
     the run on a pooled connection (the lesson of F-05 Verify D1).
2. For each active organisation, inside a savepoint, it acts as a system actor `Actor(user_id=None,
   organisation_id=org, all_branches=True)` set on `db.info["actor"]`, so the audit hook records a
   system action (user empty, shown as "System" in Activity history).
   - It selects `scheduled` appointments with `starts_at <= now`, `FOR UPDATE SKIP LOCKED`. A row
     locked by an arrival in progress is left to that arrival, and to the next run if the arrival
     fails.
   - It works out each appointment's cut-off with `rules.missed_cutoff`. Timings are read once per
     doctor, branch and date.
   - Each appointment past its cut-off is set to `missed`, with `missed_at = now`. The mapper's
     `version` column moves.
   - One `missed` event is written per appointment (`user_id` empty, `cutoff_at`).
3. It commits once. It prints, per organisation, the counts checked and marked (no names, inv#21).
   - An organisation that fails is rolled back to its savepoint and logged by error class only. The
     other organisations still commit, and the exit code is 1.
4. **"Runs once per cut-off" means idempotent per appointment.** The move Scheduled → Missed happens
   at most once, because:
   - only rows still `scheduled` are selected;
   - the row is locked when changed;
   - the run lock keeps two runs from overlapping.
   A second run finds nothing to do and writes no event. A late run (the server was off, a skipped
   tick) catches up on every appointment whose cut-off has passed, and the screens showed those as
   Missed on read in the meantime.
5. Options: `--dry-run` (counts only, rolled back) and `--now <ISO time>` (tests and catch-up checks
   only; refused unless `APP_ENV` is `development` or `test`).

**Scheduling the job (Product Owner decision: cron on Ubuntu, Task Scheduler on Windows).**
- **Windows (development machine):** a Task Scheduler entry every 15 minutes, added to the README
  beside the backup task. The log goes to the git-ignored `backend\var\log`:

  ```powershell
  schtasks /Create /TN "Renew mark missed" /SC MINUTE /MO 15 /F /TR `
    "cmd /c cd /d D:\clinic\skin_clinic\skin-clinic-renew\backend && .venv\Scripts\python.exe -m app.cli mark-missed >> var\log\mark-missed.log 2>&1"
  schtasks /Query /TN "Renew mark missed"     # /Run runs it now, /Delete removes it
  ```
- **Ubuntu server: cron.** A sample file `deploy/cron/renew-mark-missed` in `/etc/cron.d` format,
  with placeholders for the paths and the user (no systemd units are shipped):

  ```cron
  # Renew: mark appointments past their cut-off as Missed (F-08). Paths are fixed by F-23.
  SHELL=/bin/sh
  */15 * * * * <app-user> cd <app-dir>/backend && .venv/bin/python -m app.cli mark-missed >> <log-dir>/mark-missed.log 2>&1
  # When the API runs from the compose file instead, use this line in place of the one above:
  # */15 * * * * <app-user> cd <app-dir> && docker compose exec -T api python -m app.cli mark-missed >> <log-dir>/mark-missed.log 2>&1
  ```

  The README gives the same lines for a user crontab (`crontab -e`, without the user field):
  `*/15 * * * * cd <app>/backend && .venv/bin/python -m app.cli mark-missed >> <log> 2>&1`, and the
  compose variant `docker compose exec -T api python -m app.cli mark-missed`. It also gives the
  install steps (copy to `/etc/cron.d/renew-mark-missed`, owner root, mode 0644, fill in the
  placeholders, check with `grep CRON /var/log/syslog`). `-T` stops compose from asking for a
  terminal, which cron does not have.
- **Why cron is safe here:**
  - The job is idempotent, so a repeated or doubled tick changes nothing.
  - It catches up on its next run, so a run missed while the server was down is made good. Cron has
    no catch-up of its own, and none is needed: screens show Missed on read, so a skipped run costs
    nothing that the user sees.
  - The advisory lock means two runs that overlap never mark twice.
  - There is no state between runs.
- The interval (15 minutes) only decides how soon the *stored* status follows the cut-off. It is not
  a business rule. The fixed paths, the log location and installing the entry on the server are
  F-23's (`EXT-55-1`).

**Reschedule (PRD req. 8; REQ-APT-006, BR-APT-013).**
- `POST /appointments/{id}/reschedule` takes the Idempotency-Key and `{date, start_time,
  doctor_id?, reason?, overbook?, version}`.
- It locks the appointment row (`FOR UPDATE`, read afresh) and checks `version` (409 `stale_record`).
  The appointment must be Scheduled and not past its cut-off.
- It then takes the target doctor-day lock and runs booking checks 3 and 6 at the appointment's
  branch, leaving the appointment itself out of the taken test.
- It writes a `rescheduled` event with the old and new start, the old and new doctor, the user and
  the optional reason (at most 200 characters). The earlier times stay in the events, which the
  appointment dialog shows as its history.

**Cancel (PRD req. 9).** `POST /appointments/{id}/cancel` takes the Idempotency-Key and `{reason,
version}`.
- The reason is required free text (1 to 200 characters). A missing reason answers 422 `required`
  with field `reason`.
- The appointment must be Scheduled and not past its cut-off. Its status becomes `cancelled`, and a
  `cancelled` event holds the reason.
- The row stays and is readable (inv#5). It leaves the taken test, so its slot is free again.
- The day view lists the day's cancelled appointments under the grid.

**Arrival (PRD req. 12 and 14; REQ-APT-005, AC-APT-02).** `POST /appointments/{id}/arrive` takes the
Idempotency-Key and `{version?}`. In one transaction:
1. It locks the appointment row (`FOR UPDATE`, read afresh). If it is already `arrived`, it answers
   200 with the stored visit and slip (a repeated click, with or without the same key, opens one
   visit).
2. It refuses:
   - another status: 409 `appointment_not_scheduled`;
   - a date other than today on the branch clock: 422 `arrive_today_only`;
   - an appointment past its cut-off: 409 `appointment_missed`;
   - an appointment at a branch other than the actor's active branch: 409 `switch_branch`, with the
     message "Switch to the appointment's branch to mark arrival". F-06's `open_visit` opens visits
     at the active branch.
3. It calls `patients.service.open_visit(db, actor, patient_id, VisitIn(doctor_id,
   appointment_type_id))`, unchanged.
   - F-06 takes the OP number from the `visit` series (inv#17), the department (the doctor's), and
     the charges from `charges_due`. F-08 adds no charges rule.
   - Any refusal from `open_visit` (closed or inactive patient, doctor no longer at the branch,
     outside location, number in use) propagates with F-06's code and message. The transaction rolls
     back, so nothing changes.
4. It sets `status = arrived`, `arrived_at = now`, `visit_id` (unique), and writes an `arrived` event
   with the visit id.
5. It notifies the doctor through `notifications.service.notify(kind="patient_arrived",
   user_ids=<active users linked to the doctor (app_user.doctor_id)>, record_table="visit",
   record_id=visit.id, link="/reception/appointments?tab=arrived")`. The title is "Patient arrived:
   OP <number>", with no name in the notification row. With no linked user, nobody is notified.
6. The answer is `{appointment, visit, slip}`. The screen opens F-06's OP slip.

**Arrived today (PRD req. 14).** `GET /appointments/arrived?doctor_id=` returns, for the active
branch and today on the branch clock, the arrived appointments with their visit:
- arrival time, patient (name and number), OP number and appointment type;
- per doctor, oldest first.

It reads committed rows, so it shows an arrival at once (the screen refetches after arrival).
Visits opened without an appointment are not listed. Doctor › Queue (F-09) reads all visits.

**Missed list (PRD req. 15).** `GET /appointments/missed?from=&to=` lists, for the active branch,
appointments whose effective status is `missed` in the date range (default the last 7 days, at most
31), unless already rebooked or closed. Each row has patient, doctor, date and time, and
`missed_pending`. Actions:
- **Rebook** opens the booking dialog filled in from the missed appointment and books with
  `rebooked_from_id`.
- **Close** (the PRD's "Cancel"; see Open architecture decision 11) is `POST
  /appointments/{id}/close-missed` with a required reason. It writes a `missed_closed` event. The
  status stays `missed` (req. 6 forbids cancelling a missed appointment), and the row leaves the
  list. A Scheduled appointment that is missed only on read is first stored as Missed by the same
  code as the job, inside this transaction, so the event follows the status move.

**Doctors' own column (PRD req. 21).** `service.visible_doctor_ids(actor)` returns every doctor at
the branch when the actor holds `appointments.view_all`. Otherwise it returns only the doctor linked
to the actor's user (`app_user.doctor_id`), or none (Open architecture decision 3). The day view,
slots, arrived today, the missed list and appointment details all filter through it. An appointment
of a doctor the actor may not see answers 404, as for another branch.

**Patient fields in answers.** A patient's name and number appear in appointment answers only for an
actor holding `patients.view`. All default roles with `appointments.view` hold it. Without it the
cell shows "Booked" and the patient id is left out.

**Screens (PRD req. 20; prototype `PAGES.appointments`, `ACT.book`, `ACT.apptMenu`).**
`/reception/appointments`, menu entry Reception › Appointments (`appointments.view`), with tabs:
1. **Day** (default):
   - one column per visible doctor working at the active branch that day (and any doctor holding an
     appointment that day), rows of slot times (the union of the columns' slot starts);
   - Previous day, Today, Next day and a date picker;
   - a free slot is a button "+ Book" that opens the booking dialog;
   - a booking opens the appointment dialog;
   - holiday and leave cells show as blocked, with the name or "Leave";
   - past free slots are shown but cannot be clicked;
   - a clash shows a "Needs attention" mark;
   - the legend shows the statuses;
   - under the grid, the day's cancelled appointments.
   The grid is the new shared part `DayGrid`: arrow keys move between cells, Enter opens, and every
   cell has an `aria-label` such as "Book Dr A at 10:30" or "Appointment 10:30, Arrived" (inv#13).
2. **Arrived today**: one table per doctor (the doctor sees their own only).
3. **Missed**: date range, rows with Rebook and Close.
4. **Needs attention**: clashes with holidays and leave, each with Reschedule and Cancel.
5. **Holidays and leave** (shown with `appointments.view`; add, edit, deactivate and reactivate only
   with `appointments.schedule.manage`): the holidays list and form; the leave list and form (doctor,
   dates, whole or part day, reason). After a save, a dialog lists the clashes.

Dialogs:
- **Booking dialog**:
  - patient picker (F-06 search box, or "New patient" with F-06's `PatientFields` and duplicate
    list);
  - Type, Doctor, Date, Time (the doctor's free slots that day), Location (the clinic branches the
    actor holds), Source and Note;
  - buttons Book, and Book and arrive (today only, `appointments.manage`).
  A `slot_taken` with `can_overbook` shows the overbooking warning ("This slot is taken. Book one
  more patient in it?") before resending with `overbook: true`.
- **Appointment dialog**:
  - details (type, doctor, branch, source, note, status, visit);
  - history (the events, newest first);
  - Reschedule (date, time and doctor, optional reason), Cancel (required reason) and Mark arrived,
    each shown only while the effective status is Scheduled and the actor holds
    `appointments.manage`;
  - a link to the patient summary on Register / search.

Differences from the prototype, for the Product Owner's approval with this plan:

| # | Prototype | F-08 | Reason |
|---|---|---|---|
| D1 | One fixed list of slot times shared by every doctor (`SLOTS`) | Each column's slots come from that doctor's weekly timing and slot length; rows are the union of the columns' slot starts; a cell where a doctor does not work is blank | PRD req. 1, D-07 |
| D2 | Booking dialog has a Treatment select, and follow-ups and sessions are refused without one | No Treatment field; the appointment keeps an empty journey reference | PRD req. 18; AC-APT-03 moved to F-10 |
| D3 | Patient chosen from a drop-down of all patients | F-06's search box, and "New patient" with F-06's fields and duplicate list | PRD req. 17 |
| D4 | WhatsApp confirmation line in the booking dialog; "patient gets a WhatsApp update" toast | Not shown | F-24 (PRD Deferred) |
| D5 | Location lists all locations | Clinic branches the user holds | PRD req. 16 |
| D6 | No Source or Note; one Book button | Source (fixed list) and Note; Book, and Book and arrive for today | PRD req. 5, 13 |
| D7 | Appointment menu: one shared Reason field, which defaults to "not given"; Cancel works without a reason | Separate Reschedule (optional reason) and Cancel (reason required) forms, the event history, and Mark arrived opening the visit and OP slip | PRD req. 8, 9, 12 |
| D8 | "Profile" button opens the patient profile page | Link to the patient summary on Register / search | The profile page is F-18 |
| D9 | No overbooking | A warning dialog before an overbooking, when allowed | PRD req. 11, AC-APT-01 |
| D10 | Missed appointments on Reception › Follow-ups with Rebook only | A Missed tab on Appointments with Rebook and Close; Follow-ups stays F-16's | PRD req. 15 |
| D11 | No Arrived today, Needs attention, or Holidays and leave views; no blocked cells | Added as tabs; holiday and leave cells blocked | PRD req. 2 to 4, 14 |
| D12 | Previous day, Today and Next day only | Also a date picker | PRD req. 20 |
| D13 | Legend: Scheduled, "Arrived / missed" (one colour), Completed | Scheduled, Arrived, Missed and Blocked as separate badges; no Completed badge (F-09) | PRD req. 6 |
| D14 | Settings: "Appointment counts as missed after" one time | Missed cut-off mode (end of the clinic day, minutes after the slot, next morning), with the minutes and the morning time | D-31, Open architecture decision 2 |

All names, mobiles and numbers on screens, in tests and in screenshots are invented (inv#8).

## Reuse

| Need | Reused | Notes |
|---|---|---|
| Organisation and branch scoping | `core/scoping.scoped`, `ensure_visible` | The four tables are `BranchScoped` (inv#2) |
| Access rules | `core/permissions.require`; `PERMISSIONS`, `DEFAULT_ROLES`, `MODULE_TITLES`; `sync-permissions` | Five new codes (decision 3) |
| Shared columns, legacy trace | `models/base.CoreColumns`, `BranchScoped`, `LegacyTrace` | inv#14; F-22 loads `Tbl_AppointmentEntry` and `Tbl_AppointmentRescheduledHistory` into these tables |
| Repeated submissions, outdated copies | `core/idempotency.run_once`, `core/versioning.check_version` | inv#11 |
| Audit and events | The session hook; `audit/service.record_event` for `appointment_overbooked` | inv#6, inv#18; `audit/activity.TABLE_LABELS` and activity types extended |
| Doctors, timings, slot length, branches | `masters/models/doctors.Doctor`, `DoctorBranch`, `DoctorSchedule` | Read only; F-04 is unchanged |
| Appointment types | `masters/models/lists.AppointmentType`, `masters/service.active_options` | Locked value `consultation` as the default type (inv#19) |
| Patients, duplicate check, numbers, visit, charges, OP slip | `patients/service.get_visible`, `check_open` (made public), `prepare_patient` and `insert_patient` (split out of `register`), `open_visit`, `_slip` through `open_visit`, `branch_today`, `active_clinic_branch`, `_flush` pattern | No rule copied (PRD Must not change) |
| Local dates and the zone | `patients/service.branch_today` and its zone resolution | Made a small public helper `branch_zone(db, organisation_id, branch_id)` used by both modules |
| Doctor-arrived message | `notifications.service.notify`, kind `patient_arrived` (already declared "F-06/F-08") | No new kind |
| Settings | `settings/catalogue.py`, `get_setting` | inv#16; three entries move to built, two are added |
| Command line, scheduled run | `cli.py` subcommand pattern (`backup`); the README's `schtasks` block | `mark-missed`; cron sample for Ubuntu |
| Advisory locks | `pg_advisory_xact_lock` as in `lock_mobile`; `pg_try_advisory_xact_lock` as in the F-05 sign-off | Transaction-level only (F-05 Verify D1) |
| Invented data | `devdata/synthetic.Synthetic` | `Synthetic.appointments(...)`, holidays and leave |
| Screens | `DataTable`, `FilterBar`, `Dialog`, `Select`, `TextField`, `ChoiceGroup`, `Tabs`, `Card`, `Button`, `States`, `Detail`, `Note`; F-06's `PatientFields`, `DuplicateList`, `OpSlip`, `receptionApi`, `idempotency.ts` | New shared part `DayGrid`, added to the gallery `/dev/ui` and `look.test.ts` first (inv#13) |

Considered and not built:
- An in-process scheduler (APScheduler, FastAPI start-up tasks): its guide says a scheduler runs in
  the background inside the application and that you typically have only one running, so several API
  worker processes would each run their own unless coordinated (source 3 below).
- systemd units: replaced by cron (Product Owner decision).
- A message queue.
- A second charges or visit rule.
- A holiday master under Admin › Masters: holidays are dated per-branch rows with clash listing,
  not a picker list.
- Linking leave from the F-04 doctor form: it would change F-04's screen. Leave is edited on the
  Appointments tab.

**Build / Reuse / Buy.** Two nontrivial capabilities are introduced: running a periodic job, and
preventing overlapping bookings.

| Option | Fit | Effort | Cost, licence | Deployment and maintenance | Verdict |
|---|---|---|---|---|---|
| Periodic job: a CLI command started by the operating system's scheduler (Task Scheduler on Windows, cron on Ubuntu), with an advisory lock, idempotent per row, and status shown on read | Meets req. 15. It is how the backup already runs; works the same in a venv or in the compose `api` container | Small | None; cron and Task Scheduler ship with the OS | One line per machine; a missed run is caught up by the next one | **Recommended** (and decided by the Product Owner) |
| In-process scheduler, e.g. APScheduler 3.x (MIT; source 3 below) | Works, but its `BackgroundScheduler` runs "in the background inside your application", and the guide says "You typically have only one scheduler running in your application" and "Job stores must never be shared between schedulers". So several API worker processes would each run their own scheduler unless coordinated | Small to medium | MIT, no cost | The lock would save correctness, not waste; the job stops whenever the API is restarted | Rejected |
| A queue with a beat scheduler, e.g. Celery beat (source 4 below) | Far beyond need. Beat "kicks off tasks at regular intervals, that are then executed by available worker nodes", and "You have to ensure only a single scheduler is running for a schedule at a time, otherwise you'd end up with duplicate tasks". Celery's workers need a message broker (Redis or RabbitMQ); this project does not run one (the project's own deployment fact) | Large | Free software, but a broker to host | A broker service and a worker to run and watch | Rejected |
| Overlap: a transaction-level advisory lock per doctor and day, plus a partial unique index on `(doctor_id, starts_at)` | Meets req. 11 and 23, including different slot lengths. PostgreSQL documents two ways to take an advisory lock, "at session level or at transaction level"; transaction-level locks "are automatically released at the end of the transaction, and there is no explicit unlock operation" (source 1). `pg_try_advisory_xact_lock` takes a transaction-level exclusive lock without waiting and returns true or false (source 2) | Small | None | Plain SQL; no extension | **Recommended** |
| PostgreSQL exclusion constraint on `tstzrange(starts_at, ends_at)` with the `btree_gist` extension (the project's own design judgement; no external source relied on) | Database-level overlap refusal | Small to medium | PostgreSQL licence | Adds an extension to install; overbooking needs a predicate in the constraint; the lock and index above already meet the requirement | Not now |

The operating-system schedulers support the 15-minute interval (source 5 and 6 below):
- cron: crontab(5) permits step values after an asterisk, for example `*/2`, so `*/15` in the minute
  field means every 15 minutes.
- Task Scheduler: `schtasks /create /sc MINUTE` "runs every <n> minutes", n from 1 to 1439, so
  `/sc minute /mo 15` runs every 15 minutes.

Sources (all fetched on 2026-12-18):
1. PostgreSQL 15 documentation, 13.3.5 Advisory Locks, https://www.postgresql.org/docs/15/explicit-locking.html
2. PostgreSQL 15 documentation, 9.27.10 Advisory Lock Functions, https://www.postgresql.org/docs/15/functions-admin.html
3. APScheduler 3.x user guide, https://apscheduler.readthedocs.io/en/3.x/userguide.html
4. Celery 5.x (stable) documentation, Periodic Tasks, https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html
5. Ubuntu 24.04 manual page crontab(5) (cronie 1.7.1), https://manpages.ubuntu.com/manpages/noble/man5/crontab.5.html
6. Microsoft Learn, schtasks create (updated 2025-10-22), https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/schtasks-create

No materially different viable option remains open: the scheduler choice is the Product Owner's.

## Contracts / schema / data changes

**Migration** `f_08_appointments` (one Alembic revision, `down_revision = "c7e1a9d4b2f6"`, inv#4).
Four tables, all with the shared columns, `organisation_id`, `branch_id`, `version` and the legacy
trace (inv#14), all audited. No data is written. The table names follow Master PRD §12
(`appointment`, `appointment_status_event`, `holiday`); F-08 adds `doctor_leave`, which the Master PRD
version at Verify records.

`appointment` (source `Tbl_AppointmentEntry`, A.4)

| Column | Type | Rule / source |
|---|---|---|
| `patient_id` | FK `patient` not null | |
| `doctor_id` | FK `doctor` not null | |
| `appointment_type_id` | FK `appointment_type` not null | Active value for new bookings (inv#19) |
| `local_date` | date not null | The branch's calendar date of `starts_at` |
| `starts_at`, `ends_at` | timestamptz not null | UTC; check `ends_at > starts_at` |
| `status` | varchar(20) not null default `scheduled` | Check in (`scheduled`, `arrived`, `cancelled`, `missed`, `completed`); F-08 never writes `completed` |
| `source` | varchar(20) not null | Check in (`walk_in`, `phone`, `website`, `whatsapp`, `other`) |
| `note` | varchar(500) | |
| `overbooked` | boolean not null default false | |
| `arrived_at` | timestamptz | Set with `visit_id` |
| `visit_id` | FK `visit` | Unique where not null; check `visit_id IS NULL OR status IN ('arrived','completed')` (F-09's Completed keeps the visit) |
| `missed_at` | timestamptz | Set by the job or by close-missed |
| `rebooked_from_id` | FK `appointment` | The missed appointment this one rebooks; check `<> id` |
| `journey_id` | bigint | `STUB(F-10)`: no foreign key until journeys exist; always empty in F-08 |

Indexes:
- `(branch_id, local_date)`;
- `(doctor_id, local_date)`;
- `(patient_id, starts_at)`;
- `(organisation_id, status, starts_at)` (the job);
- partial unique `(doctor_id, starts_at) WHERE status IN ('scheduled','arrived') AND NOT overbooked`;
- unique `(visit_id) WHERE visit_id IS NOT NULL`;
- `(rebooked_from_id)`;
- the legacy unique index.

`appointment_status_event` (source `Tbl_AppointmentRescheduledHistory`; append-only: no route edits or
deactivates it)

| Column | Type | Rule |
|---|---|---|
| `appointment_id` | FK `appointment` not null | Indexed with `at` |
| `kind` | varchar(20) not null | Check in (`booked`, `rescheduled`, `cancelled`, `arrived`, `missed`, `missed_closed`) |
| `at` | timestamptz not null | |
| `user_id` | FK `app_user` | Empty for the job (system) |
| `from_starts_at`, `to_starts_at` | timestamptz | Reschedule; `to_starts_at` also on `booked` |
| `from_doctor_id`, `to_doctor_id` | FK `doctor` | Reschedule |
| `overbooked` | boolean not null default false | On `booked` and `rescheduled` |
| `visit_id` | FK `visit` | On `arrived` |
| `cutoff_at` | timestamptz | On `missed` |
| `reason` | varchar(200) | Required on `cancelled` and `missed_closed`; optional on `rescheduled` |

`holiday`: `holiday_date` date not null, `name` varchar(150) not null. Partial unique index
on `(branch_id, holiday_date) WHERE is_active`.

`doctor_leave`:
- columns: `doctor_id` FK `doctor` not null, `date_from` date not null, `date_to` date not null,
  `from_time` time, `to_time` time, `reason` varchar(200);
- checks: `date_to >= date_from`; times both empty or both set with `from_time < to_time`; times set
  only when `date_from = date_to`;
- index `(doctor_id, branch_id, date_from)`.

`Docs/DATA_DICTIONARY.md` is regenerated (`backend/scripts/gen_data_dictionary.py`).

**Settings (catalogue, inv#16; area Appointments).**
- **Moved from Later stage to built:**
  - `appointments.slot_minutes` (unchanged: int 15, 5 to 120);
  - `appointments.overbooking` (unchanged: bool, default off);
  - `appointments.missed_cutoff`, **re-declared** as a choice of (`end_of_day`, `minutes_after_slot`,
    `next_morning`), default `end_of_day`, label "Missed cut-off", help "When an appointment the
    patient has not arrived for becomes Missed". It was a nullable time. No value can be stored for
    it, because F-03 refuses changes to a Later-stage setting and the F-05 migration does not load
    it. T3 asserts that no `setting_value` row exists for the key before the change.
- **New:**
  - `appointments.missed_after_minutes` (organisation, int, default 30, 0 to 720, "Minutes after the
    slot");
  - `appointments.missed_morning_time` (organisation, time, default 09:00, "Next-morning time");
  - `appointments.overbook_max_per_slot` (organisation, int, default 1, 1 to 5, "Extra patients per
    slot", help "How many patients may be added to a taken slot when overbooking is allowed").
- No other switch is added (decision 12).

**Permissions (inv#3; module `appointments`, title "Appointments").** See decision 3.

| Code | Meaning | Default roles |
|---|---|---|
| `appointments.view` | See the diary, arrived today, the missed and needs-attention lists, holidays and leave | admin, manager, reception, doctor, procedure_staff |
| `appointments.view_all` | See every doctor's column (without it: only the doctor linked to the user) | admin, manager, reception, procedure_staff |
| `appointments.manage` | Book, reschedule, cancel, mark arrived, close a missed appointment | admin, reception |
| `appointments.overbook` | Add a patient to a taken slot while the setting is on | admin, manager |
| `appointments.schedule.manage` | Add, edit, deactivate and reactivate holidays and leave | admin, manager |

**Routes** (prefix `/api/v1`; each has an organisation and a branch isolation case; every error is
`{error: {code, message, field, request_id, details?}}`).

| Method and path | Rule | Purpose and errors |
|---|---|---|
| `GET /appointments/options` | `require("appointments.view")` | Clinic branches held, visible doctors at the active branch, appointment types, sources, overbooking setting and `can_overbook`, missed mode |
| `GET /appointments/day?date=` | `require("appointments.view")` | Day view of the active branch: columns, slots with state, appointments (effective status), holidays, leave, clashes, cancelled; 409 `outside_location` |
| `GET /appointments/slots?doctor_id=&date=&branch_id=` | `require("appointments.view")` | Free and taken slots of one doctor (booking and reschedule dialogs); 404 for a doctor the actor may not see |
| `POST /appointments` | `require("appointments.manage")` + `Idempotency-Key` | Book (`arrive: true` books and arrives); 201 `{appointment, visit?, slip?, patient?}`; 409 `slot_taken`, `outside_location`, `possible_duplicates`, `patient_closed`, `patient_inactive`, `patient_number_in_use`; 422 `not_a_slot`, `time_past`, `slot_blocked`, `doctor_not_at_branch`, `arrive_today_only`, `required` (naming the field); 403 when `new_patient` is sent without `patients.manage` |
| `GET /appointments/{id}` | `require("appointments.view")` | Details and events |
| `POST /appointments/{id}/reschedule` | `require("appointments.manage")` + `Idempotency-Key` | 200; 409 `stale_record`, `appointment_not_scheduled`, `appointment_missed`, `slot_taken`; 422 as booking |
| `POST /appointments/{id}/cancel` | `require("appointments.manage")` + `Idempotency-Key` | 200; 422 `required` (reason); 409 `stale_record`, `appointment_not_scheduled`, `appointment_missed` |
| `POST /appointments/{id}/arrive` | `require("appointments.manage")` + `Idempotency-Key` | 201 first time, 200 when already arrived, `{appointment, visit, slip}`; 409 `appointment_not_scheduled`, `appointment_missed`, `switch_branch`, and F-06's `patient_closed`, `patient_inactive`, `visit_number_in_use`, `outside_location`; 422 `arrive_today_only`, `doctor_not_at_branch` |
| `POST /appointments/{id}/close-missed` | `require("appointments.manage")` + `Idempotency-Key` | 200; 422 `required` (reason); 409 `appointment_not_missed` |
| `GET /appointments/arrived?doctor_id=` | `require("appointments.view")` | Arrived today at the active branch |
| `GET /appointments/missed?from=&to=` | `require("appointments.view")` | Missed list; 422 `range_too_long` (more than 31 days) |
| `GET /appointments/attention` | `require("appointments.view")` | Scheduled appointments from today on that clash with an active holiday or leave |
| `GET /appointments/holidays?from=&to=` | `require("appointments.view")` | Active and inactive holidays of the active branch |
| `POST /appointments/holidays` | `require("appointments.schedule.manage")` + `Idempotency-Key` | 201 `{holiday, clashes}`; 409 `holiday_exists` |
| `PATCH /appointments/holidays/{id}` | `require("appointments.schedule.manage")` | `version`; 200 `{holiday, clashes}`; 409 `stale_record`, `holiday_exists` |
| `POST /appointments/holidays/{id}/deactivate`, `/reactivate` | `require("appointments.schedule.manage")` | `version`; reactivate returns clashes |
| `GET /appointments/leave?from=&to=&doctor_id=` | `require("appointments.view")` | Leave of the active branch (own doctor only without `view_all`) |
| `POST /appointments/leave` | `require("appointments.schedule.manage")` + `Idempotency-Key` | 201 `{leave, clashes}`; 422 `leave_overlap`, `doctor_not_at_branch`, `invalid_times` |
| `PATCH /appointments/leave/{id}` | `require("appointments.schedule.manage")` | `version`; 200 `{leave, clashes}` |
| `POST /appointments/leave/{id}/deactivate`, `/reactivate` | `require("appointments.schedule.manage")` | `version` |

**Changes to F-06 code (no behaviour change):**
- `patients/service.register` is split into `prepare_patient` (clean and required fields) and
  `insert_patient` (mobile lock, duplicate check, patient number, insert, the
  despite-duplicate event). `register` calls `prepare_patient` → `plan_visit` → `insert_patient` →
  `_write_visit`, so it runs exactly the same checks in the same order with the same messages.
- `_check_open` gets a public name `check_open`.
- The zone resolution of `branch_today` becomes `branch_zone`.

The F-06 tests run unchanged as the proof.

**Command line.** `python -m app.cli mark-missed [--dry-run] [--now ISO]`. Exit codes: 0 done, or
another run in progress; 1 when an organisation failed; 2 for bad arguments.

**Deployment files.** New `deploy/cron/renew-mark-missed` (sample, placeholders). README sections:
"Missed appointments job" with the Windows `schtasks` line, and the Ubuntu cron line in its venv
and compose variants, with install steps.

## Security implications

- **Isolation.**
  - Every query is scoped to the organisation and the actor's branches (inv#2). An appointment,
    holiday or leave of another organisation or branch answers 404, not 403, so ids cannot be
    probed.
  - Doctor-level isolation: without `appointments.view_all`, a user sees only the column of the
    doctor linked to their account, and other doctors' appointments answer 404.
  - Patient fields are shown only with `patients.view`.
  - Outside-location branches are refused.
- **Server-side permissions** on every route (inv#3). Overbooking and patient creation are checked
  again in the service (`appointments.overbook`, `patients.manage`). The menu and buttons only
  mirror these checks.
- **The job** runs as a system actor per organisation, with no user and no request. It never crosses
  organisations in one savepoint, and it touches only `scheduled` rows past their cut-off.
- **Audit.**
  - All four tables are audited by the session hook, with before and after values (inv#6). The job's
    changes show as "System".
  - `appointment_overbooked` is a dedicated audit event.
  - Audit rows are read only through Activity history with `audit.view` (inv#18).
  - Events written with `record_event` hold ids and times only, never a name, a mobile or a reason's
    text. The hook's row values do include the reason column, as F-06's close reason does (PRD
    req. 22, inv#21).
- **No personal data in logs or URLs.**
  - Only ids and dates travel in query strings. Patient search and new-patient fields go in POST
    bodies (F-06's rule).
  - The job prints counts only, and logs errors by class and SQLSTATE (inv#21). The cron and Task
    Scheduler log files hold counts only.
  - Notification titles carry the OP number, not the name.
- **Integrity.**
  - The doctor-day lock and the partial unique index prevent double booking.
  - Row locks make arrival and the job exclusive per appointment.
  - The visit's OP number is taken in the arrival's transaction (inv#17).
  - Idempotency keys replay repeated submissions, and `version` refuses outdated copies (inv#11).
  - Nothing is deleted (inv#5).
- **Scheduler files** contain no secrets. The job reads `SQLALCHEMY_DATABASE_URI` from
  `backend/.env` or the container's environment as the API does (inv#7, inv#15). The cron sample is
  owned by root with mode 0644, and the job runs as the application user, not root.
- **No real data** in seeds, tests, screenshots or the sample files (inv#8).

## Rollback

- **Before F-22 loads real appointments:** revert the merge commit, then run `alembic downgrade
  c7e1a9d4b2f6`. The downgrade drops the four tables, which hold only invented development and test
  rows.
  - The permission rows added by `sync-permissions` stay in `permission` without routes, the existing
    behaviour for unknown codes.
  - The settings return to their earlier declarations. Values stored for the three new keys stay in
    `setting_value` and are ignored. A value stored for `appointments.missed_cutoff` becomes
    unreadable as a time: a reverted catalogue entry refuses it at read. So the rollback also deletes
    that one key's rows with a one-line SQL step written in the README rollback note. This is a
    settings row, not a clinical or financial record.
  - F-06's split of `register` reverts with the commit.
- **Remove the scheduled job first:** `schtasks /Delete /TN "Renew mark missed" /F` on Windows, or
  remove `/etc/cron.d/renew-mark-missed` on the server. Until then it fails harmlessly (unknown
  command, exit 2).
- **Visits opened by arrivals** are F-06 rows and stay. They are valid visits.
- **After real data exists (F-22):** no downgrade. Fix forward with a new migration (inv#4).

## Testing

The test plan is risk-proportionate. The high-risk parts get direct, adversarial tests: double
booking under concurrency, the overbooking matrix, arrival opening the visit, the job's
idempotency, and isolation. Pure rules get unit tests without a database. Screens get component
tests and one desktop browser journey.

| Task | Focused tests (run while building) |
|---|---|
| T1 | `tests/test_appointment_rules.py` (no database): slot grid with and without a break, validity bounds, slot length chain timing → doctor → setting, weekday mapping, past-slot rule at the boundary (current slot allowed), holiday and part-day leave blocking, `blocked_by`, the moves table (Completed not reachable). `tests/test_appointments_schedule.py`: holiday add, edit, deactivate, reactivate, no delete route, one active per date; leave whole and part day, overlap refused, doctor not at the branch; a save over existing Scheduled appointments succeeds, lists the clashes and changes none of them; the needs-attention list until rescheduled or cancelled; day view and slots read; migration up and down; data dictionary test |
| T2 | `tests/test_appointments_booking.py`: booking checks 1 to 8 (outside location refused; inactive type refused; doctor not at the branch; not a slot; past time; holiday and leave block); AC-APT-01 matrix (setting off or on × permission without or with: only on-and-with books, with the warning detail, `overbooked`, the event flag and the audit event); the overbooking cap: with `appointments.overbook_max_per_slot` at 1 the first extra patient books and the second answers `overbook_limit`; at 2 two extra patients book and the third answers `overbook_limit`; concurrent overbooking requests (two threads, two sessions) still respect the cap; two simultaneous bookings of the last free slot (two threads, two sessions) give one 201 and one `slot_taken`; the index backstop; new patient through F-06's checks (required field named, `possible_duplicates`, `confirm_new`, no number taken on refusal); reschedule keeps the earlier times in events, stale version 409, past and taken refused; cancel without a reason 422, cancel frees the slot and stays readable; follow-up or session type without a journey accepted. `tests/test_appointments_arrival.py`: AC-APT-02 (visit with OP number and charges from `charges_due`; in Arrived today at once; `patient_arrived` to the linked doctor user; no name in the title); repeated click and same key give one visit; other date refused; closed patient and doctor no longer at the branch stop the arrival with F-06's code and change nothing; switch branch; book and arrive for a walk-in. F-06's `tests/test_patients_register.py` unchanged and green |
| T3 | `tests/test_appointments_missed.py`: cut-off rules per mode (unit); show on read before the job (day view and missed list show Missed with `missed_pending`; arrive, cancel and reschedule refused with `appointment_missed`); AC-APT-04 (job marks unarrived appointments past the cut-off, an arrived one stays, a future one stays); **run twice marks each appointment once with one event**; two runs in parallel (the second reports in progress; the result is the same); a late run catches up; an arrival holding the row lock is skipped, not overwritten; system actor in audit; per-organisation failure isolation; close-missed and rebook. `tests/test_settings_registry.py` green with the re-declared and new settings; no stored value for `appointments.missed_cutoff`. `tests/test_isolation_appointments.py`: every route of the module from the route table has an organisation case and a branch case; another organisation's and branch's records answer 404; a doctor without `view_all` sees only their column and gets 404 for another doctor's appointment. `tests/test_permissions_declared.py` covers the new routes. A test checks that the README and `deploy/cron/renew-mark-missed` name the `mark-missed` command |
| T4 | Vitest `features/appointments/*.test.tsx`: day grid states and keyboard movement, booking dialog (existing and new patient, overbooking warning, Book and arrive), appointment dialog (history, reschedule, cancel reason required, mark arrived and slip), missed tab (Rebook, Close), needs attention, holidays and leave forms with the clash dialog; loading, empty and error states; `DayGrid` in `components.test.tsx` and the gallery; `look.test.ts`. Playwright `e2e/appointments.spec.ts` at desktop width: book an invented patient in a free slot, refuse a taken slot, reschedule, cancel with reason, mark arrived (OP slip, Arrived today), add a holiday over a booked day and see the clash; screenshots with `E2E_SCREENSHOTS` beside the prototype's Appointments screen |

Following the Product Owner's A6 decision (F-05 and F-06 ledgers), the full backend suite runs once
per Feature, after the last integration, not per task. Vitest and the desktop browser tests run at
Feature Verify and in CI.

## Material scope

- `backend/app/modules/appointments/` (new: `__init__.py`, `models.py`, `rules.py`, `service.py`,
  `missed.py`, `routes.py`, `schemas.py`)
- `backend/alembic/versions/<date>_<rev>_f_08_appointments.py` (new)
- `backend/app/main.py` (router), `backend/app/models/registry.py` (models)
- `backend/app/core/permissions.py` (five codes, defaults, module title)
- `backend/app/modules/settings/catalogue.py` (three entries to built, one re-declared, three new)
- `backend/app/modules/patients/service.py` (split of `register`, `check_open`, `branch_zone`; no
  behaviour change)
- `backend/app/modules/audit/activity.py` (table labels, `appointment_overbooked` type, "System"
  label if not already present)
- `backend/app/cli.py` (`mark-missed`)
- `backend/app/devdata/synthetic.py` (invented appointments, holidays, leave)
- `backend/tests/` (the files above)
- `deploy/cron/renew-mark-missed` (new sample)
- `README.md` (missed job: Windows `schtasks`, Ubuntu cron in venv and compose variants, rollback
  note)
- `Docs/DATA_DICTIONARY.md` (regenerated)
- `frontend/src/features/appointments/` (new), `frontend/src/app/App.tsx` (route),
  `frontend/src/components/layout/menu.ts` (one entry), `frontend/src/components/ui/DayGrid.tsx`,
  `frontend/src/features/dev/GalleryPage.tsx`, `frontend/src/components/components.test.tsx`,
  `frontend/src/styles/theme.css` (grid cell states only), `look.test.ts` if it lists parts
- `frontend/e2e/appointments.spec.ts` (new)
- At Verify: `Docs/codebase-state.md`, `Docs/Architecture.summary.md` (Command line, Runtime owners:
  the missed job and its schedule), `Docs/glossary.md` (Slot, Cut-off, Clash, Overbooking),
  `Docs/invariants.md` if a new rule is stated, `Docs/MASTER-PRD.md` (new version: F-08 task
  statuses, AC-APT-03 moved to F-10, REQ-APT-005 / AC-APT-02 through Arrived today, REQ-APT-001
  clinic branches only, Completed set by F-09, the table names), `Docs/features/55/ledger.md`

## Estimate

### Effort

Calibrated on measured actuals:
- **F-06 (#44):** agent compute per task 70, 65, 52 and 38 min (3.75 h in total, against an approved
  P50 of 3 h); elapsed about 6.9 h including about 2.1 h of usage-limit waits.
- **F-05 (#36):** compute 132, 80, 56 and 65 min (5.56 h, against an approved P50 of 3.75 h); elapsed
  about 9.2 h.

Each High-Risk task needed one correction round on average, of 15 to 30 min. Verify agents took 75 to
116 min. F-08 is High-Risk, with concurrency, a job and the visit on arrival, and is about F-06's
size. Its P50s therefore sit at F-06's actuals plus one correction per task, not at F-06's approved
bands. The Master PRD's six tasks are regrouped into four: T06 (tests) is carried by each task, and
T04 (overbooking, walk-in) goes with booking.

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 7 h | 12.5 h |
| Agent compute | 4.75 h | 8.5 h |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| T1 (F-08-T01) Schema and migration (appointment, appointment_status_event, holiday, doctor_leave), permissions, `rules.py` (slots, slot length, blocking, moves), holidays and leave with clashes and needs attention, day view and slots reads, invented data | 1.25 / 2.25 | 1.75 / 3 |
| T2 (F-08-T02, T04) Booking with existing or new patient (F-06 split), slot and past checks, overbooking matrix, cap and audit (declares `appointments.overbooking` to built and the new `appointments.overbook_max_per_slot`), doctor-day lock and index, reschedule, cancel, arrival opening the F-06 visit with the notification, book and arrive, arrived today; AC-APT-01, AC-APT-02 | 1.5 / 2.75 | 2.25 / 4 |
| T3 (F-08-T03) Cut-off rules and show on read, `mark-missed` job with lock and idempotency, cut-off settings (`slot_minutes` and `missed_cutoff` to built, two new; the two overbooking settings are declared in T2), missed list, close-missed and rebook, cron sample and README (Windows and Ubuntu), route-table isolation and own-column tests; AC-APT-04 | 1 / 1.75 | 1.5 / 2.75 |
| T4 (F-08-T05) Reception › Appointments (day grid, booking and appointment dialogs, Arrived today, Missed, Needs attention, Holidays and leave), `DayGrid` in the gallery, Vitest, desktop browser test and screenshots | 1 / 1.75 | 1.5 / 2.75 |

Feature Verify and Release add about 1.25 / 2 h elapsed to the critical path above (F-05 and F-06
Verify agents took 75 to 116 min).

### Proof and validation cardinality

- **Configuration:** one: Python 3.12 with PostgreSQL 15 (the CI service and the local machine),
  Node 22.
- **Focused local tests per task:** as in *Testing*.
- **Concurrency tests:** they use two real sessions on `renew_test` (threads), not mocks. The job's
  parallel-run test uses two connections.
- **Largest expensive node:** the CI `Backend` job (about 4 to 5 min with the added tests). The full
  local backend suite takes about 25 to 30 min.
- **Intermediate remote proof:** no `dia-ci-full` run is needed.
- **Feature-close integration:**
  - the full backend suite once (Product Owner A6), with the F-06 suite unchanged and green;
  - Vitest;
  - Playwright at desktop width, with screenshots beside the prototype's `appointments` screen,
    shown to the Product Owner before merge (tablet in the later pass; mobile web paused);
  - a manual run of `python -m app.cli mark-missed` twice on `renew_dev` with invented data, showing
    the counts (second run 0).
- **Schedulers:** the cron line is proven by its sample file and README only. Installing it on a
  server is `EXT-55-1`. The Windows task is created on the development machine at Verify.
- **Mandatory selected CI at PR readiness:** `CI` / `Backend` and `CI` / `Frontend` green at the
  exact head.

### Confidence and unknowns

MEDIUM. Unknowns:
- the answers to Open architecture decisions 1 to 12, notably the fifth permission code (3) and the
  missed-list Close action (11);
- whether the two-session concurrency tests run reliably in CI. The F-06 Verify R1 locks were
  tested the same way, so this is likely;
- how the grid performs with many doctors at tablet width (desktop only is signed off now);
- the server's paths, user and whether it runs compose or a venv (F-23);
- whether reviewers ask for a stored per-branch closing time instead of the per-doctor "end of the
  clinic day".

### Cheaper safe alternative

The job alone, with no show on read; arrival only, with no Book and arrive; holidays only, with leave
left to a later version; and no needs-attention list (clashes shown only on the save response).
P50 3.75 h / P90 7 h compute. It is not chosen:
- the screens would show Scheduled after the cut-off until the job runs, against the Product Owner's
  "Job + show on read" decision;
- it would leave PRD requirements 3, 4 and 13 unmet.

Buying is not cheaper (see Build / Reuse / Buy).

### Actuals and forecast

Not applicable yet: no task is past Ready.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-55-1` | Install the `mark-missed` cron entry on the Ubuntu server (from `deploy/cron/renew-mark-missed`, venv or compose variant), with the application paths, user and log location fixed by F-23 | F-23 (server setup), Product Owner | open | deployment |
| `EXT-55-2` | Create the Windows Task Scheduler entry "Renew mark missed" (every 15 minutes) on the development machine, from the README line | Coordinator, at Verify | open | none |

## Execution recommendation

Run the four tasks one at a time: T1 → T2 → T3 → T4.
- T2 needs T1's schema and slot rules.
- T3 needs T2's statuses and writes to apply and refuse the cut-off.
- T4 needs the whole API.

Implementation can start once the planning package is approved: `EXT-55-1` blocks only deployment.

## Open architecture decisions

**Decided by the Product Owner at the tech spec (2026-12-18):** item 3, doctors see only their own column through the fifth permission `appointments.view_all` (admin, manager, reception, procedure staff; grantable to any doctor); item 6, overbooking is capped per slot by the setting `appointments.overbook_max_per_slot` (default 1, 1 to 5), answering `overbook_limit` beyond it; item 11, the missed list offers "Close" with a reason and "Rebook", never "Cancel"; item 13, the missed job is `python -m app.cli mark-missed` every 15 minutes from Task Scheduler on Windows and cron on Ubuntu. The other items are recommendations for the planning review.

| Question | Recommendation | Decision |
|---|---|---|
| 1. Patient-only save for booking a new patient: extend F-06's `POST /patients` with an optional visit, or another route? | Neither changes F-06's route. Split `patients/service.register` into `prepare_patient` and `insert_patient` (register calls them around `plan_visit`, so F-06's checks, order, messages and tests are unchanged). `POST /appointments` accepts `new_patient` (F-06's patient fields with `confirm_new`) and calls them in the booking's own transaction. Patient and appointment are saved together or not at all: a taken slot takes no patient number and leaves no orphan patient (inv#17). The service also requires `patients.manage`. Alternative: `POST /patients` with `open_visit: false`, which changes F-06's request contract and needs two calls that can half-succeed. | |
| 2. Settings for D-31's three modes, and "end of the clinic day" | Re-declare `appointments.missed_cutoff` as a choice `end_of_day` (default) / `minutes_after_slot` / `next_morning`. Add `appointments.missed_after_minutes` (default 30, counted from the slot's **end**), `appointments.missed_morning_time` (default 09:00, the next calendar day) and `appointments.overbook_max_per_slot` (default 1, 1 to 5; decision 6). "End of the clinic day" is the end of the doctor's last timing that day at that branch, or the appointment's own end if later or if no timing applies. All organisation-scoped, read through `get_setting`. Built now: `appointments.slot_minutes`, `appointments.overbooking`, `appointments.missed_cutoff`, plus the three new keys. | |
| 3. Permission names and role defaults; how "Doctor V own" is enforced | `appointments.view` (admin, manager, reception, doctor, procedure_staff), `appointments.manage` (admin, reception), `appointments.overbook` (admin, manager; reception only when granted), `appointments.schedule.manage` (admin, manager), **plus a fifth code `appointments.view_all`** (admin, manager, reception, procedure_staff). Without it, a user sees only the column of the doctor linked to their account. A permission keeps the limit visible and changeable in the matrix: an owner who is also a doctor keeps the full diary through it. A hidden rule based on the role or the doctor link would get the owner-doctor and junior-doctor cases wrong. Alternative: no fifth code; the limit applies to any user linked to a doctor who lacks `appointments.manage`. | |
| 4. Where holidays and leave are edited; data model; clash listing | A "Holidays and leave" tab on Reception › Appointments (read with `appointments.view`, change with `appointments.schedule.manage`). Tables `holiday` (date, name) and `doctor_leave` (date range, optional part-day times on a single date, reason), deactivated, never deleted. Clashes are listed on save and in a Needs attention tab, computed on read by one rule `rules.blocked_by`. The F-04 doctor form is not changed or linked. | |
| 5. Slot generation | `rules.slots_for`: timings matching the weekday and validity; slot length = timing, else doctor, else the setting; the grid starts at the timing start and restarts after the break; no slot crosses the break or the end; holidays and leave mark slots blocked; a slot is past when its end is at or before now on the branch clock. | |
| 6. Double booking under concurrency; overbooking | A transaction advisory lock per organisation, doctor and local date around the slot check, plus a partial unique index `(doctor_id, starts_at)` over Scheduled and Arrived non-overbooked rows as the backstop. Overbooking requires the setting on **and** `appointments.overbook`. Then: 409 `slot_taken` with `can_overbook`, the screen's warning, a resend with `overbook: true`, the event flag and an `appointment_overbooked` audit event. The extra patients per slot are capped by the new setting `appointments.overbook_max_per_slot` (default 1, 1 to 5), counted under the same lock; beyond it the answer is 409 `overbook_limit`. Each extra patient is a separate warned and audited act. Decided by the Product Owner, 2026-12-18. | |
| 7. Reschedule history, cancel reason, past times | Events (`rescheduled` with old and new start and doctor, user, optional reason). Cancel needs a 1 to 200 character reason. A slot whose end is at or before now on the branch clock (`branch_zone`) cannot be booked or moved to, so the current slot is allowed. | |
| 8. Arrival | Lock the appointment row; repeated arrival returns the stored visit; own date only; active branch only (`switch_branch`); F-06 `open_visit` in the same transaction with the appointment type as visit type; link `visit_id`; `patient_arrived` to the users linked to the doctor, titled with the OP number; Arrived today lists the arrived appointments of the active branch today. | |
| 9. Booking source | Fixed list in code and a check constraint: `walk_in`, `phone`, `website`, `whatsapp`, `other`. No master and no integration (PRD req. 13); the screen defaults Walk-in for today and Phone for later dates. | |
| 10. Screens and differences from the prototype | Reception › Appointments with tabs Day, Arrived today, Missed, Needs attention, Holidays and leave; booking and appointment dialogs; new shared `DayGrid`. Differences D1 to D14 above, for approval. | |
| 11. The missed list's "Cancel" (PRD req. 15) conflicts with req. 6 ("a missed appointment cannot be cancelled") | Offer **Close** ("No rebooking", with a required reason). It writes a `missed_closed` event and removes the row from the list, and the status stays Missed. With Rebook, which links the new booking through `rebooked_from_id`, this gives the desk a way to clear the list without breaking req. 6. Alternative: a Missed → Cancelled move, which changes req. 6 and needs a PRD version. | |
| 12. Switches under the CLAUDE.md rule (PRD open item 5) | No new switch. Holidays and leave exist in the current application (`Tbl_Holiday`, `Tbl_Leave`, Appendix A, both empty). Overbooking is new but already has its switch `appointments.overbooking` (default off). Missed marking is a Must status the Master PRD defines (D-31), with its own cut-off setting: switching it off would leave appointments Scheduled forever. | |
| 13. How the job is started (PRD open item 3) | Decided by the Product Owner: `python -m app.cli mark-missed` every 15 minutes, from Windows Task Scheduler (development) and cron on Ubuntu (`deploy/cron/renew-mark-missed`, venv or `docker compose exec -T api` variant); idempotent per appointment, transaction advisory lock, show on read. Installing it on the server is F-23 (`EXT-55-1`). | Product Owner, 2026-12-18: Job + show on read; cron on Ubuntu, `schtasks` on Windows, no systemd units |

## Design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Master PRD CAP-04: REQ-APT-001 to 011, BR-APT-012 to 015, AC-APT-01, 02, 04 (03 moved to F-10), D-07, D-08, D-31; REQ-LOC-007; §3.2 Appointments permissions; §11 Appointments settings; the five definition decisions in PRD #55; the Product Owner's "Job + show on read" and cron decisions. Hard boundaries: inv#2, inv#3, inv#4, inv#5, inv#6, inv#11, inv#14, inv#16, inv#17, inv#21. These are implementation preferences, not blockers: the `DayGrid` part (inv#13 requires a shared part), the 15-minute interval, the 31-day cap on the missed range, and the fifth permission code (decision 3, for the Product Owner). |
| **2. Current runtime owner(s)** | Appointments, slots, holidays, leave: none (no table, route or screen on `develop`). Doctor timings and slot length: live in F-04 (`doctor_schedule`, `doctor.slot_minutes`), with no reader. Visits and charges: live in F-06 (`open_visit`, `charges_due`), called only by reception. `patient_arrived`: declared, with no caller (built-but-unwired). Settings `appointments.*`: declared, Later stage. Periodic jobs: none in the application. The only scheduled command is `backup`, a Windows scheduled task on the development machine (README); the server schedule is F-23. The current application: reference only, not read (inv#8). |
| **3. Relevant historical evidence** | Appendix A: `Tbl_AppointmentEntry` (19 rows) and `Tbl_AppointmentRescheduledHistory` (1 row) map to `appointment` and its event table; `Tbl_Holiday` and `Tbl_Leave` are empty. F-06 Verify R1: row and advisory locks for racing visits and mobiles. F-05 Verify D1: a session-level advisory lock can stay held on a pooled connection, so locks here are transaction-level. F-04: timings refuse overlaps, so the timings that apply never overlap. |
| **4. Prior failure / superseded approach** | (a) The prototype books into one fixed slot list shared by all doctors and lets Cancel default the reason to "not given": superseded by per-doctor timings and a required reason. (b) The prototype marks Missed only as stored data, with no rule for when: a job alone would leave screens wrong until it runs, and a read-only rule alone would never record the status or audit it. (c) F-05 Verify D1, a session lock outliving its request. (d) The first draft of this spec shipped systemd units: replaced by cron on the Product Owner's instruction. |
| **5. Why this design does not repeat it** | Slots come from one function over the doctor's own timings. The cut-off is one function used by the screens, the write refusals and the job, so the displayed and stored statuses cannot disagree except for the job's delay, which `missed_pending` shows. The job's lock is transaction-level, and its correctness rests on the per-row conditional move, not on the scheduler, so cron's lack of catch-up and any overlap are harmless. |
| **6. Responsibility-boundary test** | There is no probabilistic component. Each user meaning has one authority: slots (`rules.slots_for`), blocked periods (`rules.blocked_by`), allowed moves (`rules.MOVES`), the cut-off and the effective status (`rules.missed_cutoff`, `service.effective_status`), charges and OP numbers (F-06 `open_visit`, `charges_due`, `next_number`), duplicates (F-06), access (`require` per route, `visible_doctor_ids`), visibility (`scoped`), change history (audit hook). The screen and the scheduler show or trigger; they never recompute. |

**Responsibility classification**

| Responsibility | Class |
|---|---|
| Slots, blocked periods, clashes, the cut-off, effective status, day view, lists | RECONSTRUCTION / MECHANICS |
| Choosing a slot, a patient, overbooking after the warning, rescheduling or cancelling a clash, closing a missed appointment | REASONING (the user's judgement) |
| Marking Missed at the cut-off | RECONSTRUCTION / MECHANICS (deterministic job) |
| Scoping, permissions, own-column limit, double-booking refusal, past-time refusal, status moves, idempotency, stale copies, no deletion | HARD ENFORCEMENT |

**Displaced owners**

| Owner | Disposition |
|---|---|
| Settings `appointments.slot_minutes`, `appointments.overbooking` (Later stage) | REUSE / MODIFY: moved to built |
| Setting `appointments.missed_cutoff` (Later stage, nullable time) | REUSE / MODIFY: re-declared as the mode choice; no stored values exist |
| `notifications` kind `patient_arrived` (built-but-unwired) | REUSE: called on arrival |
| `patients/service.register` (one function) | REUSE / MODIFY: split into steps with the same behaviour; F-06 tests are the proof |
| Prototype fixed `SLOTS` and its reason-optional cancel | RETIRE |
| Prototype Follow-ups missed tab | KEEP for F-16; F-08 adds the reception Missed tab |
| systemd units proposed in an earlier draft | DELETE (never shipped): replaced by `deploy/cron/renew-mark-missed` |

**Historical mechanisms**

| Mechanism | Principle it protected | Protected now by | Disposition |
|---|---|---|---|
| Current application's reschedule history table | Earlier times are kept | REQ-APT-006, `appointment_status_event` | REUSE (as events; F-22 loads them) |
| Current application's holiday table (empty) | Clinic closures block bookings | PRD req. 2, `holiday` | REPLACE (per-branch rows with clashes) |
| The backup's scheduled-task pattern | Operational jobs run outside the API, by the operating system | Architecture *Runtime owners* (backup) | REUSE (`mark-missed`, `schtasks` on Windows, cron on Ubuntu) |

---

*Frozen revision: <commit SHA, filled in once the planning package that binds this spec is approved
by the one planning `dia-decision`>.*
