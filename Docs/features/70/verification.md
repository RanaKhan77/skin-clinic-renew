---
verifiedRevision: 147af6af5f84da094ec67f7a79288fbc926ea0bd
---

# Verification — F-07 Initial patient assessment (#70)

*Traceability of the approved scope through to implementation and tests.
Regenerated from live state on each `Verify Feature #70` run.*

## Verified revision

The `verifiedRevision` front-matter line above is the Feature-branch head this report was
produced against (`feature/F-07-initial-assessment`, head at the time of writing `ffb3867`; the line
holds a placeholder that the coordinator replaces with the verified head). `release` refuses to merge
if anything other than this file changed since. The code and tests at the verified head equal the
merged repair head `c8845af` (the merge of the Verify repairs R1 and R2) plus the canonical documents
merged at `ffb3867` (Master PRD 0.1.11, Architecture summary, glossary, codebase state, invariant
inv#26 added): the commits after `ffb3867` change the ledger only.

Approved scope: `Docs/features/70/PRD.md` and `Docs/features/70/tech-spec.md`, approved by the
planning decision 7869466290 (package `6b2aa710…`), the define decisions in the PRD decision log, and
the decisions listed below.

Task integration heads: T1 #71 `bbfc5bf` · T3 #73 `d5be517` · T2 #72 `73bacf9` · T4 #74 `65bb744` ·
T5 #75 `8810981`. T2 and T3 ran in two lanes in parallel; T2 was re-anchored onto the Feature head after
T3 at `317a633` (conflict-free, patch identical) and integrated after it. After T5: the full backend
suite ran at Feature head `ba1e5fb` (**1944 passed in 55.8 min**). Verify: repairs R1 and R2 merged into
the Feature branch at `c8845af`; the canonical documents (Master PRD 0.1.11, inv#26) merged at
`ffb3867`. Later commits change the ledger only.

Migration: one, `17952f8a08c1` (`f_07_initial_assessment`, created in T1 and revising F-10's
`a3f7c9e1d5b8`). It is the Alembic head. It creates eleven tables: the two masters `concern` and
`area_of_concern`, and nine checklist and assessment tables, `checklist_template`,
`checklist_template_version`, `checklist_question`, `checklist_option`, `assessment`,
`assessment_version`, `assessment_answer`, `assessment_selection` and `assessment_answer_option` (the
tech spec calls them "ten tables and the two masters"; the test name keeps that wording). It also
creates the key sequences, keys, indexes and constraints. No later task changed the schema.

Product Owner decisions that set or narrowed requirements (cited, not waivers):

- **Definition decisions** (PRD decision log, 19 Dec 2026): F-07 starts next; the doctor sees and
  updates the assessment in the Reception patient panel until F-09; a generic checklist builder with a
  `use` field, only reception intake enabled, version 1 loaded from the current questionnaire by the
  migration, F-22 loading past answers; two new masters, Concerns and Areas of concern, with treatment
  interests from F-04's treatment categories; reception chooses No change or Update for a returning
  patient (D-05).
- **Tech spec decisions 1 to 7** (PRD decision log, 19 Dec 2026): (1) update by `assessments.update`,
  no "until the doctor has seen it" state; (2) a hint to Update after a new Active journey; (3) four
  permission codes `assessments.view`, `assessments.fill`, `assessments.update`, `checklists.manage`
  with the spec's role defaults; (4) no Publish step, a used version is never written and the next is
  made on save; (5) types by the fixed rule (Selective is single choice, descriptive is free text) and
  the options of migrated choice questions from the distinct past answers of each question;
  (6) the Later-stage setting `registration.intake_checklist_version` retired; (7) no seeded list of
  concerns (EXT-70-2).
- **Planning review S1:** the options of the migrated choice questions come from the distinct past
  answers of each question (changed from a value map reviewed by the clinic); a choice question with no
  recorded answers gets no options and the migration's master review blocks sign-off until it has them
  (EXT-70-1). **Planning review S2:** T4 is high-risk (patient clinical records read with their rights).
- **Planning decision 7869466290** (package `6b2aa710…`): approved the PRD, the tech spec, the task plan
  and the estimate.
- **Directed path A6** (#36 comment 7812004286 and #44 comment 7812004795): the full backend suite runs
  once per Feature, after the last integration, not per task.
- **Desktop-only browser tests** (comment 7744215012 on #11): Playwright and sign-off screenshots at
  desktop width; tablet in a later pass; mobile web paused.
- **Verify sign-off, comment 7873192744:** the desktop screenshots and the prototype differences P1 to
  P11 and the new ones from T5 (header with patient number and mobile; the side card "Visit and
  checklist" with Save assessment / Save new version and Cancel instead of "Save and send to doctor";
  per-visit buttons in the panel; the version history side list; Settings › Checklists built from the
  Masters and Settings patterns, with a menu entry, a Settings link and a New checklist dialog) are
  approved.

## Traceability matrix

Test names are given as `file::test` (backend) or by test title (Vitest). "T1" to "T5" are the tasks
#71 to #75 (Master PRD F-07-T01 in T1, T02 in T2, T03 in T3, T04 in T4 and T5; T05 is carried by each
task's tests). Commits give the stub commit, then the failing-test commit (RED), then the
implementation; "R" rows are Verify repairs (failing-test commit, then fix); "C" is a review
correction (RED, then fix). The backend files are in `backend/tests/`; the Vitest files are
`frontend/src/features/assessments/assessments.test.tsx`,
`frontend/src/features/checklists/checklists.test.tsx` and `frontend/src/components/components.test.tsx`;
the browser test is `frontend/e2e/assessments.spec.ts`. Tech-spec elements are the bold paragraph
headings of its Architecture section. Commits by task:

- T1 #71: stubs `317ab5f`, RED `9f5bd57`, schema `91945be`, rights and masters `89b0d6a`, checklists
  module `79d7aca`, seed and data dictionary `71aa3b5`; correction C `454cbcd` (RED), `f903ca4` (fix).
- T2 #72: stubs `18e7967`, RED `13fbb78`, `e166f23`.
- T3 #73: stub `c1b8290`, RED `45198d1`, `4e00983`.
- T4 #74: stub `1c55fc8`, RED `6493e4f`, `45212d0`; correction C `e424b84` (RED), `07a8286` (fix).
- T5 #75: stubs `a7b9593`, RED `66481df`, `4ca00aa`, `f59c395`.
- Verify: R1 `899230f` (RED), `d465015`; R2 `8a1685e` (RED), `4f6085e`.

| Requirement (PRD) | Tech-spec element | Task (#) | Commit(s) | Test(s) | Status |
|---|---|---|---|---|---|
| 1 Checklist templates: name, use (only `reception_intake` enabled), numbered versions, ordered questions of four kinds with required and order, ordered options for choice kinds; one current version per template and use (REQ-ASM-003, D-27) | Templates and versions; Contracts (the migration) | #71 (T1), #75 (T5) | `317ab5f`, `9f5bd57`, `91945be`, `79d7aca`, `71aa3b5`; `a7b9593`, `66481df`, `4ca00aa` | `test_checklist_rules.py::test_the_uses_and_kinds`; `test_checklists.py::test_the_migration_creates_the_ten_tables_and_the_two_masters_with_shared_columns`, `test_the_migration_creates_the_keys_indexes_and_constraints`, `test_every_new_column_names_its_source_or_is_marked_added`, `test_the_migration_round_trips`, `test_create_makes_the_template_with_an_empty_version_1`, `test_create_refuses_a_use_not_enabled_a_missing_name_and_a_taken_use`, `test_a_repeated_create_with_one_key_makes_one_template`, `test_rename_carries_the_version_and_refuses_a_stale_copy`, `test_the_list_shows_use_current_version_and_questions_needing_options`, `test_current_version_is_the_highest_number_of_the_active_template_of_the_use`; `test_synthetic.py::test_the_synthetic_world_gets_an_invented_reception_intake_template`; Vitest (checklists) "lists the templates with their use, current version, questions and what needs options", "creates a checklist with one Idempotency-Key and opens it", "shows a refusal in the New checklist dialog (a second one for the use)" | **satisfied** |
| 2 Editing a template: add, edit, reorder, remove (deactivate) questions and options; an unused version edited in place; a used version never written, the save makes the next version; the earlier one and its answers stay; removal is deactivation, old answers still show it; outdated copy refused (REQ-ASM-010, BR-ASM-010, BR-ASM-011, inv#5, inv#11) | Templates and versions; Writes and locks | #71 (T1), #75 (T5), C | `9f5bd57`, `79d7aca`; C `454cbcd`, `f903ca4`; `66481df`, `4ca00aa` | `test_checklist_rules.py::test_an_unused_version_is_changed_in_place`, `test_a_used_version_is_never_changed_and_the_change_goes_to_the_next_version`, `test_a_save_with_nothing_changed_writes_nothing_even_on_a_used_version`, `test_reordering_is_a_change_and_numbers_the_order_from_the_list`, `test_a_left_out_question_is_refused_question_missing`, `test_a_left_out_option_is_refused_option_missing`, `test_removal_is_deactivation_and_a_deactivated_question_and_option_are_kept`, `test_options_on_a_free_text_or_yes_no_question_are_refused`, `test_a_choice_question_turned_free_text_keeps_its_options_only_deactivated`, `test_an_unknown_kind_an_unknown_key_and_a_repeated_key_are_refused`, `test_an_empty_question_text_or_option_label_is_required`, `test_texts_are_trimmed`, `test_the_caps`, `test_readiness_needs_an_active_option_on_every_active_choice_question`, `test_copy_for_next_keeps_keys_order_and_deactivated_rows`; `test_checklists.py::test_a_save_on_an_unused_version_changes_it_in_place`, `test_a_save_on_a_used_version_creates_the_next_and_leaves_the_used_one_and_its_answers`, `test_the_version_history_names_who_created_each_version` (R2), `test_a_deactivated_question_and_option_still_list_on_the_version_that_holds_them`, `test_after_a_used_version_a_burst_of_edits_makes_one_new_version`, `test_a_save_with_nothing_changed_makes_no_version`, `test_a_stale_copy_of_a_used_version_is_refused_against_the_next_version_after_its_in_place_edit` (C), `test_a_stale_counter_answers_409_and_changes_nothing`, `test_the_save_refusals_name_their_field`, `test_a_version_without_options_on_a_choice_question_is_saved_and_listed_not_ready`; Vitest (checklists) "saves the whole version in order with the counter it loaded and one Idempotency-Key, and reloads it", "says a save made the next version when the version was in use", "adds a question with its kind, and a new one is sent without a key", "removes a question that was added and not yet saved, but only deactivates a saved one", "reorders questions with the move buttons, which are keyboard buttons and stop at the ends", "reorders options, edits an option and deactivates one, keeping it in the payload", "deactivates a question and marks it, keeping it in the payload (removal is deactivation)", "shows a stale copy as a refusal with a way to reload", "names who created each version and when (tech spec: created by and at)" (R2) | **satisfied** |
| 3 Concerns and Areas of concern masters on the F-04 framework: added, edited, deactivated, reactivated, never deleted; treatment interests use treatment categories; invented development values (VR-012, VR-013, REQ-ASM-003, inv#19, inv#8) | Concerns and Areas of concern; Reuse | #71 (T1), #75 (T5) | `9f5bd57`, `89b0d6a`, `71aa3b5` | `test_masters_framework.py::test_the_two_f07_masters_are_declared_clinical_lists_with_the_master_rights`, `test_the_f07_masters_create_edit_deactivate_reactivate_and_never_delete`, `test_used_in_counts_the_f07_masters_from_the_assessment_foreign_keys`; `test_checklists.py::test_the_migration_creates_the_ten_tables_and_the_two_masters_with_shared_columns`; `test_assessment_reads.py::test_the_options_hold_the_active_masters_the_current_version_the_rights_and_today`; `test_synthetic.py::test_the_synthetic_world_gets_an_invented_reception_intake_template`; Vitest (assessments) "shows the fixed fields, the grids from the masters and every active question by its kind, in order" | **satisfied** |
| 4 Fixed intake fields: primary reason (required, one active concern), secondary concerns, treatment interests (active categories), areas of concern, reception observations, answers to the version's questions (required ones answered); who, when and the version set by the system (REQ-ASM-002, VR-012 to VR-016) | The assessment | #72 (T2), #75 (T5) | `18e7967`, `13fbb78`, `e166f23`; `66481df`, `4ca00aa` | `test_assessment_rules.py::test_a_complete_answer_set_is_returned_cleaned`, `test_empty_answers_to_optional_questions_are_dropped`, `test_a_required_question_must_be_answered`, `test_an_empty_answer_to_a_required_question_names_its_place`, `test_a_required_question_that_is_inactive_is_not_asked`, `test_a_single_choice_takes_exactly_one_option`, `test_an_option_of_another_question_is_refused`, `test_an_inactive_option_is_refused_for_a_new_answer`, `test_a_question_of_another_version_is_refused`, `test_an_inactive_question_cannot_be_answered`, `test_a_question_answered_twice_is_refused`, `test_an_answer_must_fit_the_kind_of_its_question`, `test_a_free_text_answer_has_a_cap`; `test_assessments.py::test_reception_fills_an_assessment_on_todays_visit`, `test_a_doctor_may_fill_too`, `test_the_primary_reason_is_required`, `test_an_inactive_or_wrong_master_value_is_refused`, `test_a_concern_of_another_organisation_is_refused`, `test_an_inactive_option_is_refused`, `test_a_required_question_must_be_answered`, `test_a_question_of_another_template_version_is_refused`, `test_a_version_with_a_choice_question_without_options_cannot_be_filled`; Vitest (assessments) "shows the fixed fields, the grids from the masters and every active question by its kind, in order", "needs the main reason and the required questions before it asks the server", "saves what was entered with the visit, the template version and one Idempotency-Key, then shows the assessment", "shows a server refusal on the question it names, by the place in the answers it was sent" | **satisfied** |
| 5 Assessment on the visit: belongs to a patient and a visit at the visit's branch; opened from the details panel when the patient has an open visit today; at most one current assessment per visit; a closed or inactive patient refused (REQ-ASM-001, REQ-ASM-004) | Which visit; The assessment; Writes and locks | #72 (T2), #74 (T4), #75 (T5) | `13fbb78`, `e166f23`; `6493e4f`, `45212d0`; `66481df`, `4ca00aa` | `test_assessments.py::test_a_closed_or_inactive_patient_is_refused`, `test_an_outside_location_is_refused`, `test_a_visit_not_today_or_at_another_branch_is_refused`, `test_a_visit_at_a_branch_the_user_does_not_hold_is_not_found`, `test_a_visit_holds_one_assessment`, `test_no_change_follows_the_visit_and_one_per_visit_rules`; `test_assessment_reads.py::test_the_panel_lists_only_todays_visits_at_the_active_branch`, `test_the_panel_of_a_closed_patient_offers_no_fill`, `test_the_panel_never_shows_another_patients_assessments`; Vitest (assessments) "opens the form for the visit from Fill assessment", "says when the visit is not open today", "says there is no assessment yet, and no open visit today, for a patient with neither" | **satisfied** |
| 6 Versions of an assessment: an update never overwrites, it saves a new version with the changed answers; every earlier version readable with who and when; history newest first with what each version changed (REQ-ASM-005, BR-ASM-009, AC-ASM-03) | Writes and locks; The assessment | #72 (T2), #74 (T4), #75 (T5) | `13fbb78`, `e166f23`; `6493e4f`, `45212d0`; `66481df`, `4ca00aa` | `test_assessment_rules.py::test_changed_names_nothing_for_an_identical_version`, `test_changed_names_the_fixed_fields_and_questions_that_changed`, `test_changed_for_the_first_version_names_what_it_holds`; `test_assessments.py::test_a_doctors_update_makes_version_two_and_keeps_version_one`, `test_reception_and_the_manager_may_not_update_by_default`, `test_an_update_from_an_outdated_copy_is_refused`, `test_an_update_follows_the_fill_checks`, `test_an_update_of_a_closed_patient_is_refused`, `test_an_update_of_another_branchs_assessment_is_not_found`; `test_assessment_reads.py::test_the_version_history_is_newest_first_with_who_when_and_what_changed`; Vitest (assessments) "starts from the latest answers against the assessment's own version and saves a new version", "shows a stale copy as a refusal that asks to reload", "lists every version newest first with who, when and what it changed", "opens an earlier version and shows its own answers" | **satisfied** |
| 7 Kept against its template version: an assessment shows the questions and options of the version it was filled against, including ones deactivated or changed later; a later version never changes a filled assessment (BR-ASM-010, AC of CAP-03) | The assessment; Templates and versions | #71 (T1), #72 (T2), #74 (T4), #75 (T5) | `79d7aca`; `e166f23`; `45212d0`; `4ca00aa` | `test_assessments.py::test_an_assessment_keeps_its_template_version_after_the_template_changed`; `test_checklists.py::test_a_save_on_a_used_version_creates_the_next_and_leaves_the_used_one_and_its_answers`, `test_a_deactivated_question_and_option_still_list_on_the_version_that_holds_them`; `test_assessment_reads.py::test_the_detail_shows_its_own_template_version_with_deactivated_items_marked`; Vitest (assessments) "shows the latest version against its own template version, deactivated questions and options marked" | **satisfied** |
| 8 Carry forward: the last assessment is shown; No change records a carried-forward assessment on today's visit linked to the one it carries, same answers and version; Update pre-fills a new assessment against the current version (dropped questions removed, new ones empty); none earlier means a new one; the journey hint (REQ-ASM-006, REQ-ASM-008, D-05, AC-ASM-01) | Returning patient; Writes and locks | #72 (T2), #74 (T4), #75 (T5), R1 | `13fbb78`, `e166f23`; `6493e4f`, `45212d0`, C `e424b84`, `07a8286`; `66481df`, `4ca00aa`; R1 `899230f`, `d465015` | `test_assessment_rules.py::test_carry_answers_keeps_answers_by_question_and_option_key`, `test_carry_answers_drops_an_option_no_longer_active`, `test_carry_answers_drops_a_choice_answer_left_with_no_option`, `test_carry_answers_drops_a_question_whose_kind_changed_or_that_is_no_longer_active`, `test_carry_answers_leaves_a_new_question_empty`, `test_carry_answers_onto_the_same_version_copies_everything`; `test_assessments.py::test_update_saves_a_new_assessment_against_the_current_version_linked_to_the_last`, `test_update_from_another_patients_assessment_is_refused`, `test_no_change_copies_the_last_answers_onto_todays_visit`, `test_no_change_needs_the_latest_assessment`, `test_no_change_with_a_value_deactivated_since_is_refused`, `test_no_change_from_a_migrated_assessment_is_refused_and_writes_nothing` (R1), `test_no_change_onto_another_patients_visit_is_refused`; `test_assessment_reads.py::test_suggest_update_is_true_only_for_a_journey_started_after_the_last_assessment`, `test_suggest_update_for_an_active_journey_started_after_the_last_assessment`, `test_no_suggestion_for_an_older_or_closed_journey`, `test_no_suggestion_for_a_journey_the_user_may_not_see`, `test_the_panel_carries_no_journey_data`, `test_the_prefill_maps_the_last_answers_onto_the_current_version`, `test_the_prefill_answers_not_ready_and_needs_fill`, `test_a_returning_patient_sees_the_latest_assessment_and_the_list_is_newest_first`; Vitest (assessments) "shows a returning patient the last assessment with No change and Update, and no Fill assessment (D-05)", "No change carries the last assessment onto today's visit with one request and shows the result", "tells reception to use Update when the last answers cannot be carried forward", "opens the pre-filled form from Update", "saves a new assessment against the current version with carried_from_id", "shows the journey hint to consider Update, and blocks nothing" | **satisfied** |
| 9 Doctor's view in F-07: the assessment in the Reception patient panel; with none for the open visit, "Assessment not done" and a Fill assessment button for a user allowed to fill it; nothing else blocked (REQ-ASM-005, REQ-ASM-009, D-06, AC-ASM-02) | Doctor's view in F-07; Screens | #74 (T4), #75 (T5) | `6493e4f`, `45212d0`; `66481df`, `4ca00aa`, `f59c395` | `test_assessment_reads.py::test_a_patient_with_no_assessment_today_shows_not_done_and_fill_and_nothing_else_is_blocked`, `test_a_done_visit_shows_the_status_and_the_latest_summary_without_free_text`, `test_doctors_see_every_patients_assessments_at_their_branches`, `test_the_options_say_when_the_version_is_not_ready`; Vitest (assessments) "shows \"Assessment not done\" with Fill assessment for a user who may fill, and blocks nothing else", "offers no Fill assessment to a user who may not fill (nothing is disabled)", "shows the done status with the version, who and when, and a View button", "lists the earlier assessments of the patient"; `assessments.spec.ts` "assessments: the administrator adds an option, reception fills and carries forward, the doctor updates and sees both versions" | **satisfied** |
| 10 Starting template from the current application: `Tbl_Questionnaire` (25 questions) loaded as version 1 of the reception-intake template with text, kind, order and legacy id; options of choice questions from the distinct past answers (key and value only, never free text or patient columns); a choice question with none gets none and the master review blocks sign-off; F-05 framework only, source never written (inv#23), a repeat run never overwrites an administrator's edits (inv#24); column homes (REQ-ASM-007, REQ-ASM-010, D-27, §9.13.9) | Migration loader; Changes to F-05 code | #73 (T3) | `c1b8290`, `45198d1`, `4e00983` | `test_migration_questionnaire.py::test_the_questionnaire_has_column_homes_and_no_longer_waits`, `test_the_section_runs_after_the_clinical_masters`, `test_the_25_questions_become_version_1_with_legacy_ids_kinds_and_order`, `test_choice_questions_get_their_distinct_past_answers_as_options`, `test_only_the_question_key_and_value_of_choice_answers_are_read`, `test_no_question_text_or_answer_value_reaches_a_report_issue_or_log`, `test_a_repeat_run_keeps_what_the_administrator_edited`, `test_a_new_question_is_added_while_version_1_is_unused_and_listed_once_used`, `test_a_new_answer_value_becomes_an_option_only_while_version_1_is_unused`, `test_the_master_review_lists_choice_questions_without_options_and_blocks_sign_off`, `test_the_source_is_never_written_and_every_statement_is_a_select`, `test_a_writable_source_stops_the_run_before_the_questionnaire_is_loaded`, `test_the_dry_run_rolls_back`, `test_an_empty_reception_intake_template_receives_the_questions`, `test_a_template_the_administrator_already_filled_is_not_loaded_into`, `test_an_answers_table_without_the_expected_columns_is_listed_not_a_stop`; `test_migration_value_maps.py` (the questionnaire no longer waiting for F-07, mapped and archived whole) | **satisfied** |
| 11 Permissions and isolation: four new codes with the role defaults; every route one rule; every query scoped to the organisation and the user's branches; another organisation's or branch's records answer not found; doctors see every patient's assessments at their branches (Master PRD §3; inv#2, inv#3) | Permissions; Routes; Security implications | #71 (T1), #72 (T2), #74 (T4) | `9f5bd57`, `89b0d6a`; `13fbb78`, `e166f23`; `6493e4f`, `45212d0`, C `e424b84`, `07a8286` | `test_checklists.py::test_the_four_codes_are_declared_with_their_role_defaults`, `test_every_route_declares_its_one_rule_and_there_is_no_delete_route`, `test_a_delete_request_is_refused_and_the_template_stays`, `test_the_manager_reads_read_only_and_the_other_roles_are_refused`, `test_a_role_with_only_checklists_manage_reads_and_writes`, `test_another_organisations_template_answers_404`; `test_assessments.py::test_each_write_route_declares_its_permission_and_there_is_no_delete_route`, `test_a_user_without_fill_is_refused`; `test_isolation_assessments.py::test_the_route_table_is_covered_by_the_cases_of_this_file`, `test_another_organisations_records_answer_not_found_on_every_route_that_names_one`, `test_guessed_and_huge_ids_answer_not_found`, `test_an_assessment_at_a_branch_the_user_does_not_hold_answers_not_found_on_every_route`, `test_a_user_holding_only_the_other_branch_reads_that_branch_and_not_ours`, `test_templates_belong_to_the_organisation_so_a_one_branch_user_reads_the_same_template`, `test_a_user_without_assessments_view_is_refused_on_every_assessment_read`, `test_each_read_route_declares_its_permission`; `test_assessment_reads.py::test_doctors_see_every_patients_assessments_at_their_branches`; `test_roles_matrix.py` (SPEC_DEFAULTS for the four codes); `test_permissions_declared.py::test_every_route_declares_exactly_one_access_rule`, `test_permission_codes_are_namespaced` | **satisfied** — decision where the spec was open: `checklists.manage` sits in its own permission module (see departures) |
| 12 Audit: templates, questions, options, masters and assessments audited; no typed value reaches a log or an error; the audit row masks free-text values (inv#6, inv#21) | Audit and privacy | #71 (T1), #72 (T2), #74 (T4) | `9f5bd57`, `91945be`, `79d7aca`; `13fbb78`, `e166f23`; `6493e4f`, `45212d0` | `test_checklists.py::test_the_activity_history_names_the_new_tables`, `test_template_writes_are_audited`, `test_free_text_answers_and_observations_are_masked_in_the_audit_row`; `test_assessments.py::test_free_text_is_masked_in_the_audit_rows`, `test_a_typed_value_never_reaches_an_error_body_or_the_log`; `test_assessment_rules.py::test_a_refusal_never_repeats_the_typed_value`; `test_assessment_reads.py::test_no_read_puts_a_typed_value_in_an_error_body_or_the_log`, `test_a_done_visit_shows_the_status_and_the_latest_summary_without_free_text`; `test_migration_questionnaire.py::test_no_question_text_or_answer_value_reaches_a_report_issue_or_log` | **satisfied** |
| 13 Idempotency and concurrency: `Idempotency-Key` on saving, carrying forward and a template save; a repeat makes one record; two simultaneous updates give one new version and one conflict; two carry-forwards or fills for one visit give one current assessment (inv#11) | Writes and locks | #71 (T1), #72 (T2), C | `9f5bd57`, `79d7aca`; C `454cbcd`, `f903ca4`; `13fbb78`, `e166f23` | `test_checklists.py::test_a_repeated_create_with_one_key_makes_one_template`, `test_a_repeated_save_with_one_key_makes_one_version`, `test_a_fill_holding_the_version_makes_a_racing_save_create_the_next_version`, `test_two_simultaneous_saves_on_a_used_version_give_one_new_version_and_one_stale_record` (C); `test_assessments.py::test_a_repeated_fill_with_one_key_makes_one_record`, `test_a_repeated_update_with_one_key_makes_one_version`, `test_an_update_from_an_outdated_copy_is_refused`, `test_a_visit_holds_one_assessment`, `test_two_simultaneous_fills_of_one_visit_give_one_assessment`, `test_two_simultaneous_updates_give_one_version_and_one_stale_record`, `test_a_template_changed_in_place_while_the_form_was_open_is_refused`, `test_a_form_of_a_version_that_is_no_longer_current_is_refused`; Vitest (assessments) "saves what was entered with the visit, the template version and one Idempotency-Key, then shows the assessment" | **satisfied** |
| 14 Screens follow the prototype: Settings › Checklists (list, version history, builder with reorder and deactivate, preview) and Reception › Assessment (section in the panel, fill and update form, carry-forward choice, version history); the two masters in Admin › Masters; loading, empty and error states; labelled, keyboard-accessible controls; prototype differences approved | Screens; Reuse; Differences from the prototype | #75 (T5), #74 (T4), R2 | `a7b9593`, `66481df`, `4ca00aa`, `f59c395`; R2 `8a1685e`, `4f6085e` | `components.test.tsx` "the check grid is a named group of checkboxes and reports the chosen ids", "the check grid marks an inactive value, shows an error and can be disabled", "a free-text question is a labelled text box that reports what is typed", "a yes/no question is a radio group of Yes and No", "a single-choice question is a radio group of its options and marks an inactive one", "a multiple-choice question is a check grid, and an error and a disabled state are shown", "the version list selects one version with a click and marks the selected one", "the gallery shows all three"; Vitest (assessments) "shows a loading state, then the error with a way to try again" (section, form and view), "shows a loading state while the assessments load", "leaves the section out without assessments.view, and asks the server for nothing", "is closed to a user without assessments.fill", "is closed to a user without assessments.update", "has no Update for a user without assessments.update", "shows another record as not found", "is closed to a user without assessments.view"; Vitest (checklists) "shows Checklists in Setup to users with checklists.manage or admin.settings.view, and to nobody else", "links to the checklists from the Registration tab of Settings", "shows an empty state, with New checklist for an administrator", "shows loading and the error with a way to try again", "shows a loading state while the list loads", "is closed to a user with neither right", "is read-only for the manager: the list, no New checklist", "shows the template, its versions newest first and the current version as the builder", "opens a past version read-only", "names the choice questions that still need options", "is read-only without checklists.manage: the questions in a table, no controls to change them", "shows loading, the error with a way to try again, and not found", "shows a record that is not found", "renders the active questions as the assessment form shows them, read-only, from the draft"; `assessments.spec.ts` "assessments: the administrator adds an option, reception fills and carries forward, the doctor updates and sees both versions" (passed twice at desktop width); desktop screenshots signed off in comment 7873192744 | **satisfied** — prototype differences P1 to P11 and the T5 additions approved by the PO (comment 7873192744) |
| 15 No Settings switch: the current application already has an intake questionnaire; no setting added except where a requirement needs one, read only through `get_setting` (inv#16) | Settings (no new setting); Changes to F-03 code | #71 (T1) | `9f5bd57`, `89b0d6a` | `test_checklists.py::test_the_later_stage_intake_setting_is_retired`; `test_settings.py::test_ac2_every_section_11_row_is_mapped` (the "Reception intake checklist" row maps to the checklist templates), `test_settings.py` catalogue tests (the retired `registration.intake_checklist_version` removed) | **satisfied** — decision 6: the retired setting is recorded under departures |
| AC-ASM-01 A returning patient with no new concern gets last visit's answers, filled, through No change | Returning patient | #72 (T2), #74 (T4), #75 (T5), R1 | `13fbb78`, `e166f23`; `45212d0`; `4ca00aa`; R1 `899230f`, `d465015` | `test_assessments.py::test_no_change_copies_the_last_answers_onto_todays_visit`, `test_no_change_needs_the_latest_assessment`, `test_no_change_from_a_migrated_assessment_is_refused_and_writes_nothing`; `test_assessment_reads.py::test_a_returning_patient_sees_the_latest_assessment_and_the_list_is_newest_first`; Vitest (assessments) "No change carries the last assessment onto today's visit with one request and shows the result"; `assessments.spec.ts` | **satisfied** |
| AC-ASM-02 A patient with no assessment shows "Assessment not done" and a Fill assessment button, and nothing else is blocked | Doctor's view in F-07 | #74 (T4), #75 (T5) | `45212d0`; `4ca00aa` | `test_assessment_reads.py::test_a_patient_with_no_assessment_today_shows_not_done_and_fill_and_nothing_else_is_blocked`; Vitest (assessments) "shows \"Assessment not done\" with Fill assessment for a user who may fill, and blocks nothing else", "offers no Fill assessment to a user who may not fill (nothing is disabled)" | **satisfied** |
| AC-ASM-03 After a doctor edits an answer, both versions are visible with who and when | Writes and locks; The assessment | #72 (T2), #74 (T4), #75 (T5) | `e166f23`; `45212d0`; `4ca00aa` | `test_assessments.py::test_a_doctors_update_makes_version_two_and_keeps_version_one`; `test_assessment_reads.py::test_the_version_history_is_newest_first_with_who_when_and_what_changed`; Vitest (assessments) "lists every version newest first with who, when and what it changed", "opens an earlier version and shows its own answers"; `assessments.spec.ts` | **satisfied** |
| AC of CAP-03 A changed template does not change filled assessments | Templates and versions; The assessment | #71 (T1), #72 (T2), #74 (T4) | `79d7aca`; `e166f23`; `45212d0` | `test_assessments.py::test_an_assessment_keeps_its_template_version_after_the_template_changed`; `test_checklists.py::test_a_save_on_a_used_version_creates_the_next_and_leaves_the_used_one_and_its_answers`; `test_assessment_reads.py::test_the_detail_shows_its_own_template_version_with_deactivated_items_marked` | **satisfied** |

## Frozen planning documents and later decisions / departures

`Docs/features/70/PRD.md` and `tech-spec.md` stay as approved. What changed after approval, or where
the spec was silent:

- **Permission module (T1):** `checklists.manage` is declared in its own permission module "Checklist
  templates", not in the `assessments` module the spec names. The four codes and their defaults are as
  approved (review non-trigger F3, taken to Verify).
- **Option spelling in the loader (T3):** the merged spelling of a choice option is the most frequent
  spelling with inner spaces collapsed (the spec said the first met in key order), and the source
  reader gained a keyed `SourceReader.distinct_for_keys` so only the question key and value are read.
- **An existing filled template (T3):** a template the administrator already filled is not loaded into
  (`checklist_template_exists`); the repeat run adds new questions or answer values only while version 1
  is unused and lists them once it is used.
- **Options mapped by a digest (T3):** options are mapped in `migration_map` by a digest of the answer
  value, so no value text reaches the map.
- **T1, saving:** a save that changes nothing writes nothing, and the version counters grow across the
  versions of a template (correction C, review #71 F1 and F2).
- **T4, the journey hint:** `suggest_update` compares the journey's `created_at` with the latest
  version's `filled_at`, and needs `journeys.view`; the pre-fill also requires `assessments.view`
  (correction C, review #74 F1) and carries the observations.
- **T5 extras:** the New checklist dialog, a link in Settings, a menu entry, the `NewVisitDialog`
  invalidating the panel, and the `AppShell` end. These are the screen additions approved with the
  prototype differences in comment 7873192744.
- **R1 (Verify):** No change from a migrated source (an assessment loaded by F-22 with values that
  are no longer active) is refused with 409 `carry_forward_inactive_values`
  (`899230f`, `d465015`; `test_no_change_from_a_migrated_assessment_is_refused_and_writes_nothing`).
- **R2 (Verify):** the checklist version history answers `created_by_name`, so the screen names who
  created each version (`8a1685e`, `4f6085e`;
  `test_the_version_history_names_who_created_each_version`).
- **R3 (Verify, no change):** the menu highlight of Checklists and Settings is not changed; the entries
  highlight apart by design.
- **Invariant inv#26** is added to `Docs/invariants.md` at Verify (canonical documents, `ffb3867`).
- **Deliberate changes to existing tests** (the ones the tech spec lists): the F-07 column homes in
  `test_migration_value_maps.py` (the questionnaire no longer waits for F-07) and the
  `test_settings.py` catalogue and section 11 mapping after the retired setting.
- **Prototype differences** P1 to P11 and the T5 additions: approved by the PO, comment 7873192744.

## Gaps

None open in scope. Items carried forward (the non-blocking review notes and the findings left open by
choice) are tracked in #77.

Findings triage: the review findings that were non-triggers at the tasks (T1 F3, T2 F1 and F2, T3 F1
to F5, T5 F1 to F4) were taken to Verify and triaged in comment 7873525426; those that needed a
repair became R1 and R2, the rest went to #77.

## Tests run

- **Full backend suite**, once per Feature (A6), at Feature head `ba1e5fb`: **1944 passed in 55.8 min**.
- **Per-task focused runs** (ledger `Docs/features/70/ledger.md`): T1 focused 46, consumers 262, after
  the fixes 28 and 302, correction focused 53 passed; T3 focused 16, consumers 331 passed; T2 focused
  70, F-06 and consumers 283 passed, and with T3 together after the re-anchor 150 passed; T4 focused
  and consumers 229, journeys 107 passed, correction 28 passed; T5 lint, typecheck and build clean,
  **full Vitest 513 passed**, **Playwright desktop `assessments.spec` passed twice**.
- **Verify repairs R1 and R2:** backend **76 passed**, frontend **191 passed**; lint, typecheck, ruff,
  mypy and the data dictionary check clean.
- **After merging the repairs and the documents:** `test_settings`, `test_settings_registry`,
  `test_data_dictionary`, `test_assessments`, `test_checklists` re-run.
  POST-MERGE RUN at `ffb3867` (repairs and documents merged): `test_settings.py`, `test_settings_registry.py`, `test_data_dictionary.py`, `test_assessments.py`, `test_checklists.py`: 169 passed (4.4 min); `validate_workflow.py` PASSED.
- **Left to the exact-head CI:** the backend and frontend jobs at readiness.

## External obligations

| Id | Obligation | Owner | Required before | Evidence / status | Blocks |
|---|---|---|---|---|---|
| EXT-70-1 | After the migration loads version 1 from the current questionnaire, with choice options taken from the distinct past answers, the clinic reviews it in Settings › Checklists before go-live: confirms each choice question's kind (single, multiple or yes/no), merges or corrects the loaded options, enters options for any choice question that had no recorded answers, sets the required questions, and signs the master review off (which F-07 blocks until every choice question has options) | Product Owner, clinic administrator | deployment | open | deployment only |
| EXT-70-2 | The clinic enters its own Concerns and Areas of concern in Admin › Masters (or by Excel import) before go-live; development data is invented | Product Owner, clinic administrator | deployment | open | deployment only |

## Estimate against actual

From the ledger `Docs/features/70/ledger.md` only. Agent compute is implementation, correction and
review agents; elapsed is lane start to integration. T2 and T3 ran in two lanes in parallel, so their
elapsed times overlap (an overlap, never an estimation error). The usage limit of the account stopped
the first review runs of T2 and T3; the time lost is waiting inside the elapsed figures and is not an
estimation error.

| Task | Agent compute actual | Approved P50 / P90 | Elapsed actual | Approved P50 / P90 |
|---|---|---|---|---|
| T1 (#71) | about 47 min (0.8 h) | 1 / 1.75 h | 50 min (0.83 h) | 1.25 / 2.25 h |
| T2 (#72) | about 45 min (0.75 h) | 0.8 / 1.5 h | 53 min (0.88 h), in parallel with T3 | 1 / 2 h |
| T3 (#73) | about 38 min (0.63 h) | 0.6 / 1.25 h | 43 min (0.72 h), in parallel with T2 | 0.8 / 1.5 h |
| T4 (#74) | about 33 min (0.55 h) | 0.6 / 1.25 h | 36 min (0.6 h) | 0.8 / 1.5 h |
| T5 (#75) | about 36 min (0.6 h) | 1 / 1.75 h | 38 min (0.63 h) | 1.4 / 2.5 h |
| **Feature** | about 199 min (3.3 h) | 4 / 7.5 h | critical path (T1, then T2 spanning T3, then T4, then T5) 177 min (2.95 h); plus the full backend suite 55.8 min gives about 233 min (3.9 h) | critical path 6 / 10.5 h |

Every task came in below its P50 for agent compute and elapsed time, except T3's agent compute (above
P50, below P90, 0.63 h against 0.6 h). The sum of the task elapsed times is 220 min (3.7 h); the
critical path is shorter because T2 and T3 overlapped.

**Verify agent time**, separate from the tasks (from the ledger): documents agent 3.4 min, repair agent
22 min, repair review 2.4 min, about 28 min of agent compute; the full backend suite took 55.8 min and the
post-merge run 4.4 min. The approved Feature Verify and Release allowance (about 1.5 / 2.5 h elapsed) is in
the tech spec estimate.

## Screenshots

`D:/clinic/skin_clinic/F-07-signoff-screenshots`: the desktop screens beside the prototype screens,
signed off by the Product Owner in comment 7873192744, with the prototype differences P1 to P11 and the
T5 additions listed above.

## Verdict

Every numbered requirement of the PRD (1 to 15) and the acceptance criteria (AC-ASM-01, AC-ASM-02,
AC-ASM-03, and the AC of CAP-03) is **satisfied** by the tests and commits cited in the matrix. No row
is PO-waived. No gap is open in scope; EXT-70-1 and EXT-70-2 block deployment only. The post-merge
run line is a placeholder for the coordinator, and the exact-head CI jobs are left to readiness.

**Ready for final acceptance.**
