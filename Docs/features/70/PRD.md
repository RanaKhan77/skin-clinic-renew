# PRD — F-07 Initial patient assessment (#70)

Master PRD feature **F-07** (`Docs/MASTER-PRD.md` §17 and §6.3, CAP-03). Requirements REQ-ASM-001 to
REQ-ASM-010, BR-ASM-009 to BR-ASM-011, VR-012 to VR-016, AC-ASM-01 to AC-ASM-03, decisions D-05, D-06
and D-27; migration rows §9.13.9 (`Tbl_Questionnaire`) and §9.14.12 (`Tbl_QuestionnaireAnswers`, loaded
by F-22). Tasks F-07-T01 to F-07-T05. Lane: **High-Risk** (patient clinical records kept with version
history, edit rights held by role, and a migration loader that brings the clinic's own questionnaire
into the new system; no money is posted).

**Canonical documents.** Read at `develop` `0725058383cf729cb1f68d0259af8615eec737c2`:
`Docs/invariants.md`, `Docs/Architecture.summary.md`, `Docs/glossary.md`, `Docs/codebase-state.md`.
Architecture sections relied on: *Components* (Modules, Screens, Development data), *Request path*,
*Data and integrations* (Settings, Master data, Patients and visits, Migration, Dates are the
branch's), *Runtime owners* (who may call an endpoint, which rows a user may see, change history,
schema). Invariants that apply: inv#2, inv#3, inv#4, inv#5, inv#6, inv#8, inv#9, inv#11, inv#13,
inv#14, inv#16, inv#19, inv#21, inv#23, inv#24.

## Problem

Reception asks every new patient the same intake questions (why they came, other concerns, which
treatments interest them, which areas of the body, medical history, allergies, medicines, previous
treatments), but the new build has nowhere to record the answers. The current application keeps a
fixed 25-question questionnaire; the clinic cannot change it without a release, and a change would
silently alter what older answers meant. Doctors see the patient without the intake, and nothing
shows whether an assessment was ever done. Consultation (F-09) needs the assessment on its screen and
an "Assessment not done" warning (D-06), and F-22 needs a place to load the clinic's past answers.

## Who is affected

- Reception, who fill the intake checklist for a patient at registration or arrival, and, for a
  returning patient, either carry the last answers forward or update them.
- Doctors, who see the assessment, review it and update answers; each update keeps the earlier
  version, so both reception's and the doctor's answers stay visible with who and when (BR-ASM-009).
- The administrator, who maintains the checklist template (questions, options, order) and the two
  new masters in Settings and Admin › Masters without a release (REQ-ASM-003, D-27).
- The manager, who views assessments.
- Later features: F-09 (assessment on the consultation screen, the "Assessment not done" warning, a
  consultation use of the same checklist builder), F-18 (the full patient profile), F-22 (the
  clinic's past answers loaded against version 1 of the template).

## Expected outcome

An administrator opens Settings › Checklists and sees the **Reception intake** template, version 1,
loaded from the current application's 25 questions by the migration, and reviews it before go-live:
adds, edits, reorders and deactivates questions and options. Saving a template that has already been
used makes a new version; answers already given keep the version they were filled against. In
Reception, a patient's details panel has an **Assessment** section. For a patient with an open visit
today and no assessment yet, reception opens the checklist: the primary reason (from the Concerns
master), secondary concerns, treatment interests and areas of concern (multiple choice from masters),
then the template's medical-history questions and reception observations, and saves it against the
visit. For a returning patient, the section shows the last assessment; reception chooses **No change**
(the last answers are carried forward onto today's visit) or **Update** (a new assessment pre-filled
with the last answers). A doctor opening the patient sees the assessment, or "Assessment not done"
with a **Fill assessment** button, and can update answers; the history shows each version with who
and when.

## Product requirements

1. **Checklist templates (T01; REQ-ASM-003, D-27).** A checklist template has a name, a **use**
   (only `reception_intake` is enabled in F-07; the consultation use arrives with F-09 on the same
   builder) and numbered **versions**. A version holds ordered **questions**; each question has a
   text, a kind (single choice, multiple choice, free text, yes/no), whether it is required, an
   order and, for choice kinds, ordered **options**. One version per template and use is the current
   one; the organisation has one current reception-intake version at a time.
2. **Editing a template (T01; REQ-ASM-010, BR-ASM-010, BR-ASM-011).** An administrator adds, edits,
   reorders and removes questions and options in Settings without a release. A version that has
   never been used to fill an assessment is edited in place; saving changes to a version that has
   been used creates the next version, and the earlier one stays unchanged with its answers. Removing
   a question or option deactivates it (never deleted, inv#5); old answers still show it. An outdated
   copy of a template is refused (inv#11).
3. **Concerns and areas masters (T01; VR-012, VR-013, REQ-ASM-003).** Two new masters in Admin ›
   Masters, on the F-04 master framework: **Concerns** (used for the primary reason and secondary
   concerns) and **Areas of concern**. They are added, edited, deactivated and reactivated, never
   deleted (inv#19). Treatment interests use F-04's treatment categories. Development data uses
   invented values only (inv#8); the clinic enters its real values.
4. **Fixed intake fields (T02; REQ-ASM-002, VR-012 to VR-016).** Every reception-intake assessment
   records: the primary reason (required, one active concern), secondary concerns (optional, several
   active concerns), treatment interests (optional, several active treatment categories), areas of
   concern (optional, several active areas), reception observations (optional free text), and the
   answers to the template version's questions (medical history, allergies, current medicines,
   previous treatments, as the template defines them; a required question must be answered). Who
   filled it, when, and the template version are set by the system (VR-016).
5. **Assessment on the visit (T02; REQ-ASM-001, REQ-ASM-004).** An assessment belongs to a patient
   and to one of the patient's visits (F-06), at the visit's branch. Reception opens it from the
   patient's details panel when the patient has an open visit today, which covers registration and
   arrival (both open a visit in F-06 and F-08). A visit has at most one current assessment. A closed
   or inactive patient cannot be assessed (F-06's rule).
6. **Versions of an assessment (T02; REQ-ASM-005, BR-ASM-009, AC-ASM-03).** An update by a doctor (or
   by reception before the doctor has seen it, as the tech spec decides) never overwrites: it saves a
   new version of the assessment with the changed answers, and every earlier version stays readable
   with who and when. The assessment view shows the history, newest first, and which answers each
   version changed.
7. **Kept against its template version (T02; BR-ASM-010, AC of CAP-03).** An assessment always shows
   the questions and options of the template version it was filled against, including questions or
   options deactivated or changed later. A later template version never changes a filled assessment.
8. **Carry forward (T02; REQ-ASM-006, REQ-ASM-008, D-05, AC-ASM-01).** For a returning patient whose
   last assessment exists, the panel shows it. Reception chooses **No change**: a carried-forward
   assessment is recorded on today's visit, linked to the one it carries forward, with the same
   answers and template version, and who and when; or **Update**: a new assessment pre-filled with
   the last answers, saved against the current template version (answers to questions that no longer
   exist are dropped, new questions start empty). A patient with no earlier assessment always gets a
   new one. The tech spec decides whether the panel suggests Update when the patient has a new
   Active treatment journey (F-10) since the last assessment.
9. **Doctor's view in F-07 (T04; REQ-ASM-005, REQ-ASM-009, D-06, AC-ASM-02).** In F-07 the doctor
   sees the assessment in the Reception patient panel. With no assessment for the patient's open
   visit, the panel shows "Assessment not done" and a **Fill assessment** button for a user allowed
   to fill it; nothing else is blocked (D-06). F-09 shows the same assessment and warning on the
   consultation screen.
10. **Starting template from the current application (T03; REQ-ASM-007, REQ-ASM-010, D-27, §9.13.9).**
    The migration loads the current questionnaire (`Tbl_Questionnaire`, 25 questions: 17 choice and 8
    free text) as version 1 of the reception-intake template: each question's text, kind (from the
    source type), order and legacy id (inv#14). The questionnaire table holds no options, so each
    choice question's options are the distinct answer values recorded for it in the current
    application's past answers (`Tbl_QuestionnaireAnswers`), loaded in the same run; only the question
    key and the answer value are read, never a patient, visit or user column, and free-text answers
    are never read. A choice question with no recorded answer gets no options; the clinic
    administrator reviews the kinds and options in Settings › Checklists and fills any missing ones,
    and the migration's master review blocks sign-off until every choice question has options
    (Product Owner decision 5, changed at the planning review; `EXT-70-1`). It runs through the F-05 migration framework only:
    the source is read and never written (inv#23), a repeat run never overwrites what an
    administrator changed in the new system (inv#24), and the rows F-05 archived for F-07 get their
    home. Past answers (`Tbl_QuestionnaireAnswers`) are not loaded by F-07; F-22 loads them into the
    tables F-07 builds, against version 1.
11. **Permissions and isolation (Master PRD §3; inv#2, inv#3).** New permission codes, decided in
    the tech spec, cover viewing assessments, filling (new, carry forward), updating, and managing
    checklist templates; the masters use the F-04 master rights. Defaults: reception and doctors
    fill; doctors update; the administrator manages templates and holds every right; the manager
    views. Every route declares one rule; every query is scoped to the organisation and the user's
    branches; another organisation's or branch's records answer not found. Doctors see the
    assessments of every patient at their branches (no own-patient rule).
12. **Audit (inv#6, inv#21).** Templates, questions, options, masters and assessments are audited in
    the activity history. Free-text answers and reception observations are clinical text: no typed
    value reaches a log or an error, and the audit row masks free-text values.
13. **Idempotency and concurrency (inv#11).** Saving an assessment, carrying one forward and
    publishing a template version take an `Idempotency-Key`; a repeat makes one record. Two
    simultaneous updates of one assessment give one new version and one conflict. Two carry-forwards
    or fills for one visit give one current assessment.
14. **Screens (T04; UI standard).** Screens follow the approved prototype (`Renew-Prototype.html`):
    **Settings › Checklists** (template list, version history, the question and option builder with
    reorder and deactivate, a preview) and **Reception › Assessment** (the Assessment section in the
    patient's details panel, the fill and update form, the carry-forward choice, the version history).
    The two masters appear in Admin › Masters through the F-04 framework. The tech spec compares
    these screens with the prototype and lists the differences for Product Owner approval. Loading,
    empty and error states on every data view; labelled, keyboard-accessible controls.
15. **No Settings switch.** The current application already has an intake questionnaire, so the
    CLAUDE.md switch rule does not apply; the tech spec adds a setting only where a requirement needs
    a configurable value, read only through `get_setting` (inv#16).

## Must include

- Tests for requirements 1 to 15 (T05), including: a template version used by an assessment is not
  edited in place and the next version is created; a deactivated question or option still shows on
  old assessments; an assessment shows its own template version after the template changed (the AC
  of CAP-03); AC-ASM-01 (a returning patient with no new concern gets last visit's answers, filled,
  through No change); AC-ASM-02 (a patient with no assessment shows the warning and Fill assessment,
  and nothing else is blocked); AC-ASM-03 (after a doctor edits an answer, both versions are visible
  with who and when); the required primary reason and required questions; inactive master values
  refused for a new assessment; a closed or inactive patient refused; one current assessment per
  visit, also under two simultaneous saves; a repeated save with one `Idempotency-Key` makes one
  record; a stale `version` answers 409; another organisation's or branch's records answer not found;
  each permission code on its routes with the role defaults; free text masked in the audit row and
  absent from logs and error bodies.
- The migration loader tested with an invented source questionnaire only (never the clinic's data):
  25 invented questions of both kinds become version 1 with their options and legacy ids; a repeat
  run changes nothing an administrator edited; the source is never written; the F-05 inventory and
  column homes updated so `Tbl_Questionnaire` is mapped, not archived.
- Unit tests without a database (inv#9) of the template-version rule, the carry-forward copy (dropped
  and new questions), and the version difference.
- The schema through Alembic migrations only (inv#4, inv#14): checklist templates, versions,
  questions and options, assessments with their versions and answers, the two masters; shared
  columns, `version` on editable tables, `branch_id` where the row belongs to a branch, legacy trace
  columns. Times in UTC; "today" in the branch's time zone.
- New permission codes declared and synced; every new route declares its access rule (inv#3);
  `tests/test_permissions_declared.py`, the isolation tests and the masters framework test extended.
- Loading, empty and error states on every data view; desktop browser test and sign-off screenshots
  beside the prototype screens.
- Development data: invented concerns, areas, a template and assessments added to `seed-synthetic`
  (inv#8).
- At Verify: the canonical documents updated, and a Master PRD version that marks the F-07 task
  statuses and records the doctor view in the patient panel until F-09, the generic builder with the
  reception-intake use, the two masters, the carry-forward choice and the permission codes.

## Must not change

- F-01 to F-06, F-08, F-10 and F-21 behaviour and tests. F-06's patient and visit rules and F-05's
  migration framework are reused, not copied or altered beyond the new loader and its column homes.
- The source database of the current application (read only, inv#23).
- Ports 8030 and 5180; the earlier app and its servers.

## Open product decisions

All five were decided by the Product Owner on 2026-12-19, at the tech spec (its Open architecture decisions 1 to 5), and are recorded in the decision log below.


1. Who may update an assessment after it is saved: doctors only, or reception too until the doctor
   has seen it (requirement 6).
2. Whether the panel suggests **Update** when the patient has a new Active treatment journey since
   the last assessment (requirement 8).
3. The permission codes and exact role defaults (requirement 11).
4. Whether a template change needs an explicit **Publish** step, or saving a used version publishes
   the next one at once (requirement 2).
5. How the current questionnaire's choice answers become options (from a value map reviewed by the
   clinic, or from the distinct answers in the source) and how its question types map to the four
   kinds (requirement 10).

## Decision log

Decided with the Product Owner in definition (2026-12-19) and folded into the requirements above.

| Question | Recommendation | Decision |
|---|---|---|
| Which feature starts next? | F-07, the last blocker of F-09 | F-07 (Product Owner, 2026-12-19) |
| The doctor's queue and consultation screen come with F-09. Where does the doctor see and update the assessment in F-07? | Patient panel | An Assessment section in the Reception patient panel; reception fills, a doctor reviews and updates (new version, both kept); F-09 later shows it on the consultation screen. Requirement 9 (Product Owner, 2026-12-19) |
| How broad is the checklist builder, and does it take the migrated questionnaire? | Generic, intake use only | Generic templates with a `use` field, versions, questions and options; only reception intake enabled now; version 1 loaded from the current questionnaire through the migration; F-22 loads past answers. Requirements 1, 2, 10 (Product Owner, 2026-12-19) |
| Which masters feed the primary reason, secondary concerns, treatment interests and areas of concern? | New concern and area masters | Two new masters, Concerns and Areas of concern; treatment interests reuse F-04's treatment categories. Requirement 3 (Product Owner, 2026-12-19) |
| How does reception handle a returning patient (D-05)? | Reception chooses | The last assessment is shown; reception picks No change (carried forward onto today's visit, linked) or Update (new, pre-filled). Requirement 8 (Product Owner, 2026-12-19) |
| **At the tech spec.** Who updates; the journey hint; permission codes; Publish step; question kinds and options; a starting concern list | As the tech spec recommends | Update by `assessments.update` (doctor and admin by default; grantable to reception); a hint to Update after a new Active journey; four codes `assessments.view`, `assessments.fill`, `assessments.update`, `checklists.manage` with the spec's defaults; no Publish step (a used version is never written, the next is made on save); options of the migrated choice questions come from the migration, taken from the distinct past answers of each question (changed by the Product Owner at the planning review), the administrator reviews them and fills any question with no recorded answers, and a master-review entry blocks sign-off until every choice question has options; no seeded concern list. Requirements 2, 6, 8, 10, 11 (Product Owner, 2026-12-19) |

Inferred from the Master PRD and the repository, not asked, and open to correction at plan review:

- An assessment belongs to a visit; reception fills it when the patient has an open visit today
  (registration and arrival both open one) (requirement 5).
- Doctors see the assessments of every patient at their branches; there is no own-patient rule
  (requirement 11).
- No Settings switch: the current application has an intake questionnaire (requirement 15).
- Lane High-Risk: patient clinical records with version history, role-held edit rights and a
  migration loader.

## Deferred / out of scope

- The consultation screen, its "Assessment not done" warning and a consultation use of the builder:
  F-09.
- Loading the clinic's past answers (`Tbl_QuestionnaireAnswers`): F-22.
- The full patient profile: F-18.
- Photographs, voice and attachments on an assessment: not in CAP-03.
- Tablet testing (a later pass); mobile web testing is paused (decision 7744215012 on #11).
