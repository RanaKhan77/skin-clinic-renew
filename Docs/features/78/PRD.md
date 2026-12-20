# PRD — F-09 Doctor consultation and voice notes (typed) (#78)

Master PRD feature **F-09** (`Docs/MASTER-PRD.md` §17, §6.5 CAP-05 and §6.6 CAP-06). Requirements
REQ-CON-001 to REQ-CON-010, REQ-VOI-001 to REQ-VOI-004, REQ-VOI-006, REQ-PRT-001 (case sheet), BR-CON-016
to BR-CON-018, BR-VOI-019 to BR-VOI-022, VR-023 to VR-031, AC-CON-01 to AC-CON-04, AC-VOI-01, AC-VOI-02,
decisions D-06, D-09, D-10, D-33; print layout §10.1.6; migration row §9.14.3 (`Tbl_TreatmentHistory`,
loaded by F-22). Tasks F-09-T01 to F-09-T07. Lane: **High-Risk** (patient clinical records with
versions and a reopen right, the own-queue rule, and the records that later drive procedure
confirmation (F-12) and dispensing (F-15); no money is posted).

**Canonical documents.** Read at `develop` `0deb16f`: `Docs/invariants.md`,
`Docs/Architecture.summary.md`, `Docs/glossary.md`, `Docs/codebase-state.md`. Architecture sections
relied on: *Components* (Modules, Screens, Development data), *Request path*, *Data and integrations*
(Settings, Master data, Patients and visits, Appointments, Treatment journeys, Initial assessment,
Dates are the branch's), *Runtime owners*. Invariants that apply: inv#2, inv#3, inv#4, inv#5, inv#6,
inv#8, inv#9, inv#11, inv#13, inv#14, inv#16, inv#19, inv#21, inv#26.

## Problem

Patients arrive (F-08), have an open visit (F-06), an intake assessment (F-07) and treatment journeys
(F-10), but the doctor has nowhere to record the consultation itself. The new build has no doctor
queue, no case sheet, no diagnosis, no procedure or medicine advice, and no follow-up date, so the
plan cannot reach reception and the pharmacy and nothing can be printed for the patient. Procedure
confirmation (F-12), procedure execution (F-13), prescriptions and dispensing (F-15), follow-ups (F-16),
outside reports (F-17) and multi-location consultation (F-19) all build on the consultation.

## Who is affected

- Doctors, who see their queue for today, open a patient, review the profile (assessment, earlier
  consultations, journeys), record the consultation under one or more journeys, submit it, print the
  case sheet, and reopen it with a reason when it must change.
- Junior doctors, as permitted by their role.
- Reception and pharmacy, who later receive the procedure recommendations (F-12) and prescriptions
  (F-15) recorded here; in F-09 they see neither the clinical notes nor a queue of their own.
- The administrator, who holds every consultation right by default.
- Later features: F-12, F-13, F-15, F-16, F-17, F-18 (the full patient profile), F-19, F-22 (the
  clinic's 11,707 past case sheets loaded into the tables F-09 builds).

## Expected outcome

A doctor opens **Doctor › My patients** and sees today's patients assigned to or arrived for them at
the active branch, in arrival order, with waiting time and status (waiting, in consultation, done).
Opening one shows the patient's profile: demographics, the intake assessment or "Assessment not
done" (D-06), earlier consultations and the patient's journeys. The doctor works on one or more
treatment journeys, picking existing ones or starting a new one, and records complaints and
observations, vitals, diagnoses (keyword master with inline add, plus free text), procedure
recommendations, prescription lines, investigations, a follow-up date or interval or "not required",
a billing comment for the desk, and typed notes. Each diagnosis, procedure, prescription line,
investigation and follow-up belongs to one of the consultation's journeys. On submit the case sheet is
locked and can be printed on A4. A consultation covering acne and hair loss appears in both journeys'
histories, each with only its own items. A doctor who must change a submitted case sheet reopens it
with a reason; every submit keeps a version.

## Product requirements

1. **Doctor queue (T02; REQ-CON-001).** Doctor › My patients lists today's visits at the active clinic
   branch whose doctor is the signed-in user's linked doctor, in arrival order, with patient, OP
   number, waiting time since arrival, the patient's Active journeys and a status (waiting, in
   consultation, done). Loading, empty and error states.
2. **Patient profile in the consultation (T02, T06; REQ-CON-002, D-06).** Opening a queue entry shows
   demographics, the intake assessment of the visit (F-07) or "Assessment not done" with Fill
   assessment for a user allowed to fill it, earlier consultations of the patient at the user's
   branches, and the patient's journeys. Diagnostic reports join with F-17.
3. **Consultation on the visit (T01; REQ-CON-003).** A consultation belongs to one visit (F-06) of the
   patient, at the visit's branch, written by the visit's doctor; a visit has at most one consultation.
   A consultation can be started only for a visit dated today on the branch clock, and not for a
   closed or inactive patient.
4. **Clinical content (T02; REQ-CON-003, VR-023 to VR-025, VR-031, D-09).** Complaints and observations
   (free text), vitals from the clinical field master (configurable), one or more diagnoses from the
   diagnosis keyword master with inline add of a new keyword (offered to every doctor from then on,
   AC-CON-04) plus free text, and a free-text billing comment for the desk (REQ-CON-009).
5. **Journeys (T02; REQ-CON-004, REQ-CON-010, BR-CON-016, VR-026, D-33, AC-CON-02, AC-CON-03).** The
   doctor selects one or more of the patient's Active journeys or starts a new one from the
   consultation (through F-10's start service, origin `consultation`). A consultation cannot be
   submitted without at least one journey. Each diagnosis, procedure recommendation, prescription
   line, investigation and follow-up is tagged to exactly one of the consultation's journeys, and a
   journey's history shows only its own items.
6. **Procedure recommendations (T02; REQ-CON-005, VR-027).** One or more procedures from the procedure
   master, each with instructions, planned sessions and a planned date or time where known, tagged to
   a journey. F-09 stores them and prints them; F-12 builds reception's "Procedures to confirm" list
   from these records (BR-CON-017).
7. **Prescription lines (T02; REQ-CON-006, VR-028).** One or more lines from the medicine master
   (item, unit, dosage, days, remarks), each tagged to a journey, plus an optional prescription text.
   F-09 stores and prints them; F-15 builds the pharmacy queue and dispensing from these records.
8. **Investigations (T02; REQ-CON-006, VR-029).** One or more investigations from the investigation
   master, each tagged to a journey.
9. **Follow-up (T02; REQ-CON-007, VR-030).** A follow-up per consultation, tagged to a journey: a date,
   an interval (converted to a date on the branch clock), or "follow-up not required". F-16 builds the
   follow-up lists and reminders from these records.
10. **Submit, lock, reopen and versions (T03; BR-CON-018).** A consultation is a draft until the doctor
    submits it. Submitting locks it and records a version (who, when). A user with the amend right
    (the author and the administrator by default) reopens a submitted consultation with a reason
    (required), edits, and submits again, which records the next version; every earlier version stays
    readable with who, when and the reason. Reopen and amend are audited. Items a later feature has
    already acted on (a confirmed procedure, a dispensed line) cannot be removed by an amend, only
    added to; F-09 provides the rule, F-12 and F-15 set the "acted on" marks.
11. **Typed notes with versions (T04; REQ-VOI-001 to REQ-VOI-004, BR-VOI-019 to BR-VOI-022, AC-VOI-01).**
    Until a speech-to-text provider is chosen (D-10, REQ-VOI-006), notes are typed (BR-VOI-022). Each
    clinical notes field keeps its earlier versions and a "reviewed" mark set by the doctor; a draft
    that is not confirmed never replaces the saved value (AC-VOI-01). The settings
    `consultation.speech_service` and `consultation.keep_recordings` stay at their declared stage; no
    audio is recorded or kept in F-09 (AC-VOI-02 holds trivially). The speech adapter and the
    microphone button come with the pilot.
12. **Case sheet print (T05; REQ-PRT-001, §10.1.6).** A submitted consultation prints an A4 case sheet
    with prescription: patient block (name, age, sex, phone, address, patient ID, date, doctor), the
    clinical block (findings, treatment and procedures, investigations, next follow-up), the medicines
    table (item, unit, dosage, days, remarks) and prescription text, the added fields (journey names,
    the doctor's registration number, allergies where known), and a footer with the consultant
    signature and page x of y; the header from the organisation and branch (F-02). In F-09 it is a
    browser print page built with the shared print component, like F-06's OP slip; F-11 builds the
    server PDF engine and moves this template onto it (Product Owner decision).
13. **Permissions and isolation (Master PRD §3; inv#2, inv#3).** New permission codes, decided in the
    tech spec, cover the queue and reading, writing and submitting one's own consultations, reading
    earlier consultations, and reopening (amend). A doctor writes and submits only consultations of
    visits whose doctor is linked to them; a doctor reads every earlier consultation of a patient at
    their branches; the administrator holds every right; reception and pharmacy see no clinical
    notes. Every route declares one rule; every query is scoped to the organisation and the user's
    branches; another organisation's or branch's records answer not found.
14. **Audit, idempotency and concurrency (inv#6, inv#11, inv#21).** Consultations and their items are
    audited; clinical free text is masked in the audit row and never appears in a log or error. Saving,
    submitting and reopening take an `Idempotency-Key` where they create records; a stale `version`
    answers 409; two simultaneous submits or reopens give one result and one conflict; two starts for
    one visit give one consultation.
15. **Screens (T06; UI standard).** Screens follow the approved prototype (`Renew-Prototype.html`):
    **Doctor › My patients** (the queue) and **Doctor › Consultation** (profile, journeys, the sections
    above, submit, reopen, version history, print). The tech spec compares them with the prototype and
    lists the differences for Product Owner approval. Loading, empty and error states on every data
    view; labelled, keyboard-accessible controls.
16. **No Settings switch.** The current application has consultations, so the CLAUDE.md switch rule
    does not apply; the tech spec adds a setting only where a requirement needs a configurable value,
    read only through `get_setting` (inv#16).

## Must include

- Tests for requirements 1 to 16 (T07), including: AC-CON-02 (no submit without a journey); AC-CON-03
  (a consultation covering two journeys shows in both journeys' histories, each with only its own
  diagnoses, procedures and prescription lines); AC-CON-04 (an inline diagnosis keyword is offered to
  every doctor afterwards); AC-VOI-01 (an unconfirmed note draft never replaces the saved value); the
  queue lists only the doctor's own visits of today in arrival order; a doctor cannot write another
  doctor's consultation but can read it; reception and pharmacy refused the clinical content; one
  consultation per visit, also under two simultaneous starts; a submitted consultation is locked,
  reopen without a reason is refused, reopen by a user without the amend right is refused, each submit
  keeps a version readable with who, when and why; a stale `version` answers 409; another
  organisation's or branch's records answer not found; inactive master values refused for new items;
  clinical free text masked in the audit row and absent from logs and error bodies; the case sheet
  print shows the §10.1.6 blocks. AC-CON-01 is tested for the stored records in F-09 and completed by
  F-12 (procedures list) and F-15 (pharmacy queue).
- Unit tests without a database (inv#9) of the journey-tagging rule, the follow-up interval to date,
  the queue order and status, and the amend rule for items acted on downstream.
- The schema through Alembic migrations only (inv#4, inv#14): consultation, its versions, vitals,
  diagnosis links, consultation journeys, procedure recommendations, prescription lines,
  investigation orders, follow-up, notes with versions; shared columns, `version`, `branch_id`, legacy
  trace columns (F-22 loads `Tbl_TreatmentHistory` into them, §9.14.3). Times in UTC; "today" in the
  branch's time zone.
- New permission codes declared and synced; every new route declares its access rule (inv#3); the
  isolation tests extended.
- Loading, empty and error states on every data view; desktop browser test and sign-off screenshots
  beside the prototype screens.
- Development data: invented consultations added to `seed-synthetic` (inv#8).
- At Verify: the canonical documents updated, and a Master PRD version that marks the F-09 task
  statuses and records the handoff decisions (procedures and prescriptions recorded in F-09, lists in
  F-12 and F-15), the visibility rule, the reopen-with-versions rule, typed notes until the pilot, and
  the case sheet as a print page until F-11's PDF engine.

## Must not change

- F-01 to F-08, F-10 and F-21 behaviour and tests. F-06's visits, F-07's assessments, F-08's
  arrivals and F-10's journey service are reused, not copied or altered beyond what F-09 calls.
- Ports 8030 and 5180; the earlier app and its servers.

## Open product decisions

All five were decided by the Product Owner on 2026-12-20, at the tech spec (its Open architecture decisions), and are recorded in the decision log below.


1. The permission codes and exact role defaults, including whether a junior doctor writes
   consultations or only drafts them (requirement 13).
2. What "assigned" means for the queue beyond the visit's doctor: whether booked appointments of today
   that have not arrived also show (requirement 1).
3. Whether a consultation may be started only after arrival (an open visit) or also from a booked
   appointment (requirement 3).
4. Which earlier consultations the profile shows by default: all, or the patient's journeys' only
   (requirement 2).
5. Whether the follow-up is one per consultation or one per journey (requirement 9).

## Decision log

Decided with the Product Owner in definition (2026-12-20) and folded into the requirements above.

| Question | Recommendation | Decision |
|---|---|---|
| Which feature starts next? | F-09, on the critical path | F-09 (Product Owner, 2026-12-20) |
| Procedure confirmation is F-12 and the pharmacy is F-15. What does F-09 build for procedures and prescriptions? | Record both, lists later | F-09 records procedure recommendations and prescription lines, tagged to journeys, saved and printed; F-12 and F-15 build the lists from the same records; AC-CON-01 completes then. Requirements 6, 7 (Product Owner, 2026-12-20) |
| Who sees and writes consultations? | Own queue, read all | A doctor's queue shows their own patients; a doctor writes and submits only their own consultations but reads every earlier consultation of a patient at their branches; reception and pharmacy see no clinical notes. Requirements 1, 13 (Product Owner, 2026-12-20) |
| How are changes handled after submit? | Reopen with reason, versions | Locked on submit; reopen with a reason by the amend right (author and admin by default); each submit keeps a version with who, when and why; items acted on downstream cannot be removed. Requirement 10 (Product Owner, 2026-12-20) |
| REQ-PRT-001 asks for a server PDF, but the engine is F-11's. How does F-09 print the case sheet? | Print page now, PDF in F-11 | A browser print page built with the shared print component, like F-06's OP slip; F-11 moves the template onto its PDF engine. Requirement 12 (Product Owner, 2026-12-20) |
| **At the tech spec.** Permissions; queue; start; earlier consultations; follow-up; linkable journeys; journeys switched off; allergies; appointment Completed; notes fields; acted-on items; prototype differences | As the tech spec recommends | Four codes `consultations.view`, `consultations.write`, `consultations.amend`, `consultations.amend_all` (junior doctors read only); booked-not-arrived shown read-only as Later today; start only after arrival; all earlier consultations at the user's branches with a journey filter; one follow-up per consultation, required at submit (an optional follow-up per journey is a to-do after phase 2); **any Active journey of the patient at the branch can be linked** (changed from the recommendation; the journey view still follows F-10's rules); no journey needed where journeys are switched off; a free-text Allergies field pre-filled from the latest consultation; the appointment is not marked Completed in F-09 (known gap); three notes fields (Complaints, Clinical observations, Treatment advised); **an amend may edit the free-text fields of an item acted on downstream but not remove it or change its identity fields** (changed from the recommendation); prototype differences P1-P20 accepted, signed off with the screenshots at Verify. Requirements 1, 2, 3, 5, 9, 10, 11, 12, 13 (Product Owner, 2026-12-20) |

Inferred from the Master PRD and the repository, not asked, and open to correction at plan review:

- The queue is today's visits at the active branch whose doctor is the user's linked doctor, in arrival
  order (requirement 1).
- One consultation per visit; the profile shows the F-07 assessment or "Assessment not done"
  (requirements 2, 3).
- Voice notes are typed until a provider is chosen (BR-VOI-022); no microphone, adapter or audio in
  F-09 (requirement 11).
- The follow-up records a date, interval or "not required"; lists and reminders are F-16's
  (requirement 9).
- No Settings switch (requirement 16).
- Lane High-Risk.

## Deferred / out of scope

- Reception's "Procedures to confirm" list and confirmation: F-12. The pharmacy queue and dispensing:
  F-15. Follow-up lists and reminders: F-16. Diagnostic reports in the profile: F-17. The full patient
  profile: F-18. Outside-location consultations: F-19.
- The speech-to-text adapter, provider choice, microphone and audio handling: the voice pilot
  (REQ-VOI-005, D-10).
- The server PDF engine for the case sheet: F-11.
- Loading the clinic's past case sheets (`Tbl_TreatmentHistory`): F-22.
- Tablet testing (a later pass); mobile web testing is paused (decision 7744215012 on #11).
