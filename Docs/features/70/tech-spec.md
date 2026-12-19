# Technical Specification — F-07 Initial patient assessment (#70)

*Based on the PRD: `Docs/features/70/PRD.md` @ `8294d0f`.*

Canonical documents read at `develop` `0725058` (this worktree, branch
`feature/F-07-initial-assessment` at `8294d0f`): `Docs/Architecture.summary.md` (*Components*:
Modules, Screens, Development data; *Request path*; *Data and integrations*: Settings, Master data,
Patients and visits, Concurrency of patients, Dates are the branch's, Error shape and logging, Free
text, Migration, Migration runs and sign-off, Treatment journeys; *Runtime owners*),
`Docs/invariants.md`, `Docs/glossary.md`, `Docs/codebase-state.md`. Code read on the same commit:
`masters/catalogue.py` (`_simple`, `MasterDef`, `check_catalogue`), `masters/models/lists.py`
(`SimpleList`, `table_args`, `unique_indexes`, `sources`), `masters/models/clinical.py`,
`masters/service.py` (`active_options`), `masters/usage.py`; `patients/models.py` (`Patient`,
`Visit`: a visit has no open or closed status, only `visited_at`), `patients/service.py`
(`clinic_patients`, `get_visible`, `check_open`, `_locked`, `active_clinic_branch`, `branch_zone`,
`branch_today`, `open_visit`), `patients/schemas.py` (`PlainText`, `LinesText`); `journeys/`
(`models.py`, `access.py` with `journeys(db, actor)`, `service.py` with `_locked`, `journey_out`,
`routes.py` with `run_once`); `core/` (`permissions.py` with `PERMISSIONS`, `DEFAULT_ROLES`,
`MODULE_TITLES`, `require`, `require_any`; `idempotency.run_once`; `versioning.check_version`;
`errors`); `models/base.py` (`__audited__`, `__audit_masked__`, `CoreColumns`, `OrgScoped`,
`BranchScoped`, `LegacyTrace`); `audit/service.py` (`_row_values` masks per column) and
`audit/activity.py` (`TABLE_LABELS`); `settings/catalogue.py` (the Later-stage entry
`registration.intake_checklist_version`, "Checklist version used at reception", F-07);
`migration/columns.py` (`Tbl_Questionnaire`: `qid`, `question`, `type`, each
`archived("checklist question: home built by F-07 (decision 2)")`; key `qid`),
`migration/inventory.py` (`Tbl_Questionnaire` is a data table of 9.13.9;
`Tbl_QuestionnaireAnswers` of 9.14.12, F-22), `migration/engine.py` (`RunContext`,
`upsert_by_legacy`, `resolve`, `archive_tables`, `masters_changed`), `migration/loaders/__init__.py`
(`LOAD_ORDER`), `loaders/archive_only.py` (`WAITING` with `("Tbl_Questionnaire", "F-07")`),
`loaders/clinical.py`, `loaders/common.py`, `migration/review.py` (`ENTRIES`, `AddedField`,
`ADDED_FIELDS`, required added fields block the sign-off), `migration/starting_values.py`;
`devdata/synthetic.py`; the tests that name F-07 (`tests/migration/fake_source.py` line 152,
`tests/test_migration_value_maps.py` lines 313 and 318, `tests/test_settings.py` lines 134, 202,
318 and 535); `frontend/src/features/reception/PatientSummary.tsx` (the Journeys section of F-10),
`features/settings/SettingsPage.tsx`, `features/masters/`, `components/ui`,
`components/layout/menu.ts`, `app/App.tsx`, `features/look.test.ts`; the F-10 tech spec and ledger
(`0725058:Docs/features/62/`); the prototype `Renew-Prototype.html` (`PAGES.assess`,
`ACT.saveAssess`, the consultation's "Initial assessment" card, the patient profile's "Assessment &
history" tab, the masters `concerns`, `history` and `interests`, the Today list's "Assessment" button,
the Settings tabs). Alembic head on `develop`: **`a3f7c9e1d5b8`** (F-10). No real questionnaire
content was read: the design uses the column names and the Master PRD only (inv#8).

Applicable invariants: inv#1, inv#2, inv#3, inv#4, inv#5, inv#6, inv#8, inv#9, inv#11, inv#13,
inv#14, inv#16, inv#18, inv#19, inv#21, inv#22, inv#23, inv#24.

## Architecture

F-07 adds two back-end modules in the existing pattern of one folder per business area:
`backend/app/modules/checklists/` (the generic template builder) and
`backend/app/modules/assessments/` (assessments on a visit). It adds two masters to the F-04
catalogue, one loader to the F-05 migration, and screens under `frontend/src/features/checklists/` and
`frontend/src/features/assessments/`. It changes F-05 in three declared places (the column homes of
`Tbl_Questionnaire`, its removal from `archive_only.WAITING`, one review entry) and F-03 in one
(the Later-stage setting `registration.intake_checklist_version` is retired). F-01 to F-06, F-08,
F-10 and F-21 keep their behaviour; F-07 adds entries to their declaration points (permissions,
masters catalogue, activity-history labels, menu, gallery, `LOAD_ORDER`).

**Request path (unchanged).** Screen → `lib/api.ts` → route with its one declared rule (inv#3) →
service → `scoped(...)` query (inv#2) → PostgreSQL. Each write runs in one transaction with its audit
rows (session hook, inv#6). Creates and template saves go through `core/idempotency.run_once`;
changes to an existing record carry `version` (`core/versioning.check_version`) (inv#11).

**Module layout.**

| File | Responsibility |
|---|---|
| `checklists/models.py` | `ChecklistTemplate`, `ChecklistTemplateVersion`, `ChecklistQuestion`, `ChecklistOption` (tables below) |
| `checklists/rules.py` | Pure functions, no database (inv#9, unit-tested directly): the uses (`USES`, `ENABLED_USES = ("reception_intake",)`), the four question kinds and which take options, the technical caps, `plan_save(current, payload, used)` (edit in place or make the next version; every existing question and option present; removal only by deactivation), `ready(questions)` (every active choice question has at least one active option), `copy_for_next(version)` |
| `checklists/service.py` | Template reads (list, detail, a past version), create, rename, `save_current` (one whole-version save), `current_version(db, organisation_id, use)` for the assessments module |
| `checklists/routes.py`, `schemas.py` | The routes below; free text through `PlainText` |
| `assessments/models.py` | `Assessment`, `AssessmentVersion`, `AssessmentSelection`, `AssessmentAnswer`, `AssessmentAnswerOption` |
| `assessments/rules.py` | Pure functions: `validate_answers(questions, answers)` (kind, required, options of the question, caps), `carry_answers(old_answers, old_questions, new_questions)` (by question and option key: dropped and new questions, kind changes), `changed(prev, cur)` (which fixed fields and questions a version changed), `suggest_update(last_assessed_at, journeys_started)` |
| `assessments/service.py` | Writes: fill (new, or Update pre-filled), carry forward (No change), add a version (update); the today's-visit rule; the locks |
| `assessments/reads.py` | Options, the patient panel summary, detail, one version with its changes, the pre-fill |
| `assessments/routes.py`, `schemas.py` | The routes below; `extra="forbid"`; observations through `LinesText`, answers through `LinesText` |
| `migration/loaders/questionnaire.py` | The T03 loader: `Tbl_Questionnaire` → version 1 of the reception-intake template |

The assessments module imports `checklists.service.current_version` and the question rows; the
checklists module never imports assessments except one `exists` query ("is this version used?"),
placed in `checklists/service.py` as a read of `assessment.template_version_id` through the model
registry, so the two do not import each other's services in a loop.

**Templates and versions (PRD req. 1, 2; REQ-ASM-003, REQ-ASM-010, BR-ASM-010, BR-ASM-011, D-27).**
- A template belongs to the organisation (`OrgScoped`, not a branch): the clinic has one intake
  form. It has a name and a `use`. The database check allows `reception_intake` and `consultation`
  (as F-10 allowed the origin `consultation` ahead of F-09, so F-09 needs no migration); the service
  accepts only `rules.ENABLED_USES` (422 `checklist_use_not_enabled`). One active template per
  organisation and use (unique partial index; a second answers 409 `checklist_use_taken`).
- A template has numbered versions 1, 2, 3 … The **current** version is the highest number; there is
  no draft and no current flag, so nothing can disagree about which version is current.
- A version holds ordered questions; each has a `question_key` that stays the same across versions
  (a new question gets a new key), a text, a kind (`single_choice`, `multiple_choice`, `free_text`,
  `yes_no`), `required`, `sort_order` and `is_active`. Choice questions hold ordered options with an
  `option_key`, a label, `sort_order` and `is_active`. A yes/no question has no option rows: its
  answer is a boolean.
- **One save, two outcomes** (Open architecture decision 4). The builder edits the whole current
  version on the screen and saves it once: `PUT /checklists/{id}/versions/current` with the version
  counter it loaded and the full ordered list. The service locks the current version row
  `FOR UPDATE` (read afresh), checks the counter (409 `stale_record`), and asks whether any
  assessment uses it:
  - not used: the rows are changed **in place** (texts, kinds, order, required, options added,
    deactivated or reactivated); the version counter moves;
  - used: the next version is created by copying every question and option (keys kept, deactivated
    ones copied deactivated) and applying the change to the copy; the used version is never touched
    (BR-ASM-010). The answer says `{created: true, number}`.
  So a burst of edits after a version was used makes one new version, which stays editable in place
  until an assessment is filled against it.
- **Removal is deactivation** (inv#5, BR-ASM-011): the payload must list every existing question and
  option of the version; one left out answers 422 `question_missing` / `option_missing`.
  `is_active: false` deactivates it; old assessments show it from their own version's rows.
- **Readiness.** `rules.ready` is the one test that a version can be filled: every active choice
  question has at least one active option. A save of a version that is not ready is accepted (the
  administrator may work in steps, and a migrated choice question with no recorded answers has no
  options) and the answer
  lists the questions without options; filling or carrying forward against it answers 409
  `checklist_not_ready`.
- Caps (technical, like the masters' bounds, not business values): 200 questions per version, 50
  options per question, question text 1 to 500 characters, option label 1 to 200.

**Concerns and Areas of concern (PRD req. 3; VR-012, VR-013, REQ-MST-003, AC-MST-02).** Two simple
lists declared with `_simple(...)` in `masters/catalogue.py`, group "Clinical", rules `_ALL`
(`masters.view` / `masters.manage`): `concerns` → table `concern` (Master PRD §12 4.3) and
`areas-of-concern` → table `area_of_concern`. Each is a `SimpleList` with `unique_indexes`. The
generic list, form, Excel template, import, deactivate and reactivate, Used in counts (from the
foreign keys below) and the no-delete rule (inv#19) come with no new code. No locked values.
Treatment interests read F-04's `treatment_category` (PO decision). No starting list is seeded
(Open architecture decision 7): development data invents values (inv#8) and the clinic enters its
own (`EXT-70-2`).

**The assessment (PRD req. 4, 5, 7; REQ-ASM-001, REQ-ASM-002, REQ-ASM-004, VR-012 to VR-016).**
- An `assessment` belongs to a patient and one of the patient's visits, at the visit's branch
  (`BranchScoped`, `branch_id` = the visit's). It records the template version it was filled
  against (`template_version_id`, fixed for life), its `origin` (`new`, `update` — pre-filled from
  an earlier one —, `carry_forward`, or `migration` for F-22), `carried_from_id` (the assessment it
  came from, for `update` and `carry_forward`), and `version`.
- Its content is kept as **versions**: `assessment_version` number 1, 2, … each a full snapshot (the
  fixed fields, the selections and every answer), with `kind` (`filled`, `carried_forward`,
  `updated`, `migrated`), `filled_by` and `filled_at` set by the server (VR-016). A full snapshot
  per version keeps every version readable without replaying changes; "which answers this version
  changed" is computed on read by `rules.changed` (one authority, no stored diff).
- Fixed fields on the version: `primary_concern_id` (required, an active concern, VR-012;
  nullable only for `migrated`, enforced by a check), `observations` (optional free text up to 2000
  characters, VR-015). Multiple choices (VR-013) are rows of `assessment_selection` with `kind`
  `secondary_concern`, `treatment_interest` or `area`, each pointing at its master by a real foreign
  key, so Used in counts and AC-MST-02 work.
- Answers (VR-014): one `assessment_answer` per question answered, with `text_value` (free text, up
  to 1000 characters), `yes_no`, or rows of `assessment_answer_option` (the chosen options). An
  answer may only name a question of the assessment's own template version, and options of that
  question (422 `invalid_value` naming `answers[i]`). A required active question must be answered
  (422 `required`, field `answers[i]`, details `question_id`). A single-choice answer has exactly
  one option. These are `rules.validate_answers`.
- New values must be active (inv#19): an inactive concern, area, treatment category or option is
  refused for a new assessment or a new version (422 `invalid_value`); a deactivated value stays on
  the versions that hold it and is shown with "(inactive)" (AC-MST-02).
- **Always shown against its own template version** (PRD req. 7, AC of CAP-03): the detail read
  returns the questions and options of `template_version_id`, deactivated ones included, never the
  current version's.

**Which visit (PRD req. 5; inferred in the PRD).** A visit has no open or closed status in F-06, so
"an open visit today" means: a visit of the patient at the actor's active clinic branch
(`active_clinic_branch`; 409 `outside_location`) whose `visited_at` falls on today in that branch's
time zone (`branch_today`). Fill and carry forward take `visit_id` and refuse another visit with 409
`visit_not_today`. A visit has at most one active assessment (unique partial index
`uq_assessment_visit`, `WHERE is_active`); a second answers 409 `assessment_exists` with
`details.assessment_id`. An update (a new version) is not limited to today: a doctor may review an
earlier visit's assessment.

**Writes and locks (PRD req. 6, 8, 13; inv#11, inv#22).**
- *Fill* `POST /assessments` (`assessments.fill`, Idempotency-Key): branch → patient visible, read
  afresh and locked `FOR UPDATE` (the F-06 `_locked` pattern), `check_open` (409 `patient_closed`,
  `patient_inactive`) → visit is the patient's and today's → no active assessment on the visit →
  current reception-intake version locked `FOR SHARE`, its counter equal to the one the form loaded
  (409 `checklist_changed`: the template was edited in place while the form was open; reload) and
  `rules.ready` → masters active → `validate_answers` → insert assessment, version 1 (`filled`),
  selections and answers. With `carried_from_id` (the Update choice) the origin is `update`; the
  earlier assessment must be the same patient's (422 `invalid_value`).
- *Carry forward* `POST /assessments/carry-forward` (`assessments.fill`, Idempotency-Key)
  `{visit_id, from_assessment_id}`: the same branch, patient, visit and one-per-visit checks; the
  source must be the patient's latest assessment (409 `not_latest_assessment`, so an older one is not
  carried by mistake); its template version is kept (BR-ASM-010; no readiness check is needed, it was
  filled once); its latest version's fixed fields, selections and answers are copied into version 1
  (`carried_forward`) of a new assessment with `origin = carry_forward`, `carried_from_id`, and the
  actor and time. If any copied concern, area, category or option has since been deactivated, the
  carry forward answers 409 `carry_forward_inactive_values` with the field names, and reception
  chooses Update (inv#19: a deactivated value is not accepted for a new record).
- *Update* `POST /assessments/{id}/versions` (`assessments.update`, Idempotency-Key, `version`):
  patient locked and `check_open` (a closed or inactive patient is not assessed) → assessment row
  `FOR UPDATE`, read afresh, `check_version` (409 `stale_record`) → the same validation against the
  assessment's own template version → insert version n+1 (`updated`) and move the assessment's
  `version`. Two simultaneous updates give one new version and one `stale_record`.
- *Lock order:* patient row → assessment row → template version row (shared). A template save takes
  only the template version row (exclusive). No path takes a template lock and then waits for a
  patient or assessment lock, so no cycle exists; F-06's visit opening (patient row only) and F-10's
  writes (patient row, then journey rows) share only the patient row, taken first by all.
- *Race between a fill and a template edit:* the fill holds the version `FOR SHARE` until it commits,
  and the save needs `FOR UPDATE` and then checks "used": a save that waits sees the new assessment
  and makes the next version instead of editing in place.

**Returning patient (PRD req. 8; REQ-ASM-006, REQ-ASM-008, D-05, AC-ASM-01).** The panel shows the
patient's latest assessment (any visit, any branch the actor holds) with two buttons:
- **No change** calls carry forward.
- **Update** reads `GET /assessments/{id}/prefill`: the current reception-intake version with the
  latest answers mapped by `rules.carry_answers` (same question key and same kind: kept; options
  kept by option key while active; a question no longer active or a changed kind: dropped; new
  questions: empty; inactive master values dropped from the fixed fields). The form then saves a
  normal fill with `carried_from_id`.
- A patient with no earlier assessment gets only **Fill assessment**.
- **Suggest Update** (Open architecture decision 2): when the patient has a treatment journey started
  after the latest assessment's `filled_at` and still Active, the panel shows a `Note` "A new
  treatment journey has started since the last assessment. Consider Update." Nothing is blocked. The
  count is read through `journeys.access.journeys(db, actor)`, so it follows the own-journey rule;
  only a boolean is returned.

**Doctor's view in F-07 (PRD req. 9; REQ-ASM-005, REQ-ASM-009, D-06, AC-ASM-02).** The Assessment
section in the Reception patient panel is the doctor's view until F-09. For each of the patient's
visits today at the active branch it shows the assessment or "Assessment not done" with **Fill
assessment** (`assessments.fill`). Nothing else on the panel is blocked or hidden by a missing
assessment. F-09 calls the same reads for the consultation screen.

**Audit and privacy (PRD req. 12; inv#6, inv#21).** Every new table is audited by the session hook.
`assessment_version.observations` and `assessment_answer.text_value` are listed in
`__audit_masked__`, so free text reaches the activity history only as the mask. Ids, kinds, dates
and booleans are not masked. Errors name the field and never repeat a value; the version read never
puts an answer in a URL. `audit/activity.TABLE_LABELS` gains the nine table labels.

**Screens (PRD req. 14; prototype `PAGES.assess`, the consultation's "Initial assessment" card, the
profile's "Assessment & history" tab, Admin › Masters).** Every action is rendered only when the user
holds its permission; there are no disabled buttons. Loading, empty and error states on every data
view; labelled, keyboard-reachable controls (inv#13).
1. **Assessment section in the Reception patient details panel** (`PatientSummary`, after the
   details and before Journeys; shown with `assessments.view`): per today's visit, the status
   ("Assessment done · version 2 · by … at …" or "Assessment not done" with **Fill assessment**);
   the latest assessment's summary (main reason, other concerns, interests, areas); for a returning
   patient **No change** and **Update**, with the suggest-Update note; **View** opens the
   assessment view. Empty state "No assessment yet".
2. **Assessment form** `/reception/patients/:patientId/assessment` (new, Update, and a doctor's
   update): the prototype's two-column layout. Left card: Main reason (select, required), Other
   concerns, Treatments of interest and Areas of concern (check grids from the masters), then the
   template's active questions in order by kind (radio group, check grid, Yes/No choice, text area),
   required ones marked, then Reception observations. Right card: patient, visit (OP number, doctor),
   template version, "Last filled … by …, carried forward below" for Update, and **Save**. A refusal
   is shown on its field.
3. **Assessment view** `/reception/assessments/:assessmentId`: the latest version's answers against
   its own template version (deactivated questions and values marked), **Update** (`assessments.update`),
   and the **version history** newest first: number, kind, who, when, and the changed fields and
   questions from `rules.changed`; opening a version shows its answers.
4. **Settings › Checklists** `/admin/settings/checklists` (menu entry "Checklists" in Setup after
   Settings; `checklists.manage` or `admin.settings.view`; a link from the Registration tab of
   Admin › Settings): the template list (name, use, current version, questions, "n questions need
   options"); the template page with the version history (number, created by and at, used or not);
   the **builder** for the current version: question rows with text, kind, required, active, move up
   and down (buttons, keyboard-reachable; no drag-only control), options with label, active and
   order; a notice "This version is in use: saving creates version n+1" when it is used; **Preview**
   renders the form read-only with the same field components as the assessment form; **Save**.
   Read-only for a user without `checklists.manage`.
5. **Admin › Masters** shows Concerns and Areas of concern through the F-04 screens with no new code.

New shared parts, added to the gallery `/dev/ui` and `look.test.ts` first (inv#13): `CheckGrid` (a
labelled group of checkboxes in columns, from the prototype's `.checkgrid`), `QuestionField` (one
question by kind, used by the form and the preview), `VersionList` (the history list with a
selected item). `ChoiceGroup`, `Select`, `TextField`, `Card`, `Badge`, `Note`, `DataTable`,
`Dialog`, `States` and `Detail` are reused. The look goes into `theme.css` only.

**Differences from the prototype, for the Product Owner's approval with this plan.** The screens
F-07 builds: the Assessment section of the Reception patient panel, the assessment form, the
assessment view with its version history, Settings › Checklists (list, template page, builder,
preview), and the two masters on Admin › Masters.

| # | Prototype | F-07 | Reason |
|---|---|---|---|
| P1 | A full page "Initial assessment" reached from the Today list, from "Save and start assessment" at registration and from arrival | An Assessment section in the Reception patient panel opens the form page; registration and arrival are unchanged (no automatic jump) | PRD req. 5, 9 (definition decision); the Today page is not built and F-06 and F-08 must not change |
| P2 | The side card "Send to the doctor" chooses the doctor, opens a visit and takes the consultation fee; "Save and send to doctor" notifies the doctor | The side card shows the already open visit and the template version; one **Save**; no visit, fee or notification | PRD req. 5 (an assessment needs an open visit today); the queue and its notification are F-09 |
| P3 | "Medical history" is a checkbox list from a master "Assessment: medical history items" | Medical history, allergies, medicines and previous treatments are the template's questions (version 1 from the current questionnaire) | VR-014, REQ-ASM-010, D-27 |
| P4 | "Treatments they are interested in" from a master "Assessment: treatment interests" | Treatment interests from F-04's treatment categories | PRD req. 3 (definition decision) |
| P5 | No areas of concern | "Areas of concern" check grid from the new master | REQ-ASM-002, VR-013, PRD req. 3 |
| P6 | Every visit pre-fills from the last assessment and saves a new one | Explicit **No change** (carried forward, linked) or **Update** (pre-filled new) | PRD req. 8 (definition decision), D-05 |
| P7 | No checklist builder; only the line "Questions come from the checklist template builder" | Settings › Checklists with list, version history, builder and preview, built from the Masters and Settings patterns | PRD req. 1, 2, 14 |
| P8 | The doctor writes a free-text "Doctor's review of the assessment" on the consultation | The doctor updates answers, saving a new version; both versions with who and when; no review note | BR-ASM-009, AC-ASM-03; the consultation is F-09 |
| P9 | The profile's "Assessment & history" tab lists all assessments | The assessment view's version history; the full profile is F-18 | PRD req. 6, Deferred |
| P10 | "Assessment not done" appears in the doctor's queue; Today shows an "Assessment" button | "Assessment not done" and **Fill assessment** in the patient panel | PRD req. 9; the queue is F-09 |
| P11 | Admin › Masters lists "Complaint / concern", "Assessment: medical history items", "Assessment: treatment interests" | Concerns and Areas of concern; no history or interests masters | PRD req. 3, VR-014 |

All names, mobiles, questions and answers on screens, in tests and in screenshots are invented
(inv#8).

## Reuse

| Need | Reused | Notes |
|---|---|---|
| Organisation and branch scoping | `core/scoping.scoped` | Templates, questions and options `OrgScoped`; assessments and their rows `BranchScoped` (inv#2) |
| Access rules | `core/permissions.require`, `require_any`; `PERMISSIONS`, `DEFAULT_ROLES`, `MODULE_TITLES`; `sync-permissions` | Four new codes (Contracts) |
| Shared columns, legacy trace | `models/base.CoreColumns`, `OrgScoped`, `BranchScoped`, `LegacyTrace` | inv#14; version 1 questions carry `Tbl_Questionnaire.qid`; F-22 loads answers into the assessment tables |
| Repeated submissions, outdated copies | `core/idempotency.run_once`, `core/versioning.check_version` | inv#11 |
| Audit and masking of free text | The session hook; `__audit_masked__` (the mechanism of `journey_note.text`) | inv#6, inv#21 |
| Two masters | `masters/catalogue._simple`, `SimpleList`, `unique_indexes`, `table_args`, `active_options`, `usage.py`, the generic routes, screens, Excel import | No master code is written |
| Patients and visits | `patients/service._locked` (made public as `lock_patients`, no behaviour change), `check_open`, `get_visible`, `active_clinic_branch`, `branch_today` | No rule copied |
| Journeys (suggest Update) | `journeys/access.journeys` | Read only; one boolean |
| Migration | `RunContext`, `resolve`, `read_rows`, `convert.text`, `value_maps.normalise`, `archive_tables` (already archives every row), `migration_map`, the review's `ENTRIES` and `AddedField` | One loader; F-05's engine, guard and archive unchanged |
| Free text | `patients/schemas.PlainText`, `LinesText` | Control characters refused (inv#21) |
| Invented data | `devdata/synthetic.Synthetic` | `Synthetic.assessments(...)` |
| Screens | `Card`, `Badge`, `Button`, `Dialog`, `Select`, `TextField`, `ChoiceGroup`, `Checkbox`, `DataTable`, `States`, `Detail`, `Note`, `Tabs`; `receptionApi`, `idempotency.ts`; F-04's masters screens | New parts `CheckGrid`, `QuestionField`, `VersionList` in the gallery first |

Considered and not built:
- A stored diff per version: rejected; the full snapshot plus the pure `rules.changed` is one
  authority and keeps old versions readable.
- Arrays of ids for the multiple choices and chosen options: rejected; foreign keys give Used in
  counts, AC-MST-02 and integrity for F-22.
- A draft and Publish state on templates: rejected under Open architecture decision 4.
- A current-version flag or the setting `registration.intake_checklist_version`: a second authority
  for "which version is current"; the highest version number is the one authority (decision 6).
- Masters for medical history and treatment interests (the prototype): replaced by template
  questions and F-04 categories (PRD req. 3, VR-014).
- A value map for the source's question types: decision 5.

**Build / Reuse / Buy.** F-07 introduces a form (checklist) builder capability: versioned templates of
ordered questions of four fixed kinds, rendered as a form and answered against a fixed version.

| | Internal build (recommended) | SurveyJS (Form Library + Survey Creator) | Form.io (`formio.js`) | react-jsonschema-form |
|---|---|---|---|---|
| Capability fit | Exactly the four kinds, versions keyed to clinical records, readiness, carry-forward by question key | Rich survey model (logic, pages, many question types); versioning and answer storage are ours to build | Rich form model and builder; storage and versioning designed around the Form.io server | Renders forms from JSON Schema; **no visual builder** |
| Integration effort | Two modules and three shared parts in the existing pattern | Map its JSON to our tables or store JSON; styling must be brought under `theme.css` (inv#13) | Same, plus its own CSS and component model | Builder still to build; schema mapping |
| Total cost of ownership | Agent time only (Estimate) | Creator is commercial: Basic USD 559 per developer once, USD 229 a year renewal (fetched 2026-12-19) | Library free; the platform is a separate product | Free |
| Licensing | Project code | Form Library MIT; Survey Creator proprietary | MIT | Apache-2.0 |
| Maintenance | Ours, small surface | Vendor upgrades across React versions | Vendor upgrades | Community upgrades |
| Security | Server-side validation per question (ours anyway) | Client JSON must still be validated on our server | Same | Same |
| Deployment | No new dependency | New front-end dependency | New dependency | New dependency |
| Lock-in | None | Template JSON in the vendor's model | Template JSON in Form.io's model | JSON Schema (open) |

Recommendation: the **internal build**. The PRD fixes four question kinds and no logic, the
versioning and keep-against-version rules (BR-ASM-010) and the carry-forward by question key are
domain rules that none of the candidates provides, all three would still need our own server-side
tables and validation, and the look rule (inv#13) makes a third-party builder's own styling a
liability. No materially different viable option exists for this scope; a candidate's extra
capability (logic, pages) is not in scope. Sources (fetched 2026-12-19): SurveyJS licensing,
https://surveyjs.io/licensing ("A free MIT-licensed UI component" for the Form Library; Survey
Creator among the "proprietary components", per-developer licences); Form.io library,
https://github.com/formio/formio.js (MIT; "Complete Form Builder which creates the JSON schema used
to render the forms"); react-jsonschema-form, https://github.com/rjsf-team/react-jsonschema-form
(Apache-2.0; "A simple React component capable of using JSON Schema to declaratively build and
customize web forms", no builder).

## Contracts / schema / data changes

**Migration** `f_07_initial_assessment` (one Alembic revision, `down_revision = "a3f7c9e1d5b8"`,
inv#4). No data is written. Table names follow Master PRD §12 4.3 (`checklist_template`,
`checklist_template_version`, `checklist_question`, `checklist_option`, `assessment`,
`assessment_answer`, `concern`); F-07 adds `area_of_concern`, `assessment_version`,
`assessment_selection` and `assessment_answer_option`, which the Master PRD version at Verify
records. Every table has the shared columns, `version` and the legacy trace with its unique index
(inv#14); times are UTC.

1. `concern`, `area_of_concern`: `SimpleList` (code, name, sort_order, system_code), organisation,
   case-insensitive unique name and code per organisation. Source: none (A.1 9.13.13: concerns are
   new).
2. `checklist_template` (organisation): `name` varchar(120) not null; `use` varchar(30) not null,
   check in (`reception_intake`, `consultation`). Unique partial index
   `uq_checklist_template_use` (`organisation_id`, `use`) `WHERE is_active`.
3. `checklist_template_version` (organisation): `template_id` FK not null; `number` integer not null
   check `number >= 1`. Unique (`template_id`, `number`). Source: version 1 from `Tbl_Questionnaire`
   (9.13.9).
4. `checklist_question` (organisation): `template_version_id` FK not null; `question_key` bigint not
   null (a stable key across versions, from the sequence `checklist_question_key_seq`); `text`
   varchar(500) not null; `kind` varchar(20) not null check in (`single_choice`,
   `multiple_choice`, `free_text`, `yes_no`); `required` boolean not null default false;
   `sort_order` integer not null; `is_active`. Unique (`template_version_id`, `question_key`);
   index (`template_version_id`, `sort_order`). Legacy trace on version 1 rows only
   (`Tbl_Questionnaire`, `qid`); copies into later versions carry none. Sources: `text` ←
   `Tbl_Questionnaire.question`, `kind` ← `type`.
5. `checklist_option` (organisation): `question_id` FK not null; `option_key` bigint not null (from
   `checklist_option_key_seq`); `label` varchar(200) not null; `sort_order` integer not null;
   `is_active`. Unique (`question_id`, `option_key`). Source: the distinct answer values of the
   question in `Tbl_QuestionnaireAnswers` (T03, decision 5), else entered by the clinic.
6. `assessment` (branch): `patient_id` FK not null; `visit_id` FK `visit` (nullable only for
   `origin = 'migration'`, check); `template_version_id` FK not null; `origin` varchar(20) check in
   (`new`, `update`, `carry_forward`, `migration`); `carried_from_id` FK `assessment`, check
   `(origin IN ('update','carry_forward')) = (carried_from_id IS NOT NULL)`. Unique partial index
   `uq_assessment_visit` (`visit_id`) `WHERE is_active AND visit_id IS NOT NULL`; index
   (`patient_id`, `created_at`). Source: `Tbl_QuestionnaireAnswers` (9.14.12, F-22).
7. `assessment_version` (branch): `assessment_id` FK not null; `number` integer not null; `kind`
   varchar(20) check in (`filled`, `carried_forward`, `updated`, `migrated`); `primary_concern_id`
   FK `concern`, check `kind = 'migrated' OR primary_concern_id IS NOT NULL`; `observations` text;
   `filled_by` FK `app_user`; `filled_at` timestamptz not null. Unique (`assessment_id`, `number`).
   `__audit_masked__ = ("observations",)`.
8. `assessment_selection` (branch): `assessment_version_id` FK not null; `kind` varchar(20) check in
   (`secondary_concern`, `treatment_interest`, `area`); `concern_id` FK `concern`;
   `treatment_category_id` FK `treatment_category`; `area_id` FK `area_of_concern`; a check that
   exactly the column of its kind is set. Unique (`assessment_version_id`, `kind`, `concern_id`,
   `treatment_category_id`, `area_id`) with nulls not distinct.
9. `assessment_answer` (branch): `assessment_version_id` FK not null; `question_id` FK
   `checklist_question` not null; `text_value` text; `yes_no` boolean. Unique
   (`assessment_version_id`, `question_id`). `__audit_masked__ = ("text_value",)`.
10. `assessment_answer_option` (branch): `answer_id` FK not null; `option_id` FK `checklist_option`
    not null. Unique (`answer_id`, `option_id`).

Every foreign key is `ON DELETE RESTRICT`. `Docs/DATA_DICTIONARY.md` is regenerated
(`backend/scripts/gen_data_dictionary.py`).

**Settings (inv#16).** No new setting (PRD req. 15). The Later-stage entry
`registration.intake_checklist_version` is **removed** from the catalogue (decision 6): it was never
changeable (409 `setting_later_stage`), so no value can be stored; §11's row "Reception intake
checklist" maps in `tests/test_settings.py` to the home "checklist templates (F-07, Settings ›
Checklists)" instead of the key.

**Permissions (inv#3; module `assessments`, title "Initial assessment"; Open architecture decision
3).**

| Code | Meaning | Default roles |
|---|---|---|
| `assessments.view` | See assessments, their versions and the "Assessment not done" status | admin, manager, reception, doctor, procedure_staff |
| `assessments.fill` | Fill a new assessment, Update (pre-filled new) and No change (carry forward) | admin, reception, doctor |
| `assessments.update` | Save a new version of a saved assessment | admin, doctor |
| `checklists.manage` | Create and rename checklist templates and edit their questions and options | admin |

The Checklists screen reads with `require_any("checklists.manage", "admin.settings.view")`, so the
manager sees it read-only as they see Settings. The two masters use `masters.view` and
`masters.manage`. §3.2's "Initial assessment" row (Admin V, Manager V, Reception F, Doctor F,
Procedure staff V) is followed except that the administrator holds every code (PRD req. 11) and
reception does not update by default (decision 1); the Master PRD version at Verify records it.

**Routes** (prefix `/api/v1`; every error is `{error: {code, message, field, request_id,
details?}}`; each route has an organisation and a branch isolation case; another organisation's or
branch's record answers 404).

| Method and path | Rule | Purpose and errors |
|---|---|---|
| `GET /checklists` | `require_any("checklists.manage", "admin.settings.view")` | Templates with use, current version number, question count, questions needing options |
| `GET /checklists/{id}` | as above | Template, the current version with questions and options, `used`, readiness, the version list |
| `GET /checklists/{id}/versions/{number}` | as above | A past version, read only |
| `POST /checklists` | `require("checklists.manage")` + `Idempotency-Key` | `{name, use}`; 201 with version 1 empty; 422 `checklist_use_not_enabled`; 409 `checklist_use_taken` |
| `PATCH /checklists/{id}` | `require("checklists.manage")` | `{name, version}`; 409 `stale_record` |
| `PUT /checklists/{id}/versions/current` | `require("checklists.manage")` + `Idempotency-Key` | `{version, questions: [{question_key?, text, kind, required, is_active, options: [{option_key?, label, is_active}]}]}` in order; 200 `{version, created, number, not_ready: [question_key]}`; 409 `stale_record`; 422 `question_missing`, `option_missing`, `options_not_allowed` (options on a free-text or yes/no question), `too_many`, `required`, `invalid_value` |
| `GET /assessments/options` | `require("assessments.view")` | Active concerns, areas and treatment categories; the current reception-intake version with its questions, options, counter and readiness; the user's `can` flags; today on the branch clock |
| `GET /patients/{patient_id}/assessments` | `require("assessments.view")` | Panel summary: today's visits at the active branch each with its assessment or none; the latest assessment's summary; `suggest_update`; the patient's assessments newest first (paged by `patients.page_size`); 404 for a patient the actor may not see |
| `GET /assessments/{id}` | `require("assessments.view")` | Header, its own template version's questions and options (deactivated included), the latest version, the version list with `changed` |
| `GET /assessments/{id}/versions/{number}` | `require("assessments.view")` | One version and what it changed |
| `GET /assessments/{id}/prefill` | `require("assessments.fill")` | The current version with the mapped answers (`rules.carry_answers`); 409 `checklist_not_ready` |
| `POST /assessments` | `require("assessments.fill")` + `Idempotency-Key` | `{visit_id, template_version_id, template_version, primary_concern_id, secondary_concern_ids, treatment_interest_ids, area_ids, observations, answers, carried_from_id?}`; 201; 422 `required`, `invalid_value`; 409 `outside_location`, `patient_closed`, `patient_inactive`, `visit_not_today`, `assessment_exists`, `checklist_changed`, `checklist_not_ready` |
| `POST /assessments/carry-forward` | `require("assessments.fill")` + `Idempotency-Key` | `{visit_id, from_assessment_id}`; 201; 409 as above plus `not_latest_assessment`, `carry_forward_inactive_values` |
| `POST /assessments/{id}/versions` | `require("assessments.update")` + `Idempotency-Key` | `{version, primary_concern_id, …, answers}`; 201; 422 `required`, `invalid_value`; 409 `stale_record`, `patient_closed`, `patient_inactive` |

There is no `DELETE` route in either module; a test reads the route table.

**Migration loader (T03; PRD req. 10; REQ-ASM-007, REQ-ASM-010, §9.13.9; inv#23, inv#24).**
- `migration/columns.py`: `Tbl_Questionnaire.qid` → `mapped("checklist_question.legacy_id")`,
  `question` → `mapped("checklist_question.text")`, `type` → `mapped("checklist_question.kind
  (Selective → single choice; descriptive → free text)")`. The key stays `qid`. For the options,
  the loader also reads two columns of `Tbl_QuestionnaireAnswers`: the question key and the answer
  value, for choice questions only (decision 5); no patient, visit or user column of that table is
  read, and the table stays F-22's to load (its column dispositions stay F-22's). The names are the
  Appendix's and are corrected at the first real trial (`EXT-36-3`).
- `loaders/archive_only.WAITING` loses `("Tbl_Questionnaire", "F-07")`; the rows stay archived whole
  by `archive_tables` as before. `inventory.py` needs no change (the table is already a 9.13.9 data
  table).
- `loaders/questionnaire.py`, section "reception intake checklist", placed in `LOAD_ORDER` after
  `clinical.SECTION`:
  1. Find version 1 through `migration_map` (legacy table `Tbl_Questionnaire`, key `@template`,
     target `checklist_template_version`; `@` never occurs in a `qid`). If none: use the
     organisation's active reception-intake template when one exists with no version used and no
     question (an empty template made in development), else create the template "Reception intake"
     with version 1, and record the map.
  2. Read the rows with `read_rows` in key order. For each row whose `qid` is **not** yet mapped to
     a `checklist_question`: if version 1 is not used, add the question at the end of version 1
     (`text` ← `convert.text(question)`, an empty text loads as "(missing question)", inactive,
     with the issue `question_text_missing`; `kind` from `type` by `value_maps.normalise`:
     `selective` → `single_choice`, `descriptive` → `free_text`, any other value → `free_text` with
     the issue `question_type_unknown`; `required` false; a new key), map it and count `added`; if
     version 1 is used, count `not_added_template_in_use` and list the issue.
  2a. **Options from past answers (decision 5).** For each choice question added in step 2, read the
     answer values recorded for its `qid` in `Tbl_QuestionnaireAnswers` (`read_rows`, the question key
     and the value column only, read-only, inv#23). Each value is cleaned with `convert.text`; empty
     values are skipped; values equal after trimming and case-folding are one option (the first
     spelling met in key order is kept). The distinct values become the question's active options in
     alphabetical order, each with a new key; a value longer than the 200-character option cap is not
     loaded and listed `option_too_long`; a question with more than 50 distinct values loads the first
     50 alphabetically and is listed `options_capped`. A choice question with no recorded answer gets
     no options and is listed `question_options_missing`. Free-text (`descriptive`) answers are never
     read. Options of a question already mapped are **never updated** on a repeat run (inv#24); while
     version 1 is unused, a new distinct value met on a repeat run is added as a new option (counted
     `option_added`), once used it is counted `not_added_template_in_use`.
  3. A `qid` already mapped is **never updated**: counted `kept` (inv#24: what the administrator set
     in the new system stays; the source is read only, inv#23).
  4. Anything added sets `ctx.masters_changed`, so an earlier sign-off is cleared.
- Reports, issues and the run record hold table names, legacy keys, ids, rule codes and counts only;
  no question text and no answer value (REQ-MIG-110, inv#21).
- **Master review** (decision 5): `review.ENTRIES` gains the entry "Reception intake checklist"
  (`checklist_question`, no Admin › Masters key; `_display` reads `text`) with one required
  `AddedField("options", "Kind and options")` whose `missing` lists the active choice questions of
  the current reception-intake version without an active option (a migrated question with no
  recorded answers). A required added field already blocks the sign-off (`review.py`), so the clinic
  cannot sign the master review off until each such question has options entered on Settings ›
  Checklists. The clinic also reviews the options loaded from past answers there (merging spellings,
  confirming single or multiple choice), as §9.13.9 says ("Options of choice questions confirmed on
  the master review").
- **For F-22:** past answers load as `assessment` (`origin = migration`, visit matched where the
  source allows, else empty) with one `assessment_version` (`migrated`, `filled_by` and `filled_at`
  from the source) and answers against version 1's questions found through `migration_map`
  (`Tbl_Questionnaire`, `qid`). A legacy choice answer meets the option loaded from its own value
  (the option label equals the cleaned value), unless the clinic changed it; F-22 decides that case; the tables admit a `text_value` on any answer, and the service refuses one on a
  choice question for every kind but `migrated`.

**Changes to F-06 code (no behaviour change):** `_locked` gets the public name `lock_patients`.

**Changes to F-05 code:** `columns.py` (three dispositions), `archive_only.py` (one `WAITING` entry
and the docstring), `loaders/__init__.py` (one section), `review.py` (one entry and one added field).

**Changes to F-03 code:** the catalogue entry `registration.intake_checklist_version` removed.

**Changes to F-04 code:** two `_simple` entries in `masters/catalogue.py` and the two models.

## Security implications

- **Isolation.** Assessments and their rows are scoped to the organisation and the actor's branches
  (inv#2); templates to the organisation. Another organisation's or branch's assessment, template or
  version answers 404. The patient is read through `clinic_patients`; a visit through `scoped(Visit)`
  and must be the patient's. Doctors see every assessment at their branches (no own-patient rule,
  PRD req. 11).
- **Server-side permissions** on every route (inv#3): fill, update and template edits each have their
  own code; the screens hide actions without them, and the server refuses anyway.
- **Clinical text.** Observations and free-text answers are masked in the audit row (inv#6, inv#21);
  never logged; validation errors name the field and never repeat the value; free text refuses
  control characters. The panel summary carries no free text. Only ids travel in URLs.
- **Integrity.** Patient, assessment and template-version locks make the one-per-visit rule, the
  versions and the in-place-or-next rule exclusive; `uq_assessment_visit` is the backstop. `version`
  refuses outdated copies, idempotency keys replay repeated submissions (inv#11). Nothing is
  deleted: questions and options are deactivated, assessment versions are append-only (inv#5). A
  closed duplicate keeps its assessments and is not assessed (inv#22).
- **Migration.** The loader reads through F-05's SELECT-only reader and read-only guard (inv#23),
  never updates a loaded question (inv#24), and runs only through the `migrate` command with
  `migration.manage`.
- **No real data** in seeds, tests or screenshots; the fake source keeps invented questions (inv#8).

## Rollback

- **Before real use** (no assessments typed by the clinic, no migration of real data): revert the
  merge commit, then `alembic downgrade a3f7c9e1d5b8`. The downgrade drops the ten new tables (all
  development and test rows) and the two key sequences. Permission rows added by `sync-permissions`
  stay without routes (existing behaviour for unknown codes). The removed Later-stage setting returns
  with the revert; no value was stored for it. Tbl_Questionnaire returns to "waiting F-07"; its rows
  stay archived in `legacy_record`; `migration_map` rows of the loader point at dropped tables and are
  deleted by the downgrade (organisation's rows with target tables `checklist_template_version` and
  `checklist_question`), so a later run starts clean.
- **After the clinic has recorded assessments:** no downgrade, because assessments are clinical
  records (inv#5). Fix forward with a new migration (inv#4). There is no Settings switch (PRD req.
  15); a faulty template is corrected by saving a new version, which never changes filled
  assessments.

## Testing

Risk-proportionate. The high-risk parts get direct, adversarial tests: the in-place-or-next-version
rule and its race with a fill, keep-against-version, one current assessment per visit under two
simultaneous saves, the version conflict, carry forward with inactive values, the role defaults,
isolation, masking, and the loader's read-only and repeat-run rules. Pure rules get unit tests
without a database (inv#9). Screens get component tests and one desktop browser journey.

| Task | Focused tests (run while building) |
|---|---|
| T1 | `tests/test_checklist_rules.py` (no database): `plan_save` (unused → in place; used → next version with keys kept and deactivated rows copied; a missing question or option refused; options on free text or yes/no refused; caps), `ready`, `copy_for_next`. `tests/test_checklists.py`: create (use not enabled, use taken), rename with `version`, save in place on an unused version, save on a used version creates n+1 and leaves n and its answers unchanged (BR-ASM-010), deactivated question and option still listed on the old version, a stale counter 409, a repeated save with one `Idempotency-Key` makes one version, a fill holding the version racing a save (two sessions) gives a new version, not an in-place edit; no `DELETE` route; audit rows. `tests/test_masters_framework.py` with the two masters (no delete, deactivated value kept, Used in counts from the new foreign keys); `tests/test_permissions_declared.py`, the role-defaults test with the four codes; `tests/test_settings.py` with the retired key (the deliberate change below); migration up and down; data dictionary test |
| T2 | `tests/test_assessment_rules.py` (no database): `validate_answers` (required, kinds, single choice exactly one, options of the question only), `carry_answers` (kept, dropped question, dropped option, kind change, new question empty), `changed`. `tests/test_assessments.py`: fill with every check (primary reason required; inactive concern, area, category or option refused; required question; a question of another version refused); closed and inactive patient refused; outside location; visit not today, another patient's visit; one assessment per visit, also with two simultaneous fills (two sessions) giving one assessment and one `assessment_exists`; repeated fill with one key makes one record; `checklist_changed` after an in-place edit; `checklist_not_ready`; AC-ASM-01 (No change copies the last answers onto today's visit, linked, same template version, new who and when); carry forward refused for a non-latest source and with a deactivated value; Update saves against the current version with `carried_from_id`; AC-ASM-03 (a doctor's update makes version 2; version 1 and 2 readable with who and when); two simultaneous updates give one version and one `stale_record`; reception refused 403 on update by default; an assessment still shows its own template version after the template changed (AC of CAP-03); the audit row masks observations and free-text answers; a value never appears in an error body or the log (`caplog`) |
| T3 | `tests/test_migration_questionnaire.py` with the fake source only: 25 invented questions (17 `Selective`, 8 `descriptive`, one unknown type, one empty text) become version 1 with their legacy ids, kinds and order, issues `question_type_unknown` and `question_text_missing`; invented past answers in the fake `Tbl_QuestionnaireAnswers` become each choice question's options (distinct after trimming and case-folding, alphabetical, empty skipped, over-long listed `option_too_long`, more than 50 listed `options_capped`); a choice question with no answers has no options and is listed `question_options_missing`; free-text answers are never read; no answer value or question text appears in a report, issue or log; a repeat run after the administrator edited texts, kinds and options changes nothing and counts `kept`; a new invented `qid` is added while version 1 is unused and listed `not_added_template_in_use` once used; the source is never written (the engine's guard test runs the loader); the master review lists the choice questions without options and refuses the sign-off until they have options; the dry run rolls back; `tests/test_migration_engine.py`, `test_migration_value_maps.py` (deliberate change below) and `test_migration_review.py` green |
| T4 | `tests/test_assessment_reads.py`: options; the panel summary (today's visits with and without an assessment, AC-ASM-02: "not done" and nothing else blocked, the latest assessment, `suggest_update` true only for an Active journey started after the last assessment and false for an older or closed one and for a journey the user may not see); detail against its own version with deactivated items marked; one version with `changed`; pre-fill. `tests/test_isolation_assessments.py`: every route of both modules from the route table has an organisation and a branch case; 404 |
| T5 | Vitest `features/assessments/*.test.tsx`: the panel section (not done with Fill, done with status, No change and Update, the suggest note, loading, empty, error), the form (required main reason and question, check grids, each kind, refusal on its field), the view with version history; `features/checklists/*.test.tsx`: list, builder (add, edit, reorder by buttons, deactivate, options, the in-use notice), preview, read-only without `checklists.manage`. `CheckGrid`, `QuestionField`, `VersionList` in `components.test.tsx`, the gallery and `look.test.ts`. Playwright `e2e/assessments.spec.ts` at desktop width: the administrator adds options in Settings › Checklists; reception opens a visit for an invented patient and fills the assessment; on a second invented visit chooses No change; a doctor updates an answer and sees both versions; screenshots with `E2E_SCREENSHOTS` beside the prototype's assessment page and the masters list |

**Deliberate changes to existing tests (the only ones):**
1. `tests/test_settings.py`: the §11 row "Reception intake checklist" maps to the home "checklist
   templates (F-07, Settings › Checklists)"; the key leaves the defaults (line 202), the Later-stage
   list (line 318) and the change-refused case (line 535).
2. `tests/test_migration_value_maps.py` lines 313 to 318: `Tbl_Questionnaire` is still archived
   whole (313 stays) but is no longer counted `waiting_F-07`; it is counted `added` by the new
   section.

Following the Product Owner's A6 decision, the full backend suite runs once per Feature, after the
last integration, not per task. Vitest and the desktop browser tests run at Feature Verify and in
CI.

## Material scope

- `backend/app/modules/checklists/` (new: `__init__.py`, `models.py`, `rules.py`, `service.py`,
  `routes.py`, `schemas.py`)
- `backend/app/modules/assessments/` (new: `__init__.py`, `models.py`, `rules.py`, `service.py`,
  `reads.py`, `routes.py`, `schemas.py`)
- `backend/alembic/versions/<date>_<rev>_f_07_initial_assessment.py` (new)
- `backend/app/main.py` (routers), `backend/app/models/registry.py` (models)
- `backend/app/core/permissions.py` (four codes, defaults, module title)
- `backend/app/modules/settings/catalogue.py` (one Later-stage entry removed)
- `backend/app/modules/masters/models/clinical.py` and `masters/catalogue.py` (the two masters)
- `backend/app/modules/patients/service.py` (`lock_patients`; no behaviour change)
- `backend/app/modules/migration/columns.py`, `loaders/archive_only.py`, `loaders/__init__.py`,
  `loaders/questionnaire.py` (new), `review.py`
- `backend/app/modules/audit/activity.py` (table labels)
- `backend/app/devdata/synthetic.py` (invented concerns, areas, a template with options, assessments)
- `backend/tests/` (the files above; `tests/migration/fake_source.py` gains 25 invented questions;
  the two deliberate changes)
- `Docs/DATA_DICTIONARY.md` (regenerated)
- `frontend/src/features/assessments/` (new), `frontend/src/features/checklists/` (new),
  `frontend/src/features/reception/PatientSummary.tsx` (the Assessment section),
  `frontend/src/features/settings/SettingsPage.tsx` (the link), `frontend/src/app/App.tsx` (routes),
  `frontend/src/components/layout/menu.ts` (one entry), `frontend/src/components/ui/CheckGrid.tsx`,
  `QuestionField.tsx`, `VersionList.tsx`, `frontend/src/features/dev/GalleryPage.tsx`,
  `frontend/src/components/components.test.tsx`, `frontend/src/styles/theme.css` (check grid and
  version list look only), `look.test.ts` if it lists parts
- `frontend/e2e/assessments.spec.ts` (new)
- At Verify: `Docs/codebase-state.md`, `Docs/Architecture.summary.md` (Modules, an Initial
  assessment data paragraph with the lock order, Runtime owners, Migration), `Docs/glossary.md`
  (Checklist template, Template version, Question kind, Assessment, Assessment version, Carry
  forward, Concern, Area of concern), `Docs/invariants.md` if a new rule is stated,
  `Docs/MASTER-PRD.md` (new version: F-07 task statuses; the doctor view in the patient panel until
  F-09; the generic builder with the `use` field and only reception intake enabled; the two masters;
  the carry-forward choice; the four permissions with their defaults; the tables
  `area_of_concern`, `assessment_version`, `assessment_selection`, `assessment_answer_option`; §11's
  intake row as the template, not a setting; §9.13.9 options confirmed on the master review),
  `Docs/features/70/ledger.md`

## Estimate

### Effort

Calibrated on the measured actuals of **F-10 (#62)**, the newest High-Risk feature, from its ledger:
agent compute per task about 49, 29 (resumed after a usage stop), 30, 33 and 33 minutes against
approved P50s of 0.6 to 1 h; one correction round of 2.2 min; the full backend suite 46.9 min;
Verify agents about 66 min. F-07 has more tables than F-10 (ten against four) and a builder screen,
but no change to merged booking or arrival code and fewer permission codes (four against eleven).
Its P50s sit near F-10's actual per-task time plus a margin for one correction round. The Master
PRD's five tasks map as shown; T05 (tests) is carried by each task.

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 6 h | 10.5 h |
| Agent compute | 4 h | 7.5 h |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| T1 (F-07-T01) Schema and migration (ten tables, two sequences), the two masters, the four permissions, the retired setting, `checklists` rules, service and routes (create, rename, whole-version save in place or as the next version, readiness), audit labels and masking, invented masters and template | 1 / 1.75 | 1.25 / 2.25 |
| T2 (F-07-T02) `assessments` writes: fill, Update with `carried_from_id`, carry forward, add a version; the today's-visit rule, the locks and the one-per-visit index, `rules.validate_answers`, `carry_answers`, `changed`; idempotency and conflicts; AC-ASM-01, AC-ASM-03, the AC of CAP-03 | 0.8 / 1.5 | 1 / 2 |
| T3 (F-07-T03) The questionnaire loader, column homes, `WAITING`, `LOAD_ORDER`, the master-review entry and its sign-off block, the fake source's invented questions, the deliberate F-05 test change | 0.6 / 1.25 | 0.8 / 1.5 |
| T4 (F-07-T02/T04, reads) Options, panel summary with today's visits and `suggest_update`, detail, version, pre-fill; route-table isolation for both modules; AC-ASM-02 | 0.6 / 1.25 | 0.8 / 1.5 |
| T5 (F-07-T04) The Assessment section, form, view with history; Settings › Checklists list, template page, builder and preview; `CheckGrid`, `QuestionField`, `VersionList` in the gallery; Vitest, desktop browser test and screenshots | 1 / 1.75 | 1.4 / 2.5 |

The critical path adds the full backend suite once (about 0.8 h) to the task sum (5.25 / 9.75 h).
Feature Verify and Release add about 1.5 / 2.5 h elapsed.

### Proof and validation cardinality

- **Configuration:** one: Python 3.12 with PostgreSQL 15 (CI service and the local machine),
  Node 22.
- **Focused local tests per task:** as in *Testing*. T1 also runs the masters, permissions and
  settings tests; T3 runs every migration test file, because it changes F-05's columns, waiting list,
  load order and review.
- **Concurrency tests:** two real sessions on `renew_test` (threads), not mocks: two fills of one
  visit, two updates of one assessment, a fill against a template save.
- **Largest expensive node:** the full local backend suite, about 47 min (F-10: 46.9 min), once per
  Feature (A6). The CI `Backend` job takes about 5 min.
- **Intermediate remote proof:** no `dia-ci-full` run is needed.
- **Feature-close integration:** the full backend suite once, with the F-03 and F-05 suites green
  apart from the two listed changes; Vitest; Playwright at desktop width with screenshots beside the
  prototype's assessment page and masters list, shown to the Product Owner before merge (tablet in
  the later pass; mobile web paused).
- **Mandatory selected CI at PR readiness:** `CI` / `Backend` and `CI` / `Frontend` green at the
  exact head.

### Confidence and unknowns

MEDIUM. Unknowns:
- the five Open architecture decisions marked **PO** (1 to 5) and decision 7; a different answer to 1
  or 4 changes T1 and T2 by under an hour each;
- the real `Tbl_Questionnaire` column names and type values, unproven until the first real trial
  (`EXT-36-3`); an unexpected type value loads as free text and is listed;
- whether the builder needs more than move up and down for reordering on long lists (25 questions);
- whether F-22 can match legacy answers to visits; F-07's tables allow an assessment without a visit
  only for `migration`.

### Cheaper safe alternative

A fixed intake form: the four fixed fields and the 25 questions as a template with versions, but no
builder screen (the administrator changes questions through the migration and Excel import only),
no Update pre-fill (No change or a blank new assessment), no suggest-Update note, and no
master-review entry. P50 2.75 h / P90 5 h compute. It is not chosen: it leaves PRD requirements 2 and
14 (the builder in Settings, REQ-ASM-010, D-27) and part of 8 unmet. Buying is not the cheaper safe
alternative (see Build / Reuse / Buy): every candidate still needs the same server tables and rules.

### Actuals and forecast

Not applicable yet: no task is past Ready.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-70-1` | After the migration loads version 1 from the current questionnaire, with choice options taken from the distinct past answers, the clinic reviews it in Settings › Checklists before go-live: confirms each choice question's kind (single, multiple or yes/no), merges or corrects the loaded options, enters options for any choice question that had no recorded answers, sets the required questions, and signs the master review off (which F-07 blocks until every choice question has options) | Product Owner, clinic administrator | open | deployment |
| `EXT-70-2` | The clinic enters its own Concerns and Areas of concern in Admin › Masters (or by Excel import) before go-live; development data is invented | Product Owner, clinic administrator | open | deployment |

## Execution recommendation

Recommended: two lanes for one stretch, T1 → (T2 ∥ T3) → T4 → T5. The sequential order
T1 → T2 → T3 → T4 → T5 is the fallback if the Product Owner prefers one lane.
- T2 needs T1's tables, masters and template service.
- T3 needs T1's template tables only. T2 and T3 meet the A8 safe class: no ordering dependency
  between them; disjoint modules (`assessments` and the F-06 lock helper for T2; `migration` loader,
  column homes and its master-review entry for T3); neither adds a schema change or migration (T1
  holds the only one); neither changes a shared interface, authz or data-access path, shared
  configuration, dependency or test fixture; neither is design-determining. Running them in parallel
  saves about 0.8 h elapsed; the trade-off is Feature-close integration at Verify (A8, A11), which
  the full backend suite once per Feature already provides. T3 needs T2 only through T4's ordering,
  so T4 starts when both are integrated.
- T4 needs T2's records to read.
- T5 needs the whole API.

```dia-concurrency
{"v": 1, "maxParallelTasks": 2}
```

T1, T2, T3 and T4 get the Opus reviewer: T1 for the schema, permissions and the in-place-or-next-version
rule, T2 for clinical records with versions and concurrency, T3 for the migration's read-only and
repeat-run rules, T4 because it owns the read paths of clinical assessments and the organisation and
branch isolation of every route of both modules (declared high-risk at the planning review, S2). T5
fits the Sonnet lane under the approved mixed-model rule. Implementation
can start once the planning package is approved: `EXT-70-1` and `EXT-70-2` block only deployment.

## Open architecture decisions

These are recommendations for the planning review. Items marked **PO** answer the PRD's open product
decisions or go beyond the PRD and need the Product Owner's explicit decision.

| Question | Recommendation | Decision |
|---|---|---|
| 1. Who may update a saved assessment (PRD open decision 1, req. 6) — **PO** | **The permission alone, no "until the doctor has seen it" state.** `assessments.update` is held by doctors and the administrator by default; any holder may add a version at any time, because every update is a new version with who and when, so nothing is ever overwritten and a time window protects nothing. The clinic may grant the code to reception in the permission matrix. Alternative: reception may also update until a doctor has viewed or updated it. That needs a recorded "viewed by a doctor" (a write on a read, and a definition of who counts as a doctor) and a second rule beside the permission; not recommended. || **Decided by the Product Owner (2026-12-19):** as recommended, by permission alone. |
| 2. Suggest Update when a new Active journey exists since the last assessment (PRD open decision 2, req. 8) — **PO** | **Yes, as a hint only.** `rules.suggest_update` is true when an Active journey of the patient, visible to the user, started after the latest assessment's `filled_at`; the panel shows a `Note`; nothing is blocked or preselected. It follows D-05 ("whenever a new concern or treatment starts"). Alternative: no hint (reception decides unaided). || **Decided by the Product Owner (2026-12-19):** yes, a hint only. |
| 3. Permission codes and role defaults (PRD open decision 3, req. 11) — **PO** | Four codes: `assessments.view` (admin, manager, reception, doctor, procedure staff), `assessments.fill` (admin, reception, doctor), `assessments.update` (admin, doctor), `checklists.manage` (admin); the Checklists screen also reads with `admin.settings.view`; the masters use `masters.view` and `masters.manage`. Procedure staff view, as §3.2 says. Alternative: a separate `checklists.view` code, which adds a code for a screen the manager already reaches through Settings. || **Decided by the Product Owner (2026-12-19):** the four codes and defaults as recommended. |
| 4. Publish step, or saving a used version makes the next one at once (PRD open decision 4, req. 2) — **PO** | **No Publish step.** One whole-version save: in place while the version is unused, the next version (immediately current) once it is used. The current version is the highest number, so there is no draft state and no current flag to disagree. BR-ASM-010 holds because a used version is never written. Alternative: a draft and an explicit Publish, which lets the administrator prepare changes without reception seeing them, at the cost of a second state, a second screen action and a rule for a draft older than the current version. || **Decided by the Product Owner (2026-12-19):** no Publish step. |
| 5. How source question types and choice options are derived (PRD open decision 5, req. 10) — **PO** | Types by the Master PRD's fixed rule (§9.13.9): `Selective` → single choice, `descriptive` → free text; any other value → free text, listed. The source questionnaire has no options column, so the options of each choice question are the distinct answer values recorded for it in `Tbl_QuestionnaireAnswers` (question key and value only, never a patient, visit or user column; free-text answers never read), loaded in the same run (loader step 2a). A choice question with no recorded answer gets no options and is listed; the master review blocks sign-off until every choice question has options, and filling is refused until the version is ready. Alternatives: (a) the administrator enters every option by hand; (b) a value map the clinic fills in the review; (c) no review entry. | **Decided by the Product Owner (2026-12-19), changed at the planning review:** options come from the migration, taken from the distinct past answers of each question; the administrator reviews them and fills any question with no recorded answers; the master-review entry blocks sign-off until every choice question has options. |
| 6. The Later-stage setting `registration.intake_checklist_version` | Retire it: the template's highest version number is the one authority for the current version, and a setting naming a version number would be a second one that could disagree. It was never changeable, so no value exists. §11's row "Reception intake checklist" is delivered as the template. | |
| 7. A starting list of concerns (§9.13.13: "starting list from section 4.3") — **PO** (minor) | No seeded list: the Master PRD holds no such list (its §4.3 is another section), and the PRD says the clinic enters its own values; development data invents them (`EXT-70-2`). Alternative: seed a generic starting list through `starting_values.py` for the clinic to confirm, once the Product Owner supplies it. || **Decided by the Product Owner (2026-12-19):** no seeded list; the clinic enters its own (EXT-70-2). |
| 8. The data model | Ten tables as in Contracts: full snapshot per assessment version, changes computed on read; selections and chosen options as rows with real foreign keys; stable question and option keys across template versions for carry forward; templates organisation-owned, assessments branch-owned; one active template per use; one active assessment per visit. | |
| 9. Which visit an assessment belongs to | A visit of the patient at the active clinic branch with `visited_at` today on the branch clock; fill and carry forward refuse another (`visit_not_today`); an update is not limited to today. Several visits today are listed separately. | |
| 10. Carry forward with values deactivated since | Refused with 409 `carry_forward_inactive_values` naming the fields; reception uses Update, whose pre-fill drops the inactive values (inv#19). Alternative: carry the inactive values over, which breaks "not accepted for new records". | |
| 11. Screens and differences from the prototype | As listed under *Screens*, with differences P1 to P11 for approval. The Checklists builder has no prototype screen (P7). | |

## Design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Master PRD CAP-03: REQ-ASM-001 to 010, BR-ASM-009 to 011, VR-012 to 016, AC-ASM-01 to 03, D-05, D-06, D-27; REQ-MST-003 and AC-MST-02; §9.13.9 and §9.14.12; §3.2 "Initial assessment"; the definition decisions in PRD #70. Hard boundaries: inv#2, inv#3, inv#4, inv#5, inv#6, inv#11, inv#14, inv#19, inv#21, inv#22, inv#23, inv#24. Implementation preferences, not blockers: the technical caps (200 questions, 50 options, text lengths), the stable key sequences, the full snapshot per version, the three new shared parts (inv#13 requires shared parts), the master-review entry (decision 5, for the Product Owner), and the suggest-Update hint (decision 2). |
| **2. Current runtime owner(s)** | Assessments, templates, concerns, areas: none (no table, route or screen on `develop`). `Tbl_Questionnaire`: archived whole by F-05 and counted `waiting_F-07` (live, `archive_only.WAITING`; `columns.py` dispositions "home built by F-07"). The setting `registration.intake_checklist_version`: declared, Later stage, read by no code (built-but-unwired). The patient panel: live in F-06, with F-10's Journeys section. `Tbl_QuestionnaireAnswers`: inventory data table for F-22, not read by any loader. The current application: reference only, not read (inv#8). |
| **3. Relevant historical evidence** | F-05 tech spec #36 decision 2 (homes built by later features; rows archived meanwhile) and the master review's required added fields blocking sign-off; F-04's rule that masters are declared once and never deleted (inv#19); F-10's patterns: `__audit_masked__` for free text, origin values allowed ahead of their feature, the patient-row lock first (F-06 Verify R1). |
| **4. Prior failure / superseded approach** | (a) The current application keeps a fixed questionnaire that the clinic cannot change without a release, and a change would silently alter what older answers meant (PRD Problem). (b) The prototype pre-fills every visit from the last assessment and saves a new one, so "nothing changed" and "re-entered" look the same. (c) The prototype's "medical history" master makes clinical questions a flat checkbox list without versions. (d) F-03 reserved a setting holding a version number, a second place to say which version is current. |
| **5. Why this design does not repeat it** | Templates are data with versions; a used version is never written, so an assessment always shows the questions it was answered against. No change and Update are separate, recorded origins linked to their source. Medical history is template questions with kinds and required flags. The current version is the highest number, with no setting beside it. |
| **6. Responsibility-boundary test** | There is no probabilistic component. Each user meaning has one authority: which version is current (highest `number`); edit in place or make the next version (`checklists.rules.plan_save` under the version lock); whether a version can be filled (`checklists.rules.ready`); what a valid answer set is (`assessments.rules.validate_answers`); what carries into an Update (`assessments.rules.carry_answers`); what a version changed (`assessments.rules.changed`); whether to suggest Update (`assessments.rules.suggest_update`); which visit may be assessed (the today's-visit check in `assessments.service`); access (`require` per route); scoping (`scoped`); change history (audit hook). The screens show and ask; they never recompute. |

**Responsibility classification**

| Responsibility | Class |
|---|---|
| Current version, readiness, version changes, pre-fill mapping, suggest Update, panel summary, version history | RECONSTRUCTION / MECHANICS |
| Loading version 1 from `Tbl_Questionnaire` | MECHANICS |
| Choosing answers, the primary reason, No change or Update, updating an assessment, writing questions and options | REASONING (the receptionist's, doctor's or administrator's judgement) |
| Scoping, permissions, used versions never written, one assessment per visit, active values only, idempotency, stale copies, no deletion, free-text masking, the migration's read-only and repeat-run rules | HARD ENFORCEMENT |

**Displaced owners**

| Owner | Disposition |
|---|---|
| `archive_only.WAITING` entry for `Tbl_Questionnaire` and its `waiting_F-07` count | REPLACE: by the questionnaire loader; rows still archived whole |
| `columns.py` dispositions `archived("… home built by F-07")` | REPLACE: by `mapped(...)` |
| Setting `registration.intake_checklist_version` (Later stage, unread) | DELETE: removed from the catalogue; never stored (decision 6) |
| `patients/service._locked` | REUSE: given the public name `lock_patients`, behaviour unchanged |
| `tests/test_migration_value_maps.py` waiting assertion; `tests/test_settings.py` intake key | REUSE / MODIFY: the two deliberate changes |

**Historical mechanisms**

| Mechanism | Principle it protected | Protected now by | Disposition |
|---|---|---|---|
| The current application's fixed 25-question questionnaire | Every new patient is asked the same intake questions | REQ-ASM-010, D-27: version 1 from it, then versions | REPLACE (data with versions) |
| F-05's archive-until-home for later features | No source row is lost before its home exists | `archive_tables` (unchanged) plus the loader | REUSE |
| F-05's required added fields blocking sign-off | The clinic confirms what the migration cannot know | The review entry for choice options | REUSE |
| The prototype's carry-forward by default | Returning patients are not asked everything again | REQ-ASM-006, D-05: No change and Update | SIMPLIFY (an explicit choice) |
| Loading past answers (`Tbl_QuestionnaireAnswers`) | History is migrated (D-23) | §9.14.12, F-22, against version 1 | DEFER: F-22; the evidence that promotes it is F-22's load design |

---

*Frozen revision: <commit SHA, filled in once the planning package that binds this spec is approved
by the one planning `dia-decision`>.*
