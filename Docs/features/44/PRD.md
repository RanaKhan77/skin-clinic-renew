# PRD — F-06 Patient registration (#44)

Master PRD feature **F-06** (`Docs/MASTER-PRD.md` §17, MPRD-REN v0.1.5 on `develop`; CAP-02). Lane:
**High-Risk** (patient records, the patient number series in use, audit of every change, closing
duplicates into a kept patient).

**Canonical documents.** Read at `develop` `4dc72b9`: `Docs/invariants.md`,
`Docs/Architecture.summary.md`, `Docs/glossary.md`, `Docs/codebase-state.md`. Architecture sections
relied on: *Components* (Modules, Screens), *Request path*, *Data and integrations* (settings,
number series, private file storage), *Runtime owners* (who may call an endpoint, which rows a user
may see, change history, schema). Invariants that apply: inv#2, inv#3, inv#4, inv#5, inv#6, inv#8,
inv#9, inv#10, inv#11, inv#12, inv#13, inv#14, inv#17.

## Problem

Every clinic day starts at the reception desk: find the patient, or register a new one, and open the
day's visit with a doctor. Nothing in the new build holds patients or visits yet. Without them no
later feature can start: assessment (F-07), appointments (F-08), consultation (F-09), journeys
(F-10), billing (F-11) and the migration of history (F-22) all hang off the patient and the visit.
The current data also holds many likely duplicates (207 mobile numbers shared by two or more
patients, Appendix A.3), so duplicates must be shown before a new patient is saved, and closed when
they are found.

## Who is affected

- The receptionist, who searches, registers, edits patient details and opens visits.
- Doctors and procedure staff, who read patient details and visits.
- The administrator, who closes duplicate records.
- Later features and the migration, which link to the patient and the visit.

## Expected outcome

Reception opens Reception › Register, types a name, mobile or patient ID, and sees matching patients
with their past visits. It either opens a visit for an existing patient, or registers a new one
after seeing any possible duplicates. On save the new patient gets the next patient number of the
branch's series, and the visit opens in the same step with doctor, department, visit type, OP number
and the charges due. A simple OP slip can be printed. Every change to patient details is audited.
An administrator can close a duplicate into the patient it duplicates.

## Product requirements

1. **Search first (T02; REQ-REG-001, BR-REG-005).** Reception › Register opens with one search box
   for name, mobile or patient ID. Results show the patient number, name, age and gender, mobile and
   the last visit. Closed duplicates never appear in search.
2. **Duplicates before save (T02; REQ-REG-001, BR-REG-006, AC-REG-01).** Before a new patient is
   saved, possible duplicates are listed: the same mobile, or a similar name with the same date of
   birth. The user chooses an existing patient or confirms that the patient is new.
3. **Patient record (T01; REQ-REG-003, REQ-REG-004).** Name, mobile, alternate or emergency phone,
   date of birth or age, gender (F-04 master), address, email, country, comments, enquiry source
   (F-04 master) and the referring person or referral agent (F-04 master) where given; the patient's
   branch. Patient documents are private files (inv#12). A patient ledger holds the opening balance
   that the migration loads (D-36); F-06 shows it read-only.
4. **Required fields (T03; REQ-REG-008, AC-REG-02).** A new patient cannot be saved without name,
   mobile, gender, and age or date of birth; the message names the missing field (for example
   "Gender is required") and nothing is saved.
5. **Patient number (T03; REQ-REG-002, D-04, AC-REG-03).** A new patient gets a unique patient
   number on save, from the branch's patient series in F-03's number series engine (format in
   Settings). A migrated patient keeps the current application's number, and new patients continue
   the same series per branch (inv#17).
6. **Edit and audit (T03; REQ-REG-006, BR-REG-007, AC-REG-04).** Patient details can be edited; an
   edit from an outdated copy is refused (inv#11); every change is in the audit history with before
   and after values (inv#6), so an edited phone number shows the old and the new number in
   Admin › Activity history.
7. **Opening the visit (T03; REQ-REG-007, BR-REG-008; decided in definition).** Registration, or
   choosing an existing patient, opens the visit (OP) in the same step: patient, branch, doctor,
   department, visit type, an OP number, the date and time, and the consultation charge and
   registration fee due. The charges are worked out from the doctor master (consultation fee, free
   revisit days, registration fee and its validity) and the registration-fee setting, and are
   stored on the visit as amounts due; F-11 turns them into a bill. A repeated submission opens one
   visit (inv#11). The visit table is built here, moved from F-09-T01.
8. **OP slip (decided in definition).** A simple OP slip (patient, patient number, OP number, date,
   doctor, department, visit type, charges due) is shown on screen and printed through the browser.
   F-11's PDF print engine replaces it later.
9. **History from the search result (REQ-REG-005; decided in definition).** From a search result
   reception sees the patient's details and past visits (date, doctor, branch, visit type). The same
   panel shows treatments and consultations when F-09 and F-10 add them; the full patient profile is
   F-18.
10. **Close a duplicate (T04; REQ-REG-009, approved in definition).** An administrator closes a
    duplicate record into the patient it duplicates. The closed record stays readable, links to the
    kept patient, keeps its own visits and documents, and no longer appears in search or in lists.
    Nothing is deleted (inv#5), and the action is audited and can be reversed by an administrator.
11. **Reception › Register and Reception › Patients (T05; prototype).** The screens follow the
    approved prototype: search first, the duplicate list, the registration form, the visit-opening
    step and the OP slip; the patient list with search and filters; patient edit. Loading, empty and
    error states; labelled, keyboard-accessible controls; responsive at every width, with browser
    tests and sign-off screenshots at desktop width (Product Owner decision 7744215012 on #11)
    (inv#13).
12. **Permissions and isolation.** Patients and visits belong to the organisation and the branch
    (inv#2). Reception creates and edits; doctors and procedure staff view; administrators close
    duplicates; the server checks every action (inv#3). Outside-location patients (REQ-LOC-007) are
    never searched, matched or merged with the clinic's patients.

## Must include

- Tests for requirements 1 to 12, including AC-REG-01 to AC-REG-04: a mobile of an existing patient
  shows that patient before a new one can be saved; saving without gender is refused and saves
  nothing; a migrated patient keeps its number and the next new patient gets the next number of the
  series; an edited phone shows old and new in the activity history; a closed duplicate drops out
  of search, stays readable and links to the kept patient; another organisation's or branch's
  patients answer not found; a repeated visit submission opens one visit.
- The schema through Alembic migrations only (inv#4, inv#14); money as exact decimals (inv#10).
- New permission codes declared and synced; every new route declares its access rule (inv#3).
- At Verify: canonical documents updated, and a Master PRD version that marks the F-06 task
  statuses, REQ-REG-009 as PRELIMINARY (approved in definition) and the visit table moved from
  F-09-T01 to F-06.

## Must not change

- F-01 to F-04 and F-21 behaviour and tests.
- Ports 8030 and 5180; the earlier app and its servers.
- `develop` and `main`: only the Product Owner merges or pushes them (inv#1).
- No real data: development and test patients are invented; real patients arrive only through the
  migration (F-22) (inv#8).

## Product decisions (resolved in definition, folded into the requirements above)

| Question | Recommendation | Decision |
|---|---|---|
| REQ-REG-009 (close a duplicate into the kept patient) is PROPOSED; approve it for F-06? | Approve: PRELIMINARY in a new Master PRD version; F-06 builds the admin action; nothing deleted | Approved (Product Owner, 2026-12-17) |
| What does F-06 build of "opening the visit" (REQ-REG-007)? | The visit record (moved from F-09-T01) with doctor, department, visit type, OP number and the charges due; F-11 bills them; a simple browser-printed OP slip now, F-11's PDF engine later | Approved (Product Owner, 2026-12-17) |
| What history does the search result show (REQ-REG-005)? | Patient details and past visits now; treatments and consultations when F-09/F-10 add them; full profile in F-18 | Approved (Product Owner, 2026-12-17) |

## Dependencies

- **F-03 (#19, released):** settings (registration fee rule, patient number format) and the number
  series engine (the branch patient series).
- **F-04 (#25):** doctors (fees, free revisit days, registration fee and validity, branches),
  departments, genders, enquiry sources, referral agents and appointment / visit types.
- **F-21 (#29, released):** the activity history where patient changes are read.
- Implementation starts after F-04 is merged into `develop`; planning can proceed now.

## Deferred / out of scope

- The bill for the consultation charge and registration fee, payments and the PDF OP slip: F-11.
- Assessment: F-07. Appointments and slot booking: F-08. Consultation and its history: F-09.
  Treatment journeys: F-10. The full patient profile: F-18.
- Migration of patients and visits: F-22.

---

*Frozen revision: <commit SHA, filled in once the planning package is approved>.*
