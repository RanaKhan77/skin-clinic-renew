# PRD — F-08 Appointments (#55)

Master PRD feature **F-08** (`Docs/MASTER-PRD.md` §17 and §6.4, CAP-04). Requirements REQ-APT-001 to
REQ-APT-011, BR-APT-012 to BR-APT-015, AC-APT-01 to AC-APT-04, decisions D-07, D-08 and D-31. Tasks
F-08-T01 to F-08-T06. Lane: **High-Risk** (patient-linked records, a scheduled status job, overbooking with permission and
audit, and the visit with its charges opened on arrival; no money is posted).

**Canonical documents.** Read at `develop` `65217468f38690d962cc156692302a68c6fd4784`:
`Docs/invariants.md`, `Docs/Architecture.summary.md`, `Docs/glossary.md`, `Docs/codebase-state.md`.
Architecture sections relied on: *Components* (Modules, Screens, Command line), *Request path*,
*Data and integrations* (Settings, Number series, Master data, Patients and visits, Dates are the
branch's), *Runtime owners* (who may call an endpoint, which rows a user may see, change history,
settings, schema). Invariants that apply: inv#1, inv#2, inv#3, inv#4, inv#5, inv#6, inv#8, inv#9,
inv#11, inv#13, inv#14, inv#16, inv#17, inv#18, inv#19, inv#21.

## Problem

Reception cannot yet book a patient for a later time. Patients and visits exist (F-06), and the
doctors' weekly timings exist (F-04), but nothing turns them into a diary. Without appointments the
front desk keeps a paper book, double bookings happen, patients who do not come are not counted, and
a patient who arrives is not tied to the booking made for them. Consultation (F-09), follow-ups (F-16)
and WhatsApp reminders (F-24) all need appointments to hang off.

## Who is affected

- The receptionist, who books, moves and cancels appointments, marks arrival and works the missed list.
- Doctors, who see their own day (the patients who have arrived).
- The manager, who views the diary and may be given the right to manage it.
- The administrator, who sets the slot length, overbooking and the missed cut-off in Settings.
- Later features: F-09 (the doctor's queue on the same visits), F-10 (the treatment journey link),
  F-16 (follow-ups) and F-24 (messages).

## Expected outcome

Reception opens Reception › Appointments and sees one day with one column per doctor. Free slots,
taken slots, holidays and leave are visible at a glance. Clicking a free slot opens the booking dialog
for an existing or new patient. Reception can move or cancel a booking, and mark a patient arrived;
arrival opens the visit with the doctor (OP number, charges, slip) and the patient shows in a simple
"Arrived today" list for that doctor. Past times and taken slots cannot be booked. Appointments the
patient did not keep turn Missed at the cut-off, on their own, and appear in a missed list for
reception. Every booking, move, cancellation, arrival and overbooking is in the activity history.

## Product requirements

1. **Doctor timings become slots (T01; REQ-APT-001, REQ-APT-009, D-07).** For a doctor, branch and
   date, the available slots come from the doctor's weekly timing for that day (F-04: start, end,
   break, valid from and to). The slot length is the timing's slot length, else the setting
   `appointments.slot_minutes` (default 15). A date outside every timing, inside a break or past the
   last slot has no slot. The slot rules sit in one place and are unit-tested without a database
   (inv#9).
2. **Clinic holidays (T01; REQ-APT-001).** A clinic holiday is added per branch for a date, with a
   name. A holiday blocks new bookings for every doctor at that branch on that date. A holiday can be
   edited, deactivated and reactivated; it is never deleted (inv#5). Adding one over a day that
   already has appointments is allowed; see requirement 4.
3. **Doctor leave (T01; REQ-APT-001).** Leave is added for a doctor and a branch, for a whole day or
   part of a day (from and to times), with a reason. Leave blocks new bookings in that period only.
   It can be edited, deactivated and reactivated; never deleted (inv#5).
4. **Clashes are shown, not moved (T01; decided in definition).** When a holiday or leave is saved
   over days that already hold Scheduled appointments, the save succeeds and the screen lists the
   clashing appointments (patient, doctor, date, time). The same clashes show on the day view and
   in a "Needs attention" list until reception reschedules or cancels each one. Nothing is moved,
   cancelled or messaged automatically.
5. **Book an appointment (T02; REQ-APT-001, REQ-APT-002, REQ-APT-008).** A booking holds the
   patient, branch, doctor, date and start time, an appointment type, an optional note and a source.
   The branch is a clinic branch only (see requirement 16). Appointment type comes from the F-04
   appointment type master (an inactive value is refused for new bookings, inv#19). The doctor must
   work at that branch, and the time must be a free slot of the doctor's timing, outside any holiday
   or leave. A failed rule names the field and the reason.
6. **Statuses (T02; REQ-APT-008, BR-APT-015).** Statuses in F-08 are **Scheduled, Arrived,
   Cancelled and Missed**. Allowed moves: Scheduled to Arrived, Cancelled or Missed. An arrived,
   cancelled or missed appointment cannot be moved or cancelled again; a missed appointment can be
   rebooked as a new appointment. **Completed** is set by the consultation (F-09) and is not set
   here; the status list keeps room for it. Reschedule is an event, not a status.
7. **Status events (T02; REQ-APT-006, BR-APT-013).** Every booking, reschedule, cancellation,
   arrival and missed-marking writes an event row with the time, the user, the old and new time
   where relevant, and the reason. The events are in addition to the audit history (inv#6) and are
   shown on the appointment.
8. **Reschedule (T02; REQ-APT-006, BR-APT-013).** A Scheduled appointment can be moved to another
   free slot (the same rules as requirement 5). The earlier times stay in the appointment's history
   with who moved it and an optional reason. A move is refused from an outdated copy (inv#11).
9. **Cancel (T02; REQ-APT-006, BR-APT-013).** A Scheduled appointment is cancelled with a reason in
   free text; a cancel without a reason is refused. The appointment stays, readable and listed as
   Cancelled, and frees its slot (inv#5).
10. **Past times (T02; BR-APT-012).** A time that has already passed on the branch's local clock
    cannot be booked or moved to. Today is the date in the branch's time zone, as in F-06
    (*Dates are the branch's*, inv#14). A walk-in (requirement 13) is the same-day case, not an
    exception to this rule: the booking is for the current or a later slot.
11. **Taken slot and overbooking (T04; REQ-APT-010, D-08, AC-APT-01).** A slot that already holds a
    Scheduled or Arrived appointment of that doctor shows **Slot taken** and is refused. When the
    setting `appointments.overbooking` is on (default off) and the user holds the permission
    `appointments.overbook`, the user may add patients to the taken slot, up to the setting
    `appointments.overbook_max_per_slot` extra patients per slot (organisation scope, whole number,
    default 1, range 1 to 5; Product Owner decision, 2026-12-18). Each extra patient gets a warning
    first, the `overbooked` flag, a note on the event, and a dedicated overbooking entry in the audit
    history. Beyond the cap the answer is `overbook_limit`. The cap is checked under the same
    doctor-day lock as the booking itself (requirement 23). A user without the permission is refused whatever the setting says; the setting off
    refuses everyone. Two bookings made at once for the last free slot give one booking and one
    "Slot taken" (inv#11).
12. **Arrival opens the visit (T02; REQ-APT-005, BR-APT-015, AC-APT-02).** Marking a Scheduled
    appointment Arrived, on its own date, opens the F-06 visit for that patient, branch and doctor
    in the same transaction: OP number from the `visit` series, department, visit type from the
    appointment type, and the charges due worked out by F-06's `charges_due` rule. F-08 adds no
    second charges rule. The appointment is linked to its visit. A repeated arrival click, or one
    with the same `Idempotency-Key`, opens one visit (inv#11, inv#17). The patient's closed or
    unavailable record, a doctor who no longer works at the branch, or any other refusal of F-06's
    `open_visit` stops the arrival with F-06's message and changes nothing. Arrival on another date
    is refused. The doctor is told through the in-app notification `patient_arrived`
    (F-21, kind already declared as "F-06/F-08").
13. **Walk-in and enquiry source (T04; REQ-APT-003).** A same-day booking can be made and marked
    arrived in one step (Book and arrive) for a walk-in. A future booking records its source: Walk-in,
    Phone, Website, WhatsApp or Other, a plain fixed list. No phone, website or WhatsApp
    integration is built.
14. **Arrived today list (T02, T05; REQ-APT-005, AC-APT-02).** For each doctor, a simple read-only
    list shows the patients marked arrived today: time of arrival, patient, OP number, appointment
    type. It appears at once after arrival. The full Doctor › Queue (waiting time, treatment,
    consultation, status changes) is F-09 and reads the same visits.
15. **Missed at the cut-off (T03; REQ-APT-011, BR-APT-014, D-31, AC-APT-04).** A scheduled job sets
    a Scheduled appointment to **Missed** when the cut-off passes with no arrival. The cut-off is
    chosen in Settings: the end of the clinic day (default), a number of minutes after the slot, or
    the next morning at a set time. The end of the clinic day is the end of the doctor's last timing
    that day at that branch. The job runs once per cut-off: running it twice, or two copies of it
    at once, marks each appointment once and writes one event (inv#11). It uses the branch's time
    zone, is audited as a system action, and its result is the missed list on Reception ›
    Appointments (patient, doctor, date and time, with **Close** and **Rebook**). Close needs a reason; the status stays Missed, a `missed_closed`
    status event is recorded and the item leaves the list. Rebook makes a new booking linked to
    the missed one. The list never offers Cancel: a missed appointment cannot be cancelled
    (requirement 6). The job needs no
    external service and is started the way F-01's backup is: a command on the command line that a
    scheduler calls; the exact scheduler is decided in the tech spec.
16. **Clinic branches only (T02; REQ-APT-001; decided in definition).** Appointments are made only
    at clinic branches, as F-06 visits are. A branch that is an outside location (REQ-LOC-007) is
    refused with a clear message, and the booking dialog offers clinic branches only. The Location
    field of the prototype shows the clinic branches.
17. **New and existing patients (T02, T05; REQ-APT-001).** The booking dialog finds an existing
    patient with F-06's search (name, mobile, patient number). A new patient is registered with
    F-06's registration rules: the same required fields and the same duplicate check and message.
    See the open item on quick-add in the decision log.
18. **Treatment journey link (T02; REQ-APT-007; decided in definition).** An appointment has an
    optional journey reference that is empty and unused until F-10 builds journeys. F-08 does not
    enforce REQ-APT-007 and does not block a follow-up or treatment-session appointment without a
    journey. AC-APT-03 is **moved to F-10**.
19. **Settings (T01, T03, T04; REQ-APT-009, REQ-APT-010, REQ-APT-011).** `appointments.slot_minutes`,
    `appointments.overbooking` and `appointments.missed_cutoff` move from Later stage to built, in
    the Appointments area, with the missed-cut-off choice described in requirement 15 (the exact
    setting shape is a tech spec item). One new setting is added, `appointments.overbook_max_per_slot`
    (requirement 11). All are read only through `get_setting` (inv#16). No new
    switch to turn appointments off is added unless the tech spec finds a feature the current
    application lacks; where one is needed (for example holidays and leave) it follows the
    CLAUDE.md rule.
20. **Reception › Appointments (T05; REQ-APT-004; decided in definition).** The screen follows the
    approved prototype: a **day view** with one column per doctor, previous and next day buttons, a
    date picker, free slots that open the booking dialog when clicked, existing bookings that open
    the appointment dialog (details, history, reschedule, cancel, mark arrived), holidays and leave
    shown as blocked, and the Arrived today and Missed lists. The **week view is not built**. A
    patient's WhatsApp lines in the prototype are not built (F-24). Loading, empty and error states
    on every data view; labelled, keyboard-accessible controls; the calendar can be used from the
    keyboard (inv#13). The screen uses the shared components and the theme only; any new component
    is added to the gallery first. Responsive at every width; browser tests and sign-off screenshots
    at desktop width only (Product Owner decision 7744215012 on #11). Screens: Reception ›
    Appointments, and the holidays and leave panel (Settings area or a tab; the tech spec places it).
21. **Permissions and isolation (T01, T02, T04; §3 roles; inv#2, inv#3).** New codes, declared and
    synced: `appointments.view` (Organisation admin, Manager, Reception, Doctor limited to their own
    column, Procedure staff), `appointments.manage` (book, move, cancel, mark arrived: Organisation
    admin, Reception), `appointments.overbook` (Organisation admin, Manager, and Reception only if the
    administrator grants it), `appointments.schedule.manage` (holidays and leave: Organisation admin,
    Manager), `appointments.view_all` (see every doctor's column: Organisation admin, Manager,
    Reception and Procedure staff by default, and grantable to any doctor; a user without it sees
    only the doctor linked to their own account). Defaults follow §3 (Appointments: Admin F, Manager V, Reception F, Doctor V own, Procedure
    staff V) and the administrator can change any role. Every route declares one rule. Every query
    is scoped to the organisation and the user's branches; a record of another organisation or branch
    answers not found. Reading a patient through an appointment follows `patients.view`.
22. **Audit (T02, T04; inv#6, inv#18).** Appointments, events, holidays and leave are audited
    models. Booking, reschedule, cancel, arrival, missed-marking, overbooking, holiday and leave
    changes show in Admin › Activity history with before and after values. Events written for the
    activity history hold ids and times, never a patient's name, mobile or the free text of a reason
    (inv#8, inv#21).
23. **Idempotency and concurrency (T02, T06; inv#11).** Booking, reschedule, cancel and arrival
    honour an `Idempotency-Key`; an edit from an outdated copy answers 409; two simultaneous bookings
    of one slot cannot both succeed except by permitted overbooking.

## Must include

- Tests for requirements 1 to 23 (T06), including: AC-APT-01 (a taken slot shows "Slot taken"
  unless the setting is on and the user holds the permission; each of the four combinations);
  AC-APT-02 (an arrival opens the visit with an OP number and charges, and the patient is in the
  doctor's Arrived today list at once); AC-APT-04 (at the cut-off, unarrived appointments become
  Missed and are in the missed list; an arrived one stays); double booking refused, including two
  simultaneous requests; the job runs once (twice, and in parallel, marks each appointment once with
  one event); past times refused; cancel without a reason refused; reschedule keeps the earlier
  times; a holiday or leave blocks new bookings but a save over existing appointments succeeds and
  lists the clashes without changing them; an outside-location branch is refused; Completed cannot
  be set by F-08; a follow-up or session appointment without a journey is accepted (AC-APT-03 moved
  to F-10); another organisation's or branch's records answer not found; a doctor sees only their own
  column; each route's permission.
- Unit tests of the slot rules, the cut-off rules and the status moves without a database.
- The schema through Alembic migrations only (inv#4, inv#14): appointment, appointment event,
  clinic holiday, doctor leave; shared columns, `version` on editable tables, `branch_id`, legacy
  trace columns (inv#14). Times in UTC; "today" in the branch's time zone.
- New permission codes declared and synced; every new route declares its access rule (inv#3);
  `tests/test_permissions_declared.py` and the isolation tests extended.
- The three Later-stage settings built and declared; the settings registry test stays green (inv#16).
- Loading, empty and error states on every data view; desktop browser test and sign-off
  screenshots beside the prototype screen.
- Development data: invented appointments added to `seed-synthetic` (inv#8).
- At Verify: the canonical documents updated, and a Master PRD version that marks the F-08 task
  statuses, records AC-APT-03 as moved to F-10, REQ-APT-005 / AC-APT-02 as delivered through the
  Arrived today list, REQ-APT-001 as clinic branches only, and the Completed status as set by F-09.

## Must not change

- F-01 to F-06 and F-21 behaviour and tests. F-06's `open_visit`, `charges_due`, registration and
  duplicate rules are reused, not copied or altered.
- Ports 8030 and 5180; the earlier app and its servers.
- `develop` and `main`: only the Product Owner merges or pushes them (inv#1).
- No real data: appointments in development and tests are invented; nothing is copied from the
  current application or its restored databases (inv#8).

## Decision log

Decided with the Product Owner in definition (2026-12-18) and folded into the requirements above.

| Question | Recommendation | Decision |
|---|---|---|
| REQ-APT-007 / AC-APT-03 want follow-up and session appointments linked to a journey, but journeys are built in F-10. What does F-08 do? | Optional link now; F-10 enforces the rule | Link later in F-10. Requirement 18; AC-APT-03 moved to F-10 (Product Owner, 2026-12-18) |
| AC-APT-02 wants the arrived patient in the doctor's queue; the full queue is F-09. What does F-08 deliver? | Arrival opens the F-06 visit; a simple read-only list per doctor; F-09 builds the full queue on the same visits | Arrival opens the visit; simple list. Requirements 12 and 14 (Product Owner, 2026-12-18) |
| A holiday or leave is added over a day with booked appointments. What happens? | Allow it and list the clashes; move nothing | Allow, list clashes. Requirements 2 to 4 (Product Owner, 2026-12-18) |
| The task says "day and week calendar"; the prototype has only the day view. Build the week view? | Day view only | Day view only; week view not built. Requirement 20 (Product Owner, 2026-12-18) |
| REQ-APT-001 allows booking "by branch or location". F-06 refuses visits at outside locations. | Clinic branches only | Clinic branches only. Requirement 16 (Product Owner, 2026-12-18) |
| Who sees which doctors' appointments? (decided at the tech spec) | A fifth permission `appointments.view_all` for everyone except doctors; a doctor without it sees only their own appointments | Doctors see their own column; `appointments.view_all` held by admin, manager, reception and procedure staff, grantable to any doctor (Product Owner, 2026-12-18) |
| How many extra patients may be added to a taken slot when overbooking is allowed? (decided at the planning review) | One more, as the first PRD draft said; or no cap | A cap from Settings: `appointments.overbook_max_per_slot`, default 1, range 1 to 5; beyond it `overbook_limit` (Product Owner, 2026-12-18) |
| The missed list offered "Cancel" while a missed appointment cannot be cancelled. What does the list offer? (decided at the tech spec) | "Close" with a reason (stays Missed, records an event, leaves the list) and "Rebook" (a new booking linked to it) | Close with reason, and Rebook. A missed appointment is never cancelled (Product Owner, 2026-12-18) |

Inferred from the Master PRD and the repository, not asked, and open to correction at plan review:

- Statuses are Scheduled, Arrived, Cancelled and Missed; Completed comes from F-09; reschedule is an
  event, not a status (requirements 6 and 7).
- Cancel needs a free-text reason; past times cannot be booked (requirements 9 and 10).
- Slot length is the doctor timing's slot length, else the setting (D-07, requirement 1).
- Overbooking is off by default and needs the permission as well (D-08, requirement 11).
- The missed job sets the status once per cut-off; default end of the clinic day (D-31, requirement 15).
- Appointment source (walk-in, phone, website, WhatsApp, other) is recorded as a value, with no
  integration (requirement 13).

**Open items for the tech spec** (not decided here):

1. **Quick-add of a new patient.** F-06's `register` always opens a visit in the same step, and a
   booking must not open a visit before the patient arrives. The tech spec chooses between (a) a
   patient-only save in `modules/patients` that applies the same required fields, duplicate check
   and patient number rules as `register` and opens no visit, or (b) another route that reuses
   `register`'s checks. Either way F-08 may not copy F-06's rules. Any change to F-06 must keep its
   behaviour and tests unchanged. Recommended: (a), a patient-only save with the same checks.
2. **Shape of the missed cut-off setting.** The catalogue entry `appointments.missed_cutoff` is a
   single time (empty meaning the end of the clinic day). D-31 needs three modes. The tech spec decides
   whether to add a mode setting and a minutes setting beside it, and what "end of the clinic day"
   means for a doctor with several timings.
3. **How the job is started.** A command-line entry point and the scheduler that calls it (as the
   backup job is today); the choice must keep "once per cut-off" under repeats and overlaps.
4. **Where holidays and leave are edited** (a Settings page or a tab on the Appointments screen) and
   whether F-04's doctor form links to leave.
5. **Switches under the CLAUDE.md rule.** Which parts, if any, the current application lacks
   (holidays, leave, overbooking, the missed list). Only the existing overbooking setting is
   assumed.

## Dependencies

- **F-04 (#25, merged):** doctors (branches, weekly timings with slot length, break and validity),
  appointment types, departments.
- **F-06 (#44, merged):** patients, search, duplicate check, `open_visit`, `charges_due`, the OP
  slip, the `visit` number series, branch time zones.
- **F-03 (merged):** the settings registry and number series engine.
- **F-21 (merged):** the notification `patient_arrived` and the activity history.

## Deferred / out of scope

- Enforcing that a follow-up or treatment-session appointment has a journey (REQ-APT-007, AC-APT-03):
  **F-10**. F-08 stores the optional link only.
- The full Doctor › Queue (waiting time, treatment, consultation) and the Completed status:
  **F-09** (REQ-CON-001).
- The week view (F-08-T05 wording): not built.
- Appointments at outside locations: a later feature, with a PRD version.
- WhatsApp confirmations, reminders and missed-appointment notices, and the notification switches
  for them: **F-24**.
- Follow-up due dates, lead time and overdue follow-ups: **F-16**.
- Billing of the consultation or registration fee: F-11 (F-06 stores the amounts due).
- Migration of historical appointments: F-22.

---

*Frozen revision: <commit SHA, filled in once the PRD is approved>.*
