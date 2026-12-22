# Master Product Requirements Document (Master PRD) — Renew Aesthetics Patient and Treatment Platform

| Field | Value |
|---|---|
| Document ID | `MPRD-REN` |
| Status | DRAFT — version 0.1.15, for review by the Product Owner. No item is CONFIRMED yet |
| Version | 0.1.15 |
| Authority domain | Product requirements: functional requirements, business rules, roles, prints, reports, settings, data and migration, non-functional requirements; requirement IDs and status; the Release-1 features and tasks; the single open-question and decision register |
| Owner | Product Owner: Renew Aesthetics (clinic owner). Technical Lead: the development team lead |
| Last updated | 2026-12-20 |
| Source basis | `REF-FSD` Functional Specification, Renew Aesthetics V1.0 · `REF-BRD` REN-BRD draft 0.2 (2026-12-07) · `REF-SRS` REN-SRS-NB v1.2 (2026-12-10) · `REF-OLD` Medica360, the system being replaced (screens, print layouts and a database backup of 2026-11-04; structure and counts only, no patient data) |
| Related | REN-SRS-NB v1.2 §9 (technical requirements, to become the Release-1 Tech Spec) · REN-WF v1.0 (development workflow) |

> **Status note.**
> - Version 0.1.0 brings the agreed content of REN-SRS-NB v1.2 into the Master PRD layout used by the MIA project, and adds the Release-1 features and tasks (§17).
> - Requirements from `REF-BRD`, and new ones backed by an owner decision (D-xx, OQ-xx), are `PRELIMINARY`. New requirements without a decision are `PROPOSED` and are not Release-1 scope until approved.
> - Behaviour that is not written here is not a requirement.
> - **Releases.** Release 1 = everything in §6 except where §13.4 says otherwise; it ends at go-live. Release 1 is delivered in two phases (D-41, §17.1): delivery phase 1 builds F-01 to F-21; delivery phase 2 holds F-22 to F-25 (history migration, user acceptance testing and go-live, WhatsApp, speech-to-text). Later releases add their requirements to this document as `PROPOSED` items in a new version (§2.8).

---

## 1. Product Overview

Renew Aesthetics (Trivandrum, branch TVM) runs on the current application. It handles registration, billing, pharmacy, stock and finance well, but it does not follow a patient's treatment. The new platform replaces it, keeps every function the clinic uses, and organises care around **treatment journeys**: each consultation, procedure, prescription, report, photo, bill line and follow-up belongs to a journey.

The flow is driven by the treatment. Each role works from its own queue, and the system moves the patient from one queue to the next:

| Step | Who | What happens | Next queue |
|---|---|---|---|
| 1 | Reception | Search or register the patient; open the visit | Assessment |
| 2 | Reception | Initial assessment (first visit or new concern) | Doctor's queue |
| 3 | Doctor | Consultation: diagnosis, treatment journey, procedures, prescription, investigations, follow-up | Procedures to confirm; Pharmacy |
| 4 | Reception | Confirm procedures with the patient and take payment | Procedure queue |
| 5 | Procedure staff | Consent, start, record notes and photos, complete; recommend next session | Follow-ups |
| 6 | Pharmacist | Dispense, bill, update stock | — |
| 7 | Reception | Book the next session or follow-up; reminders go out | Appointments |

**Out of scope in Release 1:** in-patient care; in-house laboratory; HR and non-medical stock; patient app or portal; insurance; accounting system posting; speech languages other than English, Malayalam and Manglish.

**Data:** the database schema is new. Masters and settings are loaded from the current application's database, field by field, with this document's added fields; no data held by the current application is missed (§12, Appendix A).

## 2. Requirement Organization and Classification

### 2.1 Requirement ID convention

`REQ-<AREA>-<NNN>`. IDs are never reused or renumbered. The **Source ID** column keeps the identifier used in `REF-BRD` and `REF-SRS` (for example `ACC-01` → `REQ-ACC-001`; `TR-MIG-13` → `REQ-MIG-113`), so every earlier document still traces.

| Area code | Area | Capability |
|---|---|---|
| ACC | Organisation and access | CAP-01 |
| REG | Patient registration | CAP-02 |
| ASM | Initial patient assessment | CAP-03 |
| APT | Appointments | CAP-04 |
| CON | Doctor consultation | CAP-05 |
| VOI | Voice-based clinical documentation | CAP-06 |
| TRT | Treatment journeys | CAP-07 |
| PRC | Procedure confirmation and payment | CAP-08 |
| PEX | Procedure execution | CAP-09 |
| FUP | Follow-up and treatment scheduling | CAP-10 |
| PHA | Prescription and pharmacy | CAP-11 |
| LAB | External diagnostic reports | CAP-12 |
| BIL | Billing and payments | CAP-13 |
| WA | WhatsApp | CAP-14 |
| LOC | Multi-location consultation | CAP-15 |
| MST | Master data | CAP-16 |
| DSH | Dashboards and reports | CAP-17 |
| NTF, AUD, MIG | Notifications, audit and migration | CAP-18 |
| PRF | Centralised patient profile | CAP-19 |
| PRT | Print formats | CAP-20 |
| RPT | Report catalogue | CAP-21 |
| SET | Settings catalogue | CAP-22 |
| DM, MD, MIG (1xx) | Data model, master data load, migration rules | CAP-23 |
| NFR | Non-functional | Cross-cutting |

Business rules use `BR-<AREA>-<NNN>` (§5). Validation rules use `VR-<NNN>` (§8). Acceptance criteria use `AC-<AREA>-<NN>` (§6). Assumptions use `AS-<NNN>` (§14). Decisions keep their IDs: `OQ-xx` (2026-12-07), `D-xx` (2026-12-08 and 2026-12-10); open items keep `Q-xx` and `DM-Q-xx` (§15). Features use `F-NN` and tasks `F-NN-Txx` (§17).

### 2.2 Item status

| Status | Meaning in this document |
|---|---|
| `CONFIRMED` | Approved by the Product Owner with evidence (§16). **None yet** |
| `PRELIMINARY` | Supported by `REF-BRD` or by an owner decision, and not contradicted. Working intent; awaiting sign-off |
| `PROPOSED` | Not in `REF-BRD` and not yet decided. **Not Release-1 scope until approved** |
| `OPEN` | Depends on an open question in §15; the default shown is a recommendation |
| `DEFERRED` | Moved to a later release by a decision |
| `OUT` | Excluded (§1, out of scope) |
| `REJECTED` | Considered and declined; kept for traceability |

### 2.3 Priority

*Must* = needed for go-live; *Should* = planned for this release but can move. It does not by itself decide release inclusion; §13.4 does.

### 2.4 Verification column (Ver)

- `Direct` — the requirement statement is itself testable as written.
- `AC-<AREA>-NN` — covered by that acceptance criterion in §6.
- `Blocked` — cannot be tested until the linked open question is decided.

### 2.5 Traceability

Each requirement traces to its source (`REF-FSD` section, `REF-BRD` ID, `REF-SRS` section or a decision), to a capability `CAP-` (§13.4) and to the feature that builds it `F-` (§17). Tests name the requirement ID they verify.

### 2.6 Shading in tables

Rows marked ➕ (and rows starting "(added)") are fields, prints, reports or settings this document adds to what the current application has.

### 2.7 Section references

Numbers such as 9.13.6 inside text copied from `REF-SRS` (in §10, §11 and Appendix A) refer to REN-SRS-NB v1.2.

### 2.8 How a later release is added

| Step | What happens | Output |
|---|---|---|
| 1 Request | A new feature is written here as requirements with status `PROPOSED` and a target release | New minor version; §16 entry |
| 2 Approval | The Product Owner approves; the requirements become `PRELIMINARY` with a release; the decision goes in §15.2 | §13.4 and §15.2 updated |
| 3 Features and tasks | Approved requirements are grouped into features with tasks (§17), each citing requirement IDs | Feature issues and task issues |
| 4 Build | Each feature follows REN-WF: understand, plan and approve, implement on a branch, verify (tests, pipeline, reviewed pull request) | Merged feature |
| 5 Acceptance | The clinic tests the release against the requirement IDs; accepted items become `CONFIRMED` | Release tag; §16 entry |

---

## 3. User Roles and Permissions

### 3.1 System roles

| Role | Main responsibilities | Lands on |
|---|---|---|
| Organisation admin | Branches, locations, users, permissions, masters, pricing, settings, audit, migration; approves discounts above the limit (D-28) | Admin dashboard |
| Manager / Owner | Dashboards and reports, approvals above limits (bill cancellation, package extension; discounts when given the right) | Manager dashboard (D-25) |
| Receptionist | Registration, assessment, appointments, arrival, payments, procedure confirmation, follow-ups, report upload, WhatsApp | Today (front desk) |
| Doctor | Consultation, assessment review, diagnosis, treatment journeys, procedures, prescription, investigations, report review, follow-up | My patients (queue) |
| Junior doctor / procedure staff | Procedure queue, consent, execution, notes, photos, next session | Procedure queue |
| Pharmacist | Dispensing, medicine billing, stock, suppliers, supplier invoices | Prescriptions to dispense |

A user can hold several roles; at Renew the front desk also works the pharmacy. Migrated users keep the role of their current user type (D-38).

### 3.2 Release-1 permission matrix

F = full · V = view · A = approve · — = no access · * when the user also holds the pharmacist role. These are defaults; the admin can change any role (REQ-ACC-003). Every action is checked on the server.

| Module | Admin | Manager | Reception | Doctor | Proc. staff | Pharmacist |
|---|---|---|---|---|---|---|
| Branches, users, roles, settings | F | V | — | — | — | — |
| Registration and patient profile | F | V | F | V | V | V |
| Initial assessment | F (all four codes; Product Owner 2026-12-19) | V | F (fill, carry forward; not update by default) | F (fill, update) | V | — |
| Appointments | F | V | F | V (own) | V | — |
| Consultation | F (all four codes) | V | — (no clinical notes; the Procedures to confirm list comes with F-12) | F (write and reopen own; read all consultations of the patient at the branches) | V | — (no clinical notes; the pharmacy queue comes with F-15) |
| Treatment journeys | F (close, reopen; Product Owner 2026-12-19) | V | V (status) | F (close, reopen) | V (notes, sessions) | — |
| Procedure confirmation and payment | F | A | F | — | — | — |
| Procedure execution | V | V | V (status) | F | F | — |
| Follow-ups | F | V | F | Create | Create | — |
| Pharmacy and stock | F (all five codes) | V (`pharmacy.view`) | F* (no code by default; given the Pharmacist role at the front desk of a small branch) | Prescribe (F-15) | — | F (all five codes) |
| External reports | V | V | Upload | Upload, review | V | — |
| Billing and payments | F | A | F | — | — | F (medicine) |
| Masters | F | V | — | — | — | Medicines, suppliers |
| Dashboards and reports | F | F | Own | Own | Own | Own |
| Activity history (audit) | F | V | — | — | — | — |

---

## 4. Organizational Hierarchy

- **Organisation** (Renew Aesthetics) → **branches** (TVM at go-live; the design allows more) → **departments** (all five of the current application, active, D-38).
- **Outside locations** (for example visiting hospitals in Malaysia or Thailand) are a branch kind with their own patient lists and number series; consultations are recorded only, with no billing (D-32, OQ-01).
- Users are assigned to one or more branches; managers can be given all branches. Every record carries its organisation and branch.

---

## 5. Business Rules and Definitions

### 5.1 Terms

| Term | Definition |
|---|---|
| Patient ID | Unique per organisation, from the branch series; migrated patients keep their the current application number; each outside location has its own series (D-32); never reused |
| Visit (OP) | One attendance of a patient on a day at a branch; one visit can cover several treatment journeys (D-33) |
| Treatment journey | A course of care for one concern, holding its own consultations, procedures, prescriptions, reports, appointments and follow-ups |
| Treatment category | Groups treatments chosen, consented, reported and followed up in the same way (for example Laser hair reduction, Peels, Injectables). Different from the clinical type (Medical / Cosmetic), which sets the tax rate |
| Session | One procedure appointment within a multi-session treatment; progress = sessions completed ÷ planned |
| Follow-up | A recommended next consultation or session with a due date |
| Missed | An appointment with no arrival by the cut-off; default the end of the clinic day (D-31) |
| Overdue | A follow-up not booked by its due date plus the grace days; default 7 days (D-31) |

### 5.2 Business rules per capability

| ID | Rule | Capability |
|---|---|---|
| BR-ACC-001 | A user sees only the branches assigned to them; managers can be given all branches. | CAP-01 |
| BR-ACC-002 | Permissions are checked on the server for every action, not only by hiding buttons. | CAP-01 |
| BR-ACC-003 | A user with no role cannot be saved. A user is blocked, never deleted. | CAP-01 |
| BR-ACC-004 | Branding (logo, name, accent colour, bill header lines) is set per organisation and can be overridden per branch. | CAP-01 |
| BR-REG-005 | Search comes first: the Register screen opens with a search by name, mobile or patient ID. | CAP-02 |
| BR-REG-006 | Possible duplicates (same mobile, or similar name with the same date of birth) are listed before saving; the user chooses an existing patient or confirms a new one. | CAP-02 |
| BR-REG-007 | Every change to patient details is kept in the audit history with before and after values. | CAP-02 |
| BR-REG-008 | Registration opens the visit (OP) with doctor, department, visit type and consultation charge, and prints the OP slip. | CAP-02 |
| BR-ASM-009 | The doctor's changes create a new version; both the reception and the doctor version are kept. | CAP-03 |
| BR-ASM-010 | An answered checklist keeps the template version it was filled against; a later template change does not alter it. | CAP-03 |
| BR-ASM-011 | the current application's 25-question questionnaire is the starting template (D-27); a removed question is deactivated, so old answers still show it. | CAP-03 |
| BR-APT-012 | Past times cannot be booked. | CAP-04 |
| BR-APT-013 | Reschedule keeps the history of earlier times; cancel needs a reason. | CAP-04 |
| BR-APT-014 | An appointment becomes Missed when the patient has not arrived by the cut-off; the default is the end of the clinic day (D-31). | CAP-04 |
| BR-APT-015 | Arrival opens the visit and puts the patient in the doctor's queue. | CAP-04 |
| BR-CON-016 | A consultation can cover several treatment journeys; every item in it belongs to exactly one of them (D-33). | CAP-05 |
| BR-CON-017 | On submit, procedure recommendations go to reception's "Procedures to confirm" and the prescription to the pharmacy queue immediately. | CAP-05 |
| BR-CON-018 | After submit, changes are allowed with permission and are recorded in the audit history. | CAP-05 |
| BR-VOI-019 | Converted text is a draft until the user confirms it; nothing unconfirmed is saved. | CAP-06 |
| BR-VOI-020 | Audio is not kept by default (setting). | CAP-06 |
| BR-VOI-021 | The provider sits behind one adapter and is chosen in Settings. | CAP-06 |
| BR-VOI-022 | Until a provider is chosen, notes are typed. | CAP-06 |
| BR-TRT-023 | Several journeys can be active at the same time. | CAP-07 |
| BR-TRT-024 | Every appointment, procedure, prescription line, report, photo and follow-up belongs to one journey; a visit or consultation can cover several (D-33). | CAP-07 |
| BR-TRT-025 | Progress = sessions completed ÷ sessions planned, with last and next visit and a timeline. | CAP-07 |
| BR-PRC-026 | Cost comes from the pricing master at the time of billing. | CAP-08 |
| BR-PRC-027 | Declined procedures need a reason and stay in the history. | CAP-08 |
| BR-PRC-028 | Discounts above the role's limit, or above the corporate rate, need approval by Admin or a role given the approve-discount right (D-28). | CAP-08 |
| BR-PRC-029 | With "payment before queue" on, only paid procedures enter the queue; each procedure can override this in the master. | CAP-08 |
| BR-PRC-030 | Package payment: up front, per session, or either (desk chooses); up-front sessions are drawn down per visit. | CAP-08 |
| BR-PEX-031 | A procedure cannot be started until its consent is recorded, when the procedure master requires consent (D-29). | CAP-09 |
| BR-PEX-032 | The signed form, with who took it and when, is kept in the patient documents and linked to the procedure. | CAP-09 |
| BR-PEX-033 | Photo consent is recorded before the first clinical photo, as often as the setting says; the signed consent is kept with the patient documents. | CAP-09 |
| BR-PEX-034 | Completing updates the journey's session count and notifies reception. | CAP-09 |
| BR-PEX-035 | Photos and reports are stored privately and served only to signed-in users with permission. | CAP-09 |
| BR-FUP-036 | Booking from the list links the appointment to the treatment in one step. | CAP-10 |
| BR-FUP-037 | A follow-up becomes Overdue when the due date plus the grace days (default 7) passes with no booking (D-31). | CAP-10 |
| BR-FUP-038 | Scheduled visits are told apart from unplanned visits. | CAP-10 |
| BR-PHA-039 | Expired batches are never sold (D-17); near-expiry batches show a warning. | CAP-11 |
| BR-PHA-040 | Dispensing suggests the earliest-expiring batch first. | CAP-11 |
| BR-PHA-041 | Stock changes only through purchase, sale, return or an adjustment with a reason. | CAP-11 |
| BR-PHA-042 | An item at or below its reorder level appears on the reorder list and the pharmacy dashboard. | CAP-11 |
| BR-BIL-043 | GST is worked out per line from the item's master rate and HSN/SAC (D-19); CGST and SGST shown separately. | CAP-13 |
| BR-BIL-044 | Rates come from the pricing master at the time of billing; later rate changes do not change saved bills. | CAP-13 |
| BR-BIL-045 | Totals round to the nearest rupee, half to even, and the rounding shows on the bill. | CAP-13 |
| BR-BIL-046 | Cancel or edit needs permission and a reason; the original is kept. | CAP-13 |
| BR-BIL-047 | Bill numbers follow a per-branch series with a year prefix. | CAP-13 |
| BR-WA-048 | Every message uses a template from the notification template master. | CAP-14 |
| BR-WA-049 | Each kind of message can be switched off in Settings. | CAP-14 |
| BR-WA-050 | Reminders go out for every upcoming appointment across all active treatments, not only the latest. | CAP-14 |
| BR-LOC-051 | Outside locations record consultations only: no assessment, treatment journeys, procedures, appointments, pharmacy, bills, payments or tax (D-32, REQ-LOC-005). | CAP-15 |
| BR-LOC-052 | A patient seen outside who later comes to the clinic is registered as a clinic patient; the outside record stays separate. | CAP-15 |
| BR-LOC-053 | Access follows the user's assigned locations and permissions. | CAP-15 |
| BR-MST-054 | A value in use cannot be deleted, only deactivated; deactivated values stay on old records and are not offered for new ones. | CAP-16 |
| BR-MST-055 | Save is enabled only after a change. | CAP-16 |
| BR-MST-056 | Every master change is audited. | CAP-16 |
| BR-DSH-057 | Every report has date-range and branch filters and exports to Excel. | CAP-17 |
| BR-DSH-058 | Figures on dashboards and reports use the same definitions, so the same number matches everywhere. | CAP-17 |
| BR-DSH-059 | Menu items show counts of waiting work for the role. | CAP-17 |
| BR-NTF-060 | Audit records cannot be changed or deleted. | CAP-18 |
| BR-NTF-061 | Migration runs as trial runs on a copy first, then a final run at cutover; each run ends with a count reconciliation report. | CAP-18 |
| BR-NTF-062 | Migrated records keep their the current application numbers. | CAP-18 |
| BR-BIL-063 | Rates come from the pricing master at the time of billing; later rate changes do not change saved bills | CAP-13 |
| BR-BIL-064 | GST per line from the item's master rate and HSN/SAC; CGST and SGST shown; a rate may be entered GST-inclusive or exclusive, as in the current application | CAP-13 |
| BR-BIL-065 | Totals round to the nearest rupee, exact half to the even rupee; the rounding shows on the bill | CAP-13 |
| BR-BIL-066 | Each role has a discount limit in Settings; above it, Admin (or a role given the right) approves (D-28) | CAP-13 |
| BR-BIL-067 | Bill numbers follow a per-branch series with a year prefix; pharmacy can have its own series | CAP-13 |
| BR-PHA-068 | Expired batches are never sold (D-17). Dispensing suggests the earliest-expiring batch first | CAP-11 |
| BR-PHA-069 | Stock changes only through purchase, sale, return or an adjustment with a reason; each is recorded | CAP-11 |
| BR-PHA-070 | Short stock is dispensed in part; the balance stays pending (D-16) | CAP-11 |
| BR-PHA-071 | Items below their reorder level show on the reorder list and the pharmacy dashboard | CAP-11 |

---

## 6. Functional Requirements

Column key: **Pri** per §2.3; **Status** per §2.2; **Ver** per §2.4.

### 6.1 Organisation and access — CAP-01

**Purpose:** Sets up the organisation, its branches, departments and users, and decides what each user can see and do.

**Users:** Organisation admin (manages); Manager (views); every user signs in.

**Screens:** Admin › Branches and locations · Admin › Users and roles · Admin › Settings › Branding · Sign-in

**Source:** FSD 1, 2, 21

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-ACC-001 | An organisation has one or more branches; each branch has departments or sections | `ACC-01` | Must | PRELIMINARY | Direct |  |
| REQ-ACC-002 | Users are created per organisation and assigned to one or more branches and departments | `ACC-02` | Must | PRELIMINARY | Direct |  |
| REQ-ACC-003 | Role-based access: a role is a set of permissions; a user can hold several roles; screens, menus and actions follow the permissions and are enforced on the server | `ACC-03` | Must | PRELIMINARY | Direct |  |
| REQ-ACC-004 | Users see and act only on data of the branches assigned to them; managers can be given all branches | `ACC-04` | Must | PRELIMINARY | Direct |  |
| REQ-ACC-005 | Each organisation's data is kept separate; no screen, report or export crosses organisations | `ACC-05` | Must | PRELIMINARY | Direct |  |
| REQ-ACC-006 | Inactive or blocked users cannot sign in; password reset by an admin | `ACC-06` | Must | PRELIMINARY | Direct |  |
| REQ-ACC-007 | Product can be sold as a purchased licence or a subscription; a subscription that lapses makes the organisation read-only (grace period to confirm) | `ACC-07` | Should | PRELIMINARY | Direct | Updated: Applies to subscription customers only. Renew is on a purchased licence (D-01) |
| REQ-ACC-008 | Organisation branding: logo, name, accent colour and bill header lines are set per organisation and branch | `ACC-08` | Should | PRELIMINARY | Direct |  |
| REQ-ACC-009 | Licence details (licence holder, number of branches and users allowed, support end date) are recorded per organisation; exceeding the user or branch count shows a warning to the admin, not a block | `ACC-09` | Should | PRELIMINARY | Direct | New; decided D-01 |
| REQ-ACC-010 | Sign-in by username or mobile and password; passwords follow a strength rule; repeated failed attempts lock the account for a set time; every sign-in is audited | `ACC-10` | Must | PRELIMINARY | Direct | Approved 2026-12-10 with the F-01 plan; limits are settings (TR-SEC-02) |

**Settings:** Password rules and lock-out after failed attempts; Session timeout (§11).

**Acceptance criteria**

- `AC-ACC-01` A receptionist assigned to TVM only cannot open any record of another branch, even by typing its address.
- `AC-ACC-02` A blocked user cannot sign in, and their past records still show their name.
- `AC-ACC-03` Changing a role's permissions takes effect at the user's next action without a release.
- `AC-ACC-04` Each organisation's data is invisible to every other organisation in screens, reports and exports.

### 6.2 Patient registration — CAP-02

**Purpose:** Finds or registers the patient and opens the day's visit in one step.

**Users:** Receptionist (creates, edits); Doctor and procedure staff (view); Admin (closes duplicates).

**Screens:** Reception › Register · Reception › Patients · Patient profile

**Source:** FSD 4

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-REG-001 | Registration starts with a search by name, mobile or patient ID; possible duplicates (same mobile, similar name) are shown before a new patient is saved | `REG-01` | Must | PRELIMINARY | Direct |  |
| REQ-REG-002 | A new patient gets a unique patient ID on save, from a per-branch number series set in settings | `REG-02` | Must | PRELIMINARY | Direct | Updated: Migrated patients keep their the current application number; new patients continue the same series per branch; format in Settings (D-04) |
| REQ-REG-003 | Demographics: name, mobile, alternate or emergency phone, date of birth or age, gender, address, email, country, comments | `REG-03` | Must | PRELIMINARY | Direct |  |
| REQ-REG-004 | Enquiry source from a master: Walk-in, Phone, Website, WhatsApp, Other; plus the referring person or agent where given | `REG-04` | Must | PRELIMINARY | Direct |  |
| REQ-REG-005 | From the search result, reception sees the patient's treatments and history before opening a visit | `REG-05` | Must | PRELIMINARY | Direct |  |
| REQ-REG-006 | Patient details can be updated; every change is kept in the audit history | `REG-06` | Must | PRELIMINARY | Direct |  |
| REQ-REG-007 | Registration opens the visit (OP) in the same step, with doctor, department, visit type and consultation charge, and prints the OP slip | `REG-07` | Must | PRELIMINARY | Direct |  |
| REQ-REG-008 | A new patient cannot be saved without name, mobile, gender, and age or date of birth; other fields are optional (D-03) | `REG-08` | Must | PRELIMINARY | Direct | New; decided D-03 |
| REQ-REG-009 | An admin can close a duplicate record into the patient it duplicates; the closed record stays readable, links to the kept one, and no longer appears in search | `REG-09` | Must | PRELIMINARY | Direct | New; approved by the Product Owner at F-06 definition, 2026-12-17 (Feature #44 PRD, product decisions); behind the setting `registration.close_duplicates` |

**Settings:** Patient ID series and format per branch; Registration fee and when it applies (§11).

**Acceptance criteria**

- `AC-REG-01` Typing a mobile that belongs to an existing patient shows that patient before a new one can be saved.
- `AC-REG-02` Saving without a gender shows "Gender is required" and nothing is saved.
- `AC-REG-03` A migrated patient opens with their the current application number; the next new patient gets the next number in the same series.
- `AC-REG-04` Editing a phone number shows the old and new number in the activity history.

### 6.3 Initial patient assessment — CAP-03

**Purpose:** Captures every concern the patient has, not only the main one, before the doctor sees them.

**Users:** Receptionist (fills); Doctor (reviews, updates, may fill); Admin (builds the checklist).

**Screens:** Reception › Assessment · Doctor › Consultation (assessment panel) · Admin › Masters › Assessment checklist

**Source:** FSD 5

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-ASM-001 | Reception opens the initial assessment checklist for the patient at registration or arrival | `ASM-01` | Must | PRELIMINARY | Direct |  |
| REQ-ASM-002 | The checklist captures the primary reason for the visit, secondary concerns, additional treatment interests, areas of concern and relevant medical history | `ASM-02` | Must | PRELIMINARY | Direct |  |
| REQ-ASM-003 | Checklist questions, options and order are built in the existing checklist template builder (used today for consultation checklists), extended with a reception intake use, plus the complaint/concern master; admins change them without a release, and each answered checklist keeps the template version it was filled against | `ASM-03` | Must | PRELIMINARY | Direct |  |
| REQ-ASM-004 | Responses and reception observations are saved against the patient, with who and when | `ASM-04` | Must | PRELIMINARY | Direct |  |
| REQ-ASM-005 | The completed checklist shows on the doctor's consultation screen; the doctor can review and update it, and both versions are kept | `ASM-05` | Must | PRELIMINARY | Direct | Built in F-07 in the Reception patient panel (Product Owner, 2026-12-19): the doctor sees and updates the assessment there, each update a new version with the earlier ones kept; the consultation screen shows the same assessment from F-09 |
| REQ-ASM-006 | A returning patient's last assessment is shown and can be carried forward and updated instead of re-entered | `ASM-06` | Should | PRELIMINARY | Direct |  |
| REQ-ASM-007 | the current application's questionnaire master (25 questions: 17 choice, 8 free text) is offered as the starting question set, for the clinic to review before go-live | `ASM-07` | Should | PRELIMINARY | Direct | Built in F-07-T03: the loader makes version 1 from `Tbl_Questionnaire`; the options of the choice questions come from the distinct past answers (§9.13.9); the clinic reviews them in Settings › Checklists |
| REQ-ASM-008 | The checklist is filled on the first visit and whenever a new concern or treatment starts; on other visits the last answers are shown and carried forward (D-05) | `ASM-08` | Must | PRELIMINARY | Direct | New; decided D-05 |
| REQ-ASM-009 | A consultation can start without a completed assessment; the doctor sees "Assessment not done" and can fill it (D-06) | `ASM-09` | Must | PRELIMINARY | Direct | New; decided D-06 |
| REQ-ASM-010 | the current application's 25-question questionnaire is loaded as the starting checklist; an admin can add, edit, reorder and remove (deactivate) each question in Settings without a release (D-27) | `ASM-10` | Must | PRELIMINARY | Direct | New; decided D-27 |

**Settings:** Checklist questions: add, edit, reorder, remove (D-27), in Settings › Checklists (§11). Reception intake is the template whose use is `reception_intake`; it is not a setting.

**Acceptance criteria**

- `AC-ASM-01` A returning patient with no new concern sees last visit's answers, already filled.
- `AC-ASM-02` A doctor opening a patient with no assessment sees a warning and a "Fill assessment" button, and can continue the consultation.
- `AC-ASM-03` After the doctor edits an answer, both versions are visible with who and when.

### 6.4 Appointments — CAP-04

**Purpose:** Books consultations, procedures, sessions, follow-ups and reviews against each doctor's working hours.

**Users:** Receptionist (books, records arrival); Doctor (sees own list); Manager (views).

**Screens:** Reception › Appointments (day view, one column per doctor) · Reception › Today

**Source:** FSD 6

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-APT-001 | Appointments for new and existing patients, by branch or location, doctor, date and time, using each doctor's slot length and working hours | `APT-01` | Must | PRELIMINARY | Direct |  |
| REQ-APT-002 | Appointment type from a master: consultation, follow-up, procedure, treatment session, review, other | `APT-02` | Must | PRELIMINARY | Direct |  |
| REQ-APT-003 | Same-day appointments for walk-ins and future appointments for phone, website and WhatsApp enquiries | `APT-03` | Must | PRELIMINARY | Direct |  |
| REQ-APT-004 | Doctor-wise availability shown as a day view with one column per doctor; free slots can be booked directly | `APT-04` | Must | PRELIMINARY | Direct |  |
| REQ-APT-005 | Arrival is recorded at the desk; an arrived appointment opens the visit and puts the patient in the doctor's list | `APT-05` | Must | PRELIMINARY | Direct |  |
| REQ-APT-006 | Reschedule (with history) and cancel (with reason) | `APT-06` | Must | PRELIMINARY | Direct |  |
| REQ-APT-007 | Each appointment can be linked to a treatment journey; follow-up and session appointments must be | `APT-07` | Must | PRELIMINARY | Direct |  |
| REQ-APT-008 | Status tracked: Scheduled, Arrived, Completed, Cancelled, Missed (see 5.2) | `APT-08` | Must | PRELIMINARY | Direct |  |
| REQ-APT-009 | Default slot length 15 minutes, set in Settings and changeable per doctor (D-07) | `APT-09` | Must | PRELIMINARY | Direct | New; decided D-07 |
| REQ-APT-010 | A taken slot cannot be booked again; a setting allows users with the overbook permission to add a patient to a taken slot, with a warning and an audit entry (D-08) | `APT-10` | Must | PRELIMINARY | Direct | New; decided D-08 |
| REQ-APT-011 | An appointment the patient has not arrived for becomes Missed at the end of the clinic day by default; Settings can instead use minutes after the slot or the next morning (D-31) | `APT-11` | Must | PRELIMINARY | Direct | New; decided D-31 |

**Statuses:** Scheduled → Arrived → Completed; Scheduled → Cancelled; Scheduled → Missed

**Settings:** Default slot length; Overbooking allowed with permission (on/off); Missed cut-off (default end of the clinic day; or minutes after the slot, or next morning) (D-31) (§11).

**Acceptance criteria**

- `AC-APT-01` Booking a slot that is already taken shows "Slot taken" unless overbooking is on and the user has the permission.
- `AC-APT-02` Marking a patient arrived shows them in the doctor's queue at once.
- `AC-APT-03` A follow-up appointment cannot be saved without a treatment. Delivered by F-10 (moved from F-08): a type flagged "needs a journey" is refused without an Active journey of the patient, on the server, for booking, book and arrive, rebook and reschedule.
- `AC-APT-04` At the cut-off, unarrived appointments show as Missed and appear in reception's missed list.

### 6.5 Doctor consultation — CAP-05

**Purpose:** The doctor examines, diagnoses and plans treatment, and the plan reaches reception and the pharmacy without phone calls.

**Users:** Doctor (records); Junior doctor (as permitted); Reception and pharmacy (receive the results).

**Screens:** Doctor › Queue · Doctor › Consultation · Patient profile

**Source:** FSD 7

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-CON-001 | The doctor sees today's assigned and arrived patients in queue order, with waiting time and treatment | `CON-01` | Must | PRELIMINARY | Direct |  |
| REQ-CON-002 | Opening a patient shows the profile: demographics, assessment, previous consultations, treatment history and diagnostic reports | `CON-02` | Must | PRELIMINARY | Direct |  |
| REQ-CON-003 | The doctor records complaints, clinical observations, vitals, diagnosis (from a keyword master, with inline add) and treatment recommendations | `CON-03` | Must | PRELIMINARY | Direct | Updated: Diagnosis from the keyword master with inline add, plus free text (D-09) |
| REQ-CON-004 | The doctor creates a new treatment journey or selects an existing one; the consultation is saved under it | `CON-04` | Must | PRELIMINARY | Direct | Updated: In one consultation the doctor can work on one or more treatment journeys, creating new ones or selecting existing ones; the consultation is linked to each of them (D-33) |
| REQ-CON-005 | The doctor recommends one or more procedures from the procedure master, with instructions and a planned date or time where known | `CON-05` | Must | PRELIMINARY | Direct |  |
| REQ-CON-006 | The doctor prescribes medicines (see REQ-PHA-001) and recommends investigations from the investigation master | `CON-06` | Must | PRELIMINARY | Direct |  |
| REQ-CON-007 | The doctor sets a follow-up date or interval, or marks "follow-up not required" | `CON-07` | Must | PRELIMINARY | Direct |  |
| REQ-CON-008 | On submit, procedure and prescription recommendations appear in the reception and pharmacy queues immediately; no phone call needed | `CON-08` | Must | PRELIMINARY | Direct | F-09 records the procedure recommendations and prescription lines, tagged to journeys, saved and printed; reception's list is built in F-12 and the pharmacy queue in F-15 from the same records (Product Owner, 2026-12-20). AC-CON-01 completes then |
| REQ-CON-009 | A free-text billing comment for the desk, as in the current application | `CON-09` | Must | PRELIMINARY | Direct |  |
| REQ-CON-010 | Each diagnosis, procedure, prescription line, investigation and follow-up recorded in a consultation is tagged to one of the consultation's journeys, so each journey's history stays complete (D-33) | `CON-10` | Must | PRELIMINARY | Direct | New; decided D-33 |

**Acceptance criteria**

- `AC-CON-01` Submitting a consultation with a procedure and a prescription shows the procedure in reception's list and the prescription in the pharmacy queue within seconds.
- `AC-CON-02` A consultation cannot be submitted without at least one treatment journey.
- `AC-CON-03` A consultation covering acne and hair loss shows in both journeys' histories, each with only its own diagnosis, procedures and prescription lines.
- `AC-CON-04` A diagnosis keyword added inline is offered to every doctor from then on.

### 6.6 Voice-based clinical documentation — CAP-06

**Purpose:** Lets doctors and procedure staff dictate notes in English, Malayalam or Manglish instead of typing.

**Users:** Doctor, junior doctor, procedure staff.

**Screens:** Microphone button on every clinical notes field (consultation, procedure)

**Source:** FSD 8

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-VOI-001 | Doctors, junior doctors and procedure staff can start and stop voice recording on any clinical notes field | `VOI-01` | Should | PRELIMINARY | Direct |  |
| REQ-VOI-002 | Speech is converted to text in English, Malayalam and mixed Malayalam-English (Manglish), subject to technical feasibility | `VOI-02` | Should | PRELIMINARY | Direct |  |
| REQ-VOI-003 | Converted text appears in the field as a draft; the user edits, adds and confirms before saving; nothing is saved unconfirmed | `VOI-03` | Should | PRELIMINARY | Direct |  |
| REQ-VOI-004 | Notes are saved against the consultation or procedure; whether audio is kept is a setting (default: not kept) | `VOI-04` | Should | PRELIMINARY | Direct |  |
| REQ-VOI-005 | The speech-to-text service sits behind one adapter and is chosen in settings, so the provider can change after the pilot (see 7.2, OQ-05) without code changes | `VOI-05` | Should | PRELIMINARY | Direct |  |
| REQ-VOI-006 | The speech-to-text pilot report records each provider's data region and health-data terms; the clinic decides where patient audio may be processed before the service is switched on (D-10) | `VOI-06` | Should | PRELIMINARY | Direct | New; decided D-10 |

**Settings:** Speech-to-text service; Keep voice recordings (default off) (§11).

**Acceptance criteria**

- `AC-VOI-01` Dictating a note puts editable text in the field; leaving without confirming keeps the old value.
- `AC-VOI-02` With "keep recordings" off, no audio file remains after the text is confirmed.
- `AC-VOI-03` Switching the provider in Settings changes the service without a release.

### 6.7 Treatment journeys — CAP-07

**Purpose:** Keeps each concern (for example hair loss, acne, pigmentation) as its own course of care inside one patient profile.

**Users:** Doctor (creates, closes); Reception and procedure staff (view, link appointments).

**Screens:** Patient profile › Treatments (overall and treatment-wise view)

**Source:** FSD 9, 15

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-TRT-001 | A patient can have several treatment journeys; several can be active at the same time | `TRT-01` | Must | PRELIMINARY | Direct |  |
| REQ-TRT-002 | A journey has a treatment category, start date, doctor, planned number of sessions where relevant, status (Active, On hold, Completed, Discontinued) and outcome notes | `TRT-02` | Must | PRELIMINARY | Direct |  |
| REQ-TRT-003 | Appointments, consultations, procedures, prescriptions, reports, photographs and follow-ups are each linked to one journey | `TRT-03` | Must | PRELIMINARY | Direct | Updated: Appointments, procedures, prescription lines, reports, photographs and follow-ups each belong to one journey; a visit or consultation can be linked to several journeys (D-33) |
| REQ-TRT-004 | Progress is shown as sessions done of planned, last and next visit, and a timeline of the journey's events | `TRT-04` | Must | PRELIMINARY | Direct | Built in F-10: progress counts **completed** sessions only; a session is attended when the patient arrives for a linked appointment of a type that counts as a session, and completed by a doctor or procedure staff; F-13 later records completions from executed procedures through the same session record (Product Owner, 2026-12-19) |
| REQ-TRT-005 | Lists of active and completed treatments, per patient and clinic-wide | `TRT-05` | Must | PRELIMINARY | Direct |  |
| REQ-TRT-006 | Only doctors and administrators can mark a treatment Completed or Discontinued, and reopen it; reception, procedure staff and the manager see the status (D-11) | `TRT-06` | Must | PRELIMINARY | Direct | New; decided D-11. Changed 2026-12-19 by the Product Owner from "doctors only" to doctors and administrators (permissions `journeys.close`, `journeys.cancel`, `journeys.reopen`; the administrator can change any role) |

**Statuses:** Active → On hold → Active; Active → Completed or Discontinued

**Acceptance criteria**

- `AC-TRT-01` A patient with acne and hair-loss journeys shows two cards, each with its own sessions and next visit.
- `AC-TRT-02` A receptionist has no Close button on a journey.
- `AC-TRT-03` Opening a journey shows only that journey's consultations, procedures, reports and follow-ups.

### 6.8 Procedure confirmation and payment — CAP-08

**Purpose:** Reception agrees the recommended procedures with the patient, takes payment and sends them to the procedure team.

**Users:** Receptionist; Admin (approves discounts above the limit, D-28).

**Screens:** Reception › Procedures to confirm

**Source:** FSD 10

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-PRC-001 | Reception sees each doctor-recommended procedure with its treatment, the doctor's instructions and the cost from the pricing master | `PRC-01` | Must | PRELIMINARY | Direct |  |
| REQ-PRC-002 | Reception confirms the procedures the patient accepts; declined ones are marked with a reason and stay in the history | `PRC-02` | Must | PRELIMINARY | Direct |  |
| REQ-PRC-003 | Discounts within the user's permitted limit; corporate discount from the master | `PRC-03` | Must | PRELIMINARY | Direct |  |
| REQ-PRC-004 | Payment is collected and an invoice generated (see 4.13); partial payment and unsettled bills allowed, as in the current application | `PRC-04` | Must | PRELIMINARY | Direct |  |
| REQ-PRC-005 | Confirmed procedures go to the procedure queue for today, or are scheduled as a future appointment | `PRC-05` | Must | PRELIMINARY | Direct |  |
| REQ-PRC-006 | Procedure staff are notified in the app when a patient enters their queue | `PRC-06` | Must | PRELIMINARY | Direct |  |
| REQ-PRC-007 | Setting "payment before queue" (default on, per FSD 10), with an override per procedure in the procedure master: when on, only paid procedures enter the queue; when off, confirmed ones enter and are billed after | `PRC-07` | Must | PRELIMINARY | Direct |  |
| REQ-PRC-008 | Package payment is a setting: up front, per session, or either (desk chooses). With up-front payment, sessions are drawn down from the package; unused sessions stay on the patient's account until the package expiry set in the procedure master | `PRC-08` | Must | PRELIMINARY | Direct |  |
| REQ-PRC-009 | When a package expires with unused sessions, the default is that they lapse and an admin can extend the expiry with a reason; Settings can instead refund pro-rata or keep the value as patient credit (D-12) | `PRC-09` | Must | PRELIMINARY | Direct | New; decided D-12 |
| REQ-PRC-010 | Reception cannot change a recommended procedure (procedure, area or sessions); it sends it back to the doctor with a note, and the doctor's change returns to the list (D-13) | `PRC-10` | Must | PRELIMINARY | Direct | New; decided D-13 |
| REQ-PRC-011 | Each role has a discount limit set in Settings; a discount above the limit waits for approval by a user with the approve-discount right (Admin by default), and the approver and reason are kept on the bill (D-28) | `PRC-11` | Must | PRELIMINARY | Direct | New; decided D-28 |

**Statuses:** Recommended → Confirmed → Paid → In queue → In procedure → Completed; Recommended → Declined; Recommended → Returned to doctor

**Settings:** Payment before queue (default on); Package payment (up front / per session / either); Unused package sessions at expiry (lapse with extension / refund / credit); Discount limit per role (%); Roles that can approve a discount above the limit (default Admin) (§11).

**Acceptance criteria**

- `AC-PRC-01` With payment before queue on, a confirmed but unpaid procedure does not appear in the procedure queue.
- `AC-PRC-02` Sending a procedure back to the doctor puts it in the doctor's list with the note.
- `AC-PRC-03` A 4-session package paid up front shows 3 sessions left after the first session.
- `AC-PRC-04` On expiry with the default setting, unused sessions show as Lapsed, and an admin can extend with a reason.

### 6.9 Procedure execution — CAP-09

**Purpose:** Procedure staff work from a queue on a tablet, record what was done with photos, and hand back to reception.

**Users:** Junior doctor / procedure staff; Reception (sees status).

**Screens:** Procedure › Queue · Procedure › Procedure (tablet friendly)

**Source:** FSD 11

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-PEX-001 | The procedure queue shows waiting and upcoming patients with procedure, doctor, room and waiting time; it works on desktop and tablet | `PEX-01` | Must | PRELIMINARY | Direct |  |
| REQ-PEX-002 | Staff open the patient profile and the relevant treatment history, with the doctor's recommendation and instructions | `PEX-02` | Must | PRELIMINARY | Direct |  |
| REQ-PEX-003 | Start procedure records the start time and the staff member; the patient shows "In procedure" to reception | `PEX-03` | Must | PRELIMINARY | Direct |  |
| REQ-PEX-004 | Staff capture procedure details (parameters, areas, products used), notes by voice or text, and clinical photographs (camera or upload, before and after) | `PEX-04` | Must | PRELIMINARY | Direct |  |
| REQ-PEX-005 | Mark completed records the end time, updates the treatment journey and session count, and notifies reception | `PEX-05` | Must | PRELIMINARY | Direct |  |
| REQ-PEX-006 | Staff recommend the next procedure date or interval, which appears in reception's follow-up list | `PEX-06` | Must | PRELIMINARY | Direct |  |
| REQ-PEX-007 | Consumables used can be deducted from pharmacy stock (setting, default off) | `PEX-07` | Should | PRELIMINARY | Direct |  |
| REQ-PEX-008 | Photo consent is recorded before clinical photographs can be taken. How often it is asked is a setting: once per patient, once per treatment, or every photo session; the signed consent is kept with the patient documents | `PEX-08` | Must | PRELIMINARY | Direct |  |
| REQ-PEX-009 | The procedure master sets which details are required before a procedure can be completed (for example parameters, areas, products used, before and after photos) (D-14) | `PEX-09` | Must | PRELIMINARY | Direct | New; decided D-14 |
| REQ-PEX-010 | Before a procedure starts, consent is recorded either as a signature on screen (tablet) or as a signed paper form photographed and uploaded (one or more pages); the allowed ways and the consent form for each procedure are set in Settings and the procedure master (D-29) | `PEX-10` | Must | PRELIMINARY | Direct | New; decided D-29 |
| REQ-PEX-011 | Several procedures can be done in one sitting on the same visit, for different treatments or the same one; each is started and completed separately with its own notes, photos and consent, and each updates its own journey's session count (D-33) | `PEX-11` | Must | PRELIMINARY | Direct | New; decided D-33 |

**Statuses:** In queue → In procedure → Completed

**Settings:** Consent methods allowed: sign on screen / upload signed paper / both (default both); Consent form per procedure (in the procedure master); Photo consent: once per patient / once per treatment / every photo session (default once per treatment); Deduct consumables from stock (default off) (§11).

**Acceptance criteria**

- `AC-PEX-01` A procedure whose master requires after-photos cannot be completed without one.
- `AC-PEX-02` Starting a procedure shows "In procedure" on reception's screen.
- `AC-PEX-03` The camera does not open until consent is recorded when consent is due.
- `AC-PEX-04` For a procedure that needs consent, Start stays disabled until a signature or an uploaded signed form is saved.
- `AC-PEX-05` A patient having a peel for acne and a laser session for pigmentation on the same visit shows two procedures in the queue; completing both adds one session to each journey.

### 6.10 Follow-up and treatment scheduling — CAP-10

**Purpose:** Makes sure no session or follow-up is forgotten across long, multi-session treatments.

**Users:** Receptionist; Doctor and procedure staff (create recommendations).

**Screens:** Reception › Follow-ups (due, overdue, missed, pending sessions)

**Source:** FSD 12

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-FUP-001 | Reception sees follow-up recommendations from doctors and procedure staff, by due date | `FUP-01` | Must | PRELIMINARY | Direct |  |
| REQ-FUP-002 | Reception books the next consultation or session from the recommendation in one step; the appointment is linked to the treatment | `FUP-02` | Must | PRELIMINARY | Direct |  |
| REQ-FUP-003 | Treatments can run over many sessions and months; each treatment keeps its own schedule | `FUP-03` | Must | PRELIMINARY | Direct |  |
| REQ-FUP-004 | Upcoming appointments are shown across all active treatments of a patient, not just the latest | `FUP-04` | Must | PRELIMINARY | Direct |  |
| REQ-FUP-005 | Lists of pending sessions, missed appointments and overdue follow-ups, each with a call outcome and next call date | `FUP-05` | Must | PRELIMINARY | Direct |  |
| REQ-FUP-006 | Scheduled follow-ups are told apart from unplanned or intermediate visits | `FUP-06` | Must | PRELIMINARY | Direct |  |
| REQ-FUP-007 | WhatsApp confirmation and reminders for every scheduled treatment appointment (see 4.14) | `FUP-07` | Should | PRELIMINARY | Direct |  |
| REQ-FUP-008 | A follow-up appears in reception's due list 3 days before its due date by default; the lead time is set in Settings (D-15) | `FUP-08` | Must | PRELIMINARY | Direct | New; decided D-15 |
| REQ-FUP-009 | A follow-up not booked becomes Overdue 7 days after its due date by default; the grace days are set in Settings (D-31) | `FUP-09` | Must | PRELIMINARY | Direct | New; decided D-31 |

**Statuses:** Due → Booked → Done; Due → Overdue

**Settings:** Lead time (default 3 days); Overdue grace days (default 7) (D-31) (§11).

**Acceptance criteria**

- `AC-FUP-01` A follow-up due on the 10th appears in the due list on the 7th.
- `AC-FUP-02` Booking from a follow-up creates an appointment linked to the same treatment and marks the follow-up Booked.
- `AC-FUP-03` A patient with two active treatments shows the upcoming appointments of both.

### 6.11 Prescription and pharmacy — CAP-11

**Purpose:** Takes the doctor's prescription to dispensing, billing and stock in one flow, and manages purchases.

**Users:** Doctor (prescribes); Pharmacist / receptionist (dispenses, buys, adjusts stock).

**Screens:** Pharmacy › To dispense · Walk-in sale · Medicines · Stock · Purchase (supplier invoices) · Returns

**Source:** FSD 13

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-PHA-001 | Doctor selects medicines from the medicine master, with dosage, frequency, duration and instructions; prescription presets per medicine | `PHA-01` | Must | PRELIMINARY | Direct |  |
| REQ-PHA-002 | Submitted prescriptions appear in the pharmacy queue; the pharmacist sees availability per line | `PHA-02` | Must | PRELIMINARY | Direct |  |
| REQ-PHA-003 | Pharmacist dispenses by batch (earliest expiry first by default), collects payment, generates the invoice and stock is reduced in the same step | `PHA-03` | Must | PRELIMINARY | Direct |  |
| REQ-PHA-004 | Walk-in sales without a prescription | `PHA-04` | Must | PRELIMINARY | Direct |  |
| REQ-PHA-005 | Patient-wise medicine history | `PHA-05` | Must | PRELIMINARY | Direct | Needs sales: delivered by F-15; F-14 builds no patient view (Feature #86) |
| REQ-PHA-006 | Medicine master: code, barcode, name, generic name, HSN, category, brand, unit, packing, GST, reorder level, shelf | `PHA-06` | Must | PRELIMINARY | Direct |  |
| REQ-PHA-007 | Supplier master and supplier invoice (purchase) entry with batch, expiry, free quantity, purchase rate, MRP, discount and GST; previous purchase details shown per item | `PHA-07` | Must | PRELIMINARY | Direct | Built in F-14 (Feature #86): supplier invoice entry with the previous purchase of each item, GST split by state; the supplier master is F-04 |
| REQ-PHA-008 | Stock addition and adjustment with a reason; available stock, expiry list, reorder list, dead stock | `PHA-08` | Must | PRELIMINARY | Direct | Built in F-14 (Feature #86): stock per branch, batch and expiry; adjustments with a reason; the expiry, reorder and dead-stock lists; the daily snapshot. Opening stock is F-22 |
| REQ-PHA-009 | Sales return and supplier credit period | `PHA-09` | Should | PRELIMINARY | Direct | The supplier credit period, supplier payments, the supplier ledger and returns to a supplier are built in F-14 (Feature #86); the sales return is F-15 |
| REQ-PHA-010 | When stock is short, the available quantity is dispensed and billed, and the balance stays pending on the prescription until stock arrives (D-16) | `PHA-10` | Must | PRELIMINARY | Direct | New; decided D-16 |

**Settings:** Dead stock after N days without a sale; Separate pharmacy bill series (on/off) (§11).

**Acceptance criteria**

- `AC-PHA-01` Dispensing 10 of a 15-tablet prescription with 10 in stock bills 10 and leaves 5 pending.
- `AC-PHA-02` An expired batch cannot be selected at sale.
- `AC-PHA-03` A supplier invoice raises stock by quantity plus free quantity for that batch.

### 6.12 External diagnostic reports — CAP-12

**Purpose:** Captures reports from outside labs and gets them reviewed by the doctor.

**Users:** Receptionist and doctor (upload); Doctor (reviews).

**Screens:** Reception › Upload report · Doctor › Reports to review · Patient profile › Lab results

**Source:** FSD 14

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-LAB-001 | Reception selects the patient and the treatment, and records test, prescribed by, test date, lab or hospital and notes | `LAB-01` | Must | PRELIMINARY | Direct |  |
| REQ-LAB-002 | Reports are captured by camera or uploaded as images or PDF; several pages per report | `LAB-02` | Must | PRELIMINARY | Direct |  |
| REQ-LAB-003 | Uploaded reports appear to the doctor as "to review"; the doctor adds remarks and marks them reviewed | `LAB-03` | Must | PRELIMINARY | Direct |  |
| REQ-LAB-004 | Reports are kept under lab results in the profile and shown in later consultations | `LAB-04` | Must | PRELIMINARY | Direct |  |
| REQ-LAB-005 | Both reception and doctors can upload outside reports; procedure staff cannot (D-18) | `LAB-05` | Must | PRELIMINARY | Direct | New; decided D-18 |

**Statuses:** Uploaded → Reviewed

**Acceptance criteria**

- `AC-LAB-01` A three-page report photographed at the desk shows as one report with three pages.
- `AC-LAB-02` An uploaded report appears in the treating doctor's "to review" list.
- `AC-LAB-03` Reviewed reports show in later consultations of that treatment.

### 6.13 Billing and payments — CAP-13

**Purpose:** Bills consultations, procedures, packages and medicines, takes payments and closes the day.

**Users:** Receptionist (bills, collects); Manager (cancels with permission, views reports).

**Screens:** Reception › Billing · Payments · Day close · Bill print

**Source:** FSD 16

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-BIL-001 | Invoices for consultation, procedure, treatment (package) and medicine; one consolidated bill per visit can be printed | `BIL-01` | Must | PRELIMINARY | Direct | Built in F-11 (Feature #95) for the consultation and procedure bills and the consolidated print (it creates no bill and takes no number); package lines come with F-12 and medicine bills with F-15 |
| REQ-BIL-002 | Payment details: mode (from the payment mode master), reference number, amount; split payments across modes | `BIL-02` | Must | PRELIMINARY | Direct | Built in F-11 (Feature #95): several modes each with a reference where the mode needs one, allocation to several bills, money on account, a receipt |
| REQ-BIL-003 | Payment status per invoice: Unpaid, Part paid, Paid, Cancelled; outstanding list and settlement later | `BIL-03` | Must | PRELIMINARY | Direct | Updated: Unpaid and part-paid bills are allowed as in the current application, with an outstanding list and later settlement (D-20) |
| REQ-BIL-004 | Patient-wise invoice history; print and download (PDF); bill formats follow the current application's printed bills | `BIL-04` | Must | PRELIMINARY | Direct | Built in F-11 (Feature #95); "download" is the browser's Save as PDF until the server PDF engine (REQ-PRT-001) is decided after phase 2 |
| REQ-BIL-005 | Cancel or edit a bill only with permission and a reason; the original is kept | `BIL-05` | Must | PRELIMINARY | Direct | Built in F-11 (Feature #95): edit only while unpaid, earlier versions kept; cancel within the same day with a reason; refund by the approve-refunds right (decision 5 of the tech spec) |
| REQ-BIL-006 | Branch-wise financial transactions, day-wise report, petty expenses and close the day | `BIL-06` | Must | PRELIMINARY | Direct | Built in F-11 (Feature #95): the day's transaction list, expenses, close with a day lock and an administrator's reopen; the report catalogue is F-20 |
| REQ-BIL-007 | Share an invoice through WhatsApp | `BIL-07` | Should | PRELIMINARY | Direct | Deferred to F-24: it needs the server PDF engine (Feature #95) |
| REQ-BIL-008 | One bill for the visit can hold the consultation, every confirmed procedure and the medicines across all the patient's treatments; each line keeps its treatment, so revenue by treatment stays correct (D-33) | `BIL-08` | Must | PRELIMINARY | Direct | New; decided D-33. Built in F-11 (Feature #95) as separate bills with their own numbers and a consolidated print; every line keeps its journey |

**Statuses:** Unpaid → Part paid → Paid; any → Cancelled (permission and reason)

**Settings:** Bill number series per branch; Payment modes (master); Opening cash for the day (§11).

**Acceptance criteria**

- `AC-BIL-01` A bill of ₹2,500.50 rounds to ₹2,500 and shows a round-off of −₹0.50.
- `AC-BIL-02` A part-paid bill appears on the outstanding list and can be settled on a later visit.
- `AC-BIL-03` Cancelling a bill without a reason is not possible, and the cancelled bill stays visible.
- `AC-BIL-04` The printed bill matches the the current application layout for that bill type.
- `AC-BIL-05` A visit with an acne procedure, a hair-loss consultation and medicines gives one bill; the revenue-by-treatment report splits it between acne and hair loss.

### 6.14 WhatsApp — CAP-14

**Purpose:** Brings the clinic's WhatsApp into the system for enquiries in and messages out.

**Users:** Receptionist (handles enquiries); system (sends messages).

**Screens:** Reception › WhatsApp · Admin › Settings › WhatsApp · Patient profile › Messages

**Source:** FSD 17

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-WA-001 | Receive patient enquiries and appointment requests (treatment, preferred date and time); identify existing patients by mobile; route to reception | `WA-01` | Should | PRELIMINARY | Direct |  |
| REQ-WA-002 | Send appointment confirmations, reminders, reschedule and cancellation updates, and missed appointment notices | `WA-02` | Should | PRELIMINARY | Direct |  |
| REQ-WA-003 | Send procedure, treatment session and follow-up reminders for all upcoming appointments across all active treatments | `WA-03` | Should | PRELIMINARY | Direct |  |
| REQ-WA-004 | Share approved prescriptions, instructions and invoices | `WA-04` | Should | PRELIMINARY | Direct |  |
| REQ-WA-005 | Keep the patient-wise communication history, shown in the profile | `WA-05` | Should | PRELIMINARY | Direct |  |
| REQ-WA-006 | The WhatsApp provider is chosen at the WhatsApp stage; the system sends and receives through one adapter so the provider can change (D-21) | `WA-06` | Should | PRELIMINARY | Direct | New; decided D-21 |

**Settings:** Message kinds on/off: confirmations, reminders, procedure and session reminders, follow-ups, missed notices, prescriptions, invoices (§11).

**Acceptance criteria**

- `AC-WA-01` An enquiry from a known mobile opens that patient for reception.
- `AC-WA-02` A patient with two treatments receives a reminder for each upcoming appointment.
- `AC-WA-03` Switching off invoice messages stops them without affecting reminders.

### 6.15 Multi-location consultation — CAP-15

**Purpose:** Records the consultations a doctor holds at outside locations (for example hospitals in Malaysia or Thailand), with each location's patients kept separate from the clinic's patients.

**Users:** Doctor (enters during the visit); Admin (sets up locations).

**Screens:** Admin › Branches and locations · Doctor › Outside location (patients and consultations)

**Source:** FSD 18; proposal module 5

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-LOC-001 | Consultation locations are configured separately from branches (for example two visiting hospitals in Malaysia) | `LOC-01` | Must | PRELIMINARY | Direct |  |
| REQ-LOC-002 | Doctors are assigned to several locations; appointments are made per location | `LOC-02` | Must | PRELIMINARY | Direct | Updated: Doctors are assigned to several locations. Outside locations record consultations only, so no appointments are made there (D-32) |
| REQ-LOC-003 | Consultations at an outside location are recorded in the same patient profile and history | `LOC-03` | Must | PRELIMINARY | Direct | Updated: Consultations at an outside location are saved in that location's own patient records, not in the clinic's patient profile (D-32) |
| REQ-LOC-004 | Location-wise reports | `LOC-04` | Should | PRELIMINARY | Direct |  |
| REQ-LOC-005 | Outside locations record consultations only: no bills, payments or tax there (owner decision, 7 December 2026). Prescriptions written there are recorded but not dispensed | `LOC-05` | Must | PRELIMINARY | Direct |  |
| REQ-LOC-006 | The doctor enters outside-location consultations during the visit on a laptop or tablet; the visit date is the consultation date (D-22) | `LOC-06` | Must | PRELIMINARY | Direct | New; decided D-22 |
| REQ-LOC-007 | Each outside location keeps its own patient records with its own patient ID series. They are not searched, matched or merged with the clinic's patients and do not appear in the clinic's patient lists, queues or follow-ups (D-32) | `LOC-07` | Must | PRELIMINARY | Direct | New; decided D-32 |
| REQ-LOC-008 | An outside-location record holds the patient's basic details and their consultations only: complaints, findings, diagnosis, advice, prescription (recorded only) and notes, with voice input as in the clinic (D-32) | `LOC-08` | Must | PRELIMINARY | Direct | New; decided D-32 |

**Acceptance criteria**

- `AC-LOC-01` A patient registered at a Malaysia location does not appear in a search at the Trivandrum front desk.
- `AC-LOC-02` A consultation at a Thailand location gets that location's patient ID series and shows only in that location's records.
- `AC-LOC-03` No bill, appointment or procedure can be created for an outside-location patient.
- `AC-LOC-04` The location-wise report counts patients and consultations per location and doctor.

**Notes**

- Internet at the outside locations: entry is online; an offline mode is not in scope unless the clinic asks.
- FSD 18 asks for location-wise appointments and for history in the centralised profile; D-32 replaces both for outside locations. To confirm with the clinic at sign-off.

### 6.16 Master data — CAP-16

**Purpose:** Holds every list, rate and template the clinic can change without a release.

**Users:** Organisation admin (manages); others (use).

**Screens:** Admin › Masters (one tab per master) · Admin › Settings

**Source:** FSD 19

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-MST-001 | Organisation, branch / location, department / section, user, role and permission masters | `MST-01` | Must | PRELIMINARY | Direct |  |
| REQ-MST-002 | Doctor master: department, consultation charge, free consultation days, registration fee, slot length, working days and hours per location, commission % | `MST-02` | Must | PRELIMINARY | Direct |  |
| REQ-MST-003 | Initial assessment checklist master and complaint / concern master | `MST-03` | Must | PRELIMINARY | Direct |  |
| REQ-MST-004 | Treatment category, treatment, procedure and procedure pricing masters (rate, GST, HSN, duration, Medical or Cosmetic) | `MST-04` | Must | PRELIMINARY | Direct |  |
| REQ-MST-005 | Medicine, supplier and investigation masters | `MST-05` | Must | PRELIMINARY | Direct |  |
| REQ-MST-006 | Appointment type, payment mode and notification template masters | `MST-06` | Must | PRELIMINARY | Direct |  |
| REQ-MST-007 | Every master supports add, edit, deactivate and Excel import; deactivated values stay on old records | `MST-07` | Must | PRELIMINARY | Direct | Updated: Excel import for every master: download template, fill, upload, preview errors, then save (D-26) |

**Acceptance criteria**

- `AC-MST-01` Importing a procedure file with one bad GST rate shows that row's error and saves nothing until it is fixed or skipped.
- `AC-MST-02` A deactivated concern no longer appears in the assessment but still shows on old assessments.

### 6.17 Dashboards and reports — CAP-17

**Purpose:** Gives each role its own start page and the manager the figures to run the clinic.

**Users:** All roles (own dashboard); Manager and admin (reports).

**Screens:** Each role's home · Admin › Reports

**Source:** FSD 20

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-DSH-001 | A dashboard per role (reception, doctor, procedure, pharmacy, manager), opened on sign-in | `DSH-01` | Must | PRELIMINARY | Direct |  |
| REQ-DSH-002 | Measures: registered patients, new and returning, today's appointments, waiting, doctor-wise appointments, active treatments, pending and completed procedures, upcoming and overdue follow-ups, missed appointments, medicine stock, daily collections | `DSH-02` | Must | PRELIMINARY | Direct |  |
| REQ-DSH-003 | Revenue by treatment, procedure and branch; date-wise reports with date range and branch filters | `DSH-03` | Must | PRELIMINARY | Direct |  |
| REQ-DSH-004 | Every report exports to Excel | `DSH-04` | Must | PRELIMINARY | Direct |  |
| REQ-DSH-005 | the current application reports kept: day-wise, full report, doctor-wise, procedure sales, discount, GST (GSTR-1 and HSN-wise), payment head, pharmacy profit | `DSH-05` | Must | PRELIMINARY | Direct |  |
| REQ-DSH-006 | The Manager dashboard shows first: today's and the month's collections, revenue by treatment, procedure and doctor, active treatments and overdue follow-ups (D-25) | `DSH-06` | Must | PRELIMINARY | Direct | New; decided D-25 |

**Acceptance criteria**

- `AC-DSH-01` The day-wise report total equals the day close total for the same day and branch.
- `AC-DSH-02` Every report downloads as an Excel file with the filters applied.

### 6.18 Notifications, audit and migration — CAP-18

**Purpose:** Tells each role when work arrives, records every change, and brings the current application data across once.

**Users:** All roles (notifications); Admin (audit search, migration).

**Screens:** Top bar › Bell · Admin › Activity history · Admin › Migration

**Source:** FSD 21

| ID | Requirement | Source ID | Pri | Status | Ver | Notes |
|---|---|---|---|---|---|---|
| REQ-NTF-001 | In-app notifications (bell) for: patient arrived (doctor), procedure queued (procedure staff), procedure completed (reception), prescription submitted (pharmacy), report uploaded (doctor) | `NTF-01` | Must | PRELIMINARY | Direct |  |
| REQ-AUD-001 | Every create, change, cancel and sign-in is recorded: user, time, branch, record, before and after | `AUD-01` | Must | PRELIMINARY | Direct |  |
| REQ-AUD-002 | Audit records cannot be changed; admins can search them by user, date and record | `AUD-02` | Must | PRELIMINARY | Direct |  |
| REQ-MIG-001 | One-time migration from the current application: patients, visits, case history, bills and payments, items, stock, suppliers and masters, with a count reconciliation report | `MIG-01` | Must | PRELIMINARY | Direct | Updated: All the current application history is migrated (D-23) |
| REQ-MIG-002 | Treatment categories, procedures, rates, GST and HSN/SAC are loaded from the current application; the migration report lists them for the clinic to check before go-live (D-30) | `MIG-02` | Must | PRELIMINARY | Direct | New; decided D-30 |

**Acceptance criteria**

- `AC-NTF-01` A trial migration report shows equal counts for patients, visits, bills, payments and stock per branch.
- `AC-NTF-02` Changing a bill shows user, time, branch and before and after values in the activity history.

### 6.19 Centralised Patient Profile (PRF) — CAP-19

The one place every role reads about the patient (FSD 15), with an overall view and a view per treatment journey.

| ID | Section | Shows | Filled by | Status |
|---|---|---|---|---|
| REQ-PRF-001 | Demographics | Details, patient ID, enquiry source, contact | Reception | PRELIMINARY |
| REQ-PRF-002 | Initial assessment and medical history | Latest checklist with versions | Reception, doctor | PRELIMINARY |
| REQ-PRF-003 | Active and completed treatments | Journeys with progress, last and next visit | Doctor | PRELIMINARY |
| REQ-PRF-004 | Consultation history | Consultations by date at the clinic (outside-location consultations are kept separately, D-32) | Doctor | PRELIMINARY |
| REQ-PRF-005 | Procedure history | Procedures with notes and parameters | Procedure staff | PRELIMINARY |
| REQ-PRF-006 | Prescriptions and medicine history | Prescribed and dispensed medicines | Doctor, pharmacist | PRELIMINARY |
| REQ-PRF-007 | Lab results | Outside reports with review status | Reception, doctor | PRELIMINARY |
| REQ-PRF-008 | Clinical photographs and documents | Before and after photos, signed consents, documents | Procedure staff, reception | PRELIMINARY |
| REQ-PRF-009 | Upcoming appointments and follow-up history | Across all active treatments | Reception | PRELIMINARY |
| REQ-PRF-010 | Invoices and payments | Bills, payments, outstanding | Reception, pharmacist | PRELIMINARY |
| REQ-PRF-011 | WhatsApp communication history | Messages in and out (WhatsApp feature) | System | PRELIMINARY |
| REQ-PRF-012 | Earlier records | Read-only rows of the current application kept in the legacy archive (REQ-MIG-112) | All with permission | PRELIMINARY (D-39) |

### 6.20 Print Formats (PRT) — CAP-20

Each print, block by block, is in §10.1. Decided under D-39.

| ID | Requirement | Source ID | Pri | Status | Ver |
|---|---|---|---|---|---|
| REQ-PRT-001 | Every print is produced on the server as a PDF from a template. The same PDF is printed, downloaded and, at the WhatsApp stage, sent (REQ-WA-004) | `PRT-01` | Must | PRELIMINARY | Direct |
| REQ-PRT-002 | The header comes from print settings (9.18): logo, clinic name, header lines 1 and 2, branch address, phone and GSTIN; drug licence numbers on pharmacy bills. Nothing is written into a template | `PRT-02` | Must | PRELIMINARY | Direct |
| REQ-PRT-003 | Paper size is set per print: A4 or A5. The defaults follow the current application: A4 for every bill and the case sheet; every print may be switched to A5 (Product Owner decision 7761814044 on #19); the current application has an A5 layout for the pharmacy bill, and each print feature adds an A5 layout for its prints | `PRT-03` | Must | PRELIMINARY | Direct |
| REQ-PRT-004 | Totals follow the billing rules: line amounts in paise, bill total rounded to the rupee (half to even) with a round-off line when it is not zero, and the amount in words in Indian numbering (lakh, crore) | `PRT-04` | Must | PRELIMINARY | Direct |
| REQ-PRT-005 | A reprint is marked DUPLICATE. A cancelled bill prints CANCELLED with the reason and date. A bill edited before payment prints the edit date | `PRT-05` | Must | PRELIMINARY | Direct |
| REQ-PRT-006 | The footer shows the declaration and terms text from settings (loaded from the current application's text), a line saying the printout is computer-generated, and who prepared, billed and settled the bill with the times | `PRT-06` | Must | PRELIMINARY | Direct |
| REQ-PRT-007 | A migrated bill reprints from its stored amounts and snapshots and matches the current application's print. It is never recalculated | `PRT-07` | Must | PRELIMINARY | Direct |
| REQ-PRT-008 | Each print and download is recorded in the audit log: who, what and when | `PRT-08` | Must | PRELIMINARY | Direct |

### 6.21 Report Catalogue (RPT) — CAP-21

Each report with its filters, columns and totals is in §10.2. Decided under D-39.

| ID | Requirement | Source ID | Pri | Status | Ver |
|---|---|---|---|---|---|
| REQ-RPT-001 | Every report filters by date range and branch, and shows only the branches the user may see. Each report has its own permission per role (section 3.1) | `RPT-01` | Must | PRELIMINARY | Direct |
| REQ-RPT-002 | Export to Excel and PDF; the formats offered are set in Settings. An export is recorded in the audit log, and an export that contains patient names needs the export permission | `RPT-02` | Must | PRELIMINARY | Direct |
| REQ-RPT-003 | Totals reconcile exactly with the bills and payments listed: line amounts, then bill rounding, as in billing. The current application's note that minor variations may occur due to rounding is not carried over, because there are none | `RPT-03` | Must | PRELIMINARY | Direct |
| REQ-RPT-004 | Migrated history appears in every report like new data; a details view shows that a row was migrated | `RPT-04` | Must | PRELIMINARY | Direct |
| REQ-RPT-005 | Bill type values come from the bill category master (Consultation, Procedure, Pharmacy, Consumables), and mode values from the payment mode master. Unpaid and Cancelled are bill statuses, not payment modes | `RPT-05` | Must | PRELIMINARY | Direct |
| REQ-RPT-006 | A report over the size set in Settings runs in the background and notifies the user when it is ready | `RPT-06` | Must | PRELIMINARY | Direct |
| REQ-RPT-007 | Rate columns (for example GST rates) come from the masters and are never fixed in the report layout | `RPT-07` | Must | PRELIMINARY | Direct |

### 6.22 Settings Catalogue (SET) — CAP-22

Every setting with its starting value is in §11. Decided under D-39.

| ID | Requirement | Source ID | Pri | Status | Ver |
|---|---|---|---|---|---|
| REQ-SET-001 | Each setting has a key, scope (organisation, branch, role or user), type, default, allowed range and the permission needed to change it | `SET-01` | Must | PRELIMINARY | Direct |
| REQ-SET-002 | The Settings screen is grouped as in the table below. Each setting shows its default, and who last changed it and when | `SET-02` | Must | PRELIMINARY | Direct |
| REQ-SET-003 | A change applies from the time it is saved. It never rewrites existing bills, journeys or other records. Every change is audited | `SET-03` | Must | PRELIMINARY | Direct |
| REQ-SET-004 | Settings are defined in one registry in the code. A setting used in the code but missing from the registry fails the automated tests | `SET-04` | Must | PRELIMINARY | Direct |

### 6.23 Master Data Load (MD) — CAP-23

Field-by-field mapping of every master: Appendix A.1.

| ID | Requirement | Source ID | Pri | Status | Ver |
|---|---|---|---|---|---|
| REQ-MD-001 | Every master and setting below is loaded from the current application's database, not typed in or seeded by hand. The load can be repeated and updates by legacy key | `TR-MD-01` | Must | PRELIMINARY | Direct |
| REQ-MD-002 | Every value is loaded, including inactive and unused ones. Values inactive in the current application come in inactive, so old records still show them | `TR-MD-02` | Must | PRELIMINARY | Direct |
| REQ-MD-003 | A value that breaks a rule of the new system (for example a GST percentage that is not a valid GST rate) is loaded inactive and listed in the migration report for the clinic to correct; it is never dropped | `TR-MD-03` | Must | PRELIMINARY | Direct |
| REQ-MD-004 | Added fields get the stated default on migrated values. Admin › Migration › Master review lists every master with the added fields the clinic must fill before go-live (for example treatment category and consent requirement per procedure); the clinic signs the review off | `TR-MD-04` | Must | PRELIMINARY | Direct |
| REQ-MD-005 | Lists the current application keeps as free text inside transactions (payment modes, genders, bill types, appointment types, purchase types, statuses) become masters built from the distinct values found. Each old value is mapped to a new value in a mapping table (migration_value_map) that the clinic reviews | `TR-MD-05` | Must | PRELIMINARY | Direct |
| REQ-MD-006 | Secrets are carried over protected, never in readable form (D-34). Each user password is turned into a one-way hash during the final run, so users sign in with their current password and are asked to change it at first sign-in (setting, default on). API keys and gateway credentials are stored encrypted (REQ-DM-010). Secrets are read only by the final run: never copied to staging, reports or logs | `TR-MD-06` | Must | PRELIMINARY | Direct |
| REQ-MD-007 | Starting values are seeded only for masters the current application does not have (9.13.13); each seeded list is shown on the master review for the clinic to confirm | `TR-MD-07` | Must | PRELIMINARY | Direct |

### 6.24 Data Migration Rules (MIG 1xx) — CAP-23

Transaction mapping: Appendix A.2. Known data findings: Appendix A.3. Every old table and its destination: Appendix A.4.

| ID | Requirement | Source ID | Pri | Status | Ver |
|---|---|---|---|---|---|
| REQ-MIG-101 | Each run starts by reading the current application's table list with row counts. A table that holds data and has no entry in Appendix A.4 stops the run | `TR-MIG-01` | Must | PRELIMINARY | Direct |
| REQ-MIG-102 | Each column of each table with data has one disposition: mapped, derived (with a comparison), archived, or protected as a secret (REQ-MD-006). A column without one stops the run | `TR-MIG-02` | Must | PRELIMINARY | Direct |
| REQ-MIG-103 | For every source table, rows read = rows migrated + rows archived + rows rejected. Each rejected row is listed with its reason; a trial with unexplained rejected rows is not signed off | `TR-MIG-03` | Must | PRELIMINARY | Direct |
| REQ-MIG-104 | Amounts reconcile per table and month: bill totals, tax, discounts, payments by mode, purchases, supplier payments, and stock quantity and value per item | `TR-MIG-04` | Must | PRELIMINARY | Direct |
| REQ-MIG-105 | Runs are repeatable: a row found by its legacy key is updated, never added twice. A dry run does everything and then undoes it, keeping only the report | `TR-MIG-05` | Must | PRELIMINARY | Direct |
| REQ-MIG-106 | Links are resolved by the current application's codes. A missing master gets an inactive legacy master built from the line's snapshot; a missing patient or bill is listed | `TR-MIG-06` | Must | PRELIMINARY | Direct |
| REQ-MIG-107 | Names stored as text (doctor, nurse, entered by) are matched to users through a reviewed name mapping; an unmatched name stays as text on the record and is listed | `TR-MIG-07` | Must | PRELIMINARY | Direct |
| REQ-MIG-108 | Times stored in local time are converted to UTC; placeholder dates (1 Jan 1900) become empty; dates stored as text are parsed, and one that cannot be parsed is listed | `TR-MIG-08` | Must | PRELIMINARY | Direct |
| REQ-MIG-109 | Order: masters and settings → users → patients → visits and case sheets → procedures and bills → payments → purchases, batches and stock → documents → audit and archive → reconciliation | `TR-MIG-09` | Must | PRELIMINARY | Direct |
| REQ-MIG-110 | Reports show record IDs and counts, never names, phone numbers or clinical text. Copies of the current application's data stay in the Indian-region staging environment and are deleted after go-live | `TR-MIG-10` | Must | PRELIMINARY | Direct |
| REQ-MIG-111 | The clinic signs off the master review, one full trial with its reconciliation, the journey linking summary and the opening stock before the final run | `TR-MIG-11` | Must | PRELIMINARY | Direct |
| REQ-MIG-112 | The legacy archive (legacy_record) holds source table, source key, linked patient and the source row without secret columns. It is read-only and shown in Admin › Migration › Earlier records, and on the patient profile for rows linked to a patient | `TR-MIG-12` | Must | PRELIMINARY | Direct |
| REQ-MIG-113 | Journey linking (D-35). Procedures are grouped per patient and treatment in date order; a new journey starts when the gap since the previous session of that treatment is more than the journey gap (setting, default 90 days). The journey takes the treatment's name and category, starts at the first session and is Completed when its last session is older than the gap at cutover, otherwise Active. A case sheet links to every journey with a session that day; failing that, to the journey whose period (first session to last session plus the gap) covers its date; failing that, to one General care journey per patient. Follow-ups and prescriptions follow their case sheet; bill lines follow their procedure. Entries that record money (9.13.6) never form journeys. Staff can merge, split or move migrated journeys | `TR-MIG-13` | Must | PRELIMINARY | Direct |
| REQ-MIG-114 | The master review shows the journey count for gaps of 60, 90, 120 and 180 days before the final run, so the clinic can change the gap | `TR-MIG-14` | Must | PRELIMINARY | Direct |

---

## 7. Workflow Requirements

### 7.1 Statuses

| Record | Statuses and moves |
|---|---|
| Appointment | Scheduled → Arrived → Completed; Scheduled → Cancelled; Scheduled → Missed (cut-off in Settings) |
| Procedure | Recommended → Confirmed → Paid → In queue → In procedure → Completed; Recommended → Declined; Recommended → Returned to doctor. With payment before queue off: Confirmed → In queue |
| Package session | Available → Used; Available → Lapsed at expiry (or refunded / credited, per setting) |
| Treatment journey | Active → On hold → Active; Active → Completed or Discontinued (doctors only) |
| Follow-up | Due → Booked → Done; Due → Overdue |
| Invoice | Unpaid → Part paid → Paid; any → Cancelled with permission and reason |
| Prescription line | Pending → Part dispensed → Dispensed |
| External report | Uploaded → Reviewed |

### 7.2 Procedure and report flows

- **Procedure (FSD 11):** doctor recommendation → reception confirmation → payment → procedure queue → consent → execution → completion → follow-up scheduling. Payment before the queue is a setting (REQ-PRC-007).
- **External report (FSD 14):** doctor recommends an investigation → patient tests outside → report uploaded by reception or doctor → linked to patient and journey → doctor reviews → kept in history.

### 7.3 Time-driven actions

| Action | When | Setting |
|---|---|---|
| Appointment becomes Missed | At the missed cut-off (default end of the clinic day) | Appointments › Missed cut-off |
| Follow-up becomes Overdue | Due date + grace days (default 7) | Follow-ups › Overdue grace days |
| Follow-up appears on the call list | Due date − lead time (default 3 days) | Follow-ups › Lead time |
| Package sessions lapse | At package expiry | Procedures and packages › Unused sessions |
| Daily stock snapshot; reorder and dead-stock lists | Nightly | Pharmacy › Dead stock days |
| Report over the size limit | Runs in the background and notifies | Reports › Background size |

---

## 8. Validation Rules

Field rules per capability. A value that breaks a rule is refused with a message naming the field; nothing is saved.

| ID | Field / record | Rule | Capability |
|---|---|---|---|
| VR-001 | Branch | Code (unique, used in number series), name, address, phone, GSTIN (format checked), state, active | CAP-01 |
| VR-002 | Department / section | Name, branch, active | CAP-01 |
| VR-003 | User | Name, login (unique), mobile, email, roles (one or more), branches, departments, linked doctor (for doctor users), status (Invited, Active, Blocked) | CAP-01 |
| VR-004 | Role | Name, permissions (per screen and action), active | CAP-01 |
| VR-005 | Name | Required; title optional | CAP-02 |
| VR-006 | Mobile | Required; 10 digits for India, with country code for others; duplicates warned, not blocked | CAP-02 |
| VR-007 | Gender | Required; from the gender list | CAP-02 |
| VR-008 | Date of birth or age | One of the two required; age is worked out from the date of birth when given | CAP-02 |
| VR-009 | Alternate / emergency phone, email, address, country, comments | Optional; email format checked | CAP-02 |
| VR-010 | Enquiry source | From the master (Walk-in, Phone, Website, WhatsApp, Other); referring person or agent optional | CAP-02 |
| VR-011 | Patient ID | Given on save from the branch series; read-only | CAP-02 |
| VR-012 | Primary reason | Required; from the concern master | CAP-03 |
| VR-013 | Secondary concerns, treatment interests, areas of concern | Optional; multiple choice from masters | CAP-03 |
| VR-014 | Medical history, allergies, current medicines, previous treatments | Questions from the checklist template | CAP-03 |
| VR-015 | Reception observations | Free text | CAP-03 |
| VR-016 | Filled by, date and time, template version | Set by the system | CAP-03 |
| VR-017 | Patient | Required; new patients can be added from the booking | CAP-04 |
| VR-018 | Branch, doctor, date, time | Required; only the doctor's free slots in working hours | CAP-04 |
| VR-019 | Appointment type | Required; from the master | CAP-04 |
| VR-020 | Treatment | Required for follow-up and session appointments | CAP-04 |
| VR-021 | Source | Walk-in, Phone, Website, WhatsApp, Other | CAP-04 |
| VR-022 | Notes | Optional | CAP-04 |
| VR-023 | Complaints and observations | Free text, voice or typed | CAP-05 |
| VR-024 | Vitals | From the clinical field master (configurable) | CAP-05 |
| VR-025 | Diagnosis | One or more from the keyword master; new keywords added inline | CAP-05 |
| VR-026 | Treatment journeys | At least one, new or existing; each item below is tagged to one of them (D-33) | CAP-05 |
| VR-027 | Procedures | From the procedure master, with instructions, sessions and planned date | CAP-05 |
| VR-028 | Prescription | See Pharmacy | CAP-05 |
| VR-029 | Investigations | From the investigation master | CAP-05 |
| VR-030 | Follow-up | Date, interval, or "not required" | CAP-05 |
| VR-031 | Billing comment | Free text for the desk | CAP-05 |
| VR-032 | Treatment category and treatment | From the masters | CAP-07 |
| VR-033 | Doctor, start date | Required | CAP-07 |
| VR-034 | Planned sessions | Where relevant | CAP-07 |
| VR-035 | Status | Active, On hold, Completed, Discontinued | CAP-07 |
| VR-036 | Outcome notes | Required when closing | CAP-07 |
| VR-037 | Patient, treatment | Required | CAP-10 |
| VR-038 | Due date | From the recommendation | CAP-10 |
| VR-039 | Recommended by | Doctor or procedure staff | CAP-10 |
| VR-040 | Call outcome, next call date | Recorded by reception | CAP-10 |
| VR-041 | Prescription line | Treatment, medicine, dosage, frequency, duration, quantity, instructions | CAP-11 |
| VR-042 | Supplier invoice line | Item, batch, expiry, quantity, free quantity, purchase rate, MRP, discount, GST | CAP-11 |
| VR-043 | Medicine master | Code, barcode, name, generic name, HSN, category, brand, unit, packing, GST, reorder level, shelf | CAP-11 |
| VR-044 | Patient, treatment | Required | CAP-12 |
| VR-045 | Test, prescribed by, test date, lab or hospital | Required except prescribed by | CAP-12 |
| VR-046 | Files | Camera, image or PDF; several pages | CAP-12 |
| VR-047 | Doctor remarks, reviewed by, reviewed on | Set at review | CAP-12 |
| VR-048 | Location | Name, country (for example Malaysia, Thailand), hospital, doctors assigned, patient ID prefix, active | CAP-15 |
| VR-049 | Outside patient | Name, mobile, gender, age or date of birth (required); other details optional | CAP-15 |
| VR-050 | Consultation | Date, doctor, complaints, findings, diagnosis, advice, prescription, notes | CAP-15 |

---

## 9. Notifications

- In-app notifications under a bell (REQ-NTF-001): approvals waiting, discounts above the limit, reports ready, overdue follow-ups, low stock.
- WhatsApp messages (CAP-14, last feature of Release 1): confirmations, reminders, procedure and session reminders, follow-ups, missed notices, prescriptions, invoices. Each kind can be switched off in Settings; all are off until the WhatsApp feature.
- Message settings loaded from the current application: clinic name, front desk number, sender email, copy number, appointment templates (Appendix A.1, 9.13.12).

---

## 10. Prints and Reporting

### 10.1 Print formats

The current application prints from 11 layouts. Six are in daily use, matching its three bill types (consultation 14,055 bills, pharmacy 12,053, procedure 8,440), together with the payment receipt and the case sheet. Each new print keeps every field the current print shows, in the same order, so staff and patients recognise it. Fields this specification adds are shaded. The old vendor's branding lines are not carried over.

#### 10.1.1 OP ticket and consultation bill (current: OP ticket, OP/Consultation bill; A4)

| Block | Fields, in print order |
|---|---|
| Title | OP / CONSULTATION BILL |
| Patient | Patient ID, name, age / sex, address, contact number |
| Visit | OP number, bill number, date, department, doctor, consultation type |
| Charges | Registration fee, consultation charge |
| Tax | CGST (%) and amount, SGST (%) and amount, total GST; cess (%) on migrated bills only |
| Total | Total amount, total in words |
| Payment | Payment mode: Cash, Card, UPI, several modes with the amount of each, or unpaid with the part paid |
| Footer | Billed by and on, settled by and on, prepared by |
| ➕ Added | SAC code, round-off, balance due, next appointment if booked |

#### 10.1.2 Procedure bill (current: Treatment/Procedure bill; A4)

| Block | Fields, in print order |
|---|---|
| Patient | Name, patient ID, age / sex, address, contact, OP number, bill number, date, clinic GSTIN |
| Lines | Serial number, treatment (with HSN/SAC), comments, type (Medical or Cosmetic), rate, discount, rate after discount, GST %, GST amount, total |
| Totals | Total rate, total discount, non-taxable amount, taxable amount, CGST (%), SGST (%), total GST, cess on migrated bills, final amount, amount in words |
| Footer | Billed by and on, settled by and on, prepared by, computer-generated line |
| ➕ Added | Journey and session on each line (for example "Session 3 of 6"), package reference, corporate discount name, payments received with mode, balance due |

#### 10.1.3 Pharmacy bill (current: Pharmacy bill; A4, A5 option)

| Block | Fields, in print order |
|---|---|
| Bill | Bill number, date, patient name, patient ID, OP number, doctor, contact, address |
| Lines | Serial number, HSN, item, manufacturer / batch, expiry, rate, quantity, total rate, GST %, GST, total |
| Totals | Total rate, discount (%) and amount, taxable amount, CGST amount, SGST amount, total GST, cess on migrated bills, total amount, amount in words |
| Footer | Declaration, terms ("goods once sold" text from settings), prepared by |
| ➕ Added | Drug licence numbers, walk-in buyer's name and GSTIN, prescription reference, Schedule H note where the item needs one |

#### 10.1.4 Consolidated bill for a visit (current: Final report; A4)

| Block | Fields, in print order |
|---|---|
| Patient | Patient ID, name, age / sex, address, contact, date |
| Consultation | Consultation type, consultation charge, department, doctor, registration charge, SGST, CGST |
| Procedures | Procedure, type, rate, discount, after discount, GST %, GST, total, comments; total discount |
| Pharmacy | Item, batch, expiry, unit rate, quantity, total rate, GST %, GST, total; discount; taxable amount, CGST, SGST, total GST |
| Total | Total amount to pay, in figures and in words |
| Footer | Declaration and terms |
| Not carried | The lab section: there is no in-house lab (1.2) |

#### 10.1.5 Payment receipt (current: Print receipt)

| Block | Fields, in print order |
|---|---|
| Receipt | Receipt number, date, "Received with thanks the sum of Rupees …" in words |
| To | Patient (or supplier) name, address, contact number |
| Payment | Payment description (the bills settled), payment mode, card or UPI reference |
| ➕ Added | Amount in figures, each bill settled with the amount applied, balance after the payment; a refund receipt in the same layout |

#### 10.1.6 Case sheet and prescription (current: Treatment/Prescription details; A4)

| Block | Fields, in print order |
|---|---|
| Patient | Name, age (years), sex, phone, address, patient ID, date, doctor |
| Clinical | Findings, treatment / procedures, investigations, next follow-up |
| Medicines | Prescription text, and a table of item, unit, dosage, days, remarks |
| Footer | Consultant signature, page x of y |
| ➕ Added | Journey name, doctor's registration number, allergies |

#### 10.1.7 Prints added by this specification

| Print | Content | Requirement |
|---|---|---|
| ➕ Package estimate and package receipt | Package, sessions, price, amount paid, sessions left, valid until | PRC |
| ➕ Consent form | Form text and version, procedure, patient signature, witness, date and time; the signed paper copy when uploaded | PEX |
| ➕ Refund note | Original bill, amount, reason, mode, approved by | BIL |
| ➕ Day close | Opening cash, collections by mode, refunds, expenses, closing cash, difference and reason | BIL |
| ➕ Outside location consultation note | Location, patient, doctor, notes; no amounts (D-32) | LOC |

> Not built: the lab bill, lab report and discharge summary layouts of the current application. There is no in-house lab, and only one test admission in three years (1.2). Their few rows are kept in the legacy archive (Appendix A.4).

### 10.2 Report catalogue

The current application has 13 reports under Reports and about 20 lists and reports under Billing, Accounts, Pharmacy and Patients. Every one is kept, with the same filters and columns. Reports added by this specification are shaded. Every report also filters by date range and branch.

#### 10.2.1 Billing, collections and accounts

| Report | Filters | Columns | Totals and rules |
|---|---|---|---|
| Full report | Bill type, user, bill number range, include cancelled, consumables | Bill no, OP no, patient ID, patient name, bill date, bill type, amount, payment mode, outstanding, user, branch | Sections: billing summary, bill settlements, payment entries, bill-type summary; totals for cash, card, UPI, unpaid, cancelled |
| Day-wise | User, patient, bill type, mode (including several modes and unpaid) | As the full report, plus a summary per bill type (consultation, procedure, pharmacy, total) | Changing a payment mode from here needs a permission and is audited |
| Doctor-wise | Doctor, bill type | Bill no, OP no, patient ID, name, bill date, bill type, amount, payment mode, branch | Total per doctor |
| Doctor-wise payments | Doctor | Payment ID, date, doctor, description, mode, debit, credit | Debit and credit totals |
| Staff-wise (current: Nurse-wise) | Staff member, bill type (procedure, pharmacy) | Bill no, OP no, patient ID, name, bill date, procedure, staff member | Count per staff member |
| Procedure sales | Doctor, procedure, patient | Treatment ID, treatment name, number of times, amount | Totals; added: grouping by treatment category |
| Discount | Bill type, bill number range | Bill no, OP no, patient ID, name, bill date, bill type, total rate, discount, rate after discount, GST, bill amount, mode, user, branch | Discount summary; added: approved by and reason (PRC) |
| Payment-head-wise | Doctor, bill type, payment head | Summary per head: cash, card, UPI, unpaid, cancelled, amount; then bill rows with the head | Changing a head needs a permission and is audited |
| All payments | Credit or debit; patient, supplier or other; mode | ID, name, date, bill no, description, mode, debit, credit | Totals by mode |
| Outstanding | Patient, supplier or other | Patient: ID, name, outstanding, last visit. Supplier: name, GSTIN, address, outstanding | Added: ageing 0–30, 31–60, 61–90, over 90 days |
| Accounts transactions | Type: petty cash, expense, refund | Transaction ID, date, description, status, mode, debit, credit | Running balance |

#### 10.2.2 GST

| Report | Filters | Columns | Totals and rules |
|---|---|---|---|
| GST report | Bill type: all, consultation, procedure, pharmacy, purchase bills, purchase consumables | Sales: bill type, bill no, date, tax %, taxable amount, CGST, SGST, cess, bill total, mode. Purchases: supplier, GSTIN, item, HSN, quantity, unit price, tax %, IGST, CGST, SGST, total | Totals per tax rate |
| GST consolidated | Bill type | As the GST report | Final CGST, SGST, cess, cash, card and amount |
| GST outward supplies | Date range | Per day: invoice numbers from and to, consultation, procedure receipts, medical receipts, pharmacy sales per GST rate, CGST, SGST, cash, card, UPI, round-off | One column per active GST rate (REQ-RPT-007); the shape of the GSTR-1 summary |
| HSN-wise | Bill type: procedure, pharmacy | HSN, item or treatment, unit, total quantity or number of times, tax rate, taxable value, IGST, CGST, SGST, cess, total GST | HSN summary for GSTR-1 |

#### 10.2.3 Pharmacy and stock

| Report | Filters | Columns | Totals and rules |
|---|---|---|---|
| Pharmacy profit | With or without GST | Bill no, date, item, quantity, batch, unit selling price, unit purchase rate, unit profit, total profit; the same with GST | Profit = (selling − purchase) × quantity |
| Stock | Item search, hide items without stock | Item code, name, available quantity, PTR per unit, tax %, total value, MRP per unit, sale unit, shelf; then batch, quantity, expiry, branch | Stock value total |
| Expiry list | Expired in the last N days, expiring in the next N days, or by date | Purchase code, item code, item name, batch, remaining quantity, rate, MRP, expiry | Expired batches stay listed until disposed of (D-37) |
| Reorder level |  | Item code, item name, reorder quantity, available quantity; batches | Items at or below the reorder level |
| Dead stock | Days without a sale (Settings) | Item, batch, quantity, value, last sale date | Value total |
| Stock and sales | Item | Item code, product, opening, purchase, sales returns and cancellations, received from a department, sales, purchase returns, issued to a department, closing, purchase value, MRP, stock value | Closing = opening + purchases + returns + received − sales − purchase returns − issued |
| Stock on a date | Date | Item code, product, quantity, unit, stock date, branch, stock value | From the daily stock snapshot |
| Stock edits |  | Item code, item name, batch, old quantity, new quantity, edited on, edited by | Added: reason |
| Sales details, sales by bill, item-wise sales | Bill, item | Bill no, item code, item name, quantity, rate, amount, GST %, GST, total. Item-wise: date, bill no, item code, barcode, item name, quantity | Totals |
| Sales returns |  | Bill no, item code, item name, batch, sold quantity, returned quantity, reason, returned on, returned by | Totals |
| Purchase details (also supplier-wise and for expiring stock) | Supplier, item | Item code, item name, batch, HSN, MRP, rate, quantity, discount %, GST %, GST amount, amount, expiry | Totals |
| Supplier ledger | Supplier | Date, purchase ID, total amount, debit, credit | Added: running balance |

#### 10.2.4 Patients, clinic activity and dashboard

| Report | Filters | Columns | Totals and rules |
|---|---|---|---|
| Patients by date | Doctor, referred by | OP no, patient ID, name, doctor, mobile, number of visits, date and time, referred by | Count |
| Birthdays | Yesterday, today, tomorrow, or a range | Patient ID, name, birth date, age, mobile |  |
| Follow-ups | Status, doctor | Patient ID, name, mobile, treatment date, doctor, next follow-up, comments, visit status | Overdue as in D-31 |
| Data export by date | Date range | Separate sheets: enquiries, follow-ups, appointments, consultations, case sheets, procedures, pharmacy, each with the columns of its list | Export permission |
| Dashboard | Today, this month, this year, a range | Enquiries by source and status; appointments not arrived, visited, cancelled, rescheduled; consultations, procedures, surgeries, sales (stock and non-stock), billing; top 5 procedures; monthly and yearly charts | The manager's dashboard of REQ-DSH-006 comes first |
| User activity | Activity type, user | Date, description, reason, type, user. Types include bill edited, bill cancelled, stock edited, item deleted, purchase return, user type changed, branch access changed | From the audit log |

#### 10.2.5 Reports added by this specification

| Report | Filters | Columns | Totals and rules |
|---|---|---|---|
| ➕ Treatment journeys | Category, status, doctor | Journey, patient, treatment, start date, sessions planned, done and left, last session, status | Counts by status |
| ➕ Package liability | Package, status | Patient, package, sessions sold, done and left, value not yet used, valid until | Total value not yet used |
| ➕ Missed and overdue | Kind: appointment or follow-up | Patient, due date, doctor, journey, days overdue, last contact | As in D-31 |
| ➕ Revenue by treatment category | Category, doctor | Category, number of procedures, gross, discount, net, GST | Category totals |
| ➕ Migration reconciliation (Admin) | Migration run | Source table, rows read, migrated, archived, rejected; amounts per month | REQ-MIG-103, REQ-MIG-104 |

---

## 11. Configuration Requirements

Every rate, limit, interval, switch and text the system uses is a setting. The starting value is the current application's value where it has one, loaded by the migration (9.13); otherwise it is the default below. Settings that are new in this specification are shaded.

| Area | Setting | Starting value | Source |
|---|---|---|---|
| Organisation and print | Clinic name, logo, header lines 1 and 2, address, phone, email | Current values | tbl_Hospital |
| Organisation and print | Clinic type | Clinic | tbl_Hospital |
| Organisation and print | Declaration and terms text on bills | Current text | Current print layouts |
| ➕ Organisation and print | GSTIN, drug licence numbers | Entered on the master review | New |
| Organisation and print | Paper size per print | A4 or A5 for every print (each print of §10.1 on its own, the package estimate and the package receipt included), default A4 | Current print layouts; Product Owner decision on issue #19 (comment 7761814044) |
| ➕ Organisation and print | Time zone | Asia/Kolkata | New |
| Numbering | Patient number format | Branch code + running number, never reset | Tbl_Codes |
| Numbering | Bill series per bill category, receipt, purchase and item code series | Continue after the current last numbers | Tbl_Codes |
| Numbering | Financial-year prefix on bill numbers | 2026-27, moving on each 1 April | tbl_Hospital |
| Numbering | Separate pharmacy bill series | No | tbl_Hospital |
| ➕ Security | Password rules; lock-out after failed sign-ins | 8 characters with letters and numbers; 5 attempts, 15 minutes | New (4.1) |
| ➕ Security | Change password at first sign-in after migration | On | D-34 |
| ➕ Security | Session timeout | 30 minutes idle | New (4.1) |
| Security | Bill cancellation window; refund time limit | Same day; no limit | Current practice |
| Registration | Registration fee and validity; free revisit days | Per doctor, current values | Tbl_Doctor |
| ➕ Registration | Duplicate check on mobile number | Warn, never block | New (4.2) |
| Registration | Reception intake checklist | Version 1 from the current questionnaire | Tbl_Questionnaire (D-27). Built in F-07 as the checklist template of use `reception_intake` (Settings › Checklists), not as a setting: the registry entry `registration.intake_checklist_version` is removed (Product Owner, 2026-12-19) |
| Appointments | Slot length; doctor timings by day | 15 minutes; current timings | Tbl_AppointmentSettings. Built in F-08: `appointments.slot_minutes` (5 to 120) |
| ➕ Appointments | Overbooking with permission | Off | New (4.4). Built in F-08: `appointments.overbooking`, and `appointments.overbook_max_per_slot` (extra patients allowed in a taken slot, default 1, range 1 to 5; Product Owner decision) |
| ➕ Appointments | Missed cut-off | End of the clinic day | D-31. Built in F-08: `appointments.missed_cutoff` (a choice: end of the clinic day, minutes after the slot, next morning), `appointments.missed_after_minutes` (default 30, from the slot's end) and `appointments.missed_morning_time` (default 09:00, the next day) |
| ➕ Consultation | Speech-to-text service; keep voice recordings | None until the pilot; off | 4.6 |
| ➕ Treatment journeys | Journeys switch (with a branch override); treatment required; start date days ahead | On; on; 30 days | New (4.7). Built in F-10: `journeys.enabled` (organisation value with a per-branch override, the first branch-scoped setting; off means the branch's journeys stay readable and cannot be changed, and appointments there need no journey), `journeys.require_treatment` (organisation, default on) and `journeys.max_future_start_days` (organisation, default 30, range 0 to 365) |
| ➕ Procedures and packages | Payment before the procedure queue | On | OQ (A.2) |
| ➕ Procedures and packages | Package payment | Either up front or per session | OQ (A.2) |
| ➕ Procedures and packages | Unused package sessions at expiry | Chosen by the clinic before go-live | 4.8 |
| Procedures and packages | Discount limit per role; roles that approve above it | Manager 100%; Admin approves | Current practice; D-28 |
| Procedures and packages | Corporate discounts | Current list and percentages | tbl_CorporateDiscount |
| ➕ Procedures and packages | Consent methods; photo consent | Both methods; once per treatment | D-29 |
| ➕ Procedures and packages | Deduct consumables from stock | Off | 4.9 |
| ➕ Follow-ups | Lead time; overdue grace days | 3 days; 7 days | D-31 |
| Pharmacy and stock | GST on pharmacy sales | On | tbl_Hospital |
| Pharmacy and stock | Sales margin per item | Current values | Tbl_Item |
| ➕ Pharmacy and stock | Dead stock days; expiry alert days | 90; 90 | New (4.11) |
| Billing and payments | Bill rounding | Nearest rupee, exact half to the even rupee | Current practice |
| Billing and payments | Payment modes | Cash, Card, UPI, Cheque | Tbl_PaymentDetails |
| Billing and payments | Payment head required on a bill | No | tbl_Hospital |
| Billing and payments | Cess on new bills | Off (migrated bills keep theirs) | Tbl_Tax |
| ➕ Billing and payments | Opening cash for the day | Entered at day start | 4.13 |
| Messages | Clinic name, front desk number, sender email, copy number | Current values | tbl_CommunicationSettings |
| Messages | WhatsApp provider, address and API key (encrypted) | Loaded, switched off | Tbl_ApiSettings |
| ➕ Messages | Message kinds on or off | All off until the WhatsApp stage | 4.14 |
| ➕ Outside locations | Billing at outside locations | Off: consultations recorded only | OQ (A.2) |
| ➕ Reports and data | Export formats; size for background reports | Excel and PDF; 50,000 rows | New (9.17) |
| ➕ Reports and data | Record retention | 7 years | Owner decision |
| ➕ Reports and data | File storage alert | At 80% of the storage plan | New; replaces the old 10 GB quota |
| ➕ Migration | Journey gap for linking migrated history | 90 days | D-35 |

**Settings ownership:** Organisation admin for all groups; the Manager may be given Billing and Reports. Each change is audited and applies from the time it is saved (REQ-SET-003).

**Settings set by the server installation:** the password length (`security.password_min_length`), the sign-in attempts per minute from one address (`security.sign_in_attempts_per_minute`) and the number of backup sets kept (`backup.keep_sets`) are read outside any organisation. They are set by the server installation, shown read-only on Admin › Settings with the note "Set by the server installation", and cannot be changed per organisation; until server configuration is built (F-23) they keep their registry defaults (8 characters; 10 attempts; 14 sets). Product Owner decision on issue #19 (comment 7760574233).

**Registration (F-06):** `registration.close_duplicates` (organisation, default on) switches the administrator's action to close a duplicate patient into the kept one (REQ-REG-009), which the current application does not have; with it off the action is hidden and refused, and a record closed earlier can still be reopened. `patients.page_size` (organisation, default 20, 5 to 100) sets how many patients and visits are listed at a time. `registration.mobile_duplicate_check` stays Later stage: F-06 always runs the same-mobile check (warn, never block) and does not read it. Feature #44 (F-06).

**Billing (F-11):** `billing.cancel_window`, `billing.refund_limit_days`, `billing.rounding`, `billing.opening_cash_entry`, `billing.cess_on_new_bills`, `billing.payment_head_required` and `org.clinic_type` are built and read only through the settings service; `procedures.discount_limit_percent` is read by F-11 per role (the highest of the user's roles; no value means 0; Manager and Admin 100 are stored values written once). Four organisation settings are added, area Billing and payments: `billing.consultation_fee_tax_rate` and `billing.registration_fee_tax_rate` (a row of the tax rates master; empty means no GST on that fee) and `billing.consultation_fee_sac` and `billing.registration_fee_sac` (text). The current application has billing, so F-11 adds no Settings switch. `procedures.discount_approver_roles` stays F-12's. Feature #95 (F-11).

**Excel import of masters:** the Excel import of every master (REQ-MST-007, D-26) is new to the clinic, so it has the switch `masters.excel_import` (organisation, default on), kept on the Reports and data tab of Admin › Settings because §11 has no Masters area. When it is off, Import is hidden and the import is refused. Feature #25 (F-04).

**Pharmacy (F-14):** `pharmacy.expiry_alert_days` (days before expiry that a batch is flagged near expiry) and `pharmacy.dead_stock_days` (days with no outward movement before stock counts as dead) are built: organisation scope, default 90, 1 to 3650, changeable on Admin › Settings and read only through the settings service. The current application has a pharmacy, so F-14 adds no Settings switch and no other setting. `pharmacy.gst_enabled` stays Later stage (F-15). Feature #86 (F-14).

---

## 12. Data and Integration Requirements

### 12.1 Data requirements

**Principles**

- The database schema is designed new (9.4). The current application's tables are a source of data, not a template: links become real keys, names repeated in child tables are not stored again, and figures the current application stores as counters are calculated.
- Master and settings data are not typed in or invented. They are loaded from the current application's database (9.13), with every field the current application holds plus the fields this specification adds. Starting values are seeded only where the current application has no such data, and each is listed for the clinic to confirm.
- No data is missed. Every table of the current application that holds data has a destination (Appendix A.4), and every column of it is migrated, derived and checked, or kept in the read-only legacy archive (9.14). Secrets are carried over protected: passwords as one-way hashes and API keys encrypted (REQ-MD-006).
- Each run proves completeness: rows read = rows migrated + rows archived + rows rejected with a reason, and amounts reconcile per table and month (9.15). Trial runs on a copy first; the clinic signs off a trial before the final run at cutover, after a backup.

The schema is new and designed from this specification. It is not a copy of the current application's tables, which link records by text codes, repeat names in child tables, store dates as text in places and have no foreign keys. Master tables keep every field the current application holds for that master, plus the fields this specification adds (9.13). Tables that receive migrated rows can trace each row back to its source (9.14).

| ID | Requirement |
|---|---|
| REQ-DM-001 | Every link is a foreign key. A name is not repeated in a child table; where a printout must show the name as it was (for example the item name on an old bill), the line keeps a snapshot of it |
| REQ-DM-002 | Every table has id, created_at, created_by, updated_at, updated_by and is_active; editable tables have version (TR-BE-11); branch-owned tables have branch_id. Dates and times are stored in UTC (TR-BE-09) |
| REQ-DM-003 | Money is decimal (12,2); rates and percentages decimal (7,3); quantities decimal (12,3). No floating point (TR-BE-08) |
| REQ-DM-004 | A master table holds every field of its source in the current application (9.13), plus the added fields. A source field is left out only where 9.13 or 9.14 states why |
| REQ-DM-005 | Every table that receives migrated rows has legacy_source, legacy_table and legacy_id, unique together and indexed, so each record traces back to its source row and a repeated run updates it instead of adding it twice |
| REQ-DM-006 | Text lengths are at least those of the current application: names 150, codes 30, bill and patient numbers 30, addresses and notes unlimited text |
| REQ-DM-007 | Data the current application holds for modules that are out of scope in this phase (in-patient, enquiries, IVF) is kept in a read-only legacy archive table (legacy_record), never dropped |
| REQ-DM-008 | A data dictionary (every table and field, type, meaning and source field) is generated from the models, kept in the repository and reviewed with every schema change |
| REQ-DM-009 | Journeys and links that the migration creates are marked origin = migrated, with the rule that made each link (same day, within the journey gap, or general care), so staff can see and correct them (REQ-MIG-113) |
| REQ-DM-010 | Secrets are stored protected: passwords only as one-way hashes (bcrypt or Argon2); API keys and gateway credentials encrypted (AES-256-GCM) with a key held outside the database, shown masked and never logged |

Main tables per module. Tables marked + hold data or settings that come from the current application and were not in the first version of this list.

| Module | Main tables |
|---|---|
| 4.1 Organisation and access | organisation, branch, department, user, user_branch, role, user_role, permission, role_permission, setting, + number_series, + print_setting, + integration_setting |
| 4.2 Registration | patient, patient_document, + document_type, enquiry_source, + referral_agent, + corporate_discount, + patient_ledger, + country, + state, + place |
| 4.3 Initial assessment | checklist_template (with its use), checklist_template_version, checklist_question, checklist_option, assessment, assessment_version (a full snapshot per version), assessment_selection (secondary concerns, treatment interests, areas), assessment_answer, assessment_answer_option, concern, area_of_concern |
| 4.4 Appointments | appointment, + appointment_status_event, appointment_type, + doctor, doctor_schedule, holiday, + doctor_leave |
| 4.5 Consultation | visit, consultation (case sheet), consultation_vital, + clinical_field, consultation_diagnosis, + diagnosis_keyword, consultation_journey (several per consultation, D-33), investigation_order, consultation_version (a snapshot per submit, F-09), consultation_procedure (F-09), + investigation_master, + investigation_category |
| 4.6 Voice notes | voice_note, voice_note_text (versions, reviewed flag) |
| 4.7 Treatment journeys | treatment_category, treatment, treatment_journey (with origin; the "link rule" is the two appointment-type flags `needs_journey` and `counts_as_session`), journey_note, journey_session (attended, completed or undone, with or without an appointment), journey_event (the timeline events) |
| 4.8 Procedure confirmation | procedure, procedure_status_event, package, package_session, discount_request |
| 4.9 Procedure execution | procedure_requirement (per procedure master), procedure_detail_value, procedure_consent, procedure_consent_page, procedure_photo |
| 4.10 Follow-ups | follow_up, follow_up_call |
| 4.11 Pharmacy | medicine, + generic_name, + item_category, + item_brand, + unit, + shelf, medicine_batch (F-14), stock_movement (F-14), + stock_snapshot (F-14), + stock_adjustment (F-14), + stock_adjustment_reason (F-14), supplier, supplier_invoice (F-14), supplier_invoice_line (F-14), + purchase_return (F-14), + supplier_payment (F-14), + supplier_payment_allocation (F-14), + supplier_ledger (F-14), prescription, prescription_line (with journey), dispense, + walk_in_buyer, walk_in_sale, sale_return |
| 4.12 Outside reports | external_report, external_report_file |
| 4.13 Billing | bill (F-11), bill_line (with journey; F-11), + bill_version (F-11), payment (F-11), + payment_mode_line (F-11), + payment_allocation (F-11), payment_mode, refund (F-11), day_close (F-11), + expense_head (F-11), + expense (F-11), + document_print (F-11) |
| 4.14 WhatsApp | message_template, outbound_message, inbound_message |
| 4.15 Multi-location | outside_location, outside_patient, outside_consultation |
| 4.16 Masters | service, procedure_master, rate, tax_rate, + gst_rate, lookup |
| 4.18 Notifications, audit, migration | notification, audit_log, file_object, migration_run, migration_map, + migration_value_map, + legacy_record |

> Key relationships: a patient has many journeys; a consultation can cover several journeys; every procedure, prescription line, bill line, report, photo and follow-up points to one journey (D-33). An outside patient belongs to one outside location and is never linked to a clinic patient (D-32). Every migrated row points to its source row through legacy_table and legacy_id.

Requirement IDs: `TR-DM-NN` above = `REQ-DM-0NN`.

### 12.2 Integration requirements

| ID | System | What the platform needs | Decision |
|---|---|---|---|
| INT-001 | the current application (the current application) | Read-only access to a copy of its database for the migration | All history (D-23); trial runs, then a final run at cutover |
| INT-002 | Speech-to-text service | Malayalam, English and Manglish; one adapter; provider chosen in Settings | Pilot of two providers on clinic recordings; data region decided after the pilot (D-10) |
| INT-003 | WhatsApp Business | Business number, approved templates, inbound webhook | Provider chosen at the WhatsApp feature, behind one adapter (D-21) |
| INT-004 | Hosting | Server, managed PostgreSQL, private file storage, daily backup | Cloud, Indian region (D-24) |
| INT-005 | Accounting | Excel export of bills, payments, purchases and expenses | No automatic posting in Release 1 |

---

## 13. Non-Functional, Cross-Feature and Dependencies

### 13.1 Non-functional requirements

| ID | Area | Requirement | Source ID | Status |
|---|---|---|---|---|
| REQ-NFR-001 | Devices | Responsive web application for desktop, tablet (procedure rooms) and mobile; loading, empty and error states on every list | `NFR-01` | PRELIMINARY |
| REQ-NFR-002 | Security | HTTPS; sign-in with roles and permissions checked on the server for every action; patient records visible only within assigned branches | `NFR-02` | PRELIMINARY |
| REQ-NFR-003 | Privacy | Clinical photographs and reports are stored privately and served only to signed-in users with permission; no patient data in logs | `NFR-03` | PRELIMINARY |
| REQ-NFR-004 | Retention | Clinical and financial records kept for 7 years; records are deactivated, not deleted | `NFR-04` | PRELIMINARY |
| REQ-NFR-005 | Performance | Search and queue screens respond within 2 seconds with 5 years of data | `NFR-05` | PRELIMINARY |
| REQ-NFR-006 | Concurrent work | Two users editing the same record cannot overwrite each other; a repeated click does not create a duplicate bill or patient | `NFR-06` | PRELIMINARY |
| REQ-NFR-007 | Usability | Search first on every entry screen; keyboard shortcuts kept from the current application; labelled, keyboard-accessible controls | `NFR-07` | PRELIMINARY |
| REQ-NFR-008 | Environments | Development, test and production; database migrations run as a separate step, after a backup | `NFR-08` | PRELIMINARY |
| REQ-NFR-009 | Backup | Daily database and file backup with a tested restore before go-live | `NFR-09` | PRELIMINARY |
| REQ-NFR-010 | Language | Screens in English; voice input as in REQ-VOI-002 | `NFR-10` | PRELIMINARY |
| REQ-NFR-011 | Hosting | Cloud server in an Indian region with managed PostgreSQL; daily backups kept off the server; file storage for photos and reports (D-24) | `NFR-11` | PRELIMINARY |

### 13.2 Cross-feature requirements

Server-side permission on every action and organisation/branch scope on every record (REQ-ACC-003…005); audit of every change (REQ-AUD-001); deactivate, never delete (REQ-NFR-004); concurrency and repeated clicks (REQ-NFR-006); settings instead of fixed values (REQ-SET-001…004).

### 13.3 Dependencies

The integrations of §12.2. Technical requirements (architecture, stack, API, security, testing, deployment) are in REN-SRS-NB v1.2 §9, to become the Release-1 Tech Spec.

### 13.4 Requirement traceability and release (area → capability → features → release)

| Area | Capability | Requirements | Features | Release |
|---|---|---|---|---|
| ACC | CAP-01 Organisation and access | REQ-ACC-001 … REQ-ACC-010 | F-02 | R1 |
| REG | CAP-02 Patient registration | REQ-REG-001 … REQ-REG-009 | F-06 | R1 |
| ASM | CAP-03 Initial patient assessment | REQ-ASM-001 … REQ-ASM-010 | F-07 | R1 |
| APT | CAP-04 Appointments | REQ-APT-001 … REQ-APT-011 | F-08 | R1 |
| CON | CAP-05 Doctor consultation | REQ-CON-001 … REQ-CON-010 | F-09 | R1 |
| VOI | CAP-06 Voice-based clinical documentation | REQ-VOI-001 … REQ-VOI-006 | F-09, F-25 | R1; speech-to-text after the pilot |
| TRT | CAP-07 Treatment journeys | REQ-TRT-001 … REQ-TRT-006 | F-10 | R1 |
| PRC | CAP-08 Procedure confirmation and payment | REQ-PRC-001 … REQ-PRC-011 | F-12 | R1 |
| PEX | CAP-09 Procedure execution | REQ-PEX-001 … REQ-PEX-011 | F-13 | R1 |
| FUP | CAP-10 Follow-up and treatment scheduling | REQ-FUP-001 … REQ-FUP-009 | F-16 | R1 |
| PHA | CAP-11 Prescription and pharmacy | REQ-PHA-001 … REQ-PHA-010 | F-14, F-15 | R1 |
| LAB | CAP-12 External diagnostic reports | REQ-LAB-001 … REQ-LAB-005 | F-17 | R1 |
| BIL | CAP-13 Billing and payments | REQ-BIL-001 … REQ-BIL-008 | F-11 | R1 |
| WA | CAP-14 WhatsApp | REQ-WA-001 … REQ-WA-006 | F-24 | R1 (last feature) |
| LOC | CAP-15 Multi-location consultation | REQ-LOC-001 … REQ-LOC-008 | F-19 | R1 |
| MST | CAP-16 Master data | REQ-MST-001 … REQ-MST-007 | F-04 | R1 |
| DSH | CAP-17 Dashboards and reports | REQ-DSH-001 … REQ-DSH-006 | F-20 | R1 |
| NTF | CAP-18 Notifications, audit and migration | REQ-NTF-001 … REQ-MIG-002 | F-21 | R1 |
| PRF | CAP-19 Centralised patient profile | REQ-PRF-001 … 012 | F-18 | R1 |
| PRT | CAP-20 Print formats | REQ-PRT-001 … 008 | F-03, F-11, F-15 | R1 |
| RPT | CAP-21 Report catalogue | REQ-RPT-001 … 007 | F-20 | R1 |
| SET | CAP-22 Settings catalogue | REQ-SET-001 … 004 | F-03 | R1 |
| DM, MD, MIG | CAP-23 Data model and migration | REQ-DM-001 … 010, REQ-MD-001 … 007, REQ-MIG-101 … 114 | F-05, F-22, F-01 | R1 |
| NFR | Cross-cutting | REQ-NFR-001 … 011 | F-01, F-23 | R1 |
| — | Later (not Release 1) | Enquiry and lead follow-up; in-patient care; in-house laboratory; patient app; insurance; accounting posting; more speech languages | — | Added as PROPOSED when asked for |

---

## 14. Assumptions

| ID | Assumption | Source | Status |
|---|---|---|---|
| AS-001 | One organisation (Renew Aesthetics) with one branch (Trivandrum) at go-live; the design allows more | REF-SRS A-01 | ASSUMPTION |
| AS-002 | the current application's workflows and bill formats are the baseline; no used screen is removed | REF-SRS A-02 | ASSUMPTION |
| AS-003 | Front desk staff also work the pharmacy, so one user can hold both roles | REF-SRS A-03 | ASSUMPTION |
| AS-004 | Investigations are always done at outside labs | REF-SRS A-04 | ASSUMPTION |
| AS-005 | Procedure rooms have a tablet with a camera | REF-SRS A-05 | ASSUMPTION |
| AS-006 | Screen names show where a function sits; layouts are designed during the build. Behaviour not listed here is not in scope | REF-SRS A-06 | ASSUMPTION |
| AS-007 | Values left to configuration are set by the clinic in Settings before go-live; the stated defaults apply until then | REF-SRS A-07 | ASSUMPTION |
| AS-008 | The outside locations have internet access for online entry (D-22) | REF-SRS A-08 | ASSUMPTION |

---

## 15. Open Questions and Decision Register

The single register for questions and decisions. IDs are never reused; resolved items stay here with their resolution.

### 15.1 Open

| ID | Question | Recommended answer | Owner (role) | Needed by | Affects |
|---|---|---|---|---|---|
| DM-Q-04 | The treatment category of each treatment | The proposed list in Appendix A.1 (9.13.6), assigned by the migration and confirmed on the master review | Product Owner | Master review (F-05) | REQ-TRT, REQ-RPT, F-04, F-05 |
| Q-04 | Text of the consent forms (procedure and photo consent) to load into Settings | — | Clinic | Before UAT | REQ-PEX |
| Q-06 | Speech-to-text provider and where audio may be processed (after the pilot) | — | Owner | After pilot | REQ-VOI-005, F-25 |
| Q-07 | WhatsApp Business number, provider and approved message templates | — | Owner | WhatsApp stage | CAP-14, F-24 |
| Q-08 | Cloud provider and region, and who holds the hosting account | — | Owner | Before go-live | F-23 |
| Q-09 | Go-live date and the cutover day for the final migration | — | Owner | After UAT | F-23 |

### 15.2 Resolved and decided

**Decisions of 2026-12-07 (OQ)**

| ID | Question | Decision |
|---|---|---|
| OQ-01 | Malaysia visits: are bills raised there, or are consultations only recorded? | Record only, no billing (REQ-LOC-005) |
| OQ-02 | Must every procedure be paid before it enters the queue? | Configurable in Settings, with a per-procedure override (REQ-PRC-007). Default: on |
| OQ-03 | Packages: paid up front or per session? | Configurable in Settings (REQ-PRC-008). Default: either, desk chooses |
| OQ-04 | When is an appointment Missed, and when is a follow-up Overdue? | Settings the clinic fills in. Defaults: missed at the end of the clinic day; overdue 0 days after due |
| OQ-05 | Which speech-to-text service? | Pilot two providers, then choose in Settings (REQ-VOI-005) |
| OQ-06 | How is photo consent recorded? | Configurable in Settings (REQ-PEX-008). Default: once per treatment |
| OQ-07 | What goes in the initial assessment checklist? | Built in the checklist template builder; the current application's 25-question questionnaire offered as the starting set (REQ-ASM-003, REQ-ASM-007) |

**Decisions of 2026-12-08 and 2026-12-10 (D)**

| ID | Topic | Decision | Where |
|---|---|---|---|
| D-01 | Product model for Renew | Renew buys a licence. Subscription rules (lapse to read-only after a grace period set per subscription) are kept for other clinics only | REQ-ACC-007, REQ-ACC-009 |
| D-02 | Roles at go-live | The five FSD roles plus a Manager / Owner role (dashboards, reports, approvals) | Section 3 |
| D-03 | Mandatory registration fields | Name, mobile, gender, and age or date of birth. Everything else is optional | REQ-REG-008 |
| D-04 | Patient ID | Migrated patients keep their the current application number; new patients continue the same series per branch; the format is set in Settings | REQ-REG-002 |
| D-05 | When the assessment is filled | On the first visit and whenever a new concern or treatment starts; otherwise the last answers are carried forward | REQ-ASM-008 |
| D-06 | Consultation without an assessment | Allowed with a warning; the doctor may fill it in | REQ-ASM-009 |
| D-07 | Slot length | 15 minutes by default, configurable in Settings and per doctor | REQ-APT-009 |
| D-08 | Overbooking | Not allowed by default; a setting lets users with the overbook permission add a patient to a taken slot | REQ-APT-010 |
| D-09 | Diagnosis | Keyword master with inline add, plus free text, as in the current application | REQ-CON-003 |
| D-10 | Where patient audio may be processed | Decided after the speech-to-text pilot; the pilot report records each provider's data region and terms | REQ-VOI-006 |
| D-11 | Who closes a treatment | Doctors and administrators (Completed or Discontinued, and reopen); changed from "doctors only" by the Product Owner, 2026-12-19 | REQ-TRT-006 |
| D-12 | Unused package sessions at expiry | Default: sessions lapse and an admin can extend the expiry with a reason. Settings can switch to pro-rata refund or patient credit | REQ-PRC-009 |
| D-13 | Reception changing a recommendation | Not allowed; reception sends it back to the doctor with a note | REQ-PRC-010 |
| D-14 | Details needed to complete a procedure | Set per procedure in the procedure master (for example parameters, areas, before and after photos) | REQ-PEX-009 |
| D-15 | Follow-up lead time | Due follow-ups appear 3 days before the due date; configurable in Settings | REQ-FUP-008 |
| D-16 | Short stock | Partial dispensing allowed; the balance stays pending until stock arrives | REQ-PHA-010 |
| D-17 | Expired stock | Never sold; no override | Rule 5.4 |
| D-18 | Who uploads outside reports | Reception and doctors | REQ-LAB-005 |
| D-19 | GST on services | Per item from the master (rate and HSN/SAC on each service, procedure and medicine) | Rule 5.3 |
| D-20 | Unpaid and part-paid bills | Allowed as in the current application, with an outstanding list and later settlement | REQ-BIL-003 |
| D-21 | WhatsApp provider | Chosen at the WhatsApp stage; the system talks to it through one adapter | REQ-WA-006 |
| D-22 | Outside-location data entry | The doctor enters consultations during the visit on a laptop or tablet (online) | REQ-LOC-006 |
| D-23 | Migration history | All the current application history: patients, visits, case sheets, bills, payments, current stock and masters | REQ-MIG-001 |
| D-24 | Hosting | Cloud server in an Indian region, managed PostgreSQL, backups kept off the server | REQ-NFR-011 |
| D-25 | Manager dashboard | Revenue and treatments first: today's and the month's collections, revenue by treatment, procedure and doctor, active treatments, overdue follow-ups | REQ-DSH-006 |
| D-26 | Excel import of masters | Every master, with a downloadable template, an error preview and then save | REQ-MST-007 |
| D-27 | Assessment checklist questions | the current application's 25-question questionnaire is the starting set. An admin can add, edit, reorder and remove (deactivate) each question in Settings | REQ-ASM-010 |
| D-28 | Discount limits and approval | The discount limit for each role is set in Settings. Admin holds the right to approve a discount above the limit; the admin can give that right to another role | REQ-PRC-011 |
| D-29 | Procedure consent | Consent is taken before the procedure, either signed on screen (tablet) or signed on paper and uploaded as photos. Which ways are allowed and the consent form for each procedure are set in Settings | REQ-PEX-010 |
| D-30 | Treatments, procedures, rates and GST | Taken from the current application during migration (categories, procedures, rates, GST and HSN/SAC); the clinic checks the loaded list | REQ-MIG-002 |
| D-31 | Missed and overdue | An appointment not arrived becomes Missed at the end of the clinic day. A follow-up not booked becomes Overdue 7 days after its due date. Both are set in Settings | REQ-APT-011, REQ-FUP-009 |
| D-32 | Patients at outside locations | Outside locations (for example hospitals in Malaysia or Thailand) keep their own patient records, separate from the clinic's patients. Only consultation details are saved there: no assessment, treatment journeys, procedures, appointments, pharmacy or bills | REQ-LOC-003, REQ-LOC-007, REQ-LOC-008 |
| D-33 | Several treatments in one visit | One consultation can cover more than one treatment journey, with each item tagged to its own journey; several procedures can be done in one sitting; one bill for the visit holds everything, each line keeping its treatment | REQ-CON-004, REQ-CON-010, REQ-TRT-003, REQ-PEX-011, REQ-BIL-008 |
| D-34 | Passwords and keys | Users' passwords are migrated as one-way hashes, so each user signs in with the current password and is asked to change it at first sign-in (setting, default on). API keys are migrated encrypted and shown masked | REQ-MD-006 |
| D-35 | Treatment journeys for history | Migrated history is linked into journeys by rule: same patient and treatment, a new journey when the gap between sessions exceeds 90 days (setting) | REQ-MIG-113 |
| D-36 | Patient outstanding | The outstanding amount stored in the current application is carried as each patient's opening balance at cutover; the difference with the recalculated figure is not pursued | 9.14.1 |
| D-37 | Expired stock | Migrated as it is: no write-off at cutover; expired batches are blocked from sale and stay on the expiry report | 9.14.10 |
| D-38 | Departments and users | All departments stay active. All users are migrated, each with the role of their current user type | 9.13.3, 9.13.4 |
| D-39 | Prints, reports and settings | Specified in full from the current application, with additions shaded | 9.16 to 9.18 |
| D-40 | One requirements document | This document is the single baseline for all releases; phases are built from phase briefs that cite requirement IDs | 8.7 |
| D-41 | Release-1 delivery phases | Release 1 is delivered in two phases. Phase 1 builds F-01 to F-21, aiming at about two weeks from 16 Dec 2026. Phase 2 holds F-22 History migration and reconciliation, F-23 User acceptance testing and go-live, F-24 WhatsApp and F-25 Speech-to-text. Their requirements stay Release-1 scope with unchanged status; go-live moves to phase 2 | §17.1 (Product Owner, 2026-12-16) |

**Data questions closed on 2026-12-10:** DM-Q-01 by D-35, DM-Q-02 by D-36, DM-Q-03 by D-37, DM-Q-05 by D-38.

---

## 16. Requirement Change History

| Version | Date | Author | Change | Approval evidence |
|---|---|---|---|---|
| 0.1.0 | 2026-12-10 | Claude Code (drafted for the project team) | First version in the Master PRD layout, from REN-SRS-NB v1.2: capabilities CAP-01…23, requirements with source IDs, business and validation rules, prints, reports, settings, data and migration, register of decisions D-01…D-40, Release-1 features F-01…F-25 with tasks | None — DRAFT |
| 0.1.1 | 2026-12-10 | Claude Code | REQ-ACC-010 PROPOSED → PRELIMINARY (approved with the F-01 plan). A.3: tbl_Login staged without passwords. F-01 stage 1 task statuses | Product Owner approval of the F-01 plan, 2026-12-10 |
| 0.1.2 | 2026-12-15 | Claude Code | F-01 task statuses at Feature #2 Verify: T01, T06, T07 built; T08 (CI, Docker compose) and T09 (backup, restore, restore check) delivered. No requirement status changed | Feature #2 planning decision on issue #2 (comment 7725982015) |
| 0.1.3 | 2026-12-16 | Claude Code | F-02 task statuses at Feature #11 Verify: T01–T06 built. Product Owner decisions during F-02: browser tests and sign-off screenshots run at desktop width during development, tablet is tested in one later pass, and mobile web testing is paused because a separate mobile app is planned (screens stay responsive, REQ-NFR-001 unchanged); the State field of the branch screen waits for the states list of F-04. No requirement status changed | Product Owner decisions on issue #11 (comment 7744215012, and the State-field waiver at Verify) |
| 0.1.4 | 2026-12-16 | Claude Code | Release 1 split into two delivery phases (D-41): phase 1 builds F-01 to F-21; phase 2 holds F-22 History migration and reconciliation, F-23 User acceptance testing and go-live, F-24 WhatsApp and F-25 Speech-to-text, so go-live moves to phase 2. Status note, §15 register (D-41), §17.1 and the F-22 to F-25 headers updated. No requirement or task changed scope or status | Product Owner decision in the Claude Code session of 2026-12-16, recorded on the pull request |
| 0.1.5 | 2026-12-16 | Claude Code | F-03 task statuses at Feature #19 Verify: T01–T05 built (settings registry with every §11 setting, values per scope with change history, registry check, number series engine and administration, print header, paper size per print and footer texts, Admin › Settings). §11: paper size may be A4 or A5 for every print of §10.1, default A4 (was: pharmacy bill only); the three settings read outside an organisation (password length, sign-in attempts per minute, backup sets kept) are set by the server installation and shown read-only. REQ-PRT-003 text aligned with the A4/A5 decision. No requirement status changed | Product Owner decisions on issue #19: comment 7760574233 (installation-only settings), comment 7761814044 (A4 or A5 for every print), and the planning decision (comment 7759398003, accepting planning review 7759273838); Feature #19 Verify |
| 0.1.6 | 2026-12-17 | Claude Code | F-04 task statuses at Feature #25 Verify: T01–T08 built (masters framework and catalogue with one table per master, add, edit, deactivate and reactivate with no delete, locked values, Used in counts, bill series per branch; doctors with branches, weekly timings and user link; treatments with effective-dated rates and required details; tax, payment modes, bill categories, referral agents, corporate discounts, enquiry sources; clinical and pharmacy masters, suppliers and places; Admin › Masters screens). Excel import of every master (REQ-MST-007, D-26) built behind the new setting `masters.excel_import` (default on; §11 note). Masters moved to the features that use them: checklists and concerns to F-07; slots, holidays and leave to F-08; expense heads to F-11; notification templates to F-24; appointment types, genders and purchase types kept in F-04. No requirement status changed | Product Owner decisions on issue #25: definition decisions folded into the Feature PRD (2026-12-15), planning decisions (comment 7765994005, accepting planning review 7765500382; comment 7768103681, accepting planning review 7768008564) and the forecast decision (comment 7793096249); Feature #25 Verify |
| 0.1.7 | 2026-12-17 | Claude Code | F-06 task statuses at Feature #44 Verify: T01–T06 built (patient, patient document, patient ledger and the visit table; search and the duplicate check; registration with required fields, the patient number from the branch series and the visit opened in the same step with its OP number and charges due; close and reopen a duplicate; Reception › Register and Patients screens with the browser-printed OP slip; tests and audit). REQ-REG-009 (close a duplicate) PROPOSED to PRELIMINARY, approved by the Product Owner at F-06 definition (Feature #44 PRD, product decisions) and built behind the new setting `registration.close_duplicates` (§11 note). The visit table moved from F-09-T01 to F-06 ("Visit now, bill later"): F-06 opens the visit with the OP number and a browser-printed OP slip; the F-09-T01 task text no longer creates it. Product Owner decisions recorded in the F-06 scope notes: fees counted per doctor; registration validity 0 or empty means the fee only at the first visit to that doctor; free revisit days 0 or empty means the consultation is always charged; the same-mobile duplicate check is always on and `registration.mobile_duplicate_check` is not read (Later stage); the charges window includes day N (decided at Verify, session of 2026-12-17); follow-up issue #51 (editing a migrated patient with an empty required field, for F-22). No other requirement changed | Product Owner decisions on issue #44: definition decisions folded into the Feature PRD (2026-12-17), the planning decisions, and the Verify decisions of 2026-12-17; Feature #44 Verify |
| 0.1.8 | 2026-12-18 | Claude Code | F-05 task statuses at Feature #36 Verify: T01–T08 built (read-only source reader with the SELECT-only guard and the allow-list permission check; table inventory and column registry with history columns; migration_run, migration_map, migration_value_map, legacy_record and the master review sign-off tables; loaders for every master of Appendix A.1, repeatable by legacy key; value maps; secrets hashed in the final run only; starting values; last numbers loaded into the number series; Admin › Migration › Master review with sign-off; tests on an invented copy of the old schema). New permissions `migration.view` and `migration.manage` and settings `masters.valid_gst_rates` and `security.require_change_after_migration`. Product Owner decisions recorded in the F-05 scope notes (read-only check by allow-list, fails closed; a repeat final run keeps passwords set in the new system and never re-activates a deactivated user; a reviewed role-template mapping applied once; "not a value" refused for bill series and role templates; role-template choices are every active role; a treatment keeps its consent, photo and session values on a category change; a category from a reviewed map counts as filled; the full backend suite once per feature). No requirement status changed. The migration of real data is not done: the first approved trial is still to come | Product Owner decisions on issue #36: definition decisions folded into the Feature PRD (2026-12-16), Technical Lead record on #38 (comment 7804832130), the A6 decision (comment 7812004286) and the Verify decisions of 2026-12-18; Feature #36 Verify |
| 0.1.9 | 2026-12-18 | Claude Code | F-08 task statuses at Feature #55 Verify: T01–T04 and T06 built; T05 built as the day view only (desktop sign-off, tablet pass later). Built: holidays, doctors' leave and slots from the slot length; the appointment with its status events (scheduled, arrived, cancelled, missed, rescheduled; Completed is set by F-09); overbooking with permission up to a cap; walk-in; arrival that opens the F-06 visit; the missed job `python -m app.cli mark-missed` and Missed shown on read; Reception › Appointments (day view, Arrived today, Missed, Needs attention, Schedule). New permissions `appointments.view`, `appointments.view_all`, `appointments.manage`, `appointments.overbook` and `appointments.schedule.manage`; new table `doctor_leave` (§12); settings built: `appointments.slot_minutes`, `appointments.overbooking`, `appointments.overbook_max_per_slot` (new), `appointments.missed_cutoff` (now a choice), `appointments.missed_after_minutes` and `appointments.missed_morning_time`. Product Owner decisions recorded in the F-08 scope notes (AC-APT-03 and the REQ-APT-007 rule move to F-10, the journey link being optional until then; REQ-APT-005 and AC-APT-02 delivered through arrival opening the visit plus the Arrived today list, the full Doctor › Queue being F-09; Completed set by F-09; holidays and leave may be saved over bookings and the clashes are listed; day view only, no week view; clinic branches only; a doctor sees only their own column without `appointments.view_all`; the missed list offers Close and Rebook, never Cancel; the overbooking cap; the missed job on Windows Task Scheduler and Ubuntu cron, the server cron being EXT-55-1 with F-23; the full backend suite once per feature, A6). No requirement status changed | Product Owner decisions on issue #55: definition decisions folded into the Feature PRD, the planning decisions, the "Job + show on read" and cron decisions, EXT-55-2 and the Verify decisions of 2026-12-18; Feature #55 Verify |
| 0.1.10 | 2026-12-19 | Claude Code | F-10 task statuses at Feature #62 Verify: T01–T05 built. Built: treatment journeys per patient (category, treatment, treating doctor, start date, planned sessions; statuses Active, On hold, Completed, Discontinued; several at once), start from the patient's details panel in Reception (creation from the consultation arrives with F-09, through the same service function, origin `consultation`), edit, hold, resume, complete and discontinue with outcome notes, reopen with a reason, and notes that are never edited; sessions (attended when the patient arrives for a linked appointment of a type that counts as a session, completed by a doctor or procedure staff, recorded without an appointment, undone with a reason); progress counts completed sessions only, with last and next visit and the timeline; the booking rule AC-APT-03 (delivered here, moved from F-08) and the Journey field in the F-08 booking and reschedule dialogs; Reception patient cards, journey view and Reception › Treatments. New tables `treatment_journey`, `journey_note`, `journey_session` and `journey_event`, and the flags `needs_journey` and `counts_as_session` on `appointment_type` (§12). New permissions `journeys.view`, `journeys.view_all`, `journeys.create`, `journeys.edit`, `journeys.close`, `journeys.cancel`, `journeys.reopen`, `journeys.notes.view`, `journeys.notes.create`, `journeys.sessions.view` and `journeys.sessions.complete`, with the role defaults in the F-10 scope notes (§3.2 row updated). New settings `journeys.enabled` (the first branch-scoped setting), `journeys.require_treatment` and `journeys.max_future_start_days` (§11). Changed by Product Owner decision (2026-12-19): D-11 and REQ-TRT-006 from doctors only to doctors and administrators; progress counts completed sessions, not attended ones (REQ-TRT-004). No requirement status changed | Product Owner decisions on issue #62: definition decisions folded into the Feature PRD, the decisions of 2026-12-19 and planning review S1; Feature #62 Verify |
| 0.1.11 | 2026-12-20 | Claude Code | F-07 task statuses at Feature #70 Verify: T01–T05 built. Built: a generic checklist builder (templates with a use and numbered versions, questions of four kinds, options; only the `reception_intake` use is enabled, the consultation use arrives with F-09) with no Publish step (a version no assessment uses is edited in place; saving a used version makes the next version and never writes the used one); the Concerns and Areas of concern masters (treatment interests come from the treatment categories); the initial assessment on the patient's visit of today, kept as versions with who and when and always shown against the template version it was filled against; the returning-patient choice No change (carry forward) or Update (pre-filled) and the hint to Update after a new Active journey; the doctor's view in the Assessment section of the Reception patient panel until F-09 ("Assessment not done" and Fill assessment); Settings › Checklists; the migration loader that makes version 1 from `Tbl_Questionnaire` with the choice options taken from the distinct past answers in `Tbl_QuestionnaireAnswers` (question key and value only), where a choice question without answers is listed and blocks the master-review sign-off; the past answers stay with F-22. New tables `checklist_template`, `checklist_template_version`, `checklist_question`, `checklist_option`, `assessment`, `assessment_version`, `assessment_selection`, `assessment_answer`, `assessment_answer_option`, `concern` and `area_of_concern` (§12). New permissions `assessments.view`, `assessments.fill`, `assessments.update` (module Initial assessment) and `checklists.manage` (module Checklist templates), with the defaults in the F-07 scope notes (§3.2 row updated). The registry entry `registration.intake_checklist_version` is removed: the reception intake is the template, not a setting (§11). No requirement status changed | Product Owner decisions on issue #70: definition decisions folded into the Feature PRD, the five decisions of 2026-12-19 at the tech spec and the planning review; Feature #70 Verify |
| 0.1.12 | 2026-12-20 | Claude Code | F-09 task statuses at Feature #78 Verify: T01–T07 built. Built: the doctor consultation (case sheet) on the patient's visit of today, started after arrival and written only by its own doctor, with the Doctor queue (waiting, in consultation, done; booked-not-arrived patients read-only as Later today), vitals, diagnosis from the keyword master with inline add and free text, procedure recommendations, prescription lines, investigations, one follow-up, a billing comment and an allergies field, each item tagged to a journey of the consultation; several journeys per consultation (any Active journey of the patient at the branch, decision 6) and starting a journey from the consultation; submit (journey, follow-up and required vitals), lock, reopen with a reason and numbered snapshot versions (who, when, why); acted-on items may have free text edited but are not removed and keep their identity (decision 11); typed notes fields with versions and a Reviewed mark until the voice pilot, with no audio; read access to every earlier consultation of a patient at the user's branches, none for reception or the pharmacist; the case sheet as a browser print page until F-11's PDF engine; Consultations section and a third timeline source in the journey view. Procedure recommendations and prescription lines are recorded in F-09; reception's list is F-12 and the pharmacy queue F-15, where AC-CON-01 completes. New tables `consultation`, `consultation_vital`, `consultation_diagnosis`, `consultation_journey`, `consultation_procedure`, `consultation_version`, `investigation_order`, `prescription`, `prescription_line`, `follow_up`, `voice_note` and `voice_note_text` (§12). New permissions `consultations.view`, `consultations.write`, `consultations.amend`, `consultations.amend_all` (module Doctor consultation), with the defaults in the F-09 scope notes (§3.2 row updated). The appointment is not marked Completed by F-09 (known gap); an optional follow-up per journey is a to-do after phase 2. No requirement status changed | Product Owner decisions on issue #78: definition decisions folded into the Feature PRD, the decisions of 2026-12-20 at the tech spec (6 and 11 changed from the recommendation); Feature #78 Verify |
| 0.1.13 | 2026-12-21 | Claude Code | F-14 task statuses at Feature #86 Verify: T01–T07 built. Built: pharmacy stock per clinic branch, item and batch (batch number, expiry, purchase rate, MRP, quantity), every change a stock movement and a batch's quantity always the sum of its movements, never below zero; supplier invoice entry (supplier, invoice and delivery numbers, free quantity, rate, MRP, discount, GST from the item master split into CGST and SGST inside the branch's state and IGST outside, the previous purchase of each item, consumables stocked like medicines and never offered for sale, no drafts); cancel of an invoice with a reason, only while no payment, return or outward movement applies; returns of a batch to its supplier with a reason, valued exactly to the paisa with no rupee rounding; supplier payments over several invoices with an on-account balance, later allocation and cancel; the supplier ledger with running balance, due dates from the credit period and overdue; stock adjustments with a reason from a clinic-kept master; expired batches never sold (no override); the expiry, reorder and dead-stock lists; the daily `stock-snapshot` command with a `low_stock` notice to the pharmacist role; Pharmacy › Purchases, Stock and Suppliers screens and a State field on the branch form. New tables `medicine_batch`, `stock_movement`, `stock_snapshot`, `stock_adjustment`, `stock_adjustment_reason`, `supplier_invoice`, `supplier_invoice_line`, `purchase_return`, `supplier_payment`, `supplier_payment_allocation` and `supplier_ledger` (§12). New permissions `pharmacy.view`, `pharmacy.purchases.manage`, `pharmacy.purchases.cancel`, `pharmacy.stock.adjust`, `pharmacy.suppliers.pay` (module Pharmacy and stock; §3.2 row updated). Settings built: `pharmacy.expiry_alert_days` and `pharmacy.dead_stock_days` (§11); no new switch. New number series `purchase_return` and `supplier_payment`; invoices use the `purchase` series. Opening stock and past purchases stay with F-22; dispensing and sales with F-15. No requirement status changed | Product Owner decisions on issue #86: planning 7884091317 (the tech spec decisions as recommended; stock per branch; no drafts; cancel only with no outward movement since; dead stock means no outward movement; `low_stock` to the pharmacist role; no new Settings switch), 7892553583 (returned free units at the line's average cost, overtaking tech spec decision 11), 7900908941 (supersedes 7900491676: returns to the paisa, no round-off), sign-off 7899532379 (desktop screens, P1–P13 and 8 differences); Feature #86 Verify |
| 0.1.14 | 2026-12-21 | Claude Code | F-11 task statuses at Feature #95 Verify: T01–T08 built (T06 as browser print pages). Built: consultation and procedure bills with their own numbers, GST per line, totals to the rupee half to even with the round-off, the role discount limit and the corporate discount, and a consolidated print that creates no bill; payments in several modes allocated to several bills with money on account and a receipt; the outstanding list and settling on a later day; edit while unpaid with kept versions and a preview at the bill's own date; cancel with a reason within the day; refunds by the new approve-refunds right; expenses and the day close with a day lock, an earlier-day rule and an administrator's reopen; the patient's branch decides who handles a bill, payment, refund, visit to bill or print; six print pages (consultation bill, procedure bill, consolidated bill, receipt, refund note, day close) with DUPLICATE and CANCELLED marks, every copy recorded; Reception › Billing, Payments, Patient bills and Day close screens. New tables `bill`, `bill_line`, `bill_version`, `payment`, `payment_mode_line`, `payment_allocation`, `refund`, `expense_head`, `expense`, `day_close` and `document_print` (§12). New permissions `billing.view`, `billing.print`, `billing.create`, `billing.edit`, `billing.collect`, `billing.cancel`, `billing.refunds.approve`, `billing.expenses`, `billing.dayclose`, `billing.dayclose.reopen`. Settings built and four added (§11); no new switch. REQ-PRT-001 (server PDF) deferred until the engine is decided after phase 2; REQ-BIL-007 deferred to F-24. No requirement status changed | Product Owner decisions on issue #95: definition and tech spec of 2026-12-21 (separate bills with a consolidated print, role limit without approval, the approve-refunds right, the locked and reopenable day, fee tax settings, payment head on the bill, browser print pages), comment 7917306639 (the patient's branch decides, the edit preview at the bill's own date, screenshots approved); Feature #95 Verify |
| 0.1.15 | 2026-12-22 | Claude Code | F-16 task statuses on the Product Owner–directed path (Feature #106): T01–T04 built. Built: follow-ups from submitted consultations and added by hand; the Due, Overdue, Missed appointments, Sessions not booked and Closed lists with counts, search and paging; booking from a follow-up through F-08's booking (Booked, Done on arrival, back on the list on a cancel or the close of a missed appointment, the link moved on a rebook); close and reopen with a reason; calls with outcomes, next call date and note on the four lists; coming appointments across every active treatment; the daily `followups-overdue` notice to reception; Reception › Follow-ups and the journey page's follow-ups. `follow_up` gains its F-16 columns and new tables `follow_up_call` and `call_outcome` (§12 4.10). New permissions `followups.view`, `followups.manage`, `followups.create` (module Follow-ups; §3.2 row unchanged). Settings built: `followups.lead_days`, `followups.overdue_grace_days` (§11); no new switch. Scope note added at F-16. No requirement text or status changed | Product Owner decisions on issue #106: 7910169204 (scope on the directed path, 2026-12-21), 7936606969 (Booked stays Booked while missed, sessions count only session-type appointments, a follow-up follows its own branch, the Closed tab, 2026-12-22) |

---

## 17. Release-1 Features and Tasks

Each feature is one branch and one or more pull requests, built with the REN-WF workflow (understand → plan and approve → implement → verify). Tasks cite the requirements they build; a task is done when its tests pass in the pipeline. Task type: DB schema and migration, BE server, FE screens, PRT print, MIG data migration, JOB background job, TEST tests, OPS delivery, DOC documentation. Status of every feature: Not started.

### 17.1 Feature list

| Feature | Title | Build phase | Capabilities | Depends on | Tasks |
|---|---|---|---|---|---|
| F-01 | Foundation and delivery pipeline | N1 | Cross-cutting | — | 10 |
| F-02 | Organisation, users, roles and permissions | N2 | CAP-01 | F-01 | 6 |
| F-03 | Settings registry, number series and print settings | N2 | CAP-22, CAP-20 | F-01 | 5 |
| F-04 | Master data | N2 | CAP-16 | F-02, F-03 | 8 |
| F-05 | Migration framework and master load | N2 | CAP-23 | F-04 | 8 |
| F-06 | Patient registration | N3 | CAP-02 | F-03, F-04 | 6 |
| F-07 | Initial patient assessment | N3 | CAP-03 | F-06 | 5 |
| F-08 | Appointments | N3 | CAP-04 | F-04, F-06 | 6 |
| F-09 | Doctor consultation and voice notes (typed) | N4 | CAP-05, CAP-06 | F-07, F-10 | 7 |
| F-10 | Treatment journeys | N4 | CAP-07 | F-04, F-06 | 5 |
| F-11 | Billing, payments and bill prints | N5 | CAP-13, CAP-20 | F-03, F-04, F-06 | 8 |
| F-12 | Procedure confirmation, packages and discount approval | N5 | CAP-08 | F-09, F-11 | 7 |
| F-13 | Procedure execution | N6 | CAP-09 | F-12 | 7 |
| F-14 | Pharmacy purchasing and stock | N7 | CAP-11 | F-04 | 7 |
| F-15 | Prescriptions, dispensing and pharmacy sales | N7 | CAP-11, CAP-20 | F-09, F-11, F-14 | 6 |
| F-16 | Follow-ups | N8 | CAP-10 | F-09, F-08 | 4 |
| F-17 | Outside diagnostic reports | N8 | CAP-12 | F-09 | 3 |
| F-18 | Centralised patient profile | N8 | CAP-19 | F-06 to F-17 | 3 |
| F-19 | Multi-location consultation | N9 | CAP-15 | F-02, F-09 | 4 |
| F-20 | Dashboards and report catalogue | N10 | CAP-17, CAP-21 | F-11, F-14, F-15 | 7 |
| F-21 | Notifications and activity history | N10 | CAP-18 | F-01 | 3 |
| F-22 | History migration and reconciliation | N11 | CAP-23 | F-05 and every module feature | 8 |
| F-23 | User acceptance testing and go-live | N12 | All | F-01 to F-22 | 5 |
| F-24 | WhatsApp | N13 | CAP-14 | F-08, F-11, F-16 | 4 |
| F-25 | Speech-to-text | After pilot | CAP-06 | F-09; pilot result (D-10) | 3 |

Total: 25 features, 145 tasks.

**Delivery phases (D-41).** Release 1 is delivered in two phases. **Phase 1:** F-01 to F-21 (19 features still to build on 16 Dec 2026), built in up to three lanes where the dependencies allow. **Phase 2:** F-22, F-23, F-24 and F-25. Go-live (F-23) and the history migration (F-22) are in phase 2, so phase 1 ends with F-01 to F-21 built, not yet live. No requirement or task changes scope or status.

### F-01 Foundation and delivery pipeline

**Build phase:** N1 · **Capabilities:** Cross-cutting · **Depends on:** —

**Requirements:** REQ-NFR-001 to REQ-NFR-009, REQ-AUD-001, REQ-DM-001 to REQ-DM-010

**Done when:** A signed-in user reaches an empty, permission-filtered shell on desktop, tablet and mobile; every endpoint is scoped and audited; the pipeline runs tests on every change.

| Task | Type | Work | Status |
|---|---|---|---|
| F-01-T01 | OPS | Repository skeleton: FastAPI, SQLAlchemy 2, Alembic, Pydantic 2; React, TypeScript, Vite, Tailwind; one setting SQLALCHEMY_DATABASE_URI and refusal to start without it | Built (F-01, Feature #2) |
| F-01-T02 | DB | Base model: id, organisation_id, branch_id, created/updated by and at, is_active, version, legacy_source / legacy_table / legacy_id (unique together) (REQ-DM-002, REQ-DM-005) | Built (stage 1) |
| F-01-T03 | BE | Sign-in with tokens, password hashing, lock-out and session timeout (REQ-ACC-010) | Built (stage 1) |
| F-01-T04 | BE | Organisation and branch scoping plus a permission check that every endpoint must declare; a test fails any endpoint without one (REQ-ACC-003 to REQ-ACC-005) | Built (stage 1) |
| F-01-T05 | BE | Audit log service with before and after values, used by every write (REQ-AUD-001) | Built (stage 1) |
| F-01-T06 | BE | Private file storage; viewing copy of images without location data; files served only through permission checks (REQ-NFR-003) | Built (F-01, Feature #2) |
| F-01-T07 | FE | App shell, menus by permission, shared loading, empty and error states, form controls with labels and keyboard access; checked at three widths (REQ-NFR-001) | Built (F-01, Feature #2) |
| F-01-T08 | OPS | Pipeline: backend and frontend tests, lint and build on every pull request; Docker compose for backend and web; database outside Docker; migrations a separate step (REQ-NFR-008) | Delivered in Feature #2: workflow CI (jobs Backend, Frontend); Docker compose (api, web) |
| F-01-T09 | OPS | Daily backup of database and files with a scripted, tested restore (REQ-NFR-009) | Delivered in Feature #2: backup, restore and restore-check commands; restore check run and recorded at Verify; server schedule and off-server copies with F-23 |
| F-01-T10 | TEST | Test harness and a generator of synthetic patients, bills and stock; no real data in any fixture | Harness and organisation/user generator built; patient, bill and stock generators come with F-06, F-11, F-14 |

### F-02 Organisation, users, roles and permissions

**Build phase:** N2 · **Capabilities:** CAP-01 · **Depends on:** F-01

**Requirements:** REQ-ACC-001 to REQ-ACC-010

**Done when:** Admin manages branches, departments, users and roles; a receptionist of one branch cannot open another branch's record (AC of CAP-01).

| Task | Type | Work | Status |
|---|---|---|---|
| F-02-T01 | BE | Branches and departments with codes, GSTIN, state; outside locations as a branch kind (REQ-LOC-007) | Built (F-02, Feature #11; State field on the screen waits for the states list, F-04) |
| F-02-T02 | BE | Users with several roles, branches and departments; block, never delete; admin password reset and forced change | Built (F-02, Feature #11) |
| F-02-T03 | BE | Roles and the role × action permission matrix, seeded from §3.4 and editable by the admin | Built (F-02, Feature #11) |
| F-02-T04 | BE | Licence details and the over-limit warning (REQ-ACC-009); branding per organisation and branch (REQ-ACC-008) | Built (F-02, Feature #11) |
| F-02-T05 | FE | Admin › Branches and locations, Users and roles, permission matrix editor | Built (F-02, Feature #11; desktop sign-off, tablet pass later) |
| F-02-T06 | TEST | Branch isolation, blocked user, permission change without release, organisation isolation (AC-ACC-01 to 04) | Built (F-02, Feature #11) |

### F-03 Settings registry, number series and print settings

**Build phase:** N2 · **Capabilities:** CAP-22, CAP-20 · **Depends on:** F-01

**Requirements:** REQ-SET-001 to REQ-SET-004, REQ-PRT-002, REQ-PRT-003, REQ-REG-002

**Done when:** Every setting in §11 exists in one registry with its default, scope and permission; number series and print header come from settings.

| Task | Type | Work | Status |
|---|---|---|---|
| F-03-T01 | BE | Settings registry: key, scope (organisation, branch, role, user), type, default, range, permission; change history (REQ-SET-001, REQ-SET-003) | Built (F-03, Feature #19) |
| F-03-T02 | TEST | Registry check: a setting key used in code but missing from the registry fails the tests (REQ-SET-004) | Built (F-03, Feature #19) |
| F-03-T03 | BE | Number series engine: prefix, financial-year prefix, padding, reset rule; continues after migrated last numbers; never lowered | Built (F-03, Feature #19) |
| F-03-T04 | BE | Print settings: logo, header lines, address, GSTIN, drug licence numbers, paper size per print, declaration and terms text | Built (F-03, Feature #19) |
| F-03-T05 | FE | Admin › Settings grouped as §11, each with its default and last change | Built (F-03, Feature #19; desktop sign-off, tablet pass later) |

### F-04 Master data

**Build phase:** N2 · **Capabilities:** CAP-16 · **Depends on:** F-02, F-03

**Requirements:** REQ-MST-001 to REQ-MST-007; master tables of §12.1

**Done when:** Every master in §12 and Appendix A.1 can be maintained on screen, with inline add where the current application has it, and deactivated instead of deleted.

| Task | Type | Work | Status |
|---|---|---|---|
| F-04-T01 | BE | Doctors, timings by day, leave, fees, free revisit days, commissions; departments | Built (F-04, Feature #25) |
| F-04-T02 | BE | Treatment categories; treatments (procedure master) with clinical type, category, is_clinical, default sessions, consent form, photos required; rates with effective dates | Built (F-04, Feature #25) |
| F-04-T03 | BE | Tax: GST rates, HSN/SAC, cess (inactive for new bills); payment modes; bill categories | Built (F-04, Feature #25) |
| F-04-T04 | BE | Referral agents, corporate discounts, enquiry sources | Built (F-04, Feature #25) |
| F-04-T05 | BE | Clinical masters: vital fields, diagnosis keywords, document types, investigation masters and categories | Built (F-04, Feature #25) |
| F-04-T06 | BE | Pharmacy masters: items, item categories, brands, units, shelves, generic names; suppliers, places, states (GST state code), countries | Built (F-04, Feature #25) |
| F-04-T07 | FE | Admin › Masters screens with search, inline add and deactivate | Built (F-04, Feature #25; desktop sign-off, tablet pass later) |
| F-04-T08 | TEST | Deactivated values stay on old records; a used value cannot be deleted | Built (F-04, Feature #25) |

Scope notes at F-04 (Feature #25, Product Owner decisions of 2026-12-15): leave in T01 is built with slots, holidays and booking in F-08 (F-04 builds the doctor and weekly timings); departments stay F-02's. Checklists and concerns are built in F-07, expense heads in F-11 and notification templates in F-24; appointment types, genders and purchase types are maintained in F-04. No master value is deleted, even one never used: it is edited or deactivated. Every master can also be imported from Excel (REQ-MST-007, D-26), behind the setting `masters.excel_import` (§11 note).

### F-05 Migration framework and master load

**Build phase:** N2 · **Capabilities:** CAP-23 · **Depends on:** F-04

**Requirements:** REQ-MD-001 to REQ-MD-007, REQ-MIG-101, REQ-MIG-102, REQ-MIG-105, REQ-MIG-106, REQ-MIG-108, REQ-MIG-110, REQ-MIG-002

**Done when:** A repeatable run loads every master and setting of Appendix A.1 from a copy of the current application's database, and the clinic can review and sign off the master review.

| Task | Type | Work | Status |
|---|---|---|---|
| F-05-T01 | MIG | Read-only connector to the staged copy of the current application's database; table inventory check that stops on an unmapped table (REQ-MIG-101) | Built (F-05, Feature #36) |
| F-05-T02 | MIG | Column disposition registry (mapped, derived, archived, protected secret); stops on a column without one (REQ-MIG-102) | Built (F-05, Feature #36) |
| F-05-T03 | DB | migration_run, migration_map, migration_value_map and legacy_record tables | Built (F-05, Feature #36) |
| F-05-T04 | MIG | Loaders for each master of Appendix A.1, repeatable by legacy key; inactive and invalid values loaded inactive (REQ-MD-002, REQ-MD-003) | Built (F-05, Feature #36) |
| F-05-T05 | MIG | Value maps for free-text lists (payment modes, genders, bill types, appointment and purchase types) (REQ-MD-005) | Built (F-05, Feature #36) |
| F-05-T06 | MIG | Secrets: passwords hashed one-way in the final run only; API keys encrypted; never in staging, reports or logs (REQ-MD-006, D-34) | Built (F-05, Feature #36) |
| F-05-T07 | FE | Admin › Migration › Master review: added fields to fill, value maps, proposed treatment categories, sign-off (REQ-MD-004, DM-Q-04) | Built (F-05, Feature #36; desktop sign-off, tablet pass later) |
| F-05-T08 | TEST | Synthetic copy of the old schema; second run updates and adds nothing; reports show counts only (REQ-MIG-105, REQ-MIG-110) | Built (F-05, Feature #36) |

Scope notes at F-05 (Feature #36, Product Owner decisions of 2026-12-16 to 2026-12-18): F-05 builds and tests the tool and the master review with invented data only. **The migration of real data is not done:** the first real trial load is a separate step the Product Owner approves, run into its own local database with counts-only reports, and the merge does not depend on it. Before that trial, the read-only check, the permission statement, the collation and the schema are to be proved on a real SQL Server in a scratch-database login matrix. Decisions: (1) the source read-only check accepts a READ_ONLY database or a login whose every permission is on an allow-list of read permissions, and fails closed (Technical Lead record on issue #38, comment 7804832130, option O1); a READ_ONLY copy skips the permission check, which leaves residual R1 (a login with extra rights on a READ_ONLY copy is not detected) and is not adopted; (2) a repeat final run never overwrites a password set in the new system and never re-activates a user an administrator deactivated; (3) a reviewed role-template mapping is applied once; (4) "not a value" is refused for the bill number series and role template value maps, and an entry left so keeps the review open (Verify, 18 Dec 2026); (5) the role-template choices are every active role (Verify, 18 Dec 2026); (6) a treatment keeps its consent, photo and session values when its category changes (Verify, 18 Dec 2026); (7) a procedure whose category comes from a reviewed map counts as filled (Verify, 18 Dec 2026); (8) the full backend suite runs once per feature, after the last integration (A6 decision on issue #36, comment 7812004286). Settings: `masters.valid_gst_rates` (organisation, Billing area; the GST percentages a rate may have, a migrated rate outside the list is loaded inactive and listed) and `security.require_change_after_migration` (organisation, default on; D-34).

### F-06 Patient registration

**Build phase:** N3 · **Capabilities:** CAP-02 · **Depends on:** F-03, F-04

**Requirements:** REQ-REG-001 to REQ-REG-009

**Done when:** Reception finds or registers a patient and opens the visit; duplicates are shown first; migrated numbers continue.

| Task | Type | Work | Status |
|---|---|---|---|
| F-06-T01 | DB | Patient, patient document, patient ledger (opening balance), referral fields; the visit table (moved here from F-09-T01) | Built (F-06, Feature #44) |
| F-06-T02 | BE | Search by name, mobile or patient ID; duplicate check (same mobile, similar name with the same birth date) | Built (F-06, Feature #44) |
| F-06-T03 | BE | Register with required fields (REQ-REG-008); registration fee rule; opens the visit (OP number, charges due, OP slip) | Built (F-06, Feature #44) |
| F-06-T04 | BE | Close a duplicate into the kept patient (REQ-REG-009) | Built (F-06, Feature #44) |
| F-06-T05 | FE | Reception › Register and Patients screens, search first; browser-printed OP slip | Built (F-06, Feature #44; desktop sign-off, tablet pass later) |
| F-06-T06 | TEST | AC-REG-01 to 04; audit of every change | Built (F-06, Feature #44) |

Scope notes at F-06 (Feature #44, Product Owner decisions of 2026-12-17): "Visit now, bill later". F-06 opens the visit with an OP number (series `visit`, per branch, format `OP{number}`) and the consultation charge and registration fee as amounts due, and prints a simple OP slip through the browser; F-11 turns the amounts into a bill and its PDF print engine replaces the slip. The visit table is built here and no longer by F-09-T01. REQ-REG-009 (close a duplicate) is approved and built behind the new setting `registration.close_duplicates` (default on; §11 note); nothing is deleted, the closed record keeps its visits and documents, and an administrator can reopen it. The charges rule: (1) fees are counted per doctor, so only the patient's earlier visits with the same doctor count; (2) the registration fee is not due again while an earlier visit that charged it lies within the doctor's registration validity days, and a validity of 0 or empty means the fee is charged only at the first visit to that doctor; (3) a revisit with the same doctor is free when an earlier visit that charged the consultation lies within the doctor's free revisit days, and 0 or empty free revisit days means the consultation is always charged; (4) the window includes day N (decided in the session of 17 Dec 2026 at Verify): with 7 free revisit days a revisit on day 7 is free and on day 8 is charged, and with a validity of 365 days day 365 needs no new registration fee and day 366 does; (5) days are counted on the branch's local calendar. The same-mobile duplicate check is always on in F-06; the setting `registration.mobile_duplicate_check` stays Later stage and is not read. Follow-up issue #51 (for F-22): a migrated patient with an empty required field (mobile or gender) cannot be edited until the field is filled, because an edit re-checks the required fields; to be handled with the migration.

### F-07 Initial patient assessment

**Build phase:** N3 · **Capabilities:** CAP-03 · **Depends on:** F-06

**Requirements:** REQ-ASM-001 to REQ-ASM-010

**Done when:** Reception fills the intake checklist against a template version; the doctor sees it in the queue.

| Task | Type | Work | Status |
|---|---|---|---|
| F-07-T01 | BE | Checklist templates with versions, questions, options; reception intake use; the Concerns and Areas of concern masters; the four permissions | Built (F-07, Feature #70) |
| F-07-T02 | BE | Assessment on the visit, kept against its template version; versions; No change (carry forward) and Update | Built (F-07, Feature #70) |
| F-07-T03 | MIG | Version 1 of the intake from the current questionnaire, its choice options taken from the distinct past answers (the answers themselves are F-22's) | Built (F-07, Feature #70) |
| F-07-T04 | FE | Settings › Checklists builder; the Assessment section of the Reception patient panel, the fill, update and view screens | Built (F-07, Feature #70; desktop sign-off, tablet pass later) |
| F-07-T05 | TEST | AC of CAP-03; a changed template does not change filled assessments | Built (F-07, Feature #70) |

Scope notes at F-07 (Feature #70, Product Owner decisions of 2026-12-19): (1) The doctor's view is the Assessment section of the Reception patient panel until F-09; with no assessment for the patient's visit of today the panel shows "Assessment not done" and a Fill assessment button (D-06), and nothing else is blocked. The "doctor sees it in the queue" of the Done-when line arrives with the Doctor queue in F-09. (2) The checklist builder is generic: a template has a name, a `use` and numbered versions; only `reception_intake` is enabled, and the consultation use arrives with F-09 on the same builder. One active template per organisation and use. (3) There is no Publish step. A version that no assessment uses is edited in place; saving a version that has been used makes the next version, and a used version is never written (BR-ASM-010). Removing a question or option deactivates it. A save of a version with a choice question without options is accepted, and filling against it is refused until it has options. (4) Two masters are added in Admin › Masters: Concerns (primary reason, secondary concerns) and Areas of concern; treatment interests use the treatment categories of F-04. No starting list is seeded; the clinic enters its own values. (5) An assessment belongs to a patient and to a visit of the patient of today at the user's active clinic branch (a visit has no open or closed status; today is the branch's), at most one per visit, kept as versions that are full snapshots (filled, carried forward, updated) with who and when; it always shows the questions and options of the template version it was filled against. (6) Returning patient: the panel shows the latest assessment with No change (carried forward onto today's visit, the same answers and template version, linked to the one it carries forward; refused when a carried value has since been deactivated) and Update (a new assessment pre-filled with the last answers against the current template version; answers to questions that no longer exist are dropped). The panel hints at Update when an Active treatment journey was started after the last assessment was filled; it blocks nothing. (7) Permissions (Admin, Manager, Reception, Doctor, Procedure staff): `assessments.view` yes, yes, yes, yes, yes; `assessments.fill` (new, Update and No change) Admin, Reception, Doctor; `assessments.update` (a new version of a saved assessment) Admin, Doctor, grantable to reception; `checklists.manage` Admin. The first three belong to the permission module "Initial assessment" and `checklists.manage` to its own module "Checklist templates". Doctors see the assessments of every patient at their branches. (8) Migration: version 1 comes from `Tbl_Questionnaire`; the options of a choice question are the distinct answer values recorded for its question in `Tbl_QuestionnaireAnswers`, reading the question key and the value only (never a patient, visit or user column, never a free-text question's answer). A choice question with no recorded answer gets no options, is listed, and blocks the master-review sign-off until the clinic enters options. The past answers themselves are loaded by F-22. (9) Assessments, templates and the two masters are audited; free-text answers and observations are masked in the audit row. Desktop sign-off only; the tablet pass is later. New tables: §12; the setting removed: §11.

### F-08 Appointments

**Build phase:** N3 · **Capabilities:** CAP-04 · **Depends on:** F-04, F-06

**Requirements:** REQ-APT-001 to REQ-APT-011

**Done when:** Reception books, moves, cancels and marks arrival; missed is set automatically at the cut-off.

| Task | Type | Work | Status |
|---|---|---|---|
| F-08-T01 | BE | Doctor schedules, slots from slot length, holidays and leave | Built (F-08, Feature #55) |
| F-08-T02 | BE | Appointment with status events (scheduled, arrived, completed, cancelled, missed, rescheduled) | Built (F-08, Feature #55) |
| F-08-T03 | JOB | Missed at the cut-off set in Settings (REQ-APT-011, D-31) | Built (F-08, Feature #55) |
| F-08-T04 | BE | Overbooking with permission; walk-in | Built (F-08, Feature #55) |
| F-08-T05 | FE | Reception › Appointments: day calendar (the week view is not built), booking dialog | Built (F-08, Feature #55; day view only, desktop sign-off, tablet pass later) |
| F-08-T06 | TEST | AC of CAP-04; double booking refused; job runs once | Built (F-08, Feature #55) |

Scope notes at F-08 (Feature #55, Product Owner decisions of 2026-12-18): (1) AC-APT-03 and the rule in REQ-APT-007 that a follow-up or session appointment needs a treatment journey move to F-10, where journeys exist; until then the journey link is optional. (2) REQ-APT-005 and AC-APT-02 are delivered through arrival opening the F-06 visit and the Arrived today list; the full Doctor › Queue is F-09. (3) Completed is set by F-09. (4) Holidays and doctors' leave may be saved over existing bookings; the clashes are listed and the appointments stay. (5) Day view only: the week view of F-08-T05 is not built. (6) Clinic branches only (REQ-APT-001); outside locations have no appointments (REQ-LOC-005). (7) A doctor sees only their own column unless they hold `appointments.view_all`. (8) The missed list offers Close and Rebook, never Cancel. (9) The overbooking cap comes from `appointments.overbook_max_per_slot` (default 1, range 1 to 5). (10) The missed job is `python -m app.cli mark-missed`, run every 15 minutes from Windows Task Scheduler on the development machine and from cron on the Ubuntu server (the server cron is EXT-55-1, with F-23; the Windows task is EXT-55-2, approved and to be created after release); an appointment past its cut-off is also shown as Missed when read, so a missed run only stores what the screens already show. (11) The full backend suite runs once per feature (A6). New permissions: `appointments.view`, `appointments.view_all`, `appointments.manage`, `appointments.overbook`, `appointments.schedule.manage` (§3.2). Settings: §11.

### F-09 Doctor consultation and voice notes (typed)

**Build phase:** N4 · **Capabilities:** CAP-05, CAP-06 · **Depends on:** F-07, F-10

**Requirements:** REQ-CON-001 to REQ-CON-010, REQ-VOI-001 to REQ-VOI-004, REQ-VOI-006, REQ-PRT-001 (case sheet)

**Done when:** The doctor completes a case sheet covering one or more journeys, with prescription and follow-up; the case sheet prints.

| Task | Type | Work | Status |
|---|---|---|---|
| F-09-T01 | DB | Consultation (case sheet) linked to the visit built in F-06, vitals, diagnosis links, consultation_journey (several), investigation orders; also procedures, prescription and lines, follow-up, versions and note tables (twelve tables) | Built (F-09, Feature #78) |
| F-09-T02 | BE | Doctor queue; findings, diagnosis keywords, treatment advised, investigations, next follow-up | Built (F-09, Feature #78) |
| F-09-T03 | BE | Reopen and amend with a reason, audited | Built (F-09, Feature #78) |
| F-09-T04 | BE | Voice note text with versions and reviewed flag (typed until the pilot) | Built (F-09, Feature #78) |
| F-09-T05 | PRT | Case sheet and prescription print (§10, print 6) | Built (F-09, Feature #78; a browser print page until F-11) |
| F-09-T06 | FE | Doctor › My patients, Consultation screen | Built (F-09, Feature #78; desktop sign-off, tablet pass later) |
| F-09-T07 | TEST | AC of CAP-05 and CAP-06 | Built (F-09, Feature #78) |

Scope notes at F-09 (Feature #78, Product Owner decisions of 2026-12-20): (1) **Handoff.** F-09 records procedure recommendations and prescription lines, each tagged to a journey of the consultation, saved with the consultation and printed on the case sheet. Reception's "Procedures to confirm" list is F-12 and the pharmacy queue is F-15, both from these records; AC-CON-01 completes when they exist. An item that F-12 or F-15 has acted on carries an acted-on mark (decision 11). (2) **Who sees and writes.** The Doctor queue shows the doctor's own patients of today at the active branch; a doctor writes and submits only their own consultations (the doctor linked to the user) and reads every earlier consultation of a patient at their branches; reception and the pharmacist see no clinical notes. A patient booked but not yet arrived shows read-only as Later today; a consultation starts only after arrival. (3) **Reopen.** A submitted consultation is locked; it is reopened with a reason by the author (`consultations.amend`) or by `consultations.amend_all`; each submit keeps a numbered version with who, when and, after a reopen, the reason and who reopened. Versions are full snapshots and are never changed. (4) **Journeys.** Any Active journey of the patient at the consultation's branch can be linked, whoever its treating doctor is (decision 6, changed from the recommendation); the journey view itself still follows F-10's visibility rule. A journey can be started from the consultation through F-10's start (origin `consultation`); it answers 409 `branch_mismatch` when the consultation is at another branch than the user's active one. Where journeys are switched off no journey is needed. Submit needs at least one journey (where journeys are on), a follow-up decision and the required vitals. (5) **Follow-up.** One follow-up per consultation, required at submit: a date, an interval or "not required". An optional follow-up per journey is a to-do after phase 2. The follow-up lists and reminders are F-16. (6) **Acted-on items.** While reopened, the free-text fields of an acted-on item (instructions, remarks) may be edited; the item cannot be removed and its identity fields (master value, journey, dose and the like) cannot change (decision 11, changed from the recommendation). (7) **Typed notes.** Complaints, clinical observations and treatment advised are notes fields with numbered versions and a Reviewed mark, typed until the voice pilot; nothing is saved unless the doctor saves it, no audio is recorded or kept, and the microphone and speech adapter come with the pilot (REQ-VOI-001 to REQ-VOI-004; the speech settings stay Later stage, F-25). (8) **Case sheet.** A browser print page built with the shared print component, like the OP slip, showing one submitted version, until F-11's PDF engine takes the template over (REQ-PRT-001). (9) **Permissions.** Four codes in the module Doctor consultation: `consultations.view` (admin, manager, doctor, procedure staff), `consultations.write` (admin, doctor), `consultations.amend` (admin, doctor), `consultations.amend_all` (admin); §3.2 row updated. A diagnosis keyword added inline (AC-CON-04) is offered to every doctor from then on; adding one needs `consultations.write` and an existing inactive keyword is not reactivated (inv#19). (10) **Not done in F-09.** The appointment is not marked Completed by F-09 (a known gap; the status stays reserved). The consultation use of the checklist builder stays disabled. The past case sheets (`Tbl_TreatmentHistory`, `Tbl_TreatmentPrescription`) are loaded by F-22 into these tables with origin `migration`. The journey timeline gains a third source, the submitted versions of consultations linking the journey (ids and labels only; shown with `consultations.view`).

### F-10 Treatment journeys

**Build phase:** N4 · **Capabilities:** CAP-07 · **Depends on:** F-04, F-06

**Requirements:** REQ-TRT-001 to REQ-TRT-006

**Done when:** A patient has journeys by category with planned and completed sessions; only doctors close them.

| Task | Type | Work | Status |
|---|---|---|---|
| F-10-T01 | DB | treatment_journey (category, treatment, status, planned sessions, origin), journey_note, journey_session, journey_event, the two appointment-type flags and the appointment's journey foreign key; the eleven permissions; the three settings | Built (F-10, Feature #62) |
| F-10-T02 | BE | Start from the patient; statuses Active, On hold, Completed, Discontinued (doctors and administrators close and reopen); notes; the booking and reschedule rule AC-APT-03; the journeys switch | Built (F-10, Feature #62) |
| F-10-T03 | BE | Progress = completed sessions ÷ planned; sessions (attended on arrival, completed, recorded, undone); journey timeline and reads | Built (F-10, Feature #62) |
| F-10-T04 | FE | Journeys section in the Reception patient details panel, journey view and dialogs, Reception › Treatments, the Journey field of the booking and reschedule dialogs (the consultation panel is F-09, the full profile F-18) | Built (F-10, Feature #62; desktop sign-off, tablet pass later) |
| F-10-T05 | TEST | AC of CAP-07 and AC-APT-03 | Built (F-10, Feature #62) |

Scope notes at F-10 (Feature #62, Product Owner decisions of 2026-12-19): (1) AC-APT-03 and the REQ-APT-007 rule are delivered here: whether an appointment type needs a journey, or counts as a session, is two flags on the appointment-type master (`needs_journey`, `counts_as_session`, both off by default), not a type name. (2) A journey is started from the patient's details panel in Reception (Register and Patients) now; creation from the consultation arrives with F-09 through the same service function, with the origin `consultation`. (3) Progress counts completed sessions only. An arrival at a linked appointment of a counting type makes an attended session in the arrival's own transaction and never refuses the arrival; a doctor, an administrator or procedure staff (`journeys.sessions.complete`) completes it; `journeys.edit` can also record a completed session without an appointment and undo a completion with a reason. F-13 records completions from executed procedures through the same session record. (4) D-11 and REQ-TRT-006 change from doctors only to doctors and administrators for Complete, Discontinue and Reopen. (5) A user without `journeys.view_all` sees and acts on only the journeys whose doctor is linked to their own user account (as F-08's `appointments.view_all`); co-treating and visiting doctors are F-19. (6) `journeys.enabled` is the first setting with a branch override; off at a branch makes its journeys read-only (409 `journeys_disabled`), except that an arrival still writes the attended session. (7) Permission defaults (Admin, Manager, Reception, Doctor, Procedure staff): `journeys.view` yes, yes, yes, yes, yes; `journeys.view_all` yes, yes, yes, no, yes; `journeys.create`, `journeys.edit`, `journeys.close`, `journeys.cancel` and `journeys.reopen` Admin and Doctor; `journeys.notes.view` Admin, Manager, Doctor, Procedure staff; `journeys.notes.create` Admin, Doctor, Procedure staff; `journeys.sessions.view` Admin, Manager, Doctor, Procedure staff; `journeys.sessions.complete` Admin, Doctor, Procedure staff. (8) Reception sees the status and progress, not note text, outcome text, reasons or session records. (9) Day-level desktop sign-off only; the tablet pass is later. New tables and flags: §12; settings: §11.

### F-11 Billing, payments and bill prints

**Build phase:** N5 · **Capabilities:** CAP-13, CAP-20 · **Depends on:** F-03, F-04, F-06

**Requirements:** REQ-BIL-001 to REQ-BIL-008, REQ-PRT-001 to REQ-PRT-008

**Done when:** Reception bills consultation and procedures, takes part and multiple payments, cancels with permission, closes the day; every bill and receipt prints as §10.

| Task | Type | Work | Status |
|---|---|---|---|
| F-11-T01 | DB | Bill, bill line (with journey), payment, payment allocation, refund, day close, expense head, expense | Built (F-11, Feature #95; eleven tables in one migration) |
| F-11-T02 | BE | Line GST from master rate and HSN/SAC, inclusive or exclusive entry; bill rounding to the rupee, half to even | Built (F-11, Feature #95) |
| F-11-T03 | BE | Payments: part, several modes, on account; allocation to bills; refund with approval | Built (F-11, Feature #95; refund by the approve-refunds right, no approval request) |
| F-11-T04 | BE | Cancel with permission, reason and same-day rule; edit only while unpaid | Built (F-11, Feature #95) |
| F-11-T05 | BE | Day close: opening cash, collections by mode, expenses, difference | Built (F-11, Feature #95; the day lock and reopen) |
| F-11-T06 | PRT | PDF print engine and templates: consultation bill, procedure bill, consolidated bill, receipt, refund note, day close; DUPLICATE and CANCELLED marks (REQ-PRT-001 to REQ-PRT-008) | Built as browser print pages (F-11, Feature #95); the server PDF engine is decided after phase 2 |
| F-11-T07 | FE | Reception › Billing, Payments, Day close | Built (F-11, Feature #95; desktop sign-off, tablet pass later) |
| F-11-T08 | TEST | Tax and rounding cases; repeated click makes one bill (REQ-NFR-006); AC of CAP-13 | Built (F-11, Feature #95) |

Scope notes at F-11 (Feature #95, Product Owner decisions of 2026-12-21 and comment 7917306639): (1) **What is billed now.** Consultation bills (the registration fee and the consultation charge of the visit, read from the visit's amounts due; the charges rule stays F-06's) and procedure bills (procedures priced from the rate in force on the bill's date, each line tagged to an Active journey where journeys are on). Each category has its own per-branch series with a financial-year prefix; receipts and refund notes use the receipt series. The consolidated bill is a print of the visit's bills that are not cancelled: it creates no bill and takes no number. F-12 adds package and confirmed-procedure lines and F-15 the pharmacy bill. (2) **GST.** Per line from the master rate and HSN/SAC, inclusive or exclusive entry, CGST and SGST from the master's two percentages, totals to the rupee half to even with the round-off shown; the consultation and registration fees take their tax rate and SAC from four organisation settings (empty: no GST on that fee). A stored amount is never recalculated by a print, a reprint or a migrated bill. (3) **Discounts.** The role limit (`procedures.discount_limit_percent`, the highest of the user's roles; Manager and Admin 100 stored once) and the corporate discount from the master; a discount above the limit is refused with the limit stated, and F-12 adds the approval request. (4) **Payments and refunds.** One payment, several modes and bills, the rest on account and applied later; a payment is never edited. A refund is recorded with a reason by a user holding the approve-refunds right (`billing.refunds.approve`, Admin and Manager) against a paid bill within `billing.refund_limit_days`, with no request-and-wait step; a part refund leaves the bill Part paid with a balance due and a refund of everything received leaves it Unpaid for a cancel. A bill with no amount to pay (total 0) is Paid. (5) **Edit and cancel.** An edit only while unpaid, with a reason, keeping the earlier versions and the number; its lines are rebuilt at the bill's own date, and `POST /billing/bills/{id}/preview` shows what the edit would store at that date. A cancel with a reason within the same day. A migrated, pharmacy or package bill is never edited here. (6) **Day close.** One close per branch per day; a closed day refuses payments, allocations, refunds, expenses and cancels dated to it until an administrator reopens it with a reason, the earlier close kept as history. A close is refused while an earlier day has money made here and no close; migrated payments and rows with a legacy id count in a day's figures but do not keep an earlier day open. (7) **The patient's branch decides** (decision 7917306639): a visit to bill, a bill, a payment, a refund and a print are the user's only when the user holds the document's branch and the clinic branch where its patient is registered; the day's figures count all the branch's money and name no patient the user may not see. (8) **Prints.** Browser print pages (the shared print component) built from stored values, with the header and footer from settings, DUPLICATE on every copy after the first and CANCELLED with the reason and date; each copy is recorded and audited. This defers REQ-PRT-001 (the server PDF) until the engine is decided after phase 2; download is the browser's Save as PDF. A visit with a bill prints the consultation bill and the OP slip stays for a visit with nothing to bill. (9) **Payment head** is on the bill (required while `billing.payment_head_required` is on). (10) **Departures from the tech spec.** Document numbers are 100 characters, not 30; a missing payment head answers 422 `required` with the field `payment_head_id` on both bill routes; the checks that a total equals net plus round-off and that a cancel carries its reason, who and when together are both waived for a migrated bill. (11) **Known limits.** An edit rebuilds a line with today's fee tax and SAC settings and the master's tax rate, HSN/SAC and clinical type; the journey name on a print is read at print time; a payment uncommitted at midnight is not seen by a close of the new day made at that moment. (12) **Screens.** Desktop screens and the six print pages were signed off with the 18 screenshots (comment 7917306639); the tablet pass is later. The new permissions are `billing.view`, `billing.print`, `billing.create`, `billing.edit`, `billing.collect`, `billing.cancel`, `billing.refunds.approve`, `billing.expenses`, `billing.dayclose` and `billing.dayclose.reopen` (module Billing and payments; §3.2 row unchanged). The loading of the clinic's past bills, payments and receipts stays with F-22.

### F-12 Procedure confirmation, packages and discount approval

**Build phase:** N5 · **Capabilities:** CAP-08 · **Depends on:** F-09, F-11

**Requirements:** REQ-PRC-001 to REQ-PRC-011

**Done when:** Reception confirms or declines recommended procedures, sells packages and takes payment; discounts above the role limit wait for approval.

| Task | Type | Work | Status |
|---|---|---|---|
| F-12-T01 | BE | Procedures to confirm: confirm, decline with reason, return to doctor | To do |
| F-12-T02 | BE | Payment before queue (setting, per-procedure override) | To do |
| F-12-T03 | BE | Packages and sessions; payment up front or per session; expiry rule for unused sessions | To do |
| F-12-T04 | BE | Discount limit per role and approval request | To do |
| F-12-T05 | PRT | Package estimate and package receipt | To do |
| F-12-T06 | FE | Reception › Procedures to confirm; approval inbox | To do |
| F-12-T07 | TEST | AC of CAP-08 | To do |

### F-13 Procedure execution

**Build phase:** N6 · **Capabilities:** CAP-09 · **Depends on:** F-12

**Requirements:** REQ-PEX-001 to REQ-PEX-011

**Done when:** Procedure staff take consent, record details and photos, complete the procedure and recommend the next session on a tablet.

| Task | Type | Work | Status |
|---|---|---|---|
| F-13-T01 | BE | Procedure queue and statuses (in queue, in procedure, completed) | To do |
| F-13-T02 | BE | Consent: sign on screen or upload signed paper; form text versions; photo consent frequency (setting) | To do |
| F-13-T03 | BE | Procedure details per procedure master (required details), photos before and after | To do |
| F-13-T04 | BE | Consumables deduction (setting, default off) | To do |
| F-13-T05 | PRT | Consent form print | To do |
| F-13-T06 | FE | Procedure › Queue and Procedure screen, tablet layout with camera | To do |
| F-13-T07 | TEST | AC of CAP-09; no start without consent | To do |

### F-14 Pharmacy purchasing and stock

**Build phase:** N7 · **Capabilities:** CAP-11 · **Depends on:** F-04

**Requirements:** REQ-PHA-005 to REQ-PHA-009 (stock part), §5 stock rules

**Done when:** The pharmacist enters supplier invoices into batches, pays suppliers, adjusts stock with a reason; expired batches cannot be sold.

| Task | Type | Work | Status |
|---|---|---|---|
| F-14-T01 | DB | Medicine batch, stock movement, stock snapshot, supplier invoice and lines, supplier payment, supplier ledger | Built (F-14, Feature #86; eleven tables) |
| F-14-T02 | BE | Purchase entry: supplier, invoice and delivery numbers, free quantity, PTR, MRP, discount, GST (CGST/SGST or IGST by state), consumables purchase | Built (F-14, Feature #86) |
| F-14-T03 | BE | Supplier payments against several invoices; supplier ledger | Built (F-14, Feature #86; with purchase returns) |
| F-14-T04 | BE | Stock adjustment with reason and permission; expired batches blocked; earliest expiry first | Built (F-14, Feature #86) |
| F-14-T05 | JOB | Daily stock snapshot; reorder and dead-stock lists | Built (F-14, Feature #86; the `stock-snapshot` command) |
| F-14-T06 | FE | Pharmacy › Purchases, Stock, Suppliers | Built (F-14, Feature #86; desktop sign-off, tablet pass later) |
| F-14-T07 | TEST | Stock never negative; expired never sold; AC of CAP-11 (stock) | Built (F-14, Feature #86) |

Scope notes at F-14 (Feature #86, Product Owner decisions of 2026-12-20 and 2026-12-21): (1) **Stock per branch.** Each clinic branch holds its own stock, purchases, adjustments and snapshot; there are no transfers between branches. Stock is counted in the item's sale unit (`units_per_pack` is shown, not applied). Stock moves only through `stock.apply_movement`; a batch's stored quantity equals the sum of its non-historical movements and is never negative (a check constraint is the backstop). (2) **Purchases.** No draft purchases. A saved invoice is never edited: it is cancelled with a reason and entered again, only while no payment allocation or return applies and no outward movement has been made on its batches since (409 `invoice_stock_used`). An invoice keeps its rupee total (grand total to the nearest rupee, half to even, with the round-off shown); a credit period of 0 days gives a due date equal to the invoice date, no credit period gives no due date and never Overdue; an invoice with a total of 0 posts no ledger entry. The State of the branch and of the supplier decides the GST split and is a field on the branch form (decision 13); no active clinic branch answers 422 `branch_required` (the tech spec said 409). (3) **Returns.** A return is valued at average cost per unit, bought and free alike (decision 7892553583, overtaking tech spec decision 11), and exactly to the paisa with no rupee rounding and no round-off (decision 7900908941); the last return of a line takes what is left of it, so a line's returns never exceed its cost. Its credit is applied to its own invoice up to the outstanding and the rest stays on the supplier's account; because the invoice keeps its rupee total, after a full return its own round-off can stay outstanding until a small payment is recorded, or sit on the supplier's account. A return's on-account credit cannot be allocated later (only payments allocate). Returns are not cancelled in F-14. (4) **Payments and ledger.** Supplier payments are recorded here; F-11's day close counts them later. A payment may be applied to several invoices, part or full; the balance stays on account and can be allocated later or the payment cancelled. Return and payment numbers are unique per organisation (as the entry number is) and come from the new series `purchase_return` and `supplier_payment`. (5) **Lists.** Expired batches (expiry before today on the branch clock) are never sold, with no override, and stay visible until cleared by an adjustment or a return. Near expiry uses `pharmacy.expiry_alert_days`. The reorder list shows items at or below their reorder level (items without a level are not listed and are counted); the dead-stock list shows stock with no outward movement for `pharmacy.dead_stock_days`, and a new purchase does not reset the age. (6) **Snapshot.** `python -m app.cli stock-snapshot` runs daily at 00:30, records yesterday's closing stock per branch and batch from the movements, catches up missed days (up to 31) and is safe to run twice; it raises the `low_stock` notice once per branch per day to the pharmacist role. `stock_snapshot` carries a `version` column because the model rules require the shared columns. (7) **Known limits.** A `low_stock` notice that reached nobody leaves no marker, so adding a pharmacist to a long-empty branch can raise one late notice; a `--date` run for a recent day moves the catch-up start forward; two simultaneous invoices that create the same new batches in opposite order can deadlock, one answering 500, with no wrong data; the return dialog lists only the first page of a supplier's invoices (the invoice page still has a Return button per line); a non-numeric invoice address showed the loading state until R3 fixed it. (8) **Screens.** Desktop screens signed off with P1–P13 and 8 further differences (tabs, the invoice detail page, the batch history dialog, the allocate and cancel-payment dialogs) (decision 7899532379); the tablet pass is later. Request shapes are in `purchase_`, `return_`, `payment_` and `adjustment_schemas.py`, not one `schemas.py`. Opening stock and past purchases stay with F-22 (D-37) and dispensing and sales with F-15.

### F-15 Prescriptions, dispensing and pharmacy sales

**Build phase:** N7 · **Capabilities:** CAP-11, CAP-20 · **Depends on:** F-09, F-11, F-14

**Requirements:** REQ-PHA-001 to REQ-PHA-004, REQ-PHA-010

**Done when:** Prescribed lines are dispensed in full or part, billed on the pharmacy bill and returned when needed; walk-in buyers can be sold to.

| Task | Type | Work | Status |
|---|---|---|---|
| F-15-T01 | BE | Prescription with a journey on each line; status pending, part dispensed, dispensed | To do |
| F-15-T02 | BE | Dispense and bill; part dispense keeps the balance pending (REQ-PHA-010) | To do |
| F-15-T03 | BE | Walk-in sale with buyer GSTIN; sales returns with reason; separate pharmacy series (setting) | To do |
| F-15-T04 | PRT | Pharmacy bill, A4 and A5 (§10, print 3) | To do |
| F-15-T05 | FE | Pharmacy › Prescriptions to dispense, Sale, Returns | To do |
| F-15-T06 | TEST | AC of CAP-11 (dispensing) | To do |

### F-16 Follow-ups

**Build phase:** N8 · **Capabilities:** CAP-10 · **Depends on:** F-09, F-08

**Requirements:** REQ-FUP-001 to REQ-FUP-009

**Done when:** Follow-ups appear from consultations and procedures, become overdue after the grace days, and are booked or closed by reception.

| Task | Type | Work | Status |
|---|---|---|---|
| F-16-T01 | BE | Follow-up from consultation, session or journey; calls and outcomes | Built (F-16, Feature #106) |
| F-16-T02 | JOB | Lead-time list and overdue after grace days (settings) | Built (F-16, Feature #106) |
| F-16-T03 | FE | Reception › Follow-ups | Built (F-16, Feature #106) |
| F-16-T04 | TEST | AC of CAP-10 | Built (F-16, Feature #106) |

Scope notes at F-16 (Feature #106, Product Owner–directed path, decisions 7910169204 and 7936606969 of 2026-12-21 and 2026-12-22): (1) **Sources.** A follow-up comes from the doctor's consultation (F-09) or is added by hand (patient, an Active treatment journey while journeys are on, what it is for, due date, an optional note); F-13 adds its session follow-ups to the same list later. Only follow-ups of submitted consultations are listed: the list keeps the last submitted date and treatment while a consultation is reopened, and a new submit updates them and keeps the calls and any booking. One follow-up per consultation stays as F-09 decided. (2) **Lists.** Reception › Follow-ups has the tabs Due, Overdue, Missed appointments (F-08's missed list), Sessions not booked and Closed, with counts, search and paging, at the active branch. Due and Overdue are worked out when read on the branch's calendar from `followups.lead_days` (default 3) and `followups.overdue_grace_days` (default 7), both built. Sessions not booked are Active journeys with a session plan not finished (completed and attended sessions below the plan) and no coming appointment of a type that counts as a session. A closed, merged or inactive patient's follow-ups are not listed. (3) **Booking.** Booking from a follow-up uses F-08's own booking with every rule it has; the appointment takes the follow-up's journey and the follow-up becomes Booked in the same transaction, and two people booking one follow-up at once make one appointment. A reschedule keeps it Booked, a cancel or the close of a missed appointment returns it to the list, a rebook of the missed appointment moves the link, and arrival makes it Done. Booked stays Booked while its appointment is missed; the appointment shows under Missed appointments. Appointments and the visit list show the follow-up an appointment came from (REQ-FUP-006). (4) **Close and reopen.** Reception closes a follow-up without a booking with a reason, keeping who, when and why, and reopens it with a reason from the Closed tab or the journey page. (5) **Calls.** A call is logged with an outcome from the Call outcomes master (Admin › Masters; it starts with No answer, Will call back, Booked, Not interested and Wrong number), an optional next call date and a note, on a follow-up, a missed appointment or a journey with sessions not booked; calls are never edited or deleted, and the lists show the last call and can be ordered by the next call date. (6) **Branch.** A follow-up follows its own branch, as F-08's appointments do, wherever the patient is registered; booking it needs the patient, as F-08's booking does. (7) **Daily notice.** `python -m app.cli followups-overdue` raises one `follow_up_overdue` notice a day per branch to reception with the number of follow-ups that newly became overdue, and none when there are none; the cron hour is on the server's clock (README). (8) **Permissions.** `followups.view` (admin, manager, reception), `followups.manage` (book, calls, close, reopen; admin, reception; booking also needs `appointments.manage`), `followups.create` (add by hand; admin, reception, doctor, procedure staff); §3.2 row unchanged. No new Settings switch. Messages to patients (REQ-FUP-007) stay with F-24, the procedure-session follow-ups with F-13, reports with F-20 and the history load with F-22.

### F-17 Outside diagnostic reports

**Build phase:** N8 · **Capabilities:** CAP-12 · **Depends on:** F-09

**Requirements:** REQ-LAB-001 to REQ-LAB-005

**Done when:** Reports from outside labs are uploaded to the patient and journey and reviewed by the doctor.

| Task | Type | Work | Status |
|---|---|---|---|
| F-17-T01 | BE | External report with files, type, date, links to visit and journey; review status | To do |
| F-17-T02 | FE | Reception › Upload report; Doctor › Reports to review | To do |
| F-17-T03 | TEST | AC of CAP-12 | To do |

### F-18 Centralised patient profile

**Build phase:** N8 · **Capabilities:** CAP-19 · **Depends on:** F-06 to F-17

**Requirements:** Profile sections (§6.19)

**Done when:** Every role reads the patient in one place, overall and per journey, including migrated history and earlier records.

| Task | Type | Work | Status |
|---|---|---|---|
| F-18-T01 | BE | Profile read model: demographics, assessment, journeys, consultations, procedures, prescriptions, reports, photos, appointments, bills | To do |
| F-18-T02 | FE | Patient profile with overall and per-journey views; Earlier records tab (legacy archive) | To do |
| F-18-T03 | TEST | Permission per section; performance with 5 years of data (REQ-NFR-005) | To do |

### F-19 Multi-location consultation

**Build phase:** N9 · **Capabilities:** CAP-15 · **Depends on:** F-02, F-09

**Requirements:** REQ-LOC-001 to REQ-LOC-008

**Done when:** Doctors record consultations at outside locations for their own patient lists, with no billing.

| Task | Type | Work | Status |
|---|---|---|---|
| F-19-T01 | BE | Outside location, outside patient (own number series), outside consultation; never linked to clinic patients | To do |
| F-19-T02 | PRT | Outside consultation note | To do |
| F-19-T03 | FE | Location switcher and outside consultation screens | To do |
| F-19-T04 | TEST | AC of CAP-15; no bill can be raised at an outside location | To do |

### F-20 Dashboards and report catalogue

**Build phase:** N10 · **Capabilities:** CAP-17, CAP-21 · **Depends on:** F-11, F-14, F-15

**Requirements:** REQ-DSH-001 to REQ-DSH-006, REQ-RPT-001 to REQ-RPT-007

**Done when:** Every report of §10 runs with its filters, permission and export, and its totals match the bills; the manager dashboard comes first.

| Task | Type | Work | Status |
|---|---|---|---|
| F-20-T01 | BE | Report framework: date and branch filters, permission per report, Excel and PDF export, background run over the size limit (REQ-RPT-001, REQ-RPT-002, REQ-RPT-006) | To do |
| F-20-T02 | BE | Billing, collections and accounts reports (§10.1) | To do |
| F-20-T03 | BE | GST reports with rate columns from the masters (§10.2, REQ-RPT-007) | To do |
| F-20-T04 | BE | Pharmacy and stock reports (§10.3) | To do |
| F-20-T05 | BE | Patient, clinic activity and dashboard reports (§10.4) and the added reports (§10.5) | To do |
| F-20-T06 | FE | Dashboards per role; manager dashboard (REQ-DSH-006); Admin › Reports | To do |
| F-20-T07 | TEST | Each report total equals the sum of its bills and payments (REQ-RPT-003) | To do |

### F-21 Notifications and activity history

**Build phase:** N10 · **Capabilities:** CAP-18 · **Depends on:** F-01

**Requirements:** REQ-NTF-001, REQ-AUD-001, REQ-AUD-002

**Done when:** Users see in-app notifications; admins search the activity history by date, type and user.

| Task | Type | Work | Status |
|---|---|---|---|
| F-21-T01 | BE | Notification service and bell | Built (F-21, issue #29) |
| F-21-T02 | FE | Admin › Activity history with the activity types of the current application | Built (F-21, issue #29) |
| F-21-T03 | TEST | AC of CAP-18 | Built (F-21, issue #29): AC-NTF-02 with the records of today (branch, user); AC-NTF-01 belongs to F-22 |

### F-22 History migration and reconciliation

**Build phase:** N11 · **Delivery phase:** 2 · **Capabilities:** CAP-23 · **Depends on:** F-05 and every module feature

**Requirements:** REQ-MIG-001, REQ-MIG-103, REQ-MIG-104, REQ-MIG-107, REQ-MIG-109, REQ-MIG-111 to REQ-MIG-114, Appendix A.2

**Done when:** A trial run migrates every table of Appendix A.4 with rows read = migrated + archived + rejected, amounts reconcile per month, and the clinic signs off the trial.

| Task | Type | Work | Status |
|---|---|---|---|
| F-22-T01 | MIG | Patients, visits, case sheets, follow-ups, structured prescriptions | To do |
| F-22-T02 | MIG | Procedures, bills and lines, payments and allocations, opening balances as stored (D-36) | To do |
| F-22-T03 | MIG | Journey linking by rule, with counts for 60, 90, 120 and 180 days (REQ-MIG-113, REQ-MIG-114) | To do |
| F-22-T04 | MIG | Pharmacy sale lines and returns, purchases, batches (expired as is, D-37), stock history, supplier ledger | To do |
| F-22-T05 | MIG | Appointments, documents and files, questionnaire answers, audit history, legacy archive | To do |
| F-22-T06 | MIG | Name mapping for doctors, nurses and users (REQ-MIG-107) | To do |
| F-22-T07 | MIG | Reconciliation report per table and month (REQ-MIG-103, REQ-MIG-104); Admin › Migration screens | To do |
| F-22-T08 | DOC | Cutover runbook: backup, final run, checks, rollback | To do |

### F-23 User acceptance testing and go-live

**Build phase:** N12 · **Delivery phase:** 2 · **Capabilities:** All · **Depends on:** F-01 to F-22

**Requirements:** All Release-1 requirements

**Done when:** The clinic signs off UAT against the requirement IDs and the final migration; the system goes live.

| Task | Type | Work | Status |
|---|---|---|---|
| F-23-T01 | DOC | UAT scripts per capability from the acceptance criteria | To do |
| F-23-T02 | OPS | Production environment in an Indian region, backups, monitoring | To do |
| F-23-T03 | TEST | UAT rounds and defect fixing | To do |
| F-23-T04 | MIG | Final migration at cutover after a backup; reconciliation signed | To do |
| F-23-T05 | DOC | User help guide and training | To do |

### F-24 WhatsApp

**Build phase:** N13 · **Delivery phase:** 2 · **Capabilities:** CAP-14 · **Depends on:** F-08, F-11, F-16

**Requirements:** REQ-WA-001 to REQ-WA-006

**Done when:** Approved templates go out for each message kind switched on, and replies are logged on the patient.

| Task | Type | Work | Status |
|---|---|---|---|
| F-24-T01 | BE | Provider adapter; templates; outbound and inbound messages; API key encrypted | To do |
| F-24-T02 | JOB | Reminders, follow-ups, missed notices, invoices and prescriptions | To do |
| F-24-T03 | FE | Reception › WhatsApp | To do |
| F-24-T04 | TEST | Each kind can be switched off; AC of CAP-14 | To do |

### F-25 Speech-to-text

**Build phase:** After pilot · **Delivery phase:** 2 · **Capabilities:** CAP-06 · **Depends on:** F-09; pilot result (D-10)

**Requirements:** REQ-VOI-005

**Done when:** Doctors dictate in English, Malayalam or Manglish through the provider chosen in Settings.

| Task | Type | Work | Status |
|---|---|---|---|
| F-25-T01 | DOC | Pilot of two providers on 30–50 clinic recordings; choice recorded | To do |
| F-25-T02 | BE | Speech-to-text adapter; provider in Settings; audio not kept by default | To do |
| F-25-T03 | TEST | Text versions and review flag unchanged | To do |

---

## Appendix A. Data from the Current Application

Copied from REN-SRS-NB v1.2 (section numbers inside refer to it). Row counts are from the backup of 2026-11-04. ➕ / "(added)" = field added by this document.

### A.1 Master and settings data

Masters and settings are loaded from the current application's database by the migration (N2 loads them first, N11 reloads them at cutover). The tables below list, for each master, every field the current application holds and where it goes, then the fields this specification adds (shaded). Row counts are from the backup of 4 November 2026.

#### 9.13.1 Organisation, branch and print settings: tbl_Hospital (1)

| Current field | New field | Rule |
|---|---|---|
| projectid | organisation.legacy_id | Key of the single clinic record |
| projectname | organisation.name, branch.name | Shown on screens and printouts |
| photopath | organisation.logo (file_object) | File copied from the current application's folder at cutover |
| projecttype | setting clinic.type | Kept for reference |
| branchcode | branch.code | Prefix of patient numbers (for example TVM); kept so migrated numbers continue |
| address | branch.address | Printed on bills |
| billheader, billheader1 | print_setting.header_line_1, header_line_2 | Printed on every bill, as today |
| billyearprefix | number_series.year_prefix | Financial-year prefix on bill numbers (for example 2026-27) |
| pharmacyseperatebillseries | setting billing.pharmacy_separate_series | Yes / No, as today |
| pharmacygststatus | setting pharmacy.gst_enabled | Yes / No, as today |
| paymentheadmandatory | setting billing.payment_head_required | Yes / No, as today |
| idate, storageingb | legacy archive only | Licence date and storage quota of the old vendor; no meaning in the new system |
| (added) | organisation.gstin, branch.gstin, branch.state_id | GST registration and place of supply |
| (added) | branch.phone, branch.email, branch.drug_licence_numbers | Printed on bills; drug licence numbers on pharmacy bills |
| (added) | branch.kind, branch.time_zone | Clinic branch or outside location (D-32); Asia/Kolkata by default |

#### 9.13.2 Number series: Tbl_Codes (20)

| Current field | New field | Rule |
|---|---|---|
| Ruby_CodeName | number_series.key | PatientId → patient number; BillNo, BillNoCons, BillNoPharma, BillNoConsPharma → bill series per bill category; TransId → receipt; PurchaseCode → purchase entry; PharItemCode → item code; EmpId → employee code. Counters for master codes (BrandCode, UomCode, PlaceCode, StateCode, CountryCode, TradingCategoryCode, TradingSupplierCode, StockCode, LedgerTypeId) are not needed, because the new system generates keys; they are kept in the legacy archive |
| Ruby_CodeValue | number_series.last_number | New numbers continue after it; never lowered |
| branchid | number_series.branch_id | TransId has a row for branch ids 1, 2 and 3; all data belongs to branch 1, so the rows for 2 and 3 are reported and loaded only if the clinic confirms those branches |
| (added) | prefix, pattern, padding, reset_rule | Format in Settings (D-04); reset yearly for bills, never for patients |

#### 9.13.3 Roles and users: tbl_Usertype (15), tbl_Login (14)

| Current field | New field | Rule |
|---|---|---|
| tbl_Usertype.utypeid, utype | role.legacy_id, role.name | Each user type becomes a role and every user keeps the role of their user type (D-38). A "limited" type becomes its own role with fewer permissions |
| (added) | role_permission, role.discount_limit | Permissions start from section 3.1; discount limit per role (D-28) |
| tbl_Login.uid | user.legacy_id |  |
| username, name | user.username, user.full_name |  |
| usertype | user_role | Through the role above |
| status | user.is_active |  |
| photopath | user.photo (file_object) | File copied at cutover |
| lastlog | user.last_sign_in_at | History only |
| docid, docname | user.doctor_id | The doctor this sign-in belongs to; the name is used only to check the link |
| branchid | user_branch |  |
| employeestatus, empid | user.is_employee, user.employee_code |  |
| password | user.password_hash | Stored in plain text in the current application. Hashed one-way during the final run (REQ-MD-006); the plain text is never copied, shown or logged. Change at first sign-in (D-34) |
| (added) | user.email, user.mobile, must_change_password, failed_sign_ins, locked_until | Password change, reset and lockout (TR-SEC) |

#### 9.13.4 Departments: Tbl_Department (5)

| Current field | New field | Rule |
|---|---|---|
| id, department | department.legacy_id, department.name | All five loaded and active (D-38) |
| paymentheadstatus | department.is_payment_head | Used by the payment head report (REQ-DSH-005) |
| (added) | department.code |  |

#### 9.13.5 Doctors and timings: Tbl_Doctor (2), Tbl_AppointmentSettings (5)

| Current field | New field | Rule |
|---|---|---|
| Tbl_Doctor.id | doctor.legacy_id | Doctor profile linked to the doctor's user (tbl_Login.docid) |
| docname, designation | doctor.display_name, doctor.designation |  |
| department | doctor.department_id |  |
| consultationcharge | doctor.consultation_fee | REQ-MST-002 |
| freeconsdays | doctor.free_consultation_days | Free revisit period (REQ-MST-002) |
| regfees, regduration | doctor.registration_fee, doctor.registration_validity_days |  |
| conscomsn, procecomsn | doctor.consultation_commission_pct, doctor.procedure_commission_pct | REQ-MST-002; zero today |
| photopath | doctor.photo (file_object) |  |
| addedby, addedon | created_by, created_at |  |
| branchid | doctor_branch |  |
| (added) | doctor.registration_number, qualification, signature (file_object) | Printed on prescriptions |
| (added) | doctor.slot_minutes | Default 15 (D-07); taken from the schedule's duration where set |
| Tbl_AppointmentSettings.docid, day | doctor_schedule.doctor_id, weekday |  |
| starttime, endtime | doctor_schedule.start_time, end_time | Time part only; the stored date (1 Jan 1900) is a placeholder |
| duration | doctor_schedule.slot_minutes |  |
| branchid | doctor_schedule.branch_id |  |
| (added) | doctor_schedule.location_id, break_start, break_end, valid_from, valid_to | Outside locations (LOC) and breaks |

#### 9.13.6 Treatments, procedures and rates: tbl_Treatment (120)

| Current field | New field | Rule |
|---|---|---|
| tid | procedure_master.legacy_id, code |  |
| tname, tdescription | procedure_master.name, description |  |
| tcost | rate.amount | Current rate, effective from the cutover date |
| type | procedure_master.clinical_type, tax_rate_id | Medical (11) or Cosmetic (109); the tax rate of that type (9.13.7). This is not the treatment category |
| hsncode | procedure_master.hsn_sac | All 120 have one (D-30) |
| duration | procedure_master.duration_minutes |  |
| (deleted treatments) | procedure_master (inactive) | Four treatments deleted in the current application are still named on 43 old procedure lines; each is created inactive from the line's name, rate and HSN, so history links |
| (added) | treatment_category_id | Proposed by the migration from the list below; confirmed by the clinic on the master review (DM-Q-04) |
| (added) | procedure_master.is_clinical | Off for the three entries that record money rather than treatment (a pending-amount entry and two advance entries, 143 old lines): they stay billable, but never form journeys or count as procedures |
| (added) | default_sessions, consent_required, consent_form_id, photos_required, required_details | REQ-PEX-009, D-14, D-29 |
| (added) | payment_before_queue (override), package options, room, machine | REQ-PRC-007, REQ-PRC-008 |

Treatment category is a field this specification adds. It groups treatments that are chosen, consented, reported and followed up in the same way. It is different from the current application's type (Medical or Cosmetic), which decides the tax rate and is kept as the clinical type. For example, CO2 laser and upper-lip laser are both Cosmetic, but one is in Laser skin treatments and the other in Laser hair reduction. The category is used in four places: (1) the treatment picker in consultation and procedure confirmation is grouped by category; (2) a journey takes its category from its treatment, and the patient profile groups journeys by it; (3) the reports and the manager's dashboard show revenue and procedures by category (9.17); (4) category-level defaults (consent form, photos required, default sessions) are copied to new treatments of that category.

Proposed categories, with examples from the current treatment master. The migration assigns each of the 120 treatments by this list; the clinic confirms or changes it on the master review (DM-Q-04).

| Proposed category | Examples from the treatment master |
|---|---|
| ➕ Laser hair reduction | Upper lip laser, under-arm laser, full body laser, half face laser |
| ➕ Laser skin treatments | CO2 laser, photo facial, pigmentation laser, tattoo removal |
| ➕ Peels | Yellow peel, melasma peel, carbon peel, cosmelan peel |
| ➕ Facials | Hydra facial, oxygeneo facial, Korean facial, vampire facial |
| ➕ Injectables | Botox, filler, skin booster, glutathione |
| ➕ Hair restoration | GFC, PRP, exosome hair therapy, hair transplant, scalp micro-pigmentation |
| ➕ Skin procedures | Micro-needling, MNRF, HIFU, cauterization, thread lift |
| ➕ Surgical procedures | Blepharoplasty, alarplasty, buccal fat removal, scar revision |
| ➕ Weight management | Fat-loss injections (Medical type) |
| ➕ Tests | Blood test, thyroid profile, vitamin D3 |
| ➕ Other services | Head wash, spa |
| ➕ Not a treatment (money entries) | The pending-amount and advance entries: is_clinical off, no journeys |

#### 9.13.7 Tax: Tbl_Tax (3), Tbl_GSTper (10)

| Current field | New field | Rule |
|---|---|---|
| Tbl_Tax.id, taxtype | tax_rate.legacy_id, tax_rate.name | Medical, Cosmetic and a cess type |
| cgstper, sgstper | tax_rate.cgst_pct, sgst_pct |  |
| status, addedby, addedon | is_active, created_by, created_at | The cess type is loaded inactive: it is kept for the old bills that carry cess; new bills have no cess |
| Tbl_GSTper.id, gstpercent, status | gst_rate.legacy_id, percent, is_active | The list of GST rates offered on items; a value that is not a valid GST rate is loaded inactive and reported (REQ-MD-003) |
| (added) | tax_rate.igst_pct, is_cess, valid_from, valid_to | Purchases from other states; rate changes by date |

#### 9.13.8 Referral, discounts and enquiry sources: tbl_Agent (12), tbl_CorporateDiscount (2), tbl_Enqsource (2)

| Current field | New field | Rule |
|---|---|---|
| tbl_Agent.id, name, agenttype | referral_agent.legacy_id, name, agent_type |  |
| address, contactno, contactperson, email, website | address, phone, contact_person, email, website |  |
| compercent, amtper | commission_type, commission_value | Percent or fixed amount |
| status | is_active |  |
| tbl_CorporateDiscount.corporateid, corporatename | corporate_discount.legacy_id, name | Discount scheme chosen on procedure lines |
| discountpercent, doneby, doneon, status | percent, created_by, created_at, is_active |  |
| tbl_Enqsource.enqsourceid, enqsourcename | enquiry_source.legacy_id, name |  |
| Tbl_Patient.reference (distinct values) | enquiry_source or referral_agent | Each value is mapped on the master review to a source or an agent; the rest go to "Other" with the text kept (REG) |
| (added) | enquiry_source values Walk-in, Phone, Website, WhatsApp, Other | Added only when not already present (section 4.2) |

#### 9.13.9 Clinical masters: Tbl_VitalMaster (6), Tbl_Diagnosis (2), Tbl_DocumentType (7), Tbl_Questionnaire (25), tbl_LabCategory (1), tbl_Labtest (1)

| Current field | New field | Rule |
|---|---|---|
| Tbl_VitalMaster.id, vital, uom | clinical_field.legacy_id, label, unit | Vitals on the consultation (CON) |
| status, addedby | is_active, created_by |  |
| (added) | clinical_field.field_type, normal_range, sort_order, required |  |
| Tbl_Diagnosis.did, dname, status | diagnosis_keyword.legacy_id, name, is_active | Keyword master with inline add (CON) |
| Tbl_DocumentType.id, doctype, typefor | document_type.legacy_id, name, applies_to |  |
| Tbl_Questionnaire.qid, question | checklist_question.legacy_id, text | Version 1 of the reception intake template (REQ-ASM-003, D-27); questions in the order of their keys. Built in F-07-T03 |
| type | checklist_question.kind | Selective → single choice; descriptive → free text; any other value → free text, listed for review |
| Tbl_QuestionnaireAnswers.qid, answer (distinct values of choice questions only) | checklist_option.label | Options of the choice questions: the distinct past answers of each question, read by question key and value only, in alphabetical order. A choice question with no recorded answer is listed and blocks the master-review sign-off until the clinic enters options in Settings › Checklists |
| tbl_LabCategory.id, category | investigation_category.legacy_id, name |  |
| tbl_Labtest.testid, testname, description | investigation_master.legacy_id, name, description | Investigation master (REQ-MST-005) |
| labamount, billingamount | cost, rate |  |
| normalvalue, category | reference_range, investigation_category_id |  |
| doneby, doneon, status | created_by, created_at, is_active |  |

#### 9.13.10 Pharmacy masters: Tbl_Item (274), Tbl_ItemRate (274), Tbl_TradingCategory (44), Tbl_Brand (70), Tbl_Uom (7), Tbl_Shelf (3), Tbl_Drug (7), tbl_Category (1), tbl_Material (36)

| Current field | New field | Rule |
|---|---|---|
| Tbl_Item.Ruby_ItemCode | medicine.legacy_id, item_code | Code kept, so staff find items as today |
| Ruby_ItemName | medicine.name |  |
| Ruby_CategoryCode, Ruby_BrandCode | item_category_id, item_brand_id |  |
| Ruby_UomCode, purchaseuom, noinstrips | sale_unit_id, purchase_unit_id, units_per_pack | For example a strip of 10 tablets |
| Ruby_ReorderQuantity | reorder_level | Low-stock alert |
| Ruby_SalesMargin | sales_margin_pct | Default selling price from cost |
| Ruby_PurchaseRate | last_purchase_rate |  |
| Ruby_Hsncode, Ruby_Gstper | hsn_code, gst_rate_id |  |
| Ruby_BarCode | barcode |  |
| Ruby_HiddenStatus | is_active | Hidden → inactive |
| drugname | generic_name_id | Matched to the generic name master; unmatched text kept |
| pattern, noofdays, notes | default_dosage, default_days, notes | Prescription defaults |
| shelfno | shelf_id |  |
| Ruby_DoneBy, Ruby_TimeStamp | created_by, created_at |  |
| Tbl_ItemRate.Ruby_ItemId, Ruby_Rate | checked against last_purchase_rate | Same value as Ruby_PurchaseRate on all 274 rows (checked); a difference in the final copy is reported |
| Tbl_TradingCategory, Tbl_Brand, Tbl_Uom (code, name, done by, time) | item_category, item_brand, unit (legacy_id, name, created_by, created_at) |  |
| Tbl_Shelf.id, shelfno, addedby, addedon, status | shelf.legacy_id, name, created_by, created_at, is_active |  |
| Tbl_Drug.id, dname, status | generic_name.legacy_id, name, is_active |  |
| tbl_Category.catid, catname | item_category (merged) | One value, CREAM, used by no item (checked): items use Tbl_TradingCategory, which has CREAM too. Merged into that category; the mapping is recorded |
| tbl_Material (matid, matname, matuom, matrate, matbrand, dates, status, avqty) | medicine (kind Consumable, inactive) | A consumables list from 2016, not linked to any sale or purchase (checked); loaded inactive so nothing is lost |
| (added) | medicine.kind, schedule, prescription_required | Medicine, consumable or retail; Schedule H, H1 or X needs a prescription |
| (added) | medicine.min_stock, max_discount_pct |  |

#### 9.13.11 Suppliers and places: Tbl_TradingSupplier (49), Tbl_Place (28), Tbl_State (7), Tbl_Country (1), Tbl_City (1)

| Current field | New field | Rule |
|---|---|---|
| Ruby_TradingSupplierCode | supplier.legacy_id, code |  |
| Ruby_SupplierName, Ruby_Type, Ruby_LedgerName | supplier.name, supplier_type, ledger_name | Ledger name used in the accounts export |
| Ruby_Address, Ruby_PlaceCode, Ruby_StateCode, Ruby_CountryCode | address, place_id, state_id, country_id | State decides CGST + SGST or IGST on purchases |
| Ruby_Phone, Ruby_EmailId | phone, email |  |
| Ruby_ContactPerson, Ruby_ContactPersonMobNo | contact_person, contact_mobile |  |
| Ruby_CreditPeriod | credit_days |  |
| Ruby_Gstinno, Ruby_Panno | gstin, pan |  |
| Ruby_Cstno, Ruby_Tinno | old_tax_numbers | Pre-GST numbers, kept for reference |
| Ruby_CustomerStatus, Ruby_CustomerCode | is_also_customer, customer_code |  |
| outstandingamt | checked against supplier_ledger | Compared with the balance from migrated purchases and payments (9.14.11) |
| Ruby_DoneBy, Ruby_TimeStamp | created_by, created_at |  |
| (added) | supplier.drug_licence_number, bank_details |  |
| Tbl_Place, Tbl_State, Tbl_Country, Tbl_City (code, name, time) | place, state, country, lookup city |  |
| (added) | state.gst_state_code | For example 32 for Kerala; GST returns |

#### 9.13.12 Expense heads, messages and integrations: tbl_ExpenseHead (1), tbl_CommunicationSettings (8), Tbl_ApiSettings (1)

| Current field | New field | Rule |
|---|---|---|
| tbl_ExpenseHead.id, head, type, branchid | expense_head.legacy_id, name, type, branch_id | Petty expense entry |
| outstandingamt | expense_head opening balance | Only after the clinic confirms it |
| tbl_CommunicationSettings type clinicname, frontdeskno, appemail, msgcopyno | setting messages.clinic_name, front_desk_number, sender_email, copy_number |  |
| type of the four appointment templates | message_template (scheduled, rescheduled, cancelled, reminder) | Provider template IDs kept; texts reviewed at the WhatsApp stage |
| value, status, branchid | value, is_active, branch_id |  |
| Tbl_ApiSettings.type, apiurl | integration_setting.provider, endpoint | WhatsApp; confirmed at the WhatsApp stage (D-21) |
| enable | integration_setting.enabled | Loaded as off |
| apikey | integration_setting.api_key (encrypted) | Encrypted, shown masked, never logged (REQ-MD-006, REQ-DM-010) |

#### 9.13.13 Masters with no source in the current application

| Master | How it is filled |
|---|---|
| Payment modes | Distinct values of Tbl_PaymentDetails.mode (Cash, Card, UPI, Cheque); NIL is a bill posting, not a mode |
| Genders, bill categories, appointment types, purchase types | Distinct values in the transactions (REQ-MD-005), mapped on the master review |
| Treatment categories | Proposed list in 9.13.6, assigned to each treatment by the migration; the clinic confirms (DM-Q-04) |
| Concerns and areas of concern (initial assessment) | New masters; no starting list is seeded, the clinic enters its own values (F-07) |
| Consent form texts | From the clinic (open item in 7.4) |
| Permissions per role | Section 3.1 as the start; reviewed with the clinic |
| Holidays | Entered by the clinic; the current application's holiday table is empty |
| Settings (limits, intervals, switches) | Defaults stated in section 4 until the clinic changes them |

### A.2 Transaction and history data

All history is migrated (D-23). For each table that holds transactions, every column is listed with where it goes. "Derived" means the new system calculates the value, and the migration compares the calculated value with the stored one and reports differences. "Archive" means the value is kept in the read-only legacy archive (REQ-DM-007) and shown under Earlier records.

#### 9.14.1 Patients: Tbl_Patient (4,475)

| Current field | New field | Rule |
|---|---|---|
| id, pid | patient.legacy_id, patient_number | Patient number kept exactly (D-04); one malformed number is listed for correction |
| pname | patient.full_name, title | A leading title (Mr, Mrs, Ms, Dr) moves to title |
| gender | gender | Through the gender master; empty → Not stated |
| dob, dobvalidstatus | date_of_birth, dob_is_estimated | Most dates of birth were worked out from age; the flag keeps that |
| age | derived | From the date of birth; the old text is archived |
| mobile, phone | mobile, alternate_phone | Normalised to +91 and 10 digits; values that cannot be normalised are kept as entered and listed |
| email, address, country | email, address, country_id |  |
| comments | notes |  |
| reference | enquiry_source_id, referral_agent_id, referral_other | Through the reviewed mapping (9.13.8) |
| initialvisit | first_visit_date | Kept: for some patients it is earlier than the first recorded visit |
| timesvisited, lastarrtime | derived | From migrated visits; compared and reported |
| outstandingamt | patient_ledger opening balance | The stored figure is carried as the patient's opening balance at cutover (D-36). Migrated bills and payments are history and do not change it; bills unpaid in the current application are shown as settled into that opening balance |
| addedby, addedon | created_by, registered_at | User matched by name (REQ-MIG-107) |
| status | is_active | Deleted → inactive, kept |
| branchid | branch_id |  |
| dentitiontype, partnerpid | archive | Empty in every row (dental, partner link) |
| (added) | see section 4.2 | Emergency contact, occupation, preferred language, allergies, WhatsApp consent and the other registration fields; empty for migrated patients |

> Duplicates: 207 mobile numbers are shared by two or more patients (families or duplicates). They are never merged by the migration; a duplicate list goes to the clinic. 1,339 patients added in 2023 have no visit or bill; they are migrated like every other patient.

#### 9.14.2 Visits and consultations: Tbl_Consultation (14,074)

| Current field | New field | Rule |
|---|---|---|
| cid | consultation.legacy_id |  |
| opno | visit.visit_number | OP number kept |
| pid, docid, department, branchid | patient_id, doctor_id, department_id, branch_id |  |
| reason | visit.reason |  |
| constype | visit.kind | Medical or Cosmetic |
| consultationcharge, regfees | bill_line (consultation fee, registration fee) | Amounts live on the consultation bill |
| sgstper, cgstper, sgstamt, cgstamt, totgstamt, finalamtaftrtax, cessper, cessamt | derived from the bill | Compared with the linked bill and reported |
| billid | visit.bill_id |  |
| consaddedby, consaddedon | created_by, created_at |  |
| pname, docname | derived | Checked against the patient and doctor; not stored again |
| ipstatus | archive | No in-patient module in this phase |

#### 9.14.3 Case sheets and follow-ups: Tbl_TreatmentHistory (11,707)

| Current field | New field | Rule |
|---|---|---|
| id, pid, treatmentdate | consultation (case sheet) legacy_id, patient_id, date | Linked to the patient's visit of that date; a case sheet with no visit that day stays a stand-alone case sheet |
| doctor | doctor_id | Matched by name; unmatched name kept as text |
| findings, diagnosis | findings, diagnosis_text | Diagnosis keywords linked where the text matches the master |
| treatment | treatment_advised |  |
| investigations | investigations_advised |  |
| prescription, prescriptionstatus | prescription.legacy_text, prescription.status | Prescriptions were free text; the pharmacy status (Pending, Dispensed) is kept |
| pcomments | consultation.patient_comment |  |
| nextfollowupdate | follow_up.due_date | 1 Jan 1900 = no follow-up. A date after cutover opens a live follow-up; earlier ones are closed history |
| followupvisitstatus, followupvisitdate, fupcomments | follow_up.status, visited_on, comment |  |
| addedby, addedon, branchid | created_by, created_at, branch_id |  |
| lastvisited, timesvisited, pname | derived | From visits and the patient |
| teethid, teethbtnid, teethimage | archive | Dental fields, empty in every row (checked) |

> Treatment journeys: the current application has no journeys. The migration builds them from the procedures done, by the rule in REQ-MIG-113 (D-35), and links case sheets, follow-ups, prescriptions and bill lines to them.

#### 9.14.4 Structured prescriptions: Tbl_TreatmentPrescription (25)

| Current field | New field | Rule |
|---|---|---|
| id, trhistoryid, pid | prescription_line.legacy_id, prescription_id, patient |  |
| itemcode, itemname | medicine_id, name snapshot |  |
| unit, dosage, days, quantity, remarks | unit, dosage, days, quantity, instructions |  |
| batchno, status, addeddate | dispensed batch, status, created_at |  |

#### 9.14.5 Procedures done: Tbl_OPTreatment (9,593)

| Current field | New field | Rule |
|---|---|---|
| id, opno, pid, billid | procedure.legacy_id, visit_id, patient_id, bill_line | One procedure and its bill line |
| tid, tname, type, hsncode | procedure_master_id, name snapshot, kind, hsn_sac snapshot | Deleted treatments → inactive masters (9.13.6) |
| docid, nurse | doctor_id, assisted_by | Nurse is stored as a name on every line: matched to staff (REQ-MIG-107) |
| rate, discamt, aftrdiscount, total | bill_line.rate, discount, net, total |  |
| gstper, gstamt, cgstper, sgstper, cgstamt, sgstamt | bill_line tax fields |  |
| corpdisname, corpdisper | corporate_discount_id, corporate_discount_pct |  |
| status | procedure.status | Active → Completed; CANCELLED → Cancelled |
| comments | procedure.notes |  |
| doneby, doneon, branchid | created_by, performed_at, branch_id |  |
| (added) | procedure.journey_id, session_number | Built by REQ-MIG-113 |

#### 9.14.6 Bills: Tbl_PatientBills (34,548), Tbl_PatientBillsConsumables (1)

| Current field | New field | Rule |
|---|---|---|
| billid, autoid | bill.bill_number, legacy_id | Bill numbers kept exactly and unique |
| opno, pid, docid, docname | visit_id, patient_id, doctor_id | Doctor name only checked |
| billdate, billtype | bill_date, category | Consultation, Procedure, Pharmacy; the consumables table → Consumables |
| totamt, disper, discamt, taxablamt, finalamt | gross, discount_pct, discount, taxable, net_total |  |
| sgstper, cgstper, sgstamt, cgstamt, totgstamt | tax fields |  |
| cessper, cessamt | cess_pct, cess_amount | Kept on old bills only |
| pmode | status | UNSETTLED → unpaid or part-paid by the payments actually received; CANCELLED → Cancelled; MULTIPLE → several payments. A mode name is not a status |
| settledby, settledon | settled_by, settled_at |  |
| nurse, addedby, addedon, branchid | assisted_by, created_by, created_at, branch_id |  |
| pmodedata | archive | Payment detail text |
| paymentheadid | archive | Zero on every row |

> Pharmacy bills take their totals from their lines, where GST is included. 610 pharmacy bills whose stored total differs from their lines are listed in the trial report for the clinic.

#### 9.14.7 Pharmacy sale lines and returns: Tbl_SalesBillDetails (29,327), Tbl_SalesReturnHistory (45)

| Current field | New field | Rule |
|---|---|---|
| id, billid, opno, pid | bill_line.legacy_id, bill_id, visit, patient |  |
| itemcode, itemname, hsncode | medicine_id, name snapshot, hsn snapshot |  |
| batchno, expiry | medicine_batch_id, expiry snapshot |  |
| unitrate, quantity, totalrate, gstper, gstamt, totamount | rate, quantity, amount, gst_pct, gst_amount, total |  |
| status, returnstatus | status, returned |  |
| saleson, nurse, branchid | sold_at, assisted_by, branch_id | Also a historical stock movement (sale) |
| Tbl_SalesReturnHistory: id, billno, itemcode, itemname, batchno | sale_return.legacy_id, bill, medicine, batch |  |
| quantity, returnqty, returnreason | sold_quantity, return_quantity, reason |  |
| returnedon, returnedby, branchid | returned_at, returned_by, branch_id | Also a historical stock movement (return) |

#### 9.14.8 Payments: Tbl_PaymentDetails (51,124)

| Current field | New field | Rule |
|---|---|---|
| type | patient or supplier side | Patient (50,058) → payment and patient_ledger; Supplier (1,066) → supplier_payment |
| transtype | entry kind | Bill (mode NIL) → patient_ledger charge entry, not money; BillSettle → payment; PaymentEntry → payment on account |
| id, transid | legacy_id, receipt_number |  |
| patsupid, billno, invoicenos | patient_id or supplier_id, payment_allocation | One supplier payment can settle several purchase bills |
| paymentdate, credit, debit | paid_at, amount, direction |  |
| mode | payment_mode_id | Through the payment mode master |
| cardno | reference | No full card number was found; if one appears, only the last four digits are kept |
| description, settlementstatus, docid | notes, settlement_status, doctor_id | Doctor for doctor-wise collections |
| status | status | Deleted (1,622) → reversed, kept with the reversal |
| doneby, doneon, branchid | created_by, created_at, branch_id |  |

#### 9.14.9 Purchases: Tbl_Purchase (1,273), Tbl_PurchaseDetails (2,434)

| Current field | New field | Rule |
|---|---|---|
| Ruby_PurchaseCode, Ruby_SupplierCode | supplier_invoice.legacy_id, supplier_id |  |
| Ruby_BillNo, Ruby_DateOfPurchase, Ruby_DeliveryNo, Ruby_DeliveryDate | invoice_number, invoice_date, delivery_number, delivery_date |  |
| Ruby_Total, Ruby_Charge, Ruby_Discount, supplierdiscountper, Ruby_Totgst, Ruby_GrandTotal | subtotal, freight, discount, discount_pct, gst, grand_total |  |
| Ruby_PaymentMode, Ruby_AmountPaid, Ruby_BalanceAmount | payment_terms, amount_paid, balance | Almost all purchases are on credit; balance checked against supplier payments |
| Ruby_Status, Ruby_LedgerStatus, purchasetype | status, ledger_status, purchase_type | Cancelled kept; For sale or Consumables |
| Ruby_DoneBy, Ruby_DoneOn, branchid | created_by, created_at, branch_id |  |
| Tbl_PurchaseDetails: Ruby_PurchaseCode, Ruby_ItemCode | supplier_invoice_line: invoice, medicine | Lines of 11 deleted items → inactive items from the line |
| Ruby_BatchNo, Ruby_ExpiryDate, Ruby_Mrp | batch_number, expiry, mrp |  |
| Ruby_Rate, Ruby_Quantity, Packing, StripsQty | rate, quantity, pack_qty, units_qty |  |
| Ruby_Disper, Rateafterdis, Ruby_Gstper, Ruby_Gstamt, Ruby_Amount | discount_pct, net_rate, gst_pct, gst_amount, amount |  |
| purchasetype, branchid | purchase_type, branch_id |  |

#### 9.14.10 Batches and stock: Tbl_Godown (1,459), Tbl_EditStockHistory (510), Tbl_StockHistory (22,003)

| Current field | New field | Rule |
|---|---|---|
| Ruby_PurchaseCode, Ruby_ItemCode, Ruby_BatchNo | medicine_batch: supplier_invoice, medicine, batch_number | Batches of 9 deleted items → inactive items |
| Ruby_Quantity, Ruby_RemainingQuantity | received_qty, remaining_qty (as in the current application) | Opening stock = physical count at cutover; the difference is an opening adjustment with a reason |
| Ruby_Rate, Ruby_Mrp, Ruby_ExpiryDate | cost, mrp, expiry |  |
| Ruby_DoneBy, Ruby_DoneOn, branchid | created_by, created_at, branch_id |  |
| Tbl_EditStockHistory (all columns) | stock_movement (adjustment, historical) | Item, batch, old and new quantity, who and when; history only, does not change today's balance |
| Tbl_StockHistory (all columns) | stock_snapshot | Daily stock quantity and value per item; used for reports of earlier dates |

> Stock rules at cutover: 73 batches hold more than was received (direct edits); the physical count decides the opening stock. The 21 expired batches that still hold stock are migrated as they are, with no write-off (D-37): marked expired, blocked from sale, and listed on the expiry report until the clinic disposes of them through a normal stock adjustment.

#### 9.14.11 Supplier ledger: Tbl_SupplierCreditDetails (3,008)

| Current field | New field | Rule |
|---|---|---|
| Ruby_Date, Ruby_SupplierCode, Ruby_PurchaseCode | supplier_ledger: date, supplier_id, supplier_invoice | Entries from 2017 to 2023 |
| Ruby_TotalAmount, Ruby_CreditType, Ruby_Credit, Ruby_Debit, branchid | amount, entry_type, credit, debit, branch_id |  |

> Each supplier's balance at cutover is calculated from the ledger, purchases and supplier payments, compared with the stored supplier outstanding, and confirmed by the clinic before go-live.

#### 9.14.12 Other history

| Current table (rows) | Destination | Rule |
|---|---|---|
| Tbl_AppointmentEntry (19) | appointment | All rows: past ones with their final status, future ones live. Dates and times stored as text are parsed; booking details of an unregistered caller kept on the appointment |
| Tbl_AppointmentRescheduledHistory (1) | appointment_status_event | Old and new date, reason, who and when |
| Tbl_WalkInPatient (15) | walk_in_buyer | Name, age, gender, contact, linked walk-in sale bills |
| Tbl_PatientDocument (16) | patient_document, file_object | Files copied from the current application's folder at cutover; a missing file is listed |
| Tbl_QuestionnaireAnswers (25) | assessment, assessment_version, assessment_answer | Against version 1 of the assessment template; F-22 loads them. F-07 reads only the distinct values of the choice questions' answers, to make their options (§9.13.9) |
| Tbl_History (2,680) | audit_log | Read-only entries marked as migrated |
| tbl_Enquiry (1), tbl_Followups (2), tbl_Task (2) | legacy_record | No enquiry module in this phase |
| Tbl_Ip (1) | legacy_record | In-patient care is out of scope |
| Tbl_EmbryoTransfer (1) | legacy_record | Not a module of this clinic |
| tbl_Investigations (11,718) | legacy_record | Every value field is empty in every row (checked 10 December 2026); keys kept. A value found in the final copy is mapped before the final run |
| Sheet1$ (1,896) | legacy_record | A contact list imported into the database in 2023; compared with patients and the differences reported |

### A.3 Known data findings and items to confirm

#### Known data findings (backup of 4 November 2026)

| Finding | Count | Rule |
|---|---|---|
| tbl_Login has no password column in the staged copy | 14 users | The staged copy was made without passwords. Trial loads (F-05) bring users in with no usable password; the final run reads passwords from the current application's database and hashes them as they are read (REQ-MD-006) |
| Mobile number shared by two or more patients | 207 numbers | Never merged by the migration; duplicate list to the clinic |
| Mobile numbers empty or not 10 digits | 14 | Kept as entered and listed |
| Malformed patient number | 1 | Corrected by hand before the final run |
| Patients with no visit or bill | 1,342 | Migrated |
| Procedure lines naming deleted treatments | 43 (4 treatments) | Inactive legacy masters |
| Purchase lines and batches naming deleted items | 11 and 9 | Inactive legacy items |
| Pharmacy bills whose total differs from their lines | 610 | Total from lines; listed |
| Patient outstanding: stored vs recalculated | ₹53.4 lakh vs ₹67.5 lakh | Stored figure carried (D-36) |
| Batches holding more than received | 73 | Physical count decides |
| Expired batches holding stock | 21 | Migrated as is, blocked from sale (D-37) |
| Deleted payments | 1,622 | Migrated as reversed |
| Passwords stored in plain text | 14 users | Hashed one-way; changed at first sign-in (D-34) |
| Treatment master entries that record money, not treatment | 3 entries, 143 lines | Kept billable; no journeys (9.13.6) |
| tbl_Category not used by any item | 1 value | Merged into the item category of the same name |
| Journeys built from 9,407 procedure lines (1,915 patients), gap 90 days | about 5,600 | Gap 60: 6,077 · 120: 5,343 · 180: 5,097 (REQ-MIG-114) |
| Case sheets: session that day / within a journey period / general care | 6,606 / 1,826 / 3,275 | REQ-MIG-113 |

#### Items to confirm with the clinic

| ID | Item | Status |
|---|---|---|
| DM-Q-01 | How migrated history forms treatment journeys | Closed by D-35 (REQ-MIG-113) |
| DM-Q-02 | Patient outstanding before go-live | Closed by D-36 |
| DM-Q-03 | Expired stock at cutover | Closed by D-37 |
| DM-Q-04 | The treatment category of each treatment: the clinic confirms the proposed list and assignment (9.13.6) | Open: master review |
| DM-Q-05 | Departments and the roles of migrated users | Closed by D-38 |

### A.4 Every table of the current application

The current application's database has 130 tables (backup of 4 November 2026): 65 hold business data, 54 are empty and 11 belong to its sign-in framework. Every table with data has a destination below; none is dropped. The list is checked again at every migration run (REQ-MIG-101).

| Table | Rows | Destination | Section |
|---|---|---|---|
| tbl_Hospital | 1 | organisation, branch, print_setting, setting | 9.13.1 |
| Tbl_Codes | 20 | number_series | 9.13.2 |
| tbl_Usertype | 15 | role | 9.13.3 |
| tbl_Login | 14 | user (password hashed), user_role, user_branch | 9.13.3 |
| Tbl_Department | 5 | department | 9.13.4 |
| Tbl_Doctor | 2 | doctor | 9.13.5 |
| Tbl_AppointmentSettings | 5 | doctor_schedule | 9.13.5 |
| tbl_Treatment | 120 | procedure_master, rate | 9.13.6 |
| Tbl_Tax | 3 | tax_rate | 9.13.7 |
| Tbl_GSTper | 10 | gst_rate | 9.13.7 |
| tbl_Agent | 12 | referral_agent | 9.13.8 |
| tbl_CorporateDiscount | 2 | corporate_discount | 9.13.8 |
| tbl_Enqsource | 2 | enquiry_source | 9.13.8 |
| Tbl_VitalMaster | 6 | clinical_field | 9.13.9 |
| Tbl_Diagnosis | 2 | diagnosis_keyword | 9.13.9 |
| Tbl_DocumentType | 7 | document_type | 9.13.9 |
| Tbl_Questionnaire | 25 | checklist_template, checklist_question | 9.13.9 |
| tbl_LabCategory | 1 | investigation_category | 9.13.9 |
| tbl_Labtest | 1 | investigation_master | 9.13.9 |
| Tbl_Item | 274 | medicine | 9.13.10 |
| Tbl_ItemRate | 274 | checked against medicine | 9.13.10 |
| Tbl_TradingCategory | 44 | item_category | 9.13.10 |
| Tbl_Brand | 70 | item_brand | 9.13.10 |
| Tbl_Uom | 7 | unit | 9.13.10 |
| Tbl_Shelf | 3 | shelf | 9.13.10 |
| Tbl_Drug | 7 | generic_name | 9.13.10 |
| tbl_Category | 1 | item_category (merged) | 9.13.10 |
| tbl_Material | 36 | medicine (inactive consumables) | 9.13.10 |
| Tbl_TradingSupplier | 49 | supplier | 9.13.11 |
| Tbl_Place | 28 | place | 9.13.11 |
| Tbl_State | 7 | state | 9.13.11 |
| Tbl_Country | 1 | country | 9.13.11 |
| Tbl_City | 1 | lookup (city) | 9.13.11 |
| tbl_ExpenseHead | 1 | expense_head | 9.13.12 |
| tbl_CommunicationSettings | 8 | setting, message_template | 9.13.12 |
| Tbl_ApiSettings | 1 | integration_setting (key encrypted) | 9.13.12 |
| Tbl_Patient | 4,475 | patient | 9.14.1 |
| Tbl_Consultation | 14,074 | visit, consultation | 9.14.2 |
| Tbl_TreatmentHistory | 11,707 | consultation (case sheet), follow_up, prescription | 9.14.3 |
| Tbl_TreatmentPrescription | 25 | prescription_line | 9.14.4 |
| Tbl_OPTreatment | 9,593 | procedure, bill_line, treatment_journey | 9.14.5 |
| Tbl_PatientBills | 34,548 | bill | 9.14.6 |
| Tbl_PatientBillsConsumables | 1 | bill (Consumables) | 9.14.6 |
| Tbl_SalesBillDetails | 29,327 | bill_line, stock_movement | 9.14.7 |
| Tbl_SalesReturnHistory | 45 | sale_return, stock_movement | 9.14.7 |
| Tbl_PaymentDetails | 51,124 | payment, patient_ledger, supplier_payment, payment_allocation | 9.14.8 |
| Tbl_Purchase | 1,273 | supplier_invoice | 9.14.9 |
| Tbl_PurchaseDetails | 2,434 | supplier_invoice_line | 9.14.9 |
| Tbl_Godown | 1,459 | medicine_batch | 9.14.10 |
| Tbl_EditStockHistory | 510 | stock_movement (historical) | 9.14.10 |
| Tbl_StockHistory | 22,003 | stock_snapshot | 9.14.10 |
| Tbl_SupplierCreditDetails | 3,008 | supplier_ledger | 9.14.11 |
| Tbl_AppointmentEntry | 19 | appointment | 9.14.12 |
| Tbl_AppointmentRescheduledHistory | 1 | appointment_status_event | 9.14.12 |
| Tbl_WalkInPatient | 15 | walk_in_buyer | 9.14.12 |
| Tbl_PatientDocument | 16 | patient_document, file_object | 9.14.12 |
| Tbl_QuestionnaireAnswers | 25 | assessment, assessment_answer | 9.14.12 |
| Tbl_History | 2,680 | audit_log | 9.14.12 |
| tbl_Enquiry | 1 | legacy_record | 9.14.12 |
| tbl_Followups | 2 | legacy_record | 9.14.12 |
| tbl_Task | 2 | legacy_record | 9.14.12 |
| Tbl_Ip | 1 | legacy_record | 9.14.12 |
| Tbl_EmbryoTransfer | 1 | legacy_record | 9.14.12 |
| tbl_Investigations | 11,718 | legacy_record | 9.14.12 |
| Sheet1$ | 1,896 | legacy_record | 9.14.12 |

#### Empty tables (54)

No rows on 4 November 2026, so nothing to migrate. If any of them holds rows in the final copy, the run stops until it is mapped (REQ-MIG-101): Tbl_AssetCategory, tbl_AssetItems, tbl_AssetStock, tbl_AssetStockAdjustment, tbl_AssetStockTransfer, tbl_BlockHistory, tbl_Booking, tbl_CancelBooking, tbl_CheckIn, tbl_CheckInDetails, tbl_CheckOutBill, tbl_CheckOutBillDetails, Tbl_CounsellorComments, Tbl_CreditSupplier, Tbl_Cycle, Tbl_CycleDetails, Tbl_DiagnosisDental, tbl_Discount, Tbl_EmbryoTransferDetails, Tbl_Employee, Tbl_EmployeeDocument, tbl_ExtraBed, tbl_ExtraBill, tbl_GuestPayment, Tbl_Holiday, tbl_Indentdetails, tbl_Indentstatus, Tbl_IPExamination, Tbl_IPInvestigations, Tbl_IPPacdetails, Tbl_IPPersonalRecords, Tbl_IPPreSurgeryQuestionnaire, Tbl_LabReport, Tbl_LabReportDetails, tbl_LabtestEntry, Tbl_Leave, Tbl_LeaveDetails, Tbl_LeaveReset, Tbl_LeaveStatus, Tbl_LeaveType, Tbl_LedgerType, tbl_OnlineDetails, Tbl_OocyteRetrievalSheet, Tbl_OPBill, Tbl_PurchaseOrder, Tbl_PurchaseOrderDetails, tbl_RateSettings, tbl_ReservedRooms, tbl_Rooms, tbl_RoomShift, tbl_RoomType, Tbl_Stock, Tbl_StockTransfer, Tbl_VitalDetails.

#### Sign-in framework tables (11)

The aspnet_* tables of the current application's web framework. They hold no business data (only aspnet_SchemaVersions has rows, the framework's own version numbers) and are not migrated.

