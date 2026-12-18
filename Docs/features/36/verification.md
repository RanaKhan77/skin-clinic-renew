---
verifiedRevision: 1ff8e9952527420289d9975eaee48285ceb7be45
---

# Verification — F-05 Migration framework and master load (#36)

*Traceability of the approved scope through to implementation and tests.
Regenerated from live state on each `Verify Feature #36` run.*

## Verified revision

The `verifiedRevision` front-matter line above is the Feature-branch head this report was
produced against (`feature/F-05-migration-masters`). `release` refuses to merge if anything
other than this file changed since. The code and tests at the verified head equal the merged
repair head `118bf9c`: the commits after it (`2a80702`, `17a3b32`, `c2836fb`) change documents
and the ledger only (`17a3b32` is the canonical documents and Master PRD 0.1.8).

Approved scope: `Docs/features/36/PRD.md` and `Docs/features/36/tech-spec.md`, approved by the
planning decisions 7767426743 and 7798975916 (open architecture decisions 1 to 6 accepted as
recommended) and the definition decisions listed below.

Task integration heads: T1 #38 `ce08ea1` · T2 #39 `42c9990` · T3 #40 `c7100d6` · T4 #41 `34c7fbb`.
After T4: the test fix `50a60f7` merged at `46a9464`. Verify: `develop` (F-06, `e98f4a8`) merged at
`f3b9457`; the migration re-pointed after F-06's last migration at `1eb9f30`; repairs R1 to R19 and
the README, then R17b `beb6dde`; all merged into the Feature branch at `118bf9c`. Canonical
documents and Master PRD 0.1.8: `17a3b32`. Later commits change the ledger only.

Migrations, in order: `2683f83be5f8` (migration tables; now revising F-06's `8e2d5c1f7a43`), then
`5b2e9c41d7a3` (`department.is_payment_head`, added in T2), then `c7e1a9d4b2f6` (one active
sign-off per organisation, added by Verify repair R17). Head: `c7e1a9d4b2f6`.

Product Owner decisions that changed or narrowed requirements (cited, not waivers):

- **Planning decisions 7767426743 and 7798975916.** Open architecture decisions 1 to 6 accepted as
  recommended: (1) the column check covers the Appendix A.1 tables and the history columns F-05 reads;
  F-22 adds the history tables. (2) Masters with no home in F-02 to F-04 (checklist questions F-07,
  expense heads F-11, message templates and integration settings F-24, logo and photo files, status
  value maps) stay in `legacy_record` and load with F-22's cutover reload; this **knowingly narrows
  F-05's "done when"** to the masters that have a home. (3) The WhatsApp API key is not read by F-05;
  F-24 builds its encryption and loader. (4) The review screen is built from the Masters & pricing and
  Settings patterns, there being no prototype screen. (5) Runs, logs and stored run data show counts and
  IDs only; the review screen, behind `migration.view`, shows master values and old values being mapped.
  (6) The structure-only column export is optional; the default of `masters.valid_gst_rates` is
  0, 0.1, 0.25, 1.5, 3, 5, 12, 18, 28, 40. The second review's S1 (Reuse section) was rejected knowingly.
- **Definition decisions** (PRD "Product decisions", 16 Dec 2026): the source is read directly and
  read-only through ODBC from a restored copy, and tests and CI use an invented copy of the old table
  structure; F-05 builds and tests the tool and the review with invented data only, the first real trial
  load is a separate Product Owner step, and the merge does not depend on it.
- **Forecast stops and accepts**: see *Estimate against actual*. First stop 7805680638, accept 7805781453;
  second stop 7811661070, accept 7811881791.
- **Directed path A6, comment 7812004286:** the full backend suite runs once per feature, after the last
  integration, not per task; per-task tests and review unchanged.
- **Technical Lead record, 7804832130 (A12 point 3, task #38).** Option O1 adopted: the read-only check is an
  allow-list of read permissions that fails closed (`370c037`). The residual R1 (a db_owner login could
  switch a READ_ONLY copy back to READ_WRITE; option O2 would also check that path) was **not adopted**;
  it stays a Product Owner option, carried to #54 item 2. The operating instruction stays: a READ_ONLY
  copy and a login with db_datareader only.
- **In-session decisions of 18 Dec 2026** (ledger, 04:31 UTC): develop (F-06) merged into the Feature
  branch and the migration re-pointed (authorised); "not a value" refused for the bill number series and
  role template value maps (R1); role-template choices stay every active role (as built); a treatment keeps
  its consent, photo and session values when the clinic changes its category (as built, pinned by a test);
  a procedure whose category comes from a reviewed map counts as filled (R2).
- **Desktop-only browser tests** (comment 7744215012 on #11, folded into PRD req. 10): Playwright and
  sign-off screenshots at desktop width; tablet in a later pass; mobile web paused. Screens stay responsive.

## Traceability matrix

Test names are given as `file::test` (backend) or by test title (Vitest). "T1" to "T4" are the tasks #38
to #41 (Master PRD F-05-T01 to T03 and part of T05 and T08 in T1; T04 for 9.13.1 and 9.13.3 to 9.13.5, and
T06, in T2; T04 for the rest and T05 in T3; T07 in T4; T08 tests are carried by each task). Commits give the
failing-test commit first, then the implementation; "R" rows are Verify repairs (failing-test commit, then
fix); "C" rows are task corrections (failing-test commit, then fix).

| Requirement (PRD) | Tech-spec element | Task (#) | Commit(s) | Test(s) | Status |
|---|---|---|---|---|---|
| 1 Read-only source connection through ODBC; one setting given to the run, never committed or logged; the run refuses to start without it; nothing is written to the source (REQ-MIG-101) | Architecture (source reader); Security implications; Testing T1 | #38 (T1), C1 to C3, R6, R9, R10 | `3fcd13b`, `3124687`; C1 `5809569`, `3cd0412`; C2 `f908814`, `888d917`; C3 `3861071`, `370c037`; R6 `47d0dc1`, `4f52f2c`; R9 `9806bd4`, `11a32b2`; R10 `f54dff2`, `fbdacbb` | `test_migration_engine.py::test_command_refuses_without_the_source_variable`, `test_cli_migrate_refuses_without_the_variable_before_touching_the_database`, `test_command_refuses_a_writable_source`, `test_reader_refuses_anything_but_a_select_it_built`, `test_odbc_reader_sql_text_and_read_only_check`, `test_permission_allow_list_accepts_a_read_only_login_on_a_read_write_copy`, `test_every_permission_outside_the_allow_list_refuses_a_read_write_copy`, `test_earlier_review_reproductions_refuse`, `test_permission_check_fails_closed_on_what_it_cannot_see`, `test_a_permission_statement_error_stops_the_run_before_the_inventory`, `test_run_stops_against_a_login_holding_anything_beyond_reading`, `test_stop_reason_names_no_securable_connection_or_driver_text`, `test_command_runs_and_never_shows_the_connection_string`, `test_connection_failure_names_only_the_error_class`, `test_command_reports_a_connection_failure_without_the_string`, `test_odbc_reader_reads_the_default_schema_only` (R6), `test_odbc_reader_takes_a_configured_schema_and_refuses_one_it_cannot_quote` (R6), `test_a_grant_with_grant_option_is_reported_as_such_and_refused` (R9), `test_every_text_column_of_the_permission_statement_takes_the_database_collation` (R10) | **satisfied** — proven against a stub connection and the invented SQLite source only; no SQL Server is available to tests or CI by decision. The permission statement's T-SQL (R9, R10) and the schema reading (R6) are proved at text level; the login matrix on a real server is carried to #54 item 1 and is a precondition of the first real trial (see *External obligations*) |
| 2 Table inventory check: each run reads the table list with row counts; a table with data and no entry in Appendix A.4 stops the run before anything is loaded, naming the table (REQ-MIG-101) | Architecture (inventory); Testing T1 | #38 (T1) | `3fcd13b`, `3124687` | `test_migration_engine.py::test_registry_equals_appendix_a4`, `test_unmapped_table_with_rows_stops_before_anything_is_loaded`, `test_unmapped_table_without_rows_does_not_stop`, `test_empty_table_that_has_rows_stops`, `test_framework_table_with_rows_does_not_stop`, `test_registry_table_missing_from_source_is_reported_not_a_stop`, `test_table_names_compare_without_regard_to_case` | **satisfied** |
| 3 Column dispositions: every column of every table with data has exactly one disposition (mapped, derived, archived, secret); a column without one stops the run naming table and column (REQ-MIG-102) | Architecture (column registry); Open decision 1; Testing T1 | #38 (T1), R8 | `3fcd13b`, `3124687`; R8 `7b214aa`, `51ee01f` | `test_migration_engine.py::test_every_a1_table_has_dispositions_and_a_key`, `test_column_without_disposition_stops_naming_table_and_column`, `test_history_table_columns_are_not_checked_by_f05`, `test_registry_column_absent_from_source_is_accepted`; `test_migration_value_maps.py::test_every_history_column_a_run_reads_has_a_disposition` (R8), `test_a_value_map_refuses_a_column_without_a_readable_disposition` (R8) | **satisfied** — scope per planning decision 7767426743 item 1: the A.1 tables in full and the history columns F-05 reads; the 29 history tables of A.2 are F-22's. The guard sits at the call sites of the distinct read (review note N6, carried to #54 item 3) |
| 4 Run records: `migration_run`, `migration_map`, `migration_value_map`, `legacy_record` | Contracts (migration `2683f83be5f8`); Testing T1 | #38 (T1), R3, R4, R5 | `3fcd13b`, `3124687`; R3 `16a51af`, `2d42878`; R4 `21fd220`, `02088ca`; R5 `f65def1`, `aeccc9a` | `test_migration_engine.py::test_migration_tables_exist`, `test_migration_map_and_legacy_record_upsert_by_legacy_key`, `test_a_changed_source_row_updates_its_legacy_record`, `test_legacy_master_is_created_inactive_once`, `test_run_is_audited_by_event`, `test_unique_violation_is_reported_by_constraint_name_only`, `test_second_concurrent_run_for_the_organisation_is_refused`, `test_stop_in_the_middle_of_a_section_keeps_nothing`, `test_keyless_and_duplicate_key_rows_keep_their_keys_in_any_order` (R3), `test_a_stopped_or_failed_run_reports_no_rolled_back_counts` (R4), `test_a_run_left_running_is_marked_interrupted_by_the_next_run` (R5) | **satisfied** — the tables carry the shared columns and `organisation_id`; `legacy_record.patient_id` is empty until F-22 (spec: `STUB(F-06)`; the F-06 patient table now exists, F-22 fills the link) |
| 5 Master loaders (REQ-MD-001 to 003, REQ-MIG-002, 105, 106, 108): every master and setting of Appendix A.1 loads into its F-02, F-03 or F-04 home; repeat run updates by legacy key; inactive values come in inactive; a rule-breaking value is loaded inactive and listed; links resolved by code and a missing master becomes an inactive legacy master; local times to UTC, 1 Jan 1900 empty, unparseable text dates listed; categories, procedures, rates, GST and HSN/SAC loaded and listed | Architecture (loaders); Testing T2, T3; Open decisions 1, 2 and 6 | #39 (T2), #40 (T3), C-T2, C-T3, R11 to R16 | `0f59eba`, `e8ea8b9`, `3ee9ca3`; C-T2 `e364846`, `399227b`, `e2ace52`; `fbcb94c`, `a7e9928`, `79e3376`; C-T3 `229c917`, `e6e7e69`; R11 `eeefe4a`; R12 `7e61e98`, `a5248ab`; R13 `1a8cf62`, `94794a4`; R14 `3d72f9a`; R15 `5c6c60d`, `648a7b6`; R16 `2bb9fd3` | `test_migration_organisation_access.py::test_organisation_and_branch_are_matched_and_updated_by_legacy_key`, `test_a_branch_not_present_is_created`, `test_settings_load_including_later_stage_ones`, `test_load_setting_value_checks_and_refuses_a_secret`, `test_departments_load_into_the_branch_with_the_payment_head`, `test_roles_start_from_the_role_template_and_an_unmatched_template_is_listed`, `test_users_load_with_roles_branches_doctor_link_and_last_sign_in_in_utc`, `test_doctors_and_weekly_timings_load_with_exact_values`, `test_a_repeat_run_adds_nothing`, `test_a_repeat_run_never_reactivates_a_user_an_administrator_deactivated` (C-T2), `test_a_role_template_mapped_after_a_trial_is_applied_once` (C-T2), `test_a_username_clash_after_the_suffix_takes_a_further_one_and_never_fails_the_run` (R12), `test_a_role_mapped_to_a_template_without_grants_is_listed` (R13), `test_load_setting_value_refuses_a_setting_of_the_installation` and `test_load_setting_value_answers_404_for_a_target_of_another_organisation` (R11); `test_migration_masters.py::test_every_master_loads_with_exact_decimals`, `test_a_second_run_adds_nothing_and_keeps_added_fields`, `test_a_changed_source_value_is_updated`, `test_inactive_source_values_load_inactive`, `test_a_gst_rate_outside_the_valid_rates_is_loaded_inactive_and_listed`, `test_the_valid_gst_rates_come_from_the_setting`, `test_an_empty_required_name_is_loaded_as_missing_inactive_and_listed`, `test_a_missing_linked_master_becomes_an_inactive_legacy_master`, `test_a_rule_breaking_value_is_emptied_and_the_row_loaded_inactive`, `test_deleted_treatments_are_built_inactive_from_distinct_lines_only`, `test_placeholder_date_is_empty_and_an_unparseable_text_date_is_listed`, `test_tbl_category_is_merged_and_mapped`, `test_tbl_material_loads_as_inactive_consumables`, `test_an_item_rate_difference_is_listed`, `test_last_numbers_load_including_the_bill_series`, `test_last_numbers_are_never_lowered`, `test_load_last_number_creates_the_series_and_counter`, `test_legacy_branches_not_in_use_are_listed_and_not_loaded`, `test_validate_row_allows_inactive_references_only_when_asked`, `test_an_administrators_reactivation_of_a_material_is_kept` (C-T3), `test_a_rate_the_clinic_added_today_is_never_edited_by_a_run` (R15), `test_a_rate_a_run_added_today_is_corrected_by_a_later_run_the_same_day` (R15), `test_an_existing_material_is_deactivated_when_its_row_breaks_a_rule` (R16); `test_migration_value_maps.py::test_a_reviewed_treatment_category_map_is_applied_on_the_next_run` (C-T3), `test_a_treatment_category_set_by_hand_is_kept_over_a_reviewed_map` (C-T3), `test_a_category_changed_by_a_reviewed_map_keeps_consent_photos_and_sessions` (R16) | **satisfied** — scope narrowed by planning decision 7767426743 item 2 (masters with no home are kept in `legacy_record`, loaded by F-22). Not exercised against the real source: column names of the A.1 tables are drafted from Appendix A.1 and are corrected at the first real trial (EXT-36-3 open). Carried to #54: a hand-set category equal to the one a run recorded cannot be told apart (item 7); a category cleared by hand counts as filled once its map is reviewed (item 4) |
| 6 Dry run: does everything a trial does, then undoes it, keeping only its report and run record (REQ-MIG-105) | Architecture (run engine, savepoint); Testing T1 | #38 (T1) | `3fcd13b`, `3124687` | `test_migration_engine.py::test_dry_run_leaves_only_its_run_record`, `test_stop_in_the_middle_of_a_section_keeps_nothing`; `test_migration_value_maps.py::test_a_dry_run_keeps_no_master` | **satisfied** |
| 7 Value maps for free-text lists: masters built from the distinct values found; each old value mapped to a new value in `migration_value_map`, reviewed and changeable before the final run (REQ-MD-005) | Architecture (value maps); Testing T1, T3; Open decision 2 | #38 (T1), #40 (T3), R1, R7, R8 | `3fcd13b`, `3124687`; `fbcb94c`, `79e3376`; R7 `83b138c`, `b9bf879`; R1 `bd269ec`, `d9c37ff`; R8 as row 3 | `test_migration_engine.py::test_value_map_reads_distinct_values_proposes_and_resolves`; `test_migration_value_maps.py::test_value_maps_read_distinct_values_of_one_column_only`, `test_payment_modes_propose_the_locked_cash_and_nil_is_not_a_mode`, `test_genders_and_the_empty_value_map_to_not_stated`, `test_bill_categories_are_built_with_their_series`, `test_appointment_and_purchase_types`, `test_referral_sources_map_to_enquiry_sources_or_other`, `test_a_reviewed_map_is_not_re_proposed`, `test_treatment_categories_are_proposed_by_keyword`, `test_values_built_from_old_values_go_through_the_master_rules` (R7); `test_migration_review.py::test_value_maps_list_the_old_values_with_their_counts_and_the_selectable_targets`, `test_a_value_map_change_is_saved_with_the_version_and_marks_it_reviewed`, `test_not_a_value_is_refused_for_bill_series_and_role_templates` (R1), `test_a_series_or_role_left_as_not_a_value_keeps_the_review_open` (R1) | **satisfied** — status value maps are built by F-22 with the transaction loaders (planning decision 7767426743 item 2) |
| 8 Protected secrets (REQ-MD-006, D-34): passwords never stored, reported or logged in readable form; a trial brings users in with no usable password; the final run hashes each password one-way as it is read and the user must change it at first sign-in (setting, default on); API keys encrypted; no secret reaches `legacy_record`, a report or a log | Security implications; Testing T2, T3; Open decision 3 | #38 (T1), #39 (T2), C-T2, #40 (T3) | `3fcd13b`, `3124687`; `0f59eba`, `e8ea8b9`; C-T2 `e364846`, `e2ace52`; `fbcb94c`, `79e3376` | `test_migration_engine.py::test_secret_columns_are_never_selected_or_archived_by_a_trial` (made order-independent by `50a60f7`); `test_migration_organisation_access.py::test_a_trial_never_selects_the_password_and_leaves_no_usable_password`, `test_a_final_run_hashes_the_password_which_signs_in_and_must_be_changed`, `test_a_final_run_with_the_setting_off_forces_no_change`, `test_an_empty_source_password_gives_no_usable_password_and_is_listed`, `test_a_repeat_final_run_keeps_a_hash_that_still_matches`, `test_the_password_appears_in_no_record_report_audit_log_or_output`, `test_a_final_run_without_the_password_column_stops`, `test_a_repeat_final_run_never_overwrites_a_password_set_in_the_new_system` (C-T2), `test_require_change_after_migration_is_built`; `test_migration_value_maps.py::test_the_api_key_column_is_never_selected`, `test_archive_only_sections_are_kept_without_secret_columns` | **satisfied** — API keys: by planning decision 7767426743 item 3 the API key column is never read by an F-05 run, so nothing needs encrypting here; F-24 builds the encryption and its loader. The hash is Argon2id, produced from the row value straight into the hash function |
| 9 Starting values (REQ-MD-007): seeded only for masters the current application does not have; each seeded list shown on the review | Architecture (starting values); Testing T3 | #40 (T3), #41 (T4) | `fbcb94c`, `79e3376`; `653d70c`, `2288e8e` | `test_migration_value_maps.py::test_starting_values_are_seeded_once_and_listed`; `test_migration_review.py::test_the_review_lists_the_seeded_lists_and_the_value_map_summary`; Vitest "cards" › "lists the seeded lists with their values" | **satisfied** |
| 10 Admin › Migration › Master review (REQ-MD-004, DM-Q-04): every loaded master with counts, values loaded inactive and why, added fields to fill (proposed category shown), value maps, seeded lists; sign-off records who and when and a later run that changes a master clears it; loading, empty and error states; keyboard access; responsive; desktop browser tests and screenshots (inv#13) | Architecture (review, screen); Design preflight; Testing T4; Open decision 4 | #41 (T4), C-T4, R1, R2, R17, R17b, R18, R19 | `653d70c`, `2288e8e`, `2249a00`, `53cc2c2`, `0093118`; C-T4 `ee1cec6`, `4cff7f9`; R2 `27dfaa5`, `ff829b4`; R17 `af79799`, `68998ca`; R17b `8f43a81`, `beb6dde`; R18 `e6127e9`, `a6bbfe3`; R19 `c2ea845`, `892cc12` | `test_migration_review.py::test_the_review_is_empty_before_any_run`, `test_the_runs_list_and_one_run_carry_counts_and_codes_only`, `test_the_review_shows_counts_per_master`, `test_the_review_lists_inactive_values_with_the_reason`, `test_the_review_lists_the_added_fields_the_clinic_must_fill`, `test_a_value_map_change_with_an_outdated_version_answers_409_and_changes_nothing`, `test_a_value_map_target_must_be_a_value_of_the_kind_in_this_organisation`, `test_sign_off_is_refused_while_the_review_is_incomplete`, `test_sign_off_is_recorded_when_the_review_is_complete`, `test_a_repeated_sign_off_with_the_same_key_is_recorded_once`, `test_sign_off_covers_a_completed_trial_or_final_run_only`, `test_a_value_map_change_clears_the_sign_off`, `test_a_later_run_that_changes_a_master_clears_the_sign_off`, `test_a_dry_run_and_a_run_that_changes_nothing_keep_the_sign_off`, `test_a_sign_off_from_an_outdated_review_answers_409_and_signs_nothing` (C-T4), `test_a_sign_off_without_the_review_version_answers_422` (C-T4), `test_the_review_version_changes_with_a_run_a_sign_off_and_a_clear`, `test_a_reviewed_category_map_counts_as_the_treatments_category` (R2), `test_the_database_refuses_a_second_active_sign_off` (R17), `test_sign_off_is_refused_while_a_run_holds_the_organisations_lock` (R17), `test_no_session_lock_is_left_after_a_sign_off_or_a_failed_one` (R17b), `test_a_capped_list_carries_the_total_and_a_truncated_flag` (R18); Vitest `migration.test.tsx` "menu and access", "states" (loading, empty, error, and the value-map tab's loading, empty and error), "cards", "value maps", "sign-off" (see row 12 for permissions; titles in *Tests run*); Playwright `e2e/migration.spec.ts` "master review: cards, value maps, added fields, sign-off and clearing" (desktop; sign-off dialog now always exercised, R19) | **satisfied** at desktop; tablet in one later pass and mobile web paused, per decision 7744215012. The Product Owner approved the desktop screenshots and accepted the prototype differences (comment 7832663643 on #36). Carried to #54 item 5: the "Show master" filter offers only masters present in a truncated list |
| 11 Counts-only reports (REQ-MIG-110): every report, screen and log of a run shows record IDs and counts, never names, phone numbers or clinical text | Security implications; Open decision 5; Testing T1, T4 | #38 (T1), #39 (T2), #41 (T4) | `3fcd13b`, `3124687`; `e8ea8b9`; `653d70c`, `2288e8e` | `test_migration_review.py::test_the_runs_list_and_one_run_carry_counts_and_codes_only`, `test_responses_carry_no_secret_and_no_patient_text`; `test_migration_engine.py::test_stop_reason_names_no_securable_connection_or_driver_text`, `test_unique_violation_is_reported_by_constraint_name_only`, `test_command_runs_and_never_shows_the_connection_string`, `test_connection_failure_names_only_the_error_class`; `test_migration_organisation_access.py::test_the_password_appears_in_no_record_report_audit_log_or_output` | **satisfied** — per open decision 5 the review screen shows master values and old values to be mapped (the referral-source old values may hold a referrer's name; they show on that screen only); invented data only in tests |
| 12 Who may run and review: running is an administrator command; the review needs a declared and synced migration permission; the server checks every action (inv#3); everything limited to the organisation (inv#2) | Permission catalogue; Security implications; Testing T1, T4 (adversarial) | #38 (T1), #41 (T4), R17 | `3fcd13b`, `3124687`, `37eeb90`; `653d70c`, `2288e8e`; `53cc2c2` | `test_migration_engine.py::test_migration_permissions_are_declared`, `test_command_refuses_an_operator_without_migration_manage`, `test_command_refuses_an_operator_of_another_organisation`, `test_final_run_needs_confirmation`; `test_migration_review.py::test_a_manager_reads_but_cannot_change_or_sign`, `test_without_migration_view_no_route_answers`, `test_ids_of_another_organisation_answer_404_and_change_nothing`; `test_isolation_acc.py::test_every_admin_route_has_an_isolation_case` and `test_ac_acc_04_admin_route_keeps_to_the_organisation` for the six `/api/v1/admin/migration/` routes (runs, one run, review, value maps, value-map change, sign-off); `test_roles_matrix.py::test_catalogue_declares_defaults_and_module_titles_for_every_code` and the `migration.view` / `migration.manage` default-role rows; `test_permissions_declared.py::test_every_route_declares_exactly_one_access_rule`; Vitest "menu and access" › "shows Setup › Migration with migration.view", "hides the entry and the screen without migration.view"; "value maps" › "shows the map read-only without migration.manage"; "sign-off" › "hides the sign-off action without migration.manage" | **satisfied** |
| Must include: tests for requirements 1 to 12 on an invented copy of the old table structure (T08): unmapped table stops; column without disposition stops; second run updates and adds nothing; inactive or rule-breaking value loaded inactive and listed; missing linked master becomes an inactive legacy master; dry run leaves no rows; reports contain counts only; no password or key in `legacy_record`, a report or a log; final-run password becomes a hash that signs in and forces a change | Testing T1 to T4 | #38 to #41 | as above | each named above: `test_unmapped_table_with_rows_stops_before_anything_is_loaded` and `test_column_without_disposition_stops_naming_table_and_column` (row 2, 3); `test_a_second_run_adds_nothing_and_keeps_added_fields` (row 5); `test_inactive_source_values_load_inactive`, `test_a_gst_rate_outside_the_valid_rates_is_loaded_inactive_and_listed` (row 5); `test_a_missing_linked_master_becomes_an_inactive_legacy_master` (row 5); `test_dry_run_leaves_only_its_run_record` (row 6); `test_the_runs_list_and_one_run_carry_counts_and_codes_only` (row 11); `test_the_password_appears_in_no_record_report_audit_log_or_output` (row 8); `test_a_final_run_hashes_the_password_which_signs_in_and_must_be_changed` (row 8). The invented source is `backend/tests/migration/fake_source.py` (SQLite) | **satisfied** |
| Must include: no SQL Server and no real data in the tests or in CI | Testing; Proof and validation cardinality | all | — | `pyodbc` is listed only in `backend/requirements-migration.txt`, which neither the tests nor CI install; `OdbcReader` is covered by `test_odbc_reader_sql_text_and_read_only_check` against a stub connection; sentinel passwords and keys and invented names only (`fake_source.py`) | **satisfied** — `OdbcReader` has never run against a real SQL Server (first exercised at the Product Owner-approved trial; see *External obligations*) |
| Must include: schema through Alembic migrations only (inv#4, inv#14); money and rates as exact decimals (inv#10) | Contracts (migrations) | #38 (T1), #39 (T2), Verify R17 | `3124687`, `e8ea8b9`, `68998ca` | `test_model_rules.py::test_no_floating_point_columns`, `test_every_business_table_has_the_core_columns`, `test_every_table_except_organisation_and_permission_is_organisation_scoped`; `test_data_dictionary.py` (data dictionary regenerated, `department.is_payment_head` in `3ee9ca3`); `test_migration_masters.py::test_every_master_loads_with_exact_decimals`; `test_migration_engine.py::test_migration_tables_exist`; `alembic upgrade head`, `downgrade`, `upgrade head` with one head (see *Tests run*) | **satisfied** — three migrations, not the one the spec planned (see *Frozen planning documents and later decisions*) |
| Must include: new permission codes declared and synced; every new route declares its access rule (inv#3) | Permission catalogue | #38 (T1), #41 (T4) | `3124687`, `37eeb90`, `2288e8e` | `test_migration_engine.py::test_migration_permissions_are_declared`; `test_roles_matrix.py::test_catalogue_declares_defaults_and_module_titles_for_every_code`; `test_permissions_declared.py::test_every_route_declares_exactly_one_access_rule`, `test_permission_codes_are_namespaced`; `test_migration_review.py::test_without_migration_view_no_route_answers` | **satisfied** |
| Must include: at Verify, canonical documents updated and a Master PRD version marking the F-05 task statuses | Verify | Verify | `17a3b32` | — (documents) | **satisfied** — Master PRD 0.1.8 (F-05-T01 to T08 built, with the scope note that the migration of real data is not done), `codebase-state.md`, `Architecture.summary.md`, `glossary.md`, `invariants.md` (new invariants 23, the migration never writes to the source, and 24, a repeat run never overwrites what was set in the new system) |
| Must not change: F-01 to F-04 behaviour and tests | — | all | — | full backend 1001 passed at `46a9464` and the focused F-01 to F-04 files (`test_isolation_acc` 69, `test_roles_matrix` 24, `test_settings` 52, `test_settings_registry` 38) include their tests. Two earlier test files were edited, both recorded in the *Scope note*: `test_settings.py` and `test_roles_matrix.py` | **satisfied** — the earlier tests' expectations changed only where F-05 builds a setting that was "later" (`security.require_change_after_migration`) and adds permission defaults; no earlier behaviour changed |
| Must not change: ports 8030 and 5180; the earlier app and its servers; the current application and its database | — | all | — | no port or server configuration in the diff against `develop`; browser tests ran on a lane database; no restored copy of the current application and no app at `localhost:8090` was opened by any task, reviewer or Verify agent (each review records it) | **satisfied** |
| Must not change: `develop` and `main`; no real data in code, tests, fixtures, screenshots, documents or commits (inv#8) | — | all | — | work on `feature/F-05-migration-masters` and task branches only; `develop` is merged into the Feature branch, never the reverse; the tests, `fake_source.py` and the screenshots use invented values and sentinels | **satisfied** |

## Scope note

Files changed outside the new `backend/app/modules/migration/` and `frontend/src/features/migration/` folders,
each needed and recorded in the task reviews or the spec's *Material scope*:

- `backend/app/core/permissions.py` (`migration.view`, `migration.manage`, the module title), `backend/app/main.py`,
  `backend/app/models/registry.py`, `backend/app/cli.py` (`migrate`), `backend/app/modules/audit/activity.py`
  (activity labels), `backend/app/modules/settings/catalogue.py`, `service.py` (`load_setting_value`) and
  `numbering.py` (`load_last_number`), `backend/app/modules/masters/framework.py` (`allow_inactive_refs`),
  `backend/app/modules/org/models.py` (`department.is_payment_head`), `backend/app/devdata/synthetic.py`,
  `backend/requirements-migration.txt` and `backend/.env.example` (variable name only).
- Earlier tests edited: `backend/tests/test_settings.py` (T2: `security.require_change_after_migration` is no
  longer a "later" setting, it is built; the "later" check now uses `billing.cancel_window`) and
  `backend/tests/test_roles_matrix.py` (expected default roles of the two migration permissions).
- `frontend/src/components/layout/menu.ts`, `frontend/src/app/App.tsx`, `frontend/src/lib/` types and
  `frontend/src/test/fakeApi.ts` for the screen and its menu entry.
- `Docs/DATA_DICTIONARY.md` (regenerated), `README.md` (the migration run section and the rollback order,
  `213ac0a`), and at Verify the canonical documents and the Master PRD.

## Gaps

In-scope gaps found at Verify (findings triage, comment 7832310613 on #36): every non-trigger finding of the task
reviews has one disposition. Each repair had a failing test first and was reviewed by the fresh-context reviewer
`f05-verify-rev-1` (first verdict CHANGES_REQUIRED on blocking defect D1 in R17; after the R17b delta,
PASS); merged in `118bf9c`. The trigger findings of the task reviews were fixed in the task corrections
(#38 F1 in three attempts plus the Technical Lead record, #39 F1 to F3, #40 F1, #41 F1).

| Gap | Classification | Action taken / required |
|---|---|---|
| R1 "Not a value" accepted for the bill number series and role-template maps (Product Owner decision, #41 F4) | in-scope | Repaired: `d9c37ff` (test `bd269ec`): 422 `value_required`; the review stays open while one is left |
| R2 A procedure whose category comes from a reviewed map counted as missing (#41 F4) | in-scope | Repaired: `ff829b4` (test `27dfaa5`) |
| R3 Keyless and duplicate-key rows keyed by position (#38 F3) | in-scope | Repaired: `2d42878` (test `16a51af`): a content digest, no secret column enters it |
| R4 A stopped or failed run reported counts of rolled-back work (#38 F4) | in-scope | Repaired: `02088ca` (test `21fd220`) |
| R5 A run left running was never marked (#38 F5) | in-scope | Repaired: `aeccc9a` (test `f65def1`) |
| R6 Catalogue queries not schema-qualified (#38 F6) | in-scope | Repaired: `4f52f2c` (test `47d0dc1`); the command-line option is carried to #54 item 6 |
| R7 Value-map master values bypassed F-04's rules (#38 F7) | in-scope | Repaired: `b9bf879` (test `83b138c`) |
| R8 History columns read for value maps had no disposition (#38 F2, #40 F4) | in-scope | Repaired: `51ee01f` (test `7b214aa`); guard placement carried to #54 item 3 |
| R9 SELECT WITH GRANT OPTION folded into a plain grant (#38 7805640143 F1) | in-scope | Repaired: `11a32b2` (test `9806bd4`); proof on a real server carried to #54 item 1 |
| R10 Collation conflict in the permission UNION (#38 7805640143 F2) | in-scope | Repaired: `fbdacbb` (test `f54dff2`); proof on a real server carried to #54 item 1 |
| R11 `load_setting_value` refusal paths untested (#39 F6) | in-scope | Pinning tests added `eeefe4a`; the code was already correct |
| R12 A suffixed username was not re-checked (#39 F7) | in-scope | Repaired: `a5248ab` (test `7e61e98`); the over-long-suffix edge is carried to #54 item 7 |
| R13 A role mapped to a template with no grants passed silently (#39 7811605443 F1) | in-scope | Repaired: `94794a4` (test `1a8cf62`): listed |
| R14 `active_values` docstring overstated the rule (#39 F2) | in-scope | Repaired: `3d72f9a` |
| R15 A same-day rate the clinic added could be edited by a run (#40 F2) | in-scope | Repaired: `648a7b6` (test `5c6c60d`) |
| R16 Category-change and material-deactivation cases untested (#40 F2, F3) | in-scope | Pinning tests `2bb9fd3`; the Product Owner confirmed in session that a treatment keeps its consent, photo and session values |
| R17 Two active sign-offs possible; a sign-off could race a run (#41 F2) | in-scope | Repaired: `68998ca` (test `af79799`, migration `c7e1a9d4b2f6`); the review found the session lock could leak onto a pooled connection (D1); fixed by R17b `beb6dde` (test `8f43a81`): a transaction-level lock |
| R18 The 500-row cap truncated lists silently (#41 F3) | in-scope | Repaired: `a6bbfe3` (test `e6127e9`): totals and `truncated` flags; the screen says so; the master filter is carried to #54 item 5 |
| R19 Trivial isolation assertion; flaky e2e waits (#41 F5) | in-scope | Repaired: `c2ea845`, `892cc12` |
| README (#39 F4) The rollback must name the revisions | in-scope | Repaired: `213ac0a` (see *Frozen planning documents and later decisions*) |
| #38 7803448525 F2, #39 F5, #40 F3 | in-scope | Fixed in the task correction or task: the allow-list `370c037`; `79e3376`; `e6e7e69` |
| Residual R1 (a READ_ONLY copy is accepted without a permission check; a db_owner login could switch it back) | out of scope (Product Owner option, not adopted) | Recorded in the Technical Lead record 7804832130 and #54 item 2; operating instruction stays |
| First-trial login matrix on a real SQL Server (including R6, R9 and R10 on a real server) | out of scope (before the first real trial, not before this merge) | #54 item 1 |
| Verify review notes N3 to N9 (a category cleared by hand; archive re-keying; guard placement; command-line `schema=`; filter on capped lists; username suffix edge; #40 F1 hand-set category equal to the recorded one) | out of scope (non-blocking) | Carried to #54 items 3 to 7 |

No finding waives an acceptance criterion, an approved behaviour, or a security or data-access property
(triage comment 7832310613).

## Tests run

Feature-close integration was required (High-Risk lane). Code and tests at the verified head equal the merged
repair head `118bf9c`; later commits change documents and the ledger only.

- **Full backend suite** at the Feature head after T4's integration (`9bcce99`, run alone, 19 min; A6 decision
  7812004286, once per feature): **1000 passed, 1 failed**. The failure was
  `test_migration_engine.py::test_secret_columns_are_never_selected_or_archived_by_a_trial`, which took the first
  `tbl_Login` record of an unordered select while T2 had added two more; no product defect (the sentinel check over
  every record passed). Fixed test-only in `50a60f7`, merged at `46a9464`.
- **Full backend suite** at `46a9464` (30.3 min): **1001 passed**, pytest exit 0.
- **Final-acceptance repair R20** (comment 7833731329 S1): a value-map change now takes the organisation's advisory transaction lock, as the sign-off does, so the two never overlap (`3624061` test, `149dd2d` fix; delta review PASS). Focused at `149dd2d`: test_migration_review 32, test_migration_engine 192, isolation migration cases 6 passed; the exact-head CI covers the rest.
- **Full backend suite at the verified head:** 1297 passed, pytest exit 0, in 27 min 18 s, at Feature head `118bf9c` on `renew_test` (the code is identical through `aba9a29`; later commits change documents and the ledger only).
  The Verify repairs and the merge of F-06 came after the last full run, so this run is required.
- **Verify repair agent, focused runs on `renew_test`** (from the ledger and the triage): `test_migration_engine.py`
  192, `test_migration_masters.py` 23, `test_migration_organisation_access.py` 26, `test_migration_review.py` 31,
  `test_migration_value_maps.py` 21, `test_isolation_acc.py` 69, `test_roles_matrix.py` 24, `test_settings.py` 52,
  `test_settings_registry.py` 38, all passed. The fresh-context reviewer `f05-verify-rev-1` re-ran the migration
  test files, `test_roles_matrix`, `test_model_rules`, `test_data_dictionary` and `test_db_privacy` (37 passed after
  the F-06 merge), `test_isolation_acc.py -k migration/value_map/review/sign_off` (7 passed) and, at `beb6dde`,
  `test_migration_review.py` (31 passed). It did not run Playwright, and could run nothing against a SQL Server.
- **Vitest: 270 passed** (whole frontend suite, after the F-06 merge); lint, typecheck and build clean. The screen's own
  titles, from `frontend/src/features/migration/migration.test.tsx`: "menu and access" (shows Setup › Migration with
  migration.view; hides the entry and the screen without migration.view); "states" (loading, empty, error with a
  retry, and the value-map tab's three states); "cards" (last run with counts per source table; each master with
  counts and a link; fields to fill; inactive values filtered by master; "says when the inactive list or the records
  to fill are cut short" and "says nothing about a cut when the lists are whole"; empty lists; seeded lists);
  "value maps" (a tab per kind; another kind from its tab; saves a changed value with the version loaded; marks an old
  value as not a value; the server message when the version is out of date; no "not a value" for the bill series and
  role templates; read-only without migration.manage); "sign-off" (not offered while incomplete; confirmation and a
  request id; the server refusal in the dialog; a reload message when the review is outdated; Escape closes and sends
  nothing; who and when after a sign-off; the cleared note; hidden without migration.manage).
- **Alembic**: round trip clean with one head, `c7e1a9d4b2f6` (`2683f83be5f8` → `5b2e9c41d7a3` → `c7e1a9d4b2f6`, after
  F-06's `8e2d5c1f7a43`). Rollback order is in the README (`213ac0a`). CI also runs `alembic upgrade head` on an empty
  PostgreSQL 15 at PR readiness.
- **Desktop Playwright**: `e2e/migration.spec.ts` ("master review: cards, value maps, added fields, sign-off and
  clearing") **passed** at desktop width on a lane database (T4 at `0093118`; again at Verify after R19).
- **Screenshots (desktop)**: `D:/clinic/skin_clinic/F-05-signoff-screenshots/` (`desktop-migration-1-review` to
  `desktop-migration-6-signoff-cleared`: the review, the value maps, the sign-off open, the sign-off dialog, signed off, sign-off
  cleared), beside the prototype's Masters & pricing and Settings screens (`prototype-masters.png`,
  `prototype-settings.png`), whose patterns the screen uses. **The prototype has no migration screen.**
- Named risks behind added tests (High-Risk): a login that can write by any route (grants at database, schema, table,
  column, object, role, ownership, procedure, WITH GRANT OPTION); a password or key on any output path; a repeat final run
  restoring a source password or re-activating a deactivated user; a second concurrent run; two sign-offs at once and a
  sign-off racing a run; a stale review signed off; a stopped run keeping work; another organisation's ids on every
  route; an unmapped table or a column without a disposition; driver or connection text in an error.
- **Product Owner sign-off of the desktop screenshots: given** (comment 7832663643 on #36, 18 Dec 2026), with the differences from the prototype accepted. The differences, as declared (tech spec open decision 4 and the T4 review):
  1. the screen is new, with no prototype screen, built from existing patterns (page head, cards, `DataTable`, status
     badges, form fields and selects of the Masters & pricing and Settings screens);
  2. a new menu entry Setup › Migration, shown with `migration.view`;
  3. the value-map kinds are shared `Tabs`; status badges use the existing tones.
- Left to the exact-head CI: `CI` / `Backend` (including `alembic upgrade head` on an empty PostgreSQL 15) and
  `CI` / `Frontend`: run by the required CI on the ready PR at its final head (see the PR checks).

## Frozen planning documents and later decisions

`Docs/features/36/PRD.md` and `tech-spec.md` stay at their approved revisions. The build departs from the spec, or
settles points it left silent, in these documented ways; none changes a PRD requirement:

- **Rollback wording (review N2).** The spec's *Rollback* says "`alembic downgrade` one revision", and `EXT-36-2` names
  `fd9f6ab5856b` as the head F-05 revises. Both are **superseded**: F-05 has three migrations, and F-06's `8e2d5c1f7a43`
  precedes them. The README (`213ac0a`) names the three revisions after F-06 in order, and gives
  `alembic downgrade 8e2d5c1f7a43` to remove all of them. The frozen spec is not edited; this is recorded as a
  departure.
- **Three migrations, not one.** The spec planned one `f_05_migration`; the build has `2683f83be5f8` (migration tables, T1),
  `5b2e9c41d7a3` (`department.is_payment_head`, T2, the spec's own table row in a separate revision) and `c7e1a9d4b2f6`
  (unique active sign-off, Verify R17). `2683f83be5f8` revises F-06's `8e2d5c1f7a43` since `1eb9f30` (it revised
  F-04's `fd9f6ab5856b` until `develop` (F-06) was merged into the Feature branch).
- **`develop` (F-06) merged into the Feature branch at Verify** (`f3b9457`), authorised by the Product Owner in session.
  The merge resolved conflicts in `permissions.py`, `main.py`, `test_roles_matrix.py` and `App.tsx` by keeping both sides in
  full; the reviewer re-checked it with `--remerge-diff`.
- **A sign-off needs the review version** (task review #41 F1): the review carries a version that changes with anything it
  shows; the sign-off sends it and answers 409 `stale_record` when outdated and 422 `version_required` when missing
  (`4cff7f9`). The spec's sign-off route was created with an `Idempotency-Key` only.
- **The sign-off takes the run lock for its own transaction only** (R17b `beb6dde`), so no session-level lock can stay on a
  pooled connection; a run and a sign-off exclude each other.
- **Repeat runs keep what was set in the new system** (task review fixes): a password, a deactivated user, a category
  the clinic set and a material's reactivation are not overwritten (`e2ace52`, `e6e7e69`); invariant 24.
- **`security.require_change_after_migration` is built** by T2 (it was "Later F-05" in F-03's catalogue); the F-03 test
  expectations were changed accordingly (see *Scope note*).
- **The read-only check is an allow-list that fails closed** (Technical Lead record 7804832130, option O1), replacing the
  spec's check of write permissions; residual R1 not adopted.
- **Decisions of planning decision 7767426743**: the narrowed "done when" (masters with no home are kept in `legacy_record`
  for F-22) and the API key not read by F-05.
- **Decision 7744215012 on #11:** desktop-only browser tests (cited above).

## External obligations

From `Docs/features/36/tech-spec.md`. The first approved real trial is a later obligation and is **not** part of this
merge (PRD, product decision of 16 Dec 2026). The checks the trial needs first are #54 item 1.

| Id | Obligation | Owner | Required before | Evidence / status | Blocks |
|---|---|---|---|---|---|
| `EXT-36-1` | F-03 (#19) merged into `develop`, and `develop` merged into `feature/F-05-migration-masters`: T1 to T4 use the settings registry, `set_setting`'s checks, the number series engine and `Tabs` | Product Owner (merge), coordinator (branch update) | implementation | **met**: F-03 squash-merged into `develop` as `b8086fd` (PR #27, 2026-12-16); `develop` merged into the Feature branch as `754a21f` | — (met) |
| `EXT-36-2` | F-04 (#25) merged into `develop`, and `develop` merged into the Feature branch: F-05's migration revises F-04's last one, and the loaders fill F-04's tables through its `MasterDef` and `validate_row` | Product Owner (merge), coordinator (branch update) | implementation | **met**: F-04 squash-merged into `develop` as `6036bd1` (PR #42, 2026-12-17); `develop` merged as `754a21f`. The head the spec names, `fd9f6ab5856b`, is superseded: after F-06's merge the chain is `fd9f6ab5856b` → F-06's `3c9e4b7a1d52` → `8e2d5c1f7a43` → F-05's three revisions (head `c7e1a9d4b2f6`) | — (met) |
| `EXT-36-3` | Structure-only list of the source's tables and columns (names and types, no rows), exported by the Product Owner from the restored copy, if decision 6 is approved; without it the column registry is drafted from A.1 and corrected at the first real trial | Product Owner | the first real trial, not this merge | **open**: not supplied (planning decision 7767426743 item 6: optional); the registry is drafted from Appendix A.1 and A.4, and a column the source lacks is accepted while a source column without a disposition stops the run, so the first trial reports any correction needed | none for this merge |
| `EXT-36-4` | Microsoft ODBC Driver for SQL Server and `pyodbc` on the machine that runs a real trial | Product Owner | the first real trial | **met** for the development machine: "ODBC Driver 17 for SQL Server" listed by `Get-OdbcDriver`, 2026-12-16; `pyodbc` is installed from `requirements-migration.txt` when the trial is run | none |
| (not an EXT row) | First-trial login matrix on an empty scratch database with invented objects and logins; proof of the permission statement (R9, R10) and the default-schema reading (R6) on a real server | Product Owner, with a coordinator | the first real trial | **open**, carried by issue #54 item 1 (also carries items 2 to 7 listed under *Gaps*) | none for this merge |

## Estimate against actual

From the ledger only (`Docs/features/36/ledger.md`). Agent compute is compared with agent compute; elapsed with
elapsed. The two are never compared with each other. Approved figures are those of the tech spec's *Estimate*.

| Task | Agent compute: approved P50 / P90 | Agent compute: actual | Elapsed: approved P50 / P90 | Elapsed: lane start to integration |
|---|---|---|---|---|
| T1 #38 | 1 h / 2 h | about 132 min (implementation 42.6 min, three corrections of about 23, 21 and 28 min, reviews, and the Technical Lead record 4.1 min): above P90 | 1.25 h / 2.5 h | 182 min, including a login stop and a session restart (waiting): above P90 |
| T2 #39 | 0.75 h / 1.5 h | about 80 min (implementation about 45 min, one correction about 30 min, reviews): within P90 | 1 h / 2 h | 208 min, including an account switch and a usage-limit wait of about 105 min (waiting): above P90 |
| T3 #40 | 1 h / 1.75 h | about 56 min (implementation 40.7 min, one correction 8.8 min, reviews): below P50 | 1.25 h / 2.25 h | 99 min, including a usage-limit stop (waiting): above P50, below P90 |
| T4 #41 | 1 h / 1.75 h | about 65 min (implementation about 60 min, one correction about 25 min, review 1.8 min; the ledger's integrate figure): above P50, below P90 | 1.25 h / 2.25 h | 67 min: below P50 |
| Verify (not estimated per task) | — | about 116 min of agents as the ledger row records it: merge agent 18.8 min, repairs agent 68.0 + 8.0 min (R17b), fresh-context review 15.6 + 3.5 min (R17b delta); the components add to 113.9 min. The documents commit `17a3b32` has no agent time in the ledger. The full-suite runs of 19 and 30.3 min are machine time, not agent compute | tech spec: Verify and Release add about 0.75 / 1 h elapsed | Verify decisions and merges 18 Dec 04:31 to 06:28 UTC; the 17 Dec 19:05 full-suite failure waited until 18 Dec 01:57 UTC for the Product Owner's approval of the test-fix merge (about 6.9 h of waiting, not work) |
| **Feature** | **3.75 h / 7 h** | **about 5.55 h** (about 333 min, tasks only): above P50, below P90 | critical path **5.5 h / 10 h** | **about 9.3 h** summed lanes (about 556 min, tasks only), including about 2.1 h of usage-limit, session-restart and account-switch waits: above P50, below P90 |

- **First forecast stop.** At T1's integration (17 Dec 12:18 UTC) the Feature forecast was agent compute 5.0 h (2.2 h actual
  plus 2.75 h for T2 to T4 at P50) against the approved 3.75 h P50 / 7 h P90: at or above P50 x 1.25 and P50 + 30 min.
  The elapsed forecast of 6.5 h was below its threshold. The coordinator stopped and posted the stop report (comment
  7805680638); T2 was not started. The Product Owner accepted (comment 7805781453): agent compute 5.0 h and elapsed 6.5 h;
  continue with T2 to T4, no re-plan. The main cause was T1's read-only check: three corrections in one class
  (security-privacy) and a Technical Lead record.
- **Second forecast stop.** At T2's integration (17 Dec 15:52 UTC) agent compute was 3.55 h actual plus 2 h
  (5.55 h) against the accepted 5.0 h (stop at 6.25 h: not reached). Elapsed was 6.45 h plus 2.5 h (8.95 h) against the accepted
  6.5 h (stop at 8.1 h: **reached**). The cause was waiting, not work: about 2.1 h of usage-limit stops, an account switch and
  a session restart. The coordinator stopped (comment 7811661070); T3 was not started. The Product Owner accepted (comment
  7811881791): agent compute 5.55 h and elapsed 8.95 h; continue with T3 and T4, no re-plan.
- **After T3 and T4.** After T3 the forecast was compute 5.5 h and elapsed 9.35 h: no stop. After T4, the last task, the Feature
  stood at agent compute about 5.56 h against the accepted 5.55 h (stop at 6.9 h; P90 7 h) and elapsed about 9.2 h against the
  accepted 8.95 h (stop at 9.45 h; P90 10 h): inside both stop thresholds and below both P90 values. The ledger rounds T4's
  sum to 5.56 h and 9.2 h; the figures above sum the per-task integration rows.
- **Waiting is not compute.** T2's elapsed (208 min) includes about 105 min waiting for an account switch and a usage limit; its
  compute (about 80 min) is within the P90 of 90 min. T1's elapsed includes a login stop and a session restart; T3's a
  usage-limit stop.
- **Attempts.** T1 used three correction attempts in one class (security-privacy) and then a Technical Lead record (A12 point
  3); T2, T3 and T4 each used one correction attempt (T2 production-correctness `e2ace52`, T3 production-correctness
  `e6e7e69`, T4 unmet-acceptance-criterion `4cff7f9`), each reviewed PASS on its delta.

## Verdict

**Ready for final acceptance.** Every requirement 1 to 12 and every "Must include" and "Must not change" item traces to implementation and passing tests; the full backend suite passed at the verified head (1297 tests); the Product Owner signed off the desktop screenshots and accepted the prototype differences (comment 7832663643); the departures from the frozen spec (the rollback wording, three migrations, the F-06 merge) are cited; no in-scope gap is open; the items carried to #54 are out of scope and non-blocking for this merge, and the first approved real trial (with the login matrix of #54 item 1) comes later. The exact-head CI runs on the ready PR at its final head.
