# PRD — F-10 Treatment journeys (#62)

Master PRD feature **F-10** (`Docs/MASTER-PRD.md` §17 and §6.7, CAP-07). Requirements REQ-TRT-001 to
REQ-TRT-006, REQ-APT-007 (moved here by F-08), BR-TRT-023 to BR-TRT-025, VR-032 to VR-036, AC-TRT-01
to AC-TRT-03, AC-APT-03, decisions D-11 and D-33. Tasks F-10-T01 to F-10-T05. Lane: **High-Risk**
(patient-linked clinical records, close and reopen rights, a session record written by F-08's
arrival, and a new rule on the booking of appointments that F-08 delivered; no money is posted).

**Canonical documents.** Read at `develop` `f884a8abec09c2581f53b61becc0387233151a2d`:
`Docs/invariants.md`, `Docs/Architecture.summary.md`, `Docs/glossary.md`, `Docs/codebase-state.md`.
Architecture sections relied on: *Components* (Modules, Screens), *Request path*, *Data and
integrations* (Settings, Master data, Patients and visits, Appointments, Dates are the branch's),
*Runtime owners* (who may call an endpoint, which rows a user may see, change history, settings,
schema). Invariants that apply: inv#2, inv#3, inv#4, inv#5, inv#6, inv#8, inv#9, inv#11, inv#13,
inv#14, inv#16, inv#19, inv#21, inv#25.

## Problem

A patient's care is a course of treatment over many visits, but the new build has no record of that
course. Appointments exist (F-08) and each already carries a journey reference, but it is always
empty. Reception cannot tell which sessions belong to which concern, a patient with acne and hair
loss looks like one stream of visits, and nobody can say "3 of 6 sessions done, next visit on the
12th". The Master PRD also requires that follow-up and treatment-session appointments belong to a
journey (REQ-APT-007, AC-APT-03); F-08 moved that rule here. Consultation (F-09), procedures (F-13),
reports (F-15), photographs (F-17) and follow-ups (F-16) all need a journey to attach to.

## Who is affected

- Doctors, who start, edit, put on hold, complete, discontinue and reopen their journeys, mark
  sessions completed, and see progress. A doctor sees only the journeys where they are the treating
  doctor, unless granted `journeys.view_all`.
- Reception, who see journeys and their status (not their notes or session records), and pick a
  journey when they book follow-up or session appointments. Reception cannot close a journey.
- Procedure staff, who see every journey at their branches, mark sessions completed and add notes.
- The manager, who views journeys, and the administrator, who by default holds every journey right
  of F-10, closing and reopening included.
- Later features: F-09 (create a journey from the consultation), F-13 (completion recorded from
  executed procedures), F-15, F-16 and F-17 (items attached to a journey), F-18 (the full patient
  profile), F-19 (co-treating and visiting doctors).

## Expected outcome

A doctor opens a patient in Reception (Register and Patients) and starts a journey: treatment
category, treatment, doctor, start date and planned sessions. The patient's details panel shows one
card per journey the user may see, with a progress bar ("3 of 6 sessions"), the status, the last
visit and the next visit. Opening a card shows the journey's sessions ("Session 3 of 6"), notes and
timeline. A patient with two journeys shows two cards, each with its own sessions and next visit.
When the patient arrives for a treatment-session appointment linked to the journey, the session
shows as **attended**; it counts toward progress only once the doctor or procedure staff mark it
**completed**. A doctor or administrator can put a journey on hold, resume it, and close it as
Completed or Discontinued with outcome notes, and reopen it. Reception sees the status and has no
Close button. When reception books a follow-up or a treatment-session appointment, the booking
dialog asks for one of the patient's active journeys and refuses the booking without it. A
clinic-wide Treatments list shows active and completed journeys for the branch. A branch whose
journeys are switched off keeps every journey readable and refuses every change.

## Product requirements

1. **Journey record (T01; REQ-TRT-001, REQ-TRT-002, BR-TRT-023, VR-032 to VR-035).** A treatment
   journey belongs to one patient and one branch, and holds: treatment category and treatment (both
   from the F-04 masters, an inactive value refused for a new journey, inv#19; the treatment is
   required or optional by the setting of requirement 21), the doctor (the treating doctor), the
   start date, the planned number of sessions (a whole number, 1 or more; may be left empty where a
   treatment has no session plan), a status, and an origin. The origin is `patient` in F-10; F-09
   adds `consultation`. A patient may have several journeys, and several may be Active at once.
2. **Statuses and moves (T02; REQ-TRT-002, VR-035, Master PRD §10 journey states).** Statuses are
   **Active, On hold, Completed and Discontinued**. Allowed moves: Active to On hold; On hold to
   Active; Active or On hold to Completed or Discontinued. A Completed or Discontinued journey can be
   reopened to Active (requirement 3a). The status list is data, not code (inv#9).
3. **Who closes (T02; REQ-TRT-006, D-11, AC-TRT-02; changed by the Product Owner, 2026-12-19).**
   Marking a journey Completed needs `journeys.close`; marking it Discontinued needs
   `journeys.cancel`. Both are held by default by the **Doctor and the Organisation admin** roles,
   and the server refuses anyone else. Reception, procedure staff and the manager see the status.
   The screen shows no Complete or Discontinue button to a user without the permission, and the
   server refuses the call anyway (inv#3). This changes D-11 and REQ-TRT-006 ("doctors only") by
   Product Owner decision; the Master PRD version at Verify records it.
3a. **Reopen (T02; REQ-TRT-006, D-11; decided in definition, rights changed 2026-12-19).** A
   Completed or Discontinued journey can be reopened to Active with a reason, only by a user holding
   `journeys.reopen` (Doctor and Organisation admin by default). A reopen without a reason is
   refused, naming the field. The reason is recorded as a `reopened` event on the timeline and kept
   as a note of kind `reopen`. The earlier outcome notes stay. Reception cannot reopen: the screen
   shows no Reopen button and the server refuses the call.
4. **Outcome notes when closing (T02; VR-036).** Closing needs outcome notes; a close without notes
   is refused, naming the field. Notes are free text that refuses control characters (inv#21).
5. **Journey notes (T01, T02; REQ-TRT-002).** Journey notes are kept in a `journey_note` table: each
   note has the journey, the text, its kind (`note`, `outcome`, `reopen` or `session_undo`), the
   author and the time. A user with `journeys.notes.create` (Doctor, Procedure staff and
   Organisation admin by default) may add a note to an Active or On hold journey. Notes are read
   only with `journeys.notes.view`; reception does not hold it, so it sees no note text, outcome
   text or reasons. Notes are never edited or deleted after saving; a correction is a new note
   (inv#5).
6. **Start a journey from the patient (T02; REQ-TRT-001, VR-033; decided in definition).** A user
   with `journeys.create` starts a journey from the patient's details panel in Reception (Register
   and Patients). The form holds category, treatment (required unless requirement 21 relaxes it),
   doctor, start date (required) and planned sessions. The treatment must belong to the chosen
   category. The doctor must work at the journey's branch. A user without `journeys.view_all` may
   name only the doctor linked to their own user account (requirement 23). The start date may be in
   the past, and in the future of the branch's local date by no more than the limit the tech spec
   sets from a setting. A closed or unavailable patient record refuses the call, as F-06 does. F-09
   will later add "create from consultation" through the same service function, with the origin
   `consultation`.
7. **Progress counts completed sessions only (T03; REQ-TRT-004, BR-TRT-025; changed by the Product
   Owner, 2026-12-19).** Progress is the number of **completed** sessions of the journey against the
   planned number (a journey with no plan shows the count only). A booked appointment never raises
   the count. An attended session that is not yet completed does not count. Cancelled, rescheduled
   and missed appointments never count. The **last visit** is the latest arrived linked appointment
   or completed session. The **next visit** is the earliest Scheduled linked appointment that is not
   in the past. One function works out progress, and it is unit-tested without a database (inv#9).
   F-13 later records completion from executed procedures through the same session record.
8. **Which appointment types need or feed a journey (T01, T03; decided in definition, meaning of the
   second flag changed 2026-12-19).** Whether an appointment type is a "follow-up" or a "treatment
   session" is not hard-coded by name. The appointment-type master carries two independent flags,
   both off by default, set in Admin › Masters: **needs a journey** (the type must be linked to a
   journey, REQ-APT-007) and **counts as a session** (an arrival of an appointment of this type,
   linked to a journey, creates an **attended** session on that journey). Every other type may
   optionally be linked to a journey. The tech spec fixes the exact columns and their migration
   defaults (inv#9, inv#19).
9. **Timeline (T03; REQ-TRT-004, BR-TRT-025, D-33, AC-TRT-03).** A journey's timeline lists, newest
   first, its own events (started, edited, put on hold, resumed, completed, discontinued, reopened, a
   note added, a session attended, completed or undone) and its linked appointments (booked, moved,
   cancelled, arrived, missed, from the F-08 events). It shows only items that belong to that
   journey (AC-TRT-03, limited to the items that exist in F-10). Note events are listed only to a
   user with `journeys.notes.view`, and session events only to a user with
   `journeys.sessions.view`. Consultations, procedures, prescriptions, reports, photographs and
   follow-ups join the timeline as F-09, F-13, F-15, F-17 and F-16 arrive; a visit or consultation
   covering several journeys will appear in each (D-33). The timeline holds ids, times and labels,
   never a free-text reason or note in the activity history (inv#8, inv#21); the journey screen
   itself shows notes to users with `journeys.notes.view`.
10. **Journey events (T01, T02, T03; REQ-TRT-004).** Every start, edit, hold, resume, completion,
    discontinuation, reopening, note, and every session attended, completed or undone, writes an
    event row with the time, the user, the old and new status where relevant, and the note or
    session id. Events are in addition to the audit history (inv#6).
11. **Journey picker in the booking dialog (T02; REQ-APT-007, AC-APT-03; decided in definition).**
    The F-08 booking dialog and the reschedule dialog gain a **Journey** field that lists the
    patient's Active journeys that the user may see. For an appointment type flagged **needs a
    journey**, a journey is required and the booking or move is refused without one, naming the
    field. For other types the link is optional. A journey of another patient, another branch or
    another organisation, one the user may not see, or one that is On hold, Completed or
    Discontinued, is refused. The rule is enforced on the server in the booking and reschedule
    service, not only in the dialog. Booking and arriving a walk-in in one step follows the same
    rule. While journeys are switched off at the branch (requirement 15), the rule is not applied and
    a booking that names a journey is refused.
12. **Existing and later appointments (T02; decided in definition).** Appointments saved before F-10
    without a journey are not changed and stay readable and usable (arrive, cancel, mark missed).
    Rescheduling an old unlinked follow-up or treatment-session appointment needs the user to pick
    an Active journey of the patient, as a new booking does. A cancel never needs a journey. Closing
    or putting a journey on hold does not touch its Scheduled appointments; they appear in the
    journey's timeline and in the day view as before, and reception decides what to do with them.
    When a journey that still has Scheduled appointments is closed, the screen warns and lists them
    (same approach as F-08 requirement 4); nothing is moved or cancelled automatically.
13. **Lists (T03, T04; REQ-TRT-005, AC-TRT-01).** The patient's details panel lists the patient's
    journeys that the user may see (requirement 23) as cards, Active first, then On hold, then
    Completed and Discontinued, each with category, treatment, doctor, status, progress, last visit
    and next visit. A patient with two journeys shows two cards with their own sessions and next
    visit (AC-TRT-01). A clinic-wide **Treatments** list in Reception shows the journeys the user may
    see at their branches, with filters for status, category, doctor and patient search, and opens
    the same journey view.
14. **Journey view (T04; REQ-TRT-004).** Opening a card shows the header (patient, category,
    treatment, doctor, start date, status, progress), the actions allowed to the user (add note,
    edit, hold, resume, complete, discontinue, reopen, complete a session, record a session, undo a
    completion), the sessions (with `journeys.sessions.view`), the notes (with
    `journeys.notes.view`), and the timeline. Loading, empty and error states on every data view;
    labelled, keyboard-accessible controls (inv#13).
15. **The `journeys.enabled` switch (T01, T02; CLAUDE.md rule; changed by the Product Owner,
    2026-12-19).** The current application has no treatment journeys, so a Settings switch
    `journeys.enabled` (default on) is declared at organisation level with a **branch override**.
    When it is off for a branch, that branch's journeys are **read-only**: existing journeys, notes
    and sessions stay readable under the permissions. Starting a journey, editing it, changing its
    status, adding a note, completing or undoing a session, and booking or moving an appointment
    with a new journey link are refused with 409 `journeys_disabled`. The AC-APT-03 booking rule is
    not applied, so F-08 books follow-up and session types without a journey as it does today.
    Nothing is ever deleted. **One exception (Product Owner, 2026-12-19, planning review S1):** an
    arrival recorded through F-08 still writes the attended session of a linked appointment of a
    "counts as a session" type while the switch is off. It is part of recording the arrival, not a
    user's change to a journey; it never counts towards progress by itself, and completing it needs
    the switch on. One central feature-access check on the server is used by every journey
    write and by the booking link check, and the screens mirror it (hiding the actions and the
    booking field, and saying the journeys are read-only). The tech spec may add a setting only
    where requirements 6, 12 and 21 need one; each is read only through `get_setting` (inv#16).
16. **Permissions and isolation (T01, T02; Master PRD §3, Treatment journeys row; inv#2, inv#3; changed by
    the Product Owner, 2026-12-19).** Codes, declared and synced, replacing the earlier
    `journeys.manage`:

    | Code | Allows | Admin | Manager | Reception | Doctor | Procedure staff |
    |---|---|---|---|---|---|---|
    | `journeys.view` | See journeys, status and progress, the timeline, the Treatments list | yes | yes | yes | yes | yes |
    | `journeys.view_all` | See and act on every journey at the user's branches, not only the user's own (requirement 23) | yes | yes | yes | no | yes |
    | `journeys.create` | Start a journey | yes | no | no | yes | no |
    | `journeys.edit` | Edit a journey, put it on hold or resume it, record a completed session without an appointment, undo a session completion | yes | no | no | yes | no |
    | `journeys.close` | Mark a journey Completed | yes | no | no | yes | no |
    | `journeys.cancel` | Mark a journey Discontinued | yes | no | no | yes | no |
    | `journeys.reopen` | Reopen a Completed or Discontinued journey | yes | no | no | yes | no |
    | `journeys.notes.view` | Read notes, outcome notes and reasons | yes | yes | no | yes | yes |
    | `journeys.notes.create` | Add a note | yes | no | no | yes | yes |
    | `journeys.sessions.view` | See a journey's session records | yes | yes | no | yes | yes |
    | `journeys.sessions.complete` | Mark an attended session completed | yes | no | no | yes | yes |

    This deliberately differs from Master PRD §3.2, where the administrator has view only on
    Treatment journeys and only the doctor closes; the Master PRD version at Verify records the
    difference. The administrator can change any role. Every route declares one rule. Every query is
    scoped to the organisation and the user's branches; a record of another organisation or branch,
    or a journey the user may not see (requirement 23), answers not found. Reading the patient
    through a journey follows `patients.view`.
17. **Audit (T01, T02; inv#6, inv#18, inv#21).** Journeys, journey notes, journey sessions and
    journey events are audited models. Their changes show in Admin › Activity history with before
    and after values. Values written to the activity history hold ids, codes and times, never a
    patient's name, mobile or the free text of a note or reason.
18. **Idempotency and concurrency (T02, T03; inv#11).** Start, status change, note creation,
    session completion and session recording honour an `Idempotency-Key`; an edit or a session
    change from an outdated copy answers 409 (the journey and the session carry `version`). Two
    simultaneous status changes to a journey give one result and one conflict. A booking made while
    its journey is being closed either succeeds against an Active journey or is refused because it
    is no longer Active; the check and the booking use the same transaction. A session completion
    racing a close is likewise either done against an Active journey or refused.
19. **Screens (T04; UI standard).** Screens follow the approved prototype (`Renew-Prototype.html`):
    the journey cards (progress bar, "n of m sessions", status chip) and the Treatments list. Before
    building, the prototype's journey screens are compared with this PRD and any difference is shown
    to the Product Owner. The screens are: the Journeys section in the Reception patient details
    panel (with Start journey, journey view, session and close dialogs), the Treatments list, and the
    Journey field of the F-08 booking and reschedule dialogs. The consultation panel of the
    prototype is F-09 and is not built. The screens use the shared components and the theme only;
    any new component is added to the gallery first. Responsive at every width; browser tests and
    sign-off screenshots at desktop width only (Product Owner decision on #11).
20. **Edit a journey (T02; decided by the Product Owner, 2026-12-19).** A user with `journeys.edit`
    can change the doctor, the start date and the planned sessions of an Active or On hold journey
    through `PATCH /journeys/{id}`. The category never changes. The treatment can be set by an edit
    only when the journey has none (a journey started while `journeys.require_treatment` was off),
    and then it must belong to the journey's category; an existing treatment is never changed, and an
    attempt answers 422. While the setting is on, an edit of a journey without a treatment needs the
    treatment to be given. The call needs the journey's `version`: an outdated copy answers 409. It
    records an `edited` event on the timeline (the names of the changed fields, never their values or
    any text; filling the treatment shows as a changed field). The doctor, start date and
    planned-session rules of requirement 6 apply to the changed fields. A Completed or Discontinued
    journey is not edited.
21. **Treatment required or optional (T01, T02; Settings; decided by the Product Owner, 2026-12-19).** A
    Settings entry `journeys.require_treatment` (organisation, on or off, default **on**). On:
    starting or editing a journey needs both a treatment category and a treatment. Off: only the
    category is needed and the treatment may be left empty; where a treatment is given, it must
    still belong to the category. The server enforces it, not only the form. A journey saved without
    a treatment shows its category alone on cards and lists.
22. **Sessions (T01, T03; REQ-TRT-004, BR-TRT-025; decided by the Product Owner, 2026-12-19).** A journey
    keeps its sessions in a session record:
    - **Attended.** When an appointment linked to a journey, of a type flagged **counts as a
      session**, is marked Arrived (including book and arrive), an **attended** session is created
      on that journey for that appointment, in the arrival's own transaction. Arrival is never
      refused because of the journey.
    - **Completed.** A user with `journeys.sessions.complete` (the doctor or procedure staff by
      default) marks an attended session **completed**. A user with `journeys.edit` (the doctor or
      the administrator by default) may also record a completed session **without an appointment**
      (with its date, not in the future), for example for a session done before the new system or
      when no appointment was booked; the session shows "recorded without an appointment". Only an
      Active journey takes a completion. Only completed sessions count toward progress.
    - **Numbering.** Completed sessions are numbered per journey in date order ("Session 3 of 6").
    - **Undo.** A user with `journeys.edit` undoes a completion with a reason. A session with an appointment returns to attended; one without an
      appointment is kept as undone and never counts. The reason is kept as a note of kind
      `session_undo`. Nothing is deleted.
    - Each change writes a session event on the timeline. F-13 later records completion from executed
      procedures through the same record.
23. **Which journeys a user sees (T02, T03; decided by the Product Owner, 2026-12-19, like F-08's
    `appointments.view_all`).** A user with `journeys.view_all` sees and acts on every journey at
    their branches, within their other permissions. A user without it sees and acts on only the
    journeys whose doctor is the doctor linked to their user account, and none when no doctor is
    linked. Every read and write, the patient cards, the Treatments list, the timeline and the
    booking picker follow this rule; another doctor's journey answers not found. Co-treating,
    assigned and visiting doctors, and time-limited sharing, are left to F-19.

## Must include

- Tests for requirements 1 to 23 (T05), including: edit of the doctor, start date and planned
  sessions with a stale `version` answering 409, an `edited` event, no change of category or
  treatment, and refusal for a user without `journeys.edit` (requirement 20); both values of
  `journeys.require_treatment` (a start and an edit without a treatment refused when on, accepted
  when off, the category always required) (requirement 21); each of the eleven permission codes on
  its routes, with the role defaults of requirement 16 (the administrator can start, complete,
  discontinue and reopen by default; reception, procedure staff and the manager cannot close);
  AC-TRT-01 (two journeys give two cards, each with its own sessions and next visit); AC-TRT-02 (a
  receptionist has no Complete, Discontinue or Reopen button, and those calls are refused by the
  server for a user without the permission); AC-TRT-03 (a journey shows only its own appointments,
  sessions and events, never another journey's, in the items F-10 has); AC-APT-03 (a follow-up or
  treatment-session appointment cannot be booked or moved without an Active journey of that
  patient; a journey of another patient, another branch, one the user may not see, an On hold or
  closed journey is refused; an optional type books with and without a journey); several Active
  journeys at once; status moves; a reopen with a reason makes the journey Active again with a
  `reopened` event; a reopen without a reason, or by a user without `journeys.reopen`, is refused;
  outcome notes required on close; sessions (requirement 22): an arrival of a linked counting type
  creates one attended session and does not raise progress, a completion raises it, a booked,
  cancelled, rescheduled or missed appointment never does, a completed session without an
  appointment counts, an undo returns the session and lowers the count, numbering follows date
  order, a completion on a journey that is not Active is refused, a completion racing a close;
  last and next visit; a booking and a close racing; stale `version` answers 409; repeated start or
  session completion with one `Idempotency-Key` makes one record; an old unlinked appointment stays
  usable; another organisation's or branch's records, and another doctor's journeys for a user
  without `journeys.view_all`, answer not found (requirement 23); note text hidden without
  `journeys.notes.view`; with the switch off at a branch, every journey write route and a booking with a
  journey are refused with `journeys_disabled` (the one exception: an arrival still writes the attended
  session of a linked counting appointment, requirement 15), every read still answers, follow-up and session types
  book without a journey, and another branch with the switch on is unaffected (requirement 15).
- Unit tests of the progress function, session numbering and the status moves without a database
  (inv#9).
- The schema through Alembic migrations only (inv#4, inv#14): `treatment_journey`, `journey_note`,
  `journey_session`, `journey_event`; the foreign key from `appointment.journey_id` (the F-08
  column, empty today) to the journey; two flags on the appointment-type master; shared columns,
  `version` on editable tables, `branch_id`, legacy trace columns. Times in UTC; "today" in the
  branch's time zone.
- New permission codes declared and synced; every new route declares its access rule (inv#3);
  `tests/test_permissions_declared.py`, the isolation tests and the settings registry test extended
  (inv#16).
- The F-08 appointment tests updated only where requirement 11 changes the answer for follow-up and
  session types; every other F-08 test stays unchanged (inv#25 still holds). F-08's arrival keeps
  its answers; it only gains the attended session of requirement 22.
- Loading, empty and error states on every data view; desktop browser test and sign-off screenshots
  beside the prototype screen.
- Development data: invented journeys and sessions added to `seed-synthetic` (inv#8).
- At Verify: the canonical documents updated, and a Master PRD version that marks the F-10 task
  statuses, records AC-APT-03 as delivered here, records the creation path (from the patient now,
  from the consultation in F-09), the progress rule (completed sessions; F-13 records completion
  from procedures), the change to D-11 and REQ-TRT-006 (doctors and administrators close and
  reopen), the eleven permission codes and their defaults, `journeys.view_all`, and the branch
  override of `journeys.enabled`.

## Must not change

- F-01 to F-08 and F-21 behaviour and tests, except the AC-APT-03 rule of requirement 11 and the
  attended session written on arrival (requirement 22). F-08's slot, overbooking, arrival, missed-job
  and visit rules are reused, not copied or altered.
- Ports 8030 and 5180; the earlier app and its servers.
- `develop` and `main`: only the Product Owner merges or pushes them (inv#1).
- No real data: journeys in development and tests are invented; nothing is copied from the current
  application or its restored databases (inv#8).

## Decision log

Decided with the Product Owner in definition (2026-12-19) and folded into the requirements above. A
row marked "superseded" was replaced by a later Product Owner decision of the same day, listed below
it.

| Question | Recommendation | Decision |
|---|---|---|
| Which feature starts first? | F-10 Treatment journeys, as F-07 and F-10 both feed F-09 | F-10 (Product Owner, 2026-12-19) |
| F-10-T02 says journeys are created from the consultation, but F-09 is not built. How are journeys created in F-10? | A doctor creates from the patient; F-09 adds the consultation path later through the same service | Doctor creates from the patient's details panel. Requirement 6 (Product Owner, 2026-12-19) |
| Progress is sessions completed of planned, but completed procedures come from F-13. What counts as a completed session in F-10? | Arrived session appointments; F-13 switches the count later | *Superseded:* a linked treatment-session appointment marked Arrived. Replaced by the "Completed sessions" decision below (Product Owner, 2026-12-19) |
| F-08 left AC-APT-03 to F-10. Enforce it now, with a journey picker in the booking dialog? | Enforce now | Enforce now. Requirements 11 and 12 (Product Owner, 2026-12-19) |
| Once a doctor marks a journey Completed or Discontinued, can it be reopened? | Doctor can reopen | Reopen with a reason, recorded on the timeline; reception cannot. Requirement 3a. Who may reopen was widened by the "Close, discontinue and reopen" decision below (Product Owner, 2026-12-19) |
| Who may start and edit a journey (`journeys.manage`)? The PRD lists the Doctor and the Organisation admin, but Master PRD §3.2 gives the administrator view only. | Follow §3.2: doctor only | Start and edit go by default to the **Doctor and the Organisation admin**. *Superseded in part:* `journeys.manage` is replaced by the granular codes below, keeping create and edit with the Doctor and the Organisation admin (Product Owner, 2026-12-19) |
| Should a doctor be able to edit a journey after starting it? The PRD names no Edit action. | Minimal edit | Yes: `PATCH /journeys/{id}` for the doctor, start date and planned sessions, with `version` (stale answers 409) and an `edited` event, needing `journeys.edit`. Requirement 20 (Product Owner, 2026-12-19) |
| When starting a journey, is the treatment required, or only the category? | Configurable, default required | A Settings entry `journeys.require_treatment` (organisation, default on): on needs category and treatment, off needs the category only. Requirements 1 and 21 (Product Owner, 2026-12-19) |
| An old follow-up or session appointment booked before F-10 has no journey. Must reception pick one on reschedule? | Yes on reschedule | Yes: an Active journey of the patient must be picked on reschedule; otherwise old appointments keep working unchanged. Requirement 12 (Product Owner, 2026-12-19) |
| **Completed sessions.** What counts as a completed session before F-13 exists? | Doctor marks complete | A booked appointment never counts. An Arrived linked appointment of a "counts as a session" type creates an **attended** session; the doctor or procedure staff (`journeys.sessions.complete`) mark it **completed**, and only completed sessions count. Cancelled, rescheduled and missed appointments never count. Sessions are numbered per journey. A completed session may be recorded without an appointment by the doctor. An undo with a reason and a timeline event. F-13 later records completion from procedures. Requirements 7, 8 and 22 (Product Owner, 2026-12-19) |
| **Visibility.** Which journeys may a doctor see and edit? | Own unless `journeys.view_all` | A new `journeys.view_all`, held by default by admin, manager, reception and procedure staff, not doctors. Without it a user sees and edits only journeys where they are the treating doctor. Reception sees status, not notes (`journeys.notes.view`). Co-treating, assigned and visiting doctors, and time-limited sharing, go to F-19. Requirements 5, 16 and 23 (Product Owner, 2026-12-19) |
| **Close, discontinue and reopen.** D-11 and REQ-TRT-006 say doctors only; who may close and reopen? | Doctors only | **Doctors and administrators** by default (`journeys.close`, `journeys.cancel`, `journeys.reopen`). Reception still has no Close. Changes D-11 and REQ-TRT-006; the Master PRD version at Verify records it. Requirements 3 and 3a (Product Owner, 2026-12-19) |
| **Granular permissions.** Which codes does F-10 declare? | Granular codes | `journeys.view`, `view_all`, `create`, `edit`, `close`, `cancel` (Discontinued), `reopen`, `notes.view`, `notes.create`, `sessions.view`, `sessions.complete`, replacing `journeys.manage`, with the role defaults of requirement 16. Session scheduling and creation codes go to F-13, photos to F-17 and F-18, reports to F-20, `journeys.assign_doctor` to F-19 (Product Owner, 2026-12-19) |
| **The `journeys.enabled` switch.** What does it do, and at what level? | Read-only when off | Organisation setting with a branch override. Off: journeys, notes and sessions stay readable; every journey write route and a journey-linked booking are refused with 409 `journeys_disabled` (the attended session written by an arrival is the one exception, decided in the planning-review row below); the AC-APT-03 rule is not applied; nothing is deleted. One central server check used by every journey write and the booking link check, mirrored on the screens. Requirement 15 (Product Owner, 2026-12-19) |
| **Appointment-type flags.** Keep the two flags? | Keep | Keep `needs_journey` and `counts_as_session` as two independent flags, both off by default, with an optional link for every other type. Requirement 8 (Product Owner, 2026-12-19) |
| **Arrival while the switch is off** (planning review S1). Does an arrival record the attended session while `journeys.enabled` is off at the branch? | Record it | Record it: the attended session is written by the arrival even while the switch is off, as the one exception to the read-only rule; completing, recording and undoing sessions stay refused. Requirement 15 (Product Owner, 2026-12-19) |

Inferred from the Master PRD and the repository, not asked, and open to correction at plan review:

- Outcome notes are required when closing (VR-036). Reception and procedure staff see the status
  (requirements 3, 4).
- Statuses are Active, On hold, Completed and Discontinued (requirement 2).
- Several journeys can be active at once (BR-TRT-023, requirement 1).
- Progress shows completed sessions of planned, last and next visit, and a timeline of the journey's
  own events, sessions and linked appointments; other item kinds join as their features arrive
  (requirements 7, 9).
- Lists per patient and clinic-wide (REQ-TRT-005, requirement 13).
- Notes go in a `journey_note` table (F-10-T01, requirement 5).
- Hold and resume go with `journeys.edit`, and the manager holds `journeys.notes.view` and
  `journeys.sessions.view` (requirement 16; the Product Owner named no code for these).
- Desktop browser tests and screenshots only.

**Open items for the tech spec** (not decided here):

1. **How a type is "follow-up" or "session".** Two flags on the appointment-type master
   (requirement 8, kept by the Product Owner). The tech spec confirms the columns, the migration
   defaults and the admin screen change.
2. **Start date limit.** Whether a future start date is allowed and how far (a setting or none).
3. **Doctor visibility.** Decided by the Product Owner on 2026-12-19 (requirement 23).
4. **Reopen details.** Whether a reopened journey keeps its original start date and planned sessions
   (assumed yes).
5. **Treatment and journey link rule.** F-10-T01 names a "link rule" column. The tech spec decides
   whether it is the appointment-type flag of requirement 8 or a per-journey field, and whether the
   treatment of a journey must match the one on a linked appointment.
6. **Where the Treatments list lives** in the Reception menu.
7. **The session record.** The tech spec designs the table, the numbering, the routes for complete,
   record and undo, and whether a completed session may stand without an appointment.

## Dependencies

- **F-04 (#25, merged):** treatment categories and treatments, doctors and their branches,
  appointment types.
- **F-06 (#44, merged):** patients, the patient details panel, branch time zones.
- **F-08 (#55, merged):** appointments, their events, booking and reschedule, Arrived, the doctor
  linked to a user, and the empty `journey_id` column.
- **F-03 (merged):** the settings registry, including branch-scoped settings. **F-21 (merged):** the
  activity history.

## Deferred / out of scope

- Creating a journey from the consultation: **F-09**, through the same service.
- Recording session completion from executed procedures, and session scheduling and creation
  permissions: **F-13**.
- Consultations, procedures, prescriptions, reports, photographs and follow-ups on the timeline:
  **F-09, F-13, F-15, F-17, F-16** as each is built.
- Journey photographs and their permissions (`journeys.photos.*`): **F-17** and **F-18**.
- Journey reports and their permissions (`journeys.reports.*`): **F-20**.
- Co-treating, assigned and visiting doctors, time-limited sharing, and `journeys.assign_doctor`:
  **F-19** (multi-location consultation).
- The consultation panel and the full patient profile with its journey tab: **F-09** and **F-18**.
- Follow-up due dates, lead time and overdue follow-ups: **F-16**.
- Merging or moving appointments between journeys: not built; a PRD change if wanted.
- Migration of historical journeys: **F-22**.
- WhatsApp or other messages about journeys: **F-24**.

---

*Frozen revision: <commit SHA, filled in once the PRD is approved>.*
