---
verifiedRevision: 9299c2d3315a4293d0491337208ec4381778c4ee
---

# Verification — F-09 Doctor consultation and voice notes, typed (#78)

*Traceability of the approved scope through to implementation and tests.
Regenerated from live state on each `Verify Feature #78` run.*

## Verified revision

The `verifiedRevision` front-matter line above is the Feature-branch head this report was
produced against (`feature/F-09-consultation`; the line holds a placeholder that the coordinator
replaces with the verified head). `release` refuses to merge if anything other than this file changed
since. The code and tests at the verified head equal the merged repair head `20fd767` (the merge of the
Verify repairs R1 to R3) plus the canonical documents merged at `181acbf` (Master PRD 0.1.12,
Architecture summary, glossary, codebase state, invariant inv#27 added): the commits after `181acbf`
change the ledger only.

Approved scope: `Docs/features/78/PRD.md` and `Docs/features/78/tech-spec.md`, approved by the planning
decision 7879290073 (package `29c1cba5…`, planning re-review 7879235960), the define decisions in the
PRD decision log, and the decisions listed below.

Task integration heads: T1 #79 `fdd269c` · T3 #81 `14c56cf` · T2 #80 `fd5aab1` · T4 #82 `22cf7a3` ·
T5 #83 `37dd831` · T6 #84 `373750c`. T2 and T3 ran in two lanes in parallel (dia-concurrency 2, A8);
T2 was re-anchored onto the Feature head `348396c` after T3 at `eb513a4` (conflict-free, patch identical,
delta reviewed) and integrated after it. After T6: the full backend suite ran at Feature head `86916b1`
(**2163 passed in 88.6 min**). Verify: repairs R1, R2 and R3 merged into the Feature branch at `20fd767`
(reviewed PASS by the fresh reviewer `f09-verify-rev-1`); the canonical documents (Master PRD 0.1.12,
inv#27) merged at `181acbf`. Later commits change the ledger only.

Migration: one, `5b2e9c7d4a1f` (`f_09_consultation`, created in T1 and revising F-07's
`17952f8a08c1`). It is the Alembic head. It creates twelve tables: `consultation`,
`consultation_version`, `consultation_journey`, `consultation_vital`, `consultation_diagnosis`,
`consultation_procedure`, `prescription`, `prescription_line`, `investigation_order`, `follow_up`,
`voice_note` and `voice_note_text`, with the key sequences, keys, partial unique indexes
(`uq_consultation_visit`), indexes, checks, `ON DELETE RESTRICT` foreign keys and the legacy trace
columns F-22 loads (§9.14.3). No data is written. No later task changed the schema.

Product Owner decisions that set or narrowed requirements (cited, not waivers):

- **Definition decisions** (PRD decision log, 20 Dec 2026): F-09 starts next; procedures and
  prescriptions are recorded in F-09 and listed later by F-12 and F-15; own queue, a doctor writes only
  their own consultations and reads every earlier consultation of a patient at their branches, reception
  and pharmacy see no clinical notes; locked on submit, reopen with a reason, each submit a version; the
  case sheet is a browser print page until F-11's PDF engine.
- **Tech spec decisions 1 to 16** (PRD decision log, 20 Dec 2026): (1) four codes
  `consultations.view`, `consultations.write`, `consultations.amend`, `consultations.amend_all`, junior
  doctors read only; (2) booked-not-arrived patients show read-only as Later today; (3) start only after
  arrival; (4) all earlier consultations at the user's branches, newest first, with a journey filter;
  (5) one follow-up per consultation, required at submit, an optional follow-up per journey is a to-do
  after phase 2; (6) **changed from the recommendation:** any Active journey of the patient at the
  branch can be linked; (7) journeys switched off need no journey; (8) a free-text Allergies field
  pre-filled from the latest consultation; (9) the appointment is not marked Completed in F-09 (known
  gap); (11) three notes fields (Complaints, Clinical observations, Treatment advised); (14) **changed
  from the recommendation:** an amend may edit the free-text fields of an acted-on item but not remove it
  or change its identity fields; (16) prototype differences P1 to P20 accepted. The other decisions are
  as recommended.
- **Planning review S1** (comment 7879195769, resolved at 7879235960): the author's own reopen path
  (author with `consultations.amend` reopens and resubmits as version 2) is tested explicitly in T4.
- **Planning decision 7879290073** (package `29c1cba5…`): approved the PRD, the tech spec, the task plan,
  the lanes (T1, then T2 and T3 in two lanes, then T4, T5, T6; T1 to T5 high-risk with the Opus reviewer,
  T6 ordinary) and the estimate.
- **Directed path A6** (the full backend suite runs once per Feature, after the last integration, not per
  task).
- **Desktop-only browser tests** (comment 7744215012 on #11): Playwright and sign-off screenshots at
  desktop width; tablet in a later pass; mobile web paused.
- **Verify sign-off, comment 7888567048:** the desktop screenshots and the prototype differences P1 to
  P20 and the five found in T6 (count cards on the queue, a new shared `StatCard`; a "Follow-up and desk
  note" section holding the follow-up, allergies and billing note; a planned time as well as a planned
  date on each procedure row; Remove on each row, with a "Confirmed by reception" or "Dispensed by
  pharmacy" badge instead on acted-on items; a "Not arrived" badge on the Later today rows) are approved.

## Traceability matrix

Test names are given as `file::test` (backend) or by test title (Vitest). "T1" to "T6" are the tasks
#79 to #84 (Master PRD F-09-T01 and part of T02 in T1, T02 in T2, T04 in T3, T03 in T4, the T02 reads and
T05 data in T5, T05 page and T06 in T6; T07 is carried by each task's tests). Commits give the stub
commit, then the failing-test commit (RED), then the implementation; "R" rows are Verify repairs
(failing-test commit, then fix); "C" is a review correction (RED, then fix). The backend files are in
`backend/tests/`: `test_consultation_rules.py` (no database, inv#9), `test_consultations.py`,
`test_consultation_content.py`, `test_consultation_notes.py`, `test_consultation_lifecycle.py`,
`test_consultation_reads.py`, `test_isolation_consultations.py`, with `test_journey_reads.py`,
`test_synthetic.py`, `test_roles_matrix.py` and the support module `consultations_support.py`. The
Vitest files are `frontend/src/features/consultations/consultations.test.tsx`,
`frontend/src/components/components.test.tsx`, `frontend/src/features/look.test.ts` and
`frontend/src/features/reception/reception.test.tsx`; the browser test is
`frontend/e2e/consultations.spec.ts`. Tech-spec elements are the bold paragraph headings of its
Architecture section. Commits by task:

- T1 #79: stubs `54d13d1`, `72808b4`, RED `7878b77`, implementation `f000d1e`; correction C `699d649`
  (RED), `783d552` (fix).
- T2 #80: RED `c7bed0d`, `8e790dd`.
- T3 #81: stubs `1476550`, RED `76a1b44`, `bd20a1f`.
- T4 #82: stubs `664ed0b`, RED `a3520dd`, `0b15299`.
- T5 #83: stub `a1cb7d4`, RED `83f0b6c`, `b630403`, tests `ae2e135`.
- T6 #84: stubs `96dd5e3`, `774e11a`, RED `63079f3`, `fd7097a`, browser test `a74226e`.
- Verify: R1 `4af7660` (RED), `3c8caa7`; R2 `f9b1a9b` (RED), `b6770d9`; R3 `38f2e6d` (RED), `be5e062`;
  documents `88810bf`.

| Requirement (PRD) | Tech-spec element | Task (#) | Commit(s) | Test(s) | Status |
|---|---|---|---|---|---|
| 1 Doctor queue: today's visits at the active branch of the user's linked doctor, arrival order, waiting time, Active journeys, status (waiting, in consultation, done); Later today read-only; loading, empty and error states (REQ-CON-001) | The doctor queue; Screens | #83 (T5), #84 (T6) | `a1cb7d4`, `83f0b6c`, `b630403`, `ae2e135`; `96dd5e3`, `63079f3`, `fd7097a` | `test_consultation_rules.py::test_queue_status_follows_the_consultation`, `test_queue_status_refuses_an_unknown_status`, `test_queue_order_is_arrival_then_visit_id`; `test_consultation_reads.py::test_the_queue_lists_only_the_doctors_own_visits_of_today_at_the_active_branch_in_arrival_order`, `test_the_queue_carries_no_clinical_text_and_leaves_out_closed_patients`, `test_the_queue_shows_the_patients_active_journeys_and_whether_the_assessment_is_done`, `test_later_today_lists_scheduled_appointments_not_past_their_cutoff_read_only`, `test_a_user_with_no_linked_doctor_gets_an_empty_queue`, `test_the_queue_needs_the_write_code`; Vitest (consultations) "lists the sections with counts, arrival times, waiting minutes, journeys and what each row may do", "shows loading, then the empty states", "shows an error with Try again", "explains a user with no linked doctor", "is in the menu only with consultations.write, and the route is not found without it"; review #83 comment 7884463019 (AC1 met) | **satisfied** |
| 2 Patient profile in the consultation: demographics, the intake assessment or "Assessment not done" with Fill assessment, earlier consultations at the user's branches, the patient's journeys (REQ-CON-002, D-06) | The patient profile in the consultation; Screens | #83 (T5), #84 (T6) | `83f0b6c`, `b630403`; `63079f3`, `fd7097a` | `test_consultation_reads.py::test_the_queue_shows_the_patients_active_journeys_and_whether_the_assessment_is_done`, `test_earlier_consultations_are_the_submitted_ones_at_the_users_branches_newest_first_by_journey`; Vitest (consultations) "shows the patient, the assessment with Fill assessment, the treatments and the earlier consultations", "filters the earlier consultations by journey", "shows an error for the earlier consultations without blocking the form" | **satisfied** — diagnostic reports join with F-17 |
| 3 Consultation on the visit: one visit, the visit's branch and doctor, at most one per visit, started only for a visit dated today on the branch clock after arrival, not for a closed or inactive patient (REQ-CON-003) | The consultation on the visit; Contracts (the migration) | #79 (T1) | `54d13d1`, `72808b4`, `7878b77`, `f000d1e` | `test_consultations.py::test_the_migration_creates_the_twelve_tables_with_shared_columns_and_keys`, `test_every_new_column_names_its_source_or_is_marked_added`, `test_a_clinic_consultation_needs_its_visit_and_doctor`, `test_a_doctor_starts_the_consultation_of_todays_visit_of_their_own`, `test_a_repeated_start_returns_the_one_consultation`, `test_two_simultaneous_starts_give_one_consultation`, `test_another_doctors_visit_is_refused_not_your_patient`, `test_a_visit_not_today_or_at_another_branch_is_refused`, `test_a_closed_or_inactive_patient_is_refused`, `test_an_outside_location_is_refused`, `test_allergies_come_from_the_latest_submitted_consultation_and_never_reach_the_answer`; Vitest (consultations) "Start consultation posts the visit with a request id and opens the consultation", "Continue and Open go to the consultation without starting one", "shows the server refusal of a start on the row" | **satisfied** |
| 4 Clinical content: complaints and observations, vitals from the clinical field master, diagnoses from the keyword master with inline add plus free text, billing comment (REQ-CON-003, REQ-CON-009, VR-023 to VR-025, VR-031, D-09, AC-CON-04) | Clinical content and the whole-draft save; the inline keyword (Changes to F-04 code) | #79 (T1), #80 (T2), #84 (T6), R1 | `7878b77`, `f000d1e`, C `699d649`, `783d552`; `c7bed0d`, `8e790dd`; `63079f3`, `fd7097a`; R1 `4af7660`, `3c8caa7` | `test_consultation_content.py::test_every_part_saves_and_reads_back_as_stored`, `test_a_repeated_save_with_one_key_changes_once`, `test_content_refusals_name_the_field`, `test_values_past_their_caps_are_refused`, `test_inactive_master_values_are_refused_for_new_items_and_kept_on_existing_ones`, `test_another_organisations_master_values_are_refused`, `test_the_options_offer_active_masters_and_the_branch_facts`, `test_a_procedure_default_past_the_planned_sessions_maximum_is_not_copied` (R1); `test_consultations.py::test_an_inline_keyword_is_created_once_and_offered_to_every_doctor`, `test_two_simultaneous_inline_adds_of_one_name_give_one_keyword_and_the_second_gets_it` (C), `test_an_inactive_keyword_is_refused_value_inactive`, `test_an_inline_keyword_needs_a_name_and_the_write_code`; Vitest (consultations) "records every part under the linked journey and sends the whole draft with the version it loaded", "adds a diagnosis keyword inline, offers it as a chip and selects it (AC-CON-04)", "shows the refusal of an inactive keyword on the keyword field", "adds a free-text diagnosis row", "shows the server refusal on the item it names" | **satisfied** |
| 5 Journeys: one or more of the patient's Active journeys or a new one started from the consultation (origin `consultation`); no submit without a journey; each diagnosis, procedure, prescription line, investigation and follow-up tagged to one linked journey (REQ-CON-004, REQ-CON-010, BR-CON-016, VR-026, D-33, AC-CON-02, AC-CON-03) | Journeys; Journey history (AC-CON-03) | #79 (T1), #80 (T2), #82 (T4), #83 (T5), #84 (T6) | `7878b77`, `f000d1e`; `c7bed0d`, `8e790dd`; `a3520dd`, `0b15299`; `83f0b6c`, `b630403`; `63079f3`, `fd7097a` | `test_consultation_rules.py::test_every_item_tagged_to_a_link_passes`, `test_an_untagged_item_is_refused_while_journeys_are_on`, `test_a_tag_outside_the_links_is_refused_naming_the_item`, `test_with_journeys_off_items_need_no_journey_but_a_tag_must_name_a_link`, `test_a_journey_with_items_cannot_be_unlinked`, `test_an_active_journey_of_the_patient_at_the_branch_links_whoever_its_doctor_is`, `test_another_patients_or_branchs_journey_is_not_found`, `test_a_journey_that_is_not_active_is_refused`; `test_consultations.py::test_a_doctor_links_another_doctors_active_journey_seeing_only_its_label_and_doctor`, `test_linking_moves_the_consultation_version_and_a_stale_copy_is_refused`, `test_a_journey_that_is_not_active_is_refused`, `test_another_patients_branchs_or_organisations_journey_is_not_found`, `test_only_the_author_links_a_journey`, `test_unlink_is_refused_while_an_item_carries_the_journey`, `test_a_journey_started_from_the_consultation_is_linked_with_origin_consultation`, `test_starting_a_journey_needs_journeys_create`, `test_f10_refusals_pass_through_a_journey_started_from_the_consultation`, `test_with_journeys_switched_off_linking_and_starting_are_refused`; `test_consultation_content.py::test_an_untagged_item_with_journeys_on_is_refused`, `test_a_tag_outside_the_consultations_links_is_refused`, `test_items_are_tagged_to_their_own_journeys`, `test_with_journeys_switched_off_items_carry_no_journey`; `test_consultation_lifecycle.py::test_a_submit_without_a_journey_is_refused` (AC-CON-02), `test_with_journeys_switched_off_a_submit_passes_with_untagged_items`; `test_consultation_reads.py::test_a_consultation_covering_two_journeys_appears_under_both_with_only_its_own_items` (AC-CON-03), `test_a_journeys_consultations_show_the_latest_submitted_version_and_follow_f10s_visibility`; `test_journey_reads.py::test_the_timeline_shows_each_submitted_version_of_a_linked_consultation_without_clinical_text`, `test_the_timelines_consultation_items_need_the_consultations_view_right`, `test_filter_timeline_drops_consultation_items_only_without_the_consultations_right`; Vitest (consultations) "shows the linked journeys and links another Active journey of the patient", "unlinks a journey with the consultation’s version", "shows a journey the server refuses to unlink on the section", "starts a journey from the consultation through the consultation route, without the patient", "offers Start journey only when the server says the user may", "hides the journey section when journeys are switched off", "asks for the journey of each item when two journeys are linked, and fills it in when there is one", "shows a submit without a journey on the journey section (AC-CON-02)", "lists the journey’s consultations with only their own items, and links the timeline item" | **satisfied** — decision 6 (any Active journey of the patient at the branch) recorded below |
| 6 Procedure recommendations: one or more procedures from the master with instructions, planned sessions, planned date or time, tagged to a journey; stored and printed, F-12 builds the list (REQ-CON-005, VR-027, BR-CON-017) | Clinical content and the whole-draft save; Acted-on items | #80 (T2), #84 (T6), R1 | `c7bed0d`, `8e790dd`; `63079f3`, `fd7097a`; R1 `4af7660`, `3c8caa7` | `test_consultation_content.py::test_every_part_saves_and_reads_back_as_stored`, `test_new_lines_and_procedures_take_the_master_defaults`, `test_a_procedure_default_past_the_planned_sessions_maximum_is_not_copied` (R1), `test_an_item_is_changed_in_place_and_one_left_out_is_deactivated_not_deleted`, `test_an_unknown_or_repeated_item_id_is_refused`; `test_consultation_rules.py::test_plan_items_keeps_changes_adds_and_deactivates`, `test_plan_items_refuses_an_unknown_or_repeated_id_by_position`, `test_an_empty_payload_deactivates_every_item_and_deletes_none`; Vitest (consultations) "records every part under the linked journey and sends the whole draft with the version it loaded", "leaves an item out of the next save when it is removed" | **satisfied** — AC-CON-01 for the stored records; the list completes in F-12 |
| 7 Prescription lines: one or more lines from the medicine master (item, unit, dosage, days, remarks) tagged to a journey, plus an optional prescription text; F-15 builds the pharmacy queue (REQ-CON-006, VR-028) | Clinical content and the whole-draft save | #80 (T2), #84 (T6) | `c7bed0d`, `8e790dd`; `63079f3`, `fd7097a` | `test_consultation_content.py::test_every_part_saves_and_reads_back_as_stored`, `test_new_lines_and_procedures_take_the_master_defaults`, `test_the_medicine_search_finds_active_medicines_of_the_organisation`, `test_values_past_their_caps_are_refused`, `test_inactive_master_values_are_refused_for_new_items_and_kept_on_existing_ones`; Vitest (consultations) "records every part under the linked journey and sends the whole draft with the version it loaded" | **satisfied** — AC-CON-01 for the stored records; the pharmacy queue completes in F-15 |
| 8 Investigations: one or more from the investigation master, each tagged to a journey (REQ-CON-006, VR-029) | Clinical content and the whole-draft save | #80 (T2), #84 (T6) | `c7bed0d`, `8e790dd`; `fd7097a` | `test_consultation_content.py::test_every_part_saves_and_reads_back_as_stored`, `test_items_are_tagged_to_their_own_journeys`, `test_inactive_master_values_are_refused_for_new_items_and_kept_on_existing_ones`; Vitest (consultations) "records every part under the linked journey and sends the whole draft with the version it loaded" | **satisfied** |
| 9 Follow-up: one per consultation, tagged to a journey: a date, an interval converted on the branch clock, or "not required"; required at submit (REQ-CON-007, VR-030) | Clinical content and the whole-draft save; Submit | #79 (T1), #80 (T2), #82 (T4), #84 (T6) | `7878b77`, `f000d1e`; `c7bed0d`, `8e790dd`; `a3520dd`, `0b15299`; `fd7097a` | `test_consultation_rules.py::test_follow_up_due_counts_from_the_consultation_date`, `test_follow_up_due_refuses_an_interval_out_of_range`; `test_consultation_content.py::test_the_follow_up_interval_converts_on_the_branch_date`, `test_follow_up_not_required_carries_nothing_and_one_row_is_kept`, `test_follow_up_refusals`; `test_consultation_lifecycle.py::test_a_submit_needs_the_follow_up_decision_and_the_required_vitals`; Vitest (consultations) "offers the three follow-up kinds, each with its own fields", "shows a submit without a follow-up decision on the follow-up" | **satisfied** — follow-up per journey is a to-do after phase 2 (decision 5) |
| 10 Submit, lock, reopen and versions: a draft until submitted; a submit locks and records a version (who, when); reopen by the amend right with a reason; every earlier version readable with who, when and why; reopen and amend audited; acted-on items cannot be removed, only their free text edited (BR-CON-018) | Submit, lock, reopen and versions; Acted-on items | #80 (T2), #82 (T4), #83 (T5), #84 (T6) | `c7bed0d`, `8e790dd`; `a3520dd`, `0b15299`; `83f0b6c`, `b630403`; `63079f3`, `fd7097a` | `test_consultation_lifecycle.py::test_a_submit_locks_and_records_version_1_with_every_item_label_and_note_number`, `test_a_repeated_submit_with_one_key_submits_once`, `test_a_stale_or_missing_version_is_refused_on_submit_and_reopen`, `test_only_the_author_submits`, `test_a_closed_patients_consultation_refuses_a_submit`, `test_a_reopen_without_a_reason_is_refused`, `test_a_too_long_reason_is_refused_without_repeating_it`, `test_the_author_with_amend_reopens_with_a_reason_and_resubmits_as_version_2`, `test_a_reopen_by_a_user_without_the_amend_right_is_refused`, `test_the_administrator_with_amend_all_reopens_edits_and_resubmits`, `test_only_a_submitted_consultation_is_reopened`, `test_an_acted_on_items_text_edit_across_a_reopen_lands_in_the_next_version_only`; `test_consultation_content.py::test_a_submitted_consultation_refuses_a_save`, `test_removing_an_acted_on_item_is_refused`, `test_changing_an_identity_field_of_an_acted_on_item_is_refused_naming_the_field`, `test_the_free_text_of_an_acted_on_item_may_be_edited_and_new_items_added`; `test_consultation_rules.py::test_an_acted_on_item_cannot_be_removed`, `test_an_acted_on_procedure_keeps_its_identity_fields`, `test_an_acted_on_line_keeps_its_identity_fields`, `test_an_acted_on_item_may_change_its_free_text_and_new_items_may_be_added`, `test_items_not_acted_on_change_and_go_freely`; `test_consultation_reads.py::test_one_version_reads_with_who_when_and_why`, `test_a_reader_reads_the_last_submitted_version_and_a_reopened_one_shows_it_until_resubmitted`; Vitest (consultations) "saves the draft, then submits with the new version, and shows the consultation locked", "does not submit when the save is refused", "shows a submitted consultation read-only with Print case sheet and Reopen", "does not offer Reopen when the server does not allow it", "needs a reason to reopen, then posts it with the version and shows the draft again", "shows a refused reopen in the dialog", "lists the versions with who, when and why, and opens an earlier one", "does not open a version chosen before Reopen once the screen becomes the form (F-09-V R3)" (R3), "sends the ids of the items already recorded and keeps an acted-on item from being removed or changed"; `consultations.spec.ts` "consultations: reception arrives a patient, the doctor consults under two journeys, submits, prints, reopens and submits version 2" | **satisfied** — R3 `38f2e6d`, `be5e062` |
| 11 Typed notes with versions: each clinical notes field keeps its earlier versions and a reviewed mark set by the doctor; an unconfirmed draft never replaces the saved value; no audio recorded or kept (REQ-VOI-001 to REQ-VOI-004, BR-VOI-019 to BR-VOI-022, AC-VOI-01, AC-VOI-02) | Typed notes with versions | #81 (T3), #83 (T5), #84 (T6) | `1476550`, `76a1b44`, `bd20a1f`; `83f0b6c`, `b630403`, `ae2e135`; `63079f3`, `fd7097a` | `test_consultation_notes.py::test_each_save_adds_the_next_version_and_the_versions_read_newest_first`, `test_a_field_with_no_version_reads_empty`, `test_a_note_save_does_not_move_the_consultation_version`, `test_a_stale_draft_is_refused_and_the_saved_value_stays` (AC-VOI-01), `test_reads_never_write_a_version` (AC-VOI-01), `test_an_unchanged_text_is_refused`, `test_a_repeated_request_with_one_key_saves_once`, `test_a_text_and_the_version_it_is_based_on_are_required`, `test_an_unknown_field_is_refused`, `test_a_save_may_carry_the_reviewed_mark`, `test_the_reviewed_mark_goes_on_the_current_version_only_and_never_changes_the_text`, `test_a_field_with_no_version_cannot_be_marked`, `test_a_submitted_consultation_refuses_saves_and_marks`, `test_a_reopened_consultation_takes_notes_from_its_author_and_amend_all`, `test_only_the_author_saves_or_marks`, `test_versions_are_readable_by_other_readers_once_submitted`, `test_notes_are_typed_and_no_audio_setting_is_read` (AC-VOI-02), `test_two_saves_of_one_field_give_one_version_and_one_stale_record`, `test_two_fields_saved_side_by_side_both_succeed`; `test_consultation_reads.py::test_unsubmitted_note_versions_of_a_reopened_consultation_stay_hidden_from_other_readers` (closes review #81 F1); `test_consultation_lifecycle.py::test_a_note_saved_before_a_racing_submit_lands_in_its_snapshot`, `test_a_note_save_racing_a_submit_that_came_first_is_refused`; Vitest (consultations) "saves a note only on Save note, from the version it was based on, then marks it reviewed", "discards a draft back to the saved value without a request", "shows the earlier versions of a note with who and when", "shows the refusal of a stale note save on the note", "will not submit while a note change is unsaved"; Vitest (components) "the notes field shows the saved version, the reviewed mark and the earlier versions", "a changed draft is saved only by the explicit Save note, and can be discarded", "a note never saved says so, shows the refusal and keeps the place for the microphone", "a disabled notes field cannot be edited" | **satisfied** — the speech adapter and microphone come with the pilot (D-10, REQ-VOI-006) |
| 12 Case sheet print: a submitted consultation prints an A4 case sheet with the §10.1.6 blocks (patient block, clinical block, medicines table and prescription text, journey names, registration number, allergies, signature, page x of y); header from the organisation and branch; browser print page until F-11 (REQ-PRT-001) | Case sheet print; Screens | #83 (T5), #84 (T6), R2 | `83f0b6c`, `b630403`; `63079f3`, `fd7097a`; R2 `f9b1a9b`, `b6770d9` | `test_consultation_reads.py::test_the_case_sheet_print_data_holds_the_blocks_the_header_and_the_paper_size`, `test_the_print_reads_an_earlier_version_and_refuses_one_that_does_not_exist`; Vitest (consultations) "shows the blocks of the A4 case sheet and prints through the browser", "leaves out allergies when none are recorded and asks for the version in the address", "opens the case sheet from Print case sheet", "shows loading and the refusal of a draft"; R2 Vitest (components) "print sheet asks for page numbers only when told to (F-09-V R2)", (look) "no unnamed page rule carries the counter", "the counter lives on a named page chosen only by a sheet with page numbers", (reception) the OP slip carries no `data-page-numbers`; `consultations.spec.ts` (prints the case sheet) | **satisfied** — the browser print preview of the named `@page` counter was not run (see Tests run) |
| 13 Permissions and isolation: four new codes with the role defaults; every route one rule; every query scoped to the organisation and the user's branches; a doctor writes only their own and reads all earlier ones at their branches; the administrator holds every right; reception and pharmacy see no clinical notes; another organisation's or branch's record answers not found (Master PRD §3; inv#2, inv#3) | Who writes and who reads; Permissions; Routes; Security implications | #79 (T1), #80 (T2), #81 (T3), #82 (T4), #83 (T5) | `7878b77`, `f000d1e`; `c7bed0d`; `76a1b44`; `a3520dd`; `83f0b6c`, `ae2e135` | `test_consultations.py::test_the_four_codes_are_declared_with_the_decided_defaults`, `test_every_t1_route_has_its_one_rule_and_there_is_no_delete_route`, `test_roles_without_the_write_code_cannot_start`, `test_reception_and_pharmacist_cannot_read_a_consultation`, `test_another_organisations_or_branchs_consultation_is_not_found`, `test_a_visit_at_a_branch_the_user_does_not_hold_is_not_found`, `test_another_organisations_visit_is_not_found`, `test_a_never_submitted_draft_is_read_only_by_its_author`; `test_consultation_notes.py::test_each_notes_route_declares_its_one_rule`, `test_another_organisations_or_branchs_consultation_is_not_found`; `test_consultation_lifecycle.py::test_submit_and_reopen_declare_their_one_rule`, `test_another_branchs_consultation_is_not_found_for_submit_and_reopen`; `test_consultation_content.py::test_another_doctor_and_roles_without_the_write_code_are_refused`, `test_another_branchs_or_organisations_consultation_is_not_found`; `test_consultation_reads.py::test_every_read_route_declares_its_one_rule`, `test_a_doctor_reads_another_doctors_submitted_consultation_but_not_their_draft`, `test_reception_and_the_pharmacist_are_refused_every_clinical_read`; `test_isolation_consultations.py::test_the_route_table_is_covered_by_the_cases_of_this_file`, `test_another_organisations_records_answer_not_found_on_every_route_that_names_one`, `test_a_consultation_at_a_branch_the_user_does_not_hold_answers_not_found_on_every_route`, `test_a_reader_holding_a1_does_not_see_the_patients_a2_consultation_in_the_list`; `test_roles_matrix.py` (SPEC_DEFAULTS for the four codes); `test_permissions_declared.py::test_every_route_declares_exactly_one_access_rule`, `test_permission_codes_are_namespaced` | **satisfied** — decision 6 limits the journey picker to a label and the treating doctor's name; the journey view still follows F-10's rule |
| 14 Audit, idempotency and concurrency: consultations and items audited; free text masked in the audit row and never in a log or error; `Idempotency-Key` on saving, submitting and reopening; a stale `version` 409; two simultaneous submits or reopens give one result and one conflict; two starts for one visit give one consultation (inv#6, inv#11, inv#21) | Audit and privacy; Writes and locks | #79 (T1), #80 (T2), #81 (T3), #82 (T4) | `7878b77`, `f000d1e`, C `699d649`, `783d552`; `c7bed0d`; `76a1b44`; `a3520dd`, `0b15299` | `test_consultations.py::test_the_twelve_tables_have_activity_labels`, `test_write_answers_carry_no_clinical_text`, `test_the_allergies_copied_at_start_are_masked_in_the_audit_row`, `test_two_simultaneous_starts_give_one_consultation`, `test_two_simultaneous_inline_adds_of_one_name_give_one_keyword_and_the_second_gets_it` (C); `test_consultation_content.py::test_every_free_text_column_is_masked_in_the_audit_row`, `test_no_typed_value_reaches_an_error_body_or_the_log`, `test_a_repeated_save_with_one_key_changes_once`, `test_a_stale_or_missing_version_is_refused`; `test_consultation_notes.py::test_the_text_is_masked_in_the_audit_row_and_never_in_the_answer_or_the_log`, `test_too_long_or_control_characters_are_refused_without_the_value`, `test_two_saves_of_one_field_give_one_version_and_one_stale_record`; `test_consultation_lifecycle.py::test_the_reason_and_the_snapshot_are_masked_in_the_audit_rows`, `test_a_repeated_submit_with_one_key_submits_once`, `test_two_simultaneous_submits_give_one_version_and_one_stale_record`, `test_two_simultaneous_reopens_give_one_reopen_and_one_stale_record`; `test_consultation_reads.py::test_the_queue_carries_no_clinical_text_and_leaves_out_closed_patients` | **satisfied** |
| 15 Screens follow the prototype: Doctor › My patients and Doctor › Consultation (profile, journeys, sections, submit, reopen, version history, print); loading, empty and error states; labelled, keyboard-accessible controls; prototype differences approved (UI standard) | Screens; Reuse; Differences from the prototype | #84 (T6), R2, R3 | `96dd5e3`, `774e11a`, `63079f3`, `fd7097a`, `a74226e`; R2 `f9b1a9b`, `b6770d9`; R3 `38f2e6d`, `be5e062` | Vitest (consultations) "shows loading, and an error for a consultation that cannot be read", "labels the controls and takes the keyboard (inv#13)", "shows a reader the last submitted version, with the journeys of that version and no editing", "shows loading, empty and error states of the section", "is not shown, and not asked for, without consultations.view"; Vitest (components) "chips toggle with aria-pressed and report the chosen ids", "chips are not operable when disabled", "the count card names its label and value", "the gallery shows the notes field, the chips and the count card"; `look.test.ts` (named page, R2); `consultations.spec.ts` (passed at desktop width); eight desktop screenshots beside `prototype-my-patients.png` and `prototype-consultation.png`, signed off in comment 7888567048; review #84 comment 7887633775 (AC1 to AC3 met) | **satisfied** — prototype differences P1 to P20 and the five T6 additions approved by the PO (comment 7888567048); tablet paused (decision on #11) |
| 16 No Settings switch: the current application has consultations; no setting added; `consultation.speech_service` and `consultation.keep_recordings` stay Later stage and are not read; the case sheet's paper size is the existing `print.paper.case_sheet` (inv#16) | Settings (no new setting) | #81 (T3), #83 (T5) | `76a1b44`, `bd20a1f`; `83f0b6c` | `test_consultation_notes.py::test_notes_are_typed_and_no_audio_setting_is_read`; `test_consultation_reads.py::test_the_case_sheet_print_data_holds_the_blocks_the_header_and_the_paper_size` (the paper size read through the setting); `test_settings.py`, `test_settings_registry.py` unchanged and re-run after the merge (see Tests run) | **satisfied** |
| AC-CON-01 Procedures and prescription lines recorded in the consultation reach reception's list and the pharmacy | Clinical content; For F-12, F-15, F-16 and F-22 | #80 (T2), #83 (T5) | `8e790dd`; `b630403` | The stored, tagged, printed and acted-on-marked records: `test_consultation_content.py::test_every_part_saves_and_reads_back_as_stored`, `test_removing_an_acted_on_item_is_refused`; `test_consultation_reads.py::test_the_case_sheet_print_data_holds_the_blocks_the_header_and_the_paper_size` | **satisfied** for the stored records (PRD "Must include"); completed by F-12 (procedures list) and F-15 (pharmacy queue) |
| AC-CON-02 A consultation cannot be submitted without at least one journey | Submit; Journeys | #82 (T4), #84 (T6) | `a3520dd`, `0b15299`; `fd7097a` | `test_consultation_lifecycle.py::test_a_submit_without_a_journey_is_refused`, `test_with_journeys_switched_off_a_submit_passes_with_untagged_items`; `test_consultation_rules.py::test_submit_needs_a_journey_the_follow_up_and_the_required_vitals`, `test_with_journeys_off_no_journey_is_needed`; Vitest (consultations) "shows a submit without a journey on the journey section (AC-CON-02)" | **satisfied** |
| AC-CON-03 A consultation covering two journeys appears in both histories, each with only its own diagnoses, procedures and prescription lines | Journey history | #83 (T5), #84 (T6) | `83f0b6c`, `b630403`; `fd7097a` | `test_consultation_reads.py::test_a_consultation_covering_two_journeys_appears_under_both_with_only_its_own_items`, `test_a_journeys_consultations_show_the_latest_submitted_version_and_follow_f10s_visibility`; `test_journey_reads.py::test_the_timeline_shows_each_submitted_version_of_a_linked_consultation_without_clinical_text`; Vitest (consultations) "lists the journey’s consultations with only their own items, and links the timeline item"; `consultations.spec.ts` (the journey view) | **satisfied** |
| AC-CON-04 A diagnosis keyword added inline is offered to every doctor afterwards | Clinical content; Changes to F-04 code | #79 (T1), #84 (T6) | `7878b77`, `f000d1e`, C `699d649`, `783d552`; `fd7097a` | `test_consultations.py::test_an_inline_keyword_is_created_once_and_offered_to_every_doctor`, `test_two_simultaneous_inline_adds_of_one_name_give_one_keyword_and_the_second_gets_it`; Vitest (consultations) "adds a diagnosis keyword inline, offers it as a chip and selects it (AC-CON-04)" | **satisfied** |
| AC-VOI-01 An unconfirmed note draft never replaces the saved value | Typed notes with versions | #81 (T3), #84 (T6) | `76a1b44`, `bd20a1f`; `fd7097a` | `test_consultation_notes.py::test_a_stale_draft_is_refused_and_the_saved_value_stays`, `test_reads_never_write_a_version`; Vitest (consultations) "saves a note only on Save note, from the version it was based on, then marks it reviewed", "discards a draft back to the saved value without a request"; Vitest (components) "a changed draft is saved only by the explicit Save note, and can be discarded" | **satisfied** |
| AC-VOI-02 No audio is recorded or kept | Typed notes with versions; Settings | #81 (T3) | `76a1b44`, `bd20a1f` | `test_consultation_notes.py::test_notes_are_typed_and_no_audio_setting_is_read` (holds trivially: no audio route, column or setting read) | **satisfied** |

## Frozen planning documents and later decisions / departures

`Docs/features/78/PRD.md` and `tech-spec.md` stay as approved. What changed after approval, or where
the spec was silent:

- **Inline keyword race (T1, correction C):** `masters.service.add_inline` now adds the row inside the
  savepoint, so a racing add returns the existing keyword with 200 instead of a 500 (review #79 F1,
  comment 7879864212; RED `699d649`, fix `783d552`; delta review 7879968896).
- **Route not in the spec's table (T1):** `POST /consultations/{id}/journeys/start` answers 409
  `branch_mismatch` when the active branch is not the consultation's; it guards F-10's start, which
  creates the journey at the active branch (review #79 F2). Recorded in `Docs/codebase-state.md` at
  Verify.
- **Options and the medicine search in `reads.py` (T2):** outside the task's file list but inside the
  tech spec's module layout and Material scope (review #80).
- **Test changed outside the two listed (T5):**
  `test_consultation_notes.py::test_versions_are_readable_by_other_readers_once_submitted` submits
  through the real route (the review #81 F1 fix owned by T5); it is an F-09 test, not an existing F-01
  to F-08 or F-10 test (review #83 F4).
- **StatCard (T6):** a third shared part beside `NoteField` and `ChipGroup`, in the gallery and tests; it
  and the four other extra differences are in the approved sign-off list (comment 7888567048).
- **R1 (Verify):** a procedure's `default_sessions` over the planned-sessions maximum (999) is no longer
  copied into a new item, which used to end in a 500 (`4af7660` RED, `3c8caa7`;
  `test_a_procedure_default_past_the_planned_sessions_maximum_is_not_copied`; review #80 F1).
- **R2 (Verify):** the case sheet's "Page x of y" counter is scoped to a named page chosen only by a
  sheet that asks for page numbers, so F-06's A5 OP slip prints no counter (`f9b1a9b` RED, `b6770d9`;
  review #84 F2).
- **R3 (Verify):** the version chosen in the history is cleared on Reopen, so the old version does not
  open unasked when the screen becomes the form (`38f2e6d` RED, `be5e062`; review #84 F3).
- **Invariant inv#27** is added to `Docs/invariants.md` at Verify (canonical documents, `181acbf`).
- **Deliberate changes to existing tests** (the ones the tech spec lists): the role-defaults matrix
  (`SPEC_DEFAULTS`) gains the four codes; `tests/test_journey_reads.py` gains the consultation source
  cases (additions only; its existing cases are unchanged).
- **Known gaps recorded, not in scope:** the appointment is not marked Completed on submit (decision 9);
  an optional follow-up per journey is a to-do after phase 2 (decision 5); the patient is found through
  the patient's home branch (review #83 F3). All three are in `Docs/codebase-state.md`.
- **Prototype differences** P1 to P20 and the five T6 additions: approved by the PO, comment 7888567048.

## Gaps

None open in scope. Items carried forward (the non-blocking review notes and the findings left open by
choice) are tracked in #94: the unbounded `default_sessions` master field, submit not re-checking tags
or journey activity, live link labels and live print values for readers of a reopened consultation, the
home-branch patient lookup, and two slow consultation screen tests.

Findings triage: the review findings that were non-triggers at the tasks (T1 F2, T2 F1, T3 F1 and F2,
T4 F1 and F2, T5 F1 to F4, T6 F1 to F3) were taken to Verify and triaged in comment 7892050680 (follow-up issue #94);
those that needed a repair became R1 (T2 F1), R2 (T6 F2) and R3 (T6 F3), T3 F1 was closed in T5 (review
#83), T6 F1 is covered by the sign-off, and the rest went to #94 or were noted.

## Tests run

- **Full backend suite**, once per Feature (A6), at Feature head `86916b1`: **2163 passed in 88.6 min**.
- **Per-task focused runs** (ledger `Docs/features/78/ledger.md`): T1 focused 123, consumers 92 and 184
  passed, correction 80 passed; T3 195 passed on the lane database; T2 focused 38, consumers 217 passed,
  and with T3 together after the re-anchor 104 passed (review #80); T4 lifecycle 24, consumers 246
  passed; T5 focused and consumers 411 passed, two test-data failures fixed and re-run (43 passed);
  T6 **Vitest 584 passed**, lint, typecheck and build clean, **Playwright desktop
  `consultations.spec` passed**.
- **Verify repairs R1 to R3:** the repair agent ran Vitest (consultations, reception, components, look)
  **245 passed** with `--no-file-parallelism`; two consultation tests ("records every part under the
  linked journey and sends the whole draft with the version it loaded" and its leftover, "sends the ids
  of the items already recorded and keeps an acted-on item from being removed or changed") time out at
  the 5 s limit under machine load and pass alone (#94 item 5). The R1 backend test is the named
  RED-then-fix test above.
- **After merging the repairs and the documents:** `test_settings`, `test_settings_registry`,
  `test_data_dictionary` and the consultation rules and content tests re-run.
  POST-MERGE RUN at `181acbf` (repairs and documents merged): `test_settings.py`, `test_settings_registry.py`, `test_data_dictionary.py`, `test_consultation_rules.py`, `test_consultation_content.py`: 181 passed (5.4 min)
- **Not run:** the browser print preview of the named `@page` counter (its absence on the OP slip and
  its presence on the case sheet are tested through the component and the stylesheet text, not a real
  print preview); tablet widths (paused by the Product Owner decision on #11); mobile web.
- **Left to the exact-head CI:** the backend and frontend jobs at readiness.

## External obligations

| Id | Obligation | Owner | Required before | Evidence / status | Blocks |
|---|---|---|---|---|---|
| EXT-78-1 | The clinic enters its Clinical fields (vitals: label, unit, number or text, required) in Admin › Masters; development data is invented | Product Owner, clinic administrator | deployment | open | deployment only |
| EXT-78-2 | The clinic reviews the Diagnosis keywords and Investigations loaded by the F-05 migration (or enters them), and links each doctor's user account to their doctor record (Admin › Masters › Doctors), without which a doctor's queue is empty | Product Owner, clinic administrator | deployment | open | deployment only |
| EXT-78-3 | The speech-to-text pilot report records each provider's data region and health-data terms, and the clinic decides where patient audio may be processed (REQ-VOI-006, D-10), before F-25 switches dictation on | Product Owner | F-25 | open | none |

## Estimate against actual

From the ledger `Docs/features/78/ledger.md` only. Agent compute is implementation, correction and
review agents; elapsed is lane start to integration. T2 and T3 ran in two lanes in parallel, so their
elapsed times overlap (an overlap, never an estimation error). The account usage limit stopped the first
runs of T2, T3 and T6; the waiting (about 4 h for T2 and T3 together, about 3 h for T6) is inside the
elapsed figures and is not an estimation error. Elapsed is shown with and without the wait.

| Task | Agent compute actual | Approved P50 / P90 | Elapsed actual | Approved P50 / P90 |
|---|---|---|---|---|
| T1 (#79) | about 49 min (0.8 h) | 0.9 / 1.75 h | 55 min (0.92 h) | 1.1 / 2.1 h |
| T2 (#80) | about 38 min (0.63 h) | 0.8 / 1.5 h | 285 min with the wait, about 45 min (0.75 h) without; in parallel with T3 | 1 / 1.9 h |
| T3 (#81) | about 30 min (0.5 h) | 0.5 / 1 h | 272 min with the wait, about 32 min (0.53 h) without; in parallel with T2 | 0.7 / 1.3 h |
| T4 (#82) | about 25 min (0.42 h) | 0.8 / 1.5 h | 27 min (0.45 h) | 1 / 1.9 h |
| T5 (#83) | about 44 min (0.73 h) | 0.8 / 1.5 h | 46 min (0.77 h) | 1 / 1.9 h |
| T6 (#84) | about 47 min (0.78 h) | 1.1 / 2 h | 226 min with the wait, about 46 min (0.77 h) without | 1.4 / 2.6 h |
| **Feature** | about 233 min (3.9 h) | 5 / 9.5 h | critical path (T1, then T2 spanning T3, then T4, T5, T6) about 219 min (3.65 h) without the waits; plus the full backend suite 88.6 min gives about 308 min (5.1 h); with the waits the critical path is 639 min (10.7 h) | critical path 6.5 / 11.5 h |

Every task came in below its P50 for agent compute and elapsed time without the wait, except T3's agent
compute (about P50, 0.5 h against 0.5 h). The full backend suite took 88.6 min against the estimated
"about 1 h" (the suite had grown with F-07, F-08 and F-10). The sum of the task elapsed times without the
waits is 251 min (4.2 h); the critical path is shorter because T2 and T3 overlapped.

**Verify agent time**, separate from the tasks (from the ledger): docs agent (Sonnet, duration not kept), repair agent 26.0 min (Opus), repair review 10.0 min (Opus), verification draft 3.7 min (Sonnet): about 40 min of agent compute plus the docs agent; the full backend
suite took 88.6 min and the post-merge run is recorded above. The approved Feature Verify and Release
allowance (about 1.5 / 2.5 h elapsed) is in the tech spec estimate.

## Screenshots

`D:/clinic/skin_clinic/F-09-signoff-screenshots` (ten files): eight desktop screens (My patients, a new and
a filled consultation, a submitted consultation, the case sheet, the reopen dialog, the version history
and the journey view's Consultations section) beside the prototype captures `prototype-my-patients.png`
and `prototype-consultation.png`, signed off by the Product Owner in comment 7888567048, with the
prototype differences P1 to P20 and the five T6 additions listed above.

## Verdict

Every numbered requirement of the PRD (1 to 16) and the acceptance criteria (AC-CON-01 to AC-CON-04,
AC-VOI-01 and AC-VOI-02) is **satisfied** by the tests and commits cited in the matrix; AC-CON-01 is
satisfied for the stored records in F-09 and completes with F-12 and F-15, as the PRD states. No row is
PO-waived. No gap is open in scope; EXT-78-1 and EXT-78-2 block deployment only, EXT-78-3 blocks nothing
in F-09. The post-merge run line, the triage comment and the Verify agent time are placeholders for the
coordinator, and the exact-head CI jobs are left to readiness.

**Ready for final acceptance.**
