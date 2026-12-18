---
verifiedRevision: 8c86b0a3481424b3aa1973cffbcb09cac4bbc3b1
---

# Verification — F-06 Patient registration (#44)

*Traceability of the approved scope through to implementation and tests.
Regenerated from live state on each `Verify Feature #44` run.*

## Verified revision

The `verifiedRevision` front-matter line above is the Feature-branch head this report was
produced against (`feature/F-06-patient-registration`). `release` refuses to merge if anything
other than this file changed since. The code and tests at the verified head equal the repaired head
`f8cb5af`: commits after `f8cb5af` (`b35ccf3`, `721a840`) change only the ledger.

Approved scope: `Docs/features/44/PRD.md` and `Docs/features/44/tech-spec.md` (EXT-44-1 met),
approved by the planning decision 7801064293 (review S1: fees counted per doctor and the rules for
an empty or 0 registration validity and free revisit days; review S2: the same-mobile duplicate check
is always on) and the definition decisions listed below.

Task integration heads: T1 #45 `1102517` · T2 #46 `b1a0d43` · T3 #47 `7596446` · T4 #48 `7b54c64`.
Canonical documents and Master PRD 0.1.7: `cee1965`. Verify repairs R1 to R10 merged in `f8cb5af`
(repair head `dda527f`). `f8cb5af..HEAD` changes the ledger only.

Migrations: `3c9e4b7a1d52` (patients and visits, revising F-04's `fd9f6ab5856b`) then
`8e2d5c1f7a43` (the closed-together check). Head: `8e2d5c1f7a43`. The Verify repairs add no
migration (`git diff 5213f16 f8cb5af -- backend/alembic` is empty).

Product Owner decisions that changed or narrowed requirements (cited, not waivers):

- **Planning decision 7801064293** (on the planning review): S1, fees, free revisit days and
  registration validity are counted per doctor; an empty or 0 registration validity charges the
  registration fee only at the patient's first visit to that doctor; empty or 0 free revisit days
  charge the consultation always. S2, the same-mobile duplicate check is always on and the setting
  `registration.mobile_duplicate_check` is not read.
- **Definition decisions** (PRD "Product decisions", 17 Dec 2026): REQ-REG-009 (close a duplicate)
  approved and PRELIMINARY; "visit now, bill later" (F-06 opens the visit with charges due, F-11 bills
  them; a browser-printed OP slip now, F-11's PDF engine later); "visits now, rest later" (the search
  result shows details and past visits; treatments and consultations come with F-09 and F-10, the
  profile with F-18).
- **Forecast stop 7810784573 and accept 7811361335**: see *Estimate against actual*.
- **Directed path A6, comment 7812004795**: the full backend suite runs once per feature, after the
  last integration, not per task; per-task tests and review unchanged.
- **In-session Verify decisions of 17 Dec 2026** (ledger, 17:34): the charges windows keep day N
  included (review #46 F1, as built); editing a migrated patient whose required field is empty
  (review #46 F6) is carried to issue #51.
- **Desktop-only browser tests** (comment 7744215012 on #11, folded into PRD req. 11): Playwright and
  sign-off screenshots at desktop width; tablet in a later pass; mobile web paused. Screens stay
  responsive.

## Traceability matrix

Test names are given as `file::test` (backend) or by test title (Vitest). "T1" to "T4" are the tasks
#45 to #48 (Master PRD F-06-T01/T02, T03, T04, T05; F-06-T06 tests are carried by each task).
Commits give the failing-test commit first, then the implementation; "R" rows are Verify repairs
(failing-test commit, then fix).

| Requirement (PRD) | Tech-spec element | Task (#) | Commit(s) | Test(s) | Status |
|---|---|---|---|---|---|
| 1 Search first: one box for name, mobile or patient ID; results show number, name, age, gender, mobile, last visit; closed duplicates never appear | Architecture (search, `rules.py`); Testing T1; Open decision 2 | #45 (T1), R2 | `31c587a`, `21200b2`, `ef60671`; correction `48df4d0`, `75a4ced`, `aef99a5`; R2 `595d811`, `e159d03` | `test_patients_search.py::test_search_by_name_words`, `test_search_wildcards_in_the_text_are_literal`, `test_search_by_mobile_digits`, `test_search_by_the_start_or_the_end_of_the_patient_number`, `test_search_leaves_out_closed_inactive_and_outside_location_patients`, `test_the_filters_new_in_30_days_and_closed`, `test_search_order_exact_number_then_name_start_then_latest_visit`, `test_search_pages_follow_the_page_size_setting`, `test_the_default_page_size_is_twenty`, `test_the_page_size_setting_and_the_activity_labels`, `test_the_t1_routes_exist_and_search_text_never_travels_in_a_url`, `test_search_by_get_with_the_text_in_the_url_is_not_offered`, `test_no_name_or_mobile_reaches_the_log`, `test_control_characters_are_refused_before_any_query_and_never_logged`; `test_db_privacy.py::test_the_application_engine_hides_parameters`, `test_every_engine_in_the_code_hides_parameters`, `test_a_database_error_in_a_request_logs_no_parameter_value`, `test_a_server_message_that_quotes_a_value_is_never_logged` (R2); `test_closed_inactive_and_outside_location_patients_are_not_duplicates`; Vitest "Register / search: search first" › "shows the recent patients with number, age, gender, mobile and last visit", "searches by what is typed, in the request body and never in the address" | **satisfied** |
| 2 Duplicates before save: the same mobile, or a similar name with the same date of birth; the user chooses an existing patient or confirms the patient is new (AC-REG-01) | Architecture (duplicate rule); Open decision S2; Testing T1, T2 | #45 (T1), #46 (T2), R1 | `21200b2`, `ef60671`; `2eba7c4`, `7f05a89`; R1 `bb2a784`, `7248029` | `test_patient_rules.py::test_similar_names`, `test_names_that_are_not_similar`, `test_the_same_date_of_birth`, `test_a_mobile_is_normalised`; `test_patients_search.py::test_the_same_mobile_is_a_possible_duplicate`, `test_a_similar_name_with_the_same_date_of_birth_is_a_possible_duplicate`, `test_both_reasons_are_named_once`, `test_an_unusable_mobile_in_the_duplicate_check_is_ignored`, `test_a_doctor_views_but_does_not_run_the_duplicate_check`; `test_patients_register.py::test_a_mobile_of_an_existing_patient_is_listed_and_the_save_refused_until_confirmed` (AC-REG-01), `test_a_similar_name_with_the_same_exact_date_of_birth_is_listed`, `test_a_similar_name_with_the_same_estimated_birth_year_is_listed`, `test_the_same_mobile_check_cannot_be_switched_off`, `test_registration_holds_a_lock_on_the_organisation_and_mobile_before_the_duplicate_check` (R1), `test_an_edit_takes_the_mobile_lock_only_when_the_mobile_changes` (R1); Vitest "Register: the new patient form" › "lists the possible duplicates a refused save returns; a new visit for them opens the New visit dialog", "\"Different person: save as new\" sends confirm_new with a new request id", "checks the mobile against existing patients while typing and shows who has it" | **satisfied** — the name-and-date-of-birth half of the check is not serialised between two registrations saved at the same instant (carried to #52 item 2) |
| 3 Patient record: name, mobile, alternate phone, date of birth or age, gender (F-04), address, email, country, comments, enquiry source, referring person or agent, branch; documents are private files; the patient ledger holds the opening balance, shown read-only | Contracts (migration 3c9e4b7a1d52, `patient`, `patient_ledger`, `patient_document`); Architecture (documents, private files) | #45 (T1), #46 (T2), R6 | `31c587a`, `21200b2`, `ef60671`; R6 `11219bd`, `7f77bff` | `test_model_rules.py::test_every_source_field_is_named` (F-06 `Tbl_Patient.`, `Tbl_Consultation.`, `Tbl_PatientDocument` sources, patient, visit, ledger and document columns); `test_data_dictionary.py::test_every_patients_column_names_its_source_or_is_marked_added` (R6); `test_patients_search.py::test_patient_details_with_opening_balance_closed_link_and_documents`, `test_a_document_opens_through_a_signed_link`, `test_registration_options`; `test_patients_register.py::test_register_with_the_optional_fields`, `test_a_master_value_of_another_organisation_or_inactive_is_refused`; `test_synthetic.py::test_the_synthetic_world_gets_invented_patients_and_visits`; Vitest "shows the details and past visits of a result: opening balance and documents too" | **satisfied** — no route writes the opening balance (F-22 loads it); document upload left to F-17 and F-18 (approved in open decision 4 of the tech spec) |
| 4 Required fields: name, mobile, gender, age or date of birth; the message names the missing field; nothing saved (AC-REG-02) | Contracts (required rules); Testing T2 | #46 (T2), R3 | `2eba7c4`, `7f05a89`; R3 `484a010`, `0195ae4` | `test_patients_register.py::test_each_missing_required_field_is_named_and_nothing_is_saved` (AC-REG-02), `test_an_unusable_mobile_or_value_is_refused_naming_the_field`, `test_control_characters_are_refused_and_never_echoed`, `test_a_database_refusal_other_than_a_clash_answers_422_with_no_field` (R3); `test_patients_edit.py::test_a_required_field_cannot_be_emptied`; Vitest "names the missing field the server reports and saves nothing", "names a missing doctor under the doctor field" | **satisfied** |
| 5 Patient number: a new patient gets the next number of the branch's patient series (format in Settings); a migrated patient keeps its number and the series continues (AC-REG-03, inv#17) | Architecture (numbering, F-03 engine); Testing T2 | #46 (T2) | `2eba7c4`, `7f05a89` | `test_patients_register.py::test_register_opens_the_visit_with_the_numbers_charges_and_slip`, `test_a_migrated_patient_keeps_its_number_and_the_next_new_patient_continues_the_series` (AC-REG-03), `test_a_number_already_in_use_answers_patient_number_in_use_and_saves_nothing`; `test_number_series.py::test_ac1_default_patient_number_starts_with_the_branch_code` (F-03's engine, unchanged) | **satisfied** |
| 6 Edit and audit: details can be edited; an outdated copy is refused (inv#11); every change audited with before and after (inv#6); an edited phone shows old and new in Admin › Activity history (AC-REG-04) | Architecture (edit); Testing T2 | #46 (T2) | `2eba7c4`, `7f05a89`, `bc5e3ad` | `test_patients_edit.py::test_an_edited_mobile_shows_old_and_new_in_the_activity_history` (AC-REG-04), `test_a_stale_version_answers_409_and_changes_nothing`, `test_an_age_replaces_the_date_of_birth_as_an_estimate`, `test_a_changed_mobile_of_another_patient_needs_confirmation`, `test_an_unchanged_shared_mobile_does_not_block_other_edits`, `test_the_patient_number_and_unknown_fields_cannot_be_edited`, `test_control_characters_are_refused_in_an_edit`, `test_edits_need_patients_manage_and_another_scope_answers_404`, `test_an_edit_returns_the_details`; `test_patients_search.py::test_the_page_size_setting_and_the_activity_labels` (activity labels for the four tables); Vitest "edit dialog" › "loads the details and sends only the changed fields with the version", "refuses an outdated copy with the server message and offers the latest details" | **satisfied** — a migrated patient with an empty required field cannot be edited until it is supplied (review #46 F6; carried to #51 by the Product Owner's in-session decision) |
| 7 Opening the visit in the same step: patient, branch, doctor, department, visit type, OP number, date and time, consultation charge and registration fee due from the doctor master and the registration-fee rule; a repeated submission opens one visit (inv#11); the visit table is built here | Architecture (visit, charges rule); Contracts (`visit`); Open decisions 3 and S1; Testing T2 | #46 (T2), R1, R7 | `2eba7c4`, `0732e19`, `7f05a89`, `bc5e3ad`; R1 `bb2a784`, `7248029`; R7 `b8869a1`, `0edac11` | `test_patient_rules.py::test_charges_due`, `test_charges_ignore_a_visit_dated_after_today`; `test_patients_register.py::test_the_op_number_series_is_catalogued`, `test_register_opens_the_visit_with_the_numbers_charges_and_slip`, `test_a_revisit_inside_the_window_is_free_and_registration_still_valid`, `test_a_revisit_outside_the_windows_is_charged`, `test_charges_are_counted_per_doctor`, `test_empty_fees_and_empty_free_days_are_zero_and_always_charged`, `test_the_charges_preview_uses_the_same_rule`, `test_the_age_is_counted_on_the_branch_local_date`, `test_a_doctor_not_at_the_branch_is_refused`, `test_the_visit_type_and_department_are_checked`, `test_the_visit_department_defaults_to_the_doctor_department_at_the_branch`, `test_an_outside_location_branch_is_refused`, `test_an_op_number_already_in_use_answers_visit_number_in_use_and_saves_nothing`, `test_the_same_idempotency_key_gives_one_patient_and_one_visit`, `test_a_save_without_an_idempotency_key_is_refused`, `test_a_closed_or_inactive_patient_gets_no_new_visit`, `test_opening_a_visit_locks_the_patient_before_it_is_checked_and_charged` (R1); Vitest "New visit dialog" › "previews the charges for the patient and opens the visit with a request id", "a second click after a failure sends the same request id", "shows the charges from the server when a doctor is chosen, including a waived fee" | **satisfied** — money is exact decimals and no sum is computed on the client; windows include day N by the Product Owner's in-session decision; concurrent charging of the same visit closed by R1 |
| 8 OP slip: patient, patient number, OP number, date, doctor, department, visit type, charges due; on screen and printed through the browser | Architecture (OP slip); Design preflight (`PrintSheet`) | #46 (T2), #48 (T4), R7 | `2eba7c4`, `7f05a89`; `807fe16`, `635c057`; R7 `b8869a1`, `0edac11` | `test_patients_register.py::test_the_op_slip_has_the_print_header_and_paper_size`, `test_the_op_slip_gives_the_date_and_time_in_the_branch_zone` (R7), `test_a_visit_of_an_outside_location_patient_has_no_slip_here`; Vitest "OP slip" › "shows the print header, the patient, the OP number, the visit and the charges due", "prints the server's branch-local date and time, not the browser's zone (Verify R7)", "prints through the browser"; `components.test.tsx` "gallery: components added in F-06 › shows the print sheet on the gallery, with its paper size and a Print button"; Playwright `e2e/reception.spec.ts` (print step) | **satisfied** |
| 9 History from the search result: the patient's details and past visits (date, doctor, branch, visit type); treatments and consultations when F-09 and F-10 add them | Architecture (details panel, visits read); Testing T1, T4 | #45 (T1), #48 (T4) | `21200b2`, `ef60671`; `807fe16`, `635c057`, `6ccbc11`, `c0992f2` | `test_patients_search.py::test_past_visits_newest_first_and_paged`, `test_patient_details_with_opening_balance_closed_link_and_documents`, `test_a_visit_at_another_branch_is_not_listed_to_a_user_of_the_patient_branch`; Vitest "shows the details and past visits of a result: opening balance and documents too", "shows an error state for the past visits", "shows an empty state when there are no past visits"; "after a visit is opened" › "refreshes the past visits panel and the last visit of the result row" (T4 review trigger F1, fixed in `c0992f2`) | **satisfied** — treatments and consultations come with F-09 and F-10 (decided in definition) |
| 10 Close a duplicate (REQ-REG-009): an administrator closes a duplicate into the kept patient; the closed record stays readable, links to the kept patient, keeps its visits and documents, leaves search and lists; nothing deleted (inv#5); audited and reversible | Architecture (close and reopen); Contracts (migration 8e2d5c1f7a43); Testing T3 | #47 (T3), #48 (T4), R1, R4, R8 | `ddc6308`, `1d12853`; `807fe16`, `635c057`; R1 `bb2a784`, `7248029`; R4 `ad0ed5d`, `61c506f`; R8 `d3c7fee`, `23de540` | `test_patients_close.py::test_close_links_the_duplicate_to_the_kept_patient_and_records_who_and_why`, `test_a_closed_patient_stays_readable_and_the_kept_one_lists_it`, `test_a_closed_patient_leaves_search_duplicates_and_the_default_list`, `test_visits_stay_on_the_closed_record_and_nothing_moves`, `test_a_closed_patient_refuses_new_visits_and_edits`, `test_a_closed_patient_cannot_be_closed_again`, `test_a_chain_of_closed_records_is_refused`, `test_the_kept_patient_must_be_another_open_active_visible_clinic_patient`, `test_the_kept_patient_the_reason_and_the_version_are_required`, `test_a_stale_version_is_refused`, `test_the_reason_refuses_control_characters_and_long_text`, `test_reopen_clears_the_close_and_the_patient_is_back`, `test_reopen_of_an_open_patient_or_a_stale_copy_is_refused`, `test_close_and_reopen_write_their_audit_events`, `test_a_refused_close_writes_no_event`, `test_the_close_and_reopen_events_have_activity_labels`, `test_the_switch_off_refuses_close_but_not_reopen`, `test_the_close_duplicates_switch_is_catalogued`, `test_registration_options_report_the_switch`, `test_only_patients_close_duplicate_may_close_or_reopen`, `test_the_database_refuses_a_close_without_who_when_or_why`, `test_the_database_refuses_close_columns_without_the_kept_patient`, `test_an_id_the_user_cannot_see_answers_404_whether_the_switch_is_on_or_off` (R4); Vitest "close as duplicate and reopen" › "finds the record to keep, leaves out the record itself and closes with the version and reason", "reopens a closed record with its version", "explains a refusal because other records were closed into this one, without naming anyone"; "Reception › Patients" › "shows closed duplicates under their filter with the patient they were closed into", "says neutrally that the kept record cannot be opened here when the details have no link (Verify R8)", "hides Close as duplicate when the Settings switch is off" | **satisfied** — behind the Settings switch `registration.close_duplicates` (default on), as required for a feature the current application does not have |
| 11 Reception › Register and Reception › Patients per the prototype: search first, duplicate list, registration form, visit step, OP slip, patient list with search and filters, patient edit; loading, empty and error states; labelled, keyboard-accessible controls; responsive; desktop browser tests and sign-off screenshots (inv#13) | Architecture (screens); Design preflight; Testing T4 | #48 (T4), R7, R8, R9 | `807fe16`, `5ae2521`, `635c057`, `239f7c2`; `6ccbc11`, `c0992f2`; R7 to R9 as above, R9 `2254fb8`, `dda527f` | Vitest `reception.test.tsx`: "menu and permissions" (3 tests), "Register / search: search first" (loading, empty, error and detail states), "Register: the new patient form", "New visit dialog", "after a visit is opened", "OP slip", "Reception › Patients" (loading, empty, error, paging, viewer, permissions, details), "edit dialog", "close as duplicate and reopen"; "opens a document through its signed link, in a window opened at the click" and "closes the window it opened when the link cannot be had" (R9); `look.test.ts`; `components.test.tsx` "gallery: components added in F-06", "gallery: labelled values, amounts and the summary box (F-06)"; Playwright `e2e/reception.spec.ts` "reception: search, register through the duplicate list, open a visit, print, edit, close and reopen" (desktop) | **satisfied** at desktop; tablet and mobile per decision 7744215012. The Product Owner signed off the desktop screenshots beside the prototype (comment 7828297979) and accepted the differences listed in *Tests run* (comment 7828379247) |
| 12 Permissions and isolation: patients and visits belong to the organisation and the branch (inv#2); reception creates and edits, doctors and procedure staff view, administrators close; the server checks every action (inv#3); outside-location patients are never searched, matched or merged | Security implications; Testing T3 (adversarial) | #45 (T1), #46 (T2), #47 (T3), R5 | `21200b2`, `2eba7c4`, `ddc6308`, `1d12853`; R5 `7d400f7`, `560ae07` | `test_isolation_patients.py::test_every_patients_route_has_an_isolation_case`, `test_route_discovery_follows_the_patients_router_not_a_path_prefix` (R5), `test_another_organisation_cannot_reach_this_organisation_through`, `test_another_branch_cannot_reach_this_branch_through`, `test_a_user_without_the_permission_gets_403_from`, `test_an_outside_location_patient_never_appears_in_search_or_duplicates_and_is_never_closed`; `test_patients_search.py::test_the_patient_permissions_are_declared_with_their_default_roles`, `test_routes_without_the_permission_answer_403`, `test_another_organisation_never_sees_the_patients`, `test_another_branch_never_sees_the_patients`, `test_an_outside_location_patient_is_not_readable_here`; `test_patients_register.py::test_the_t2_routes_need_their_permissions`, `test_another_organisation_cannot_use_or_read_these_records`, `test_another_branch_cannot_use_or_read_these_records` (requires 404 since `ddc6308`); `test_roles_matrix.py` (the F-06 default-role rows of §3.2: `patients.view`, `patients.manage`, `patients.close_duplicate`); Vitest "menu and permissions" › "shows Register / search and Patients to a user with patients.view", "leaves the entries and the screens out without patients.view", "a viewer sees the search and the details but no write action" | **satisfied** — one clinic branch today; patients are branch-scoped by the accepted open decision 1 |
| Must include: tests for requirements 1 to 12 including AC-REG-01 to AC-REG-04, and the listed cases (a mobile of an existing patient shows that patient before a new one is saved; no gender, nothing saved; migrated number kept and the series continues; edited phone old and new in the history; a closed duplicate out of search, readable, linked; another organisation's or branch's patients answer not found; a repeated visit submission opens one visit) | Testing T1 to T4 | #45 to #48 | as above | each named in rows 2, 4, 5, 6, 7, 10 and 12: `test_a_mobile_of_an_existing_patient_is_listed_and_the_save_refused_until_confirmed`, `test_each_missing_required_field_is_named_and_nothing_is_saved`, `test_a_migrated_patient_keeps_its_number_and_the_next_new_patient_continues_the_series`, `test_an_edited_mobile_shows_old_and_new_in_the_activity_history`, `test_a_closed_patient_leaves_search_duplicates_and_the_default_list`, `test_a_closed_patient_stays_readable_and_the_kept_one_lists_it`, `test_another_organisation_cannot_reach_this_organisation_through`, `test_another_branch_cannot_reach_this_branch_through`, `test_the_same_idempotency_key_gives_one_patient_and_one_visit` | **satisfied** |
| Must include: schema through Alembic migrations only (inv#4, inv#14); money as exact decimals (inv#10) | Contracts (migrations) | #45 (T1), #47 (T3) | `31c587a`, `1d12853` | `test_model_rules.py::test_no_floating_point_columns`, `test_every_business_table_has_the_core_columns`, `test_every_table_except_organisation_and_permission_is_organisation_scoped`, `test_every_source_field_is_named`; `test_patients_register.py::test_charges_are_counted_per_doctor`, `test_empty_fees_and_empty_free_days_are_zero_and_always_charged`; `test_patients_close.py::test_the_database_refuses_a_close_without_who_when_or_why`; `alembic upgrade head`, `downgrade -1`, `upgrade head` and `alembic check` clean on `renew_f06_test` at each of T1 (`3c9e4b7a1d52`), T2 and T3 (`8e2d5c1f7a43`), one head; `gen_data_dictionary --check` clean | **satisfied** — the Verify repairs add no migration; the migration round trip was last run at T3's head and is also run by CI on an empty PostgreSQL 15 at PR readiness |
| Must include: new permission codes declared and synced; every new route declares its access rule (inv#3) | Permission catalogue | #45 (T1), #47 (T3) | `ef60671`, `1d12853` | `test_permissions_declared.py::test_every_route_declares_exactly_one_access_rule`, `test_permission_codes_are_namespaced`; `test_roles_matrix.py::test_catalogue_declares_defaults_and_module_titles_for_every_code`, `test_new_synthetic_organisation_has_the_six_roles_with_their_defaults`; `test_patients_search.py::test_the_patient_permissions_are_declared_with_their_default_roles`; `test_patients_close.py::test_only_patients_close_duplicate_may_close_or_reopen`; `test_isolation_patients.py::test_a_user_without_the_permission_gets_403_from` | **satisfied** |
| Must include: at Verify, canonical documents updated and a Master PRD version marking the F-06 task statuses, REQ-REG-009 PRELIMINARY and the visit table moved from F-09-T01 to F-06 | Verify | Verify | `cee1965` | — (documents) | **satisfied** — Master PRD 0.1.7 (T01 to T06 built, REQ-REG-009 PRELIMINARY, F-09-T01 narrowed to the consultation linked to the visit, setting `registration.close_duplicates`), `codebase-state.md`, `Architecture.summary.md` (including the optional `details` key on the shared error shape, review #46 F2), `glossary.md`, `invariants.md` |
| Must not change: F-01 to F-04 and F-21 behaviour and tests | — | all | — | full backend 996 passed at `f8cb5af` and Vitest 239 passed include F-01 to F-04 and F-21 tests. The changes to earlier files are listed in the *Scope note*: `test_roles_matrix.py` expectations now include the F-06 defaults (a consequence of adding permission defaults, not a behaviour change); `core/errors.py` gains an optional `details` key (present only when set); `hide_parameters=True` on every engine | **satisfied** |
| Must not change: ports 8030 and 5180; the earlier app and its servers | — | all | — | no port or server configuration in the diff against `develop`; browser tests ran on the lane database `renew_f06_dev` (API 8033, Vite 5183) | **satisfied** |
| Must not change: `develop` and `main`; no real data (inv#8) | — | all | — | work on `feature/F-06-patient-registration` only; patients and visits in tests, seeds and screenshots are invented (`test_synthetic.py::test_the_synthetic_world_gets_invented_patients_and_visits`); real patients arrive only through F-22 | **satisfied** |

## Scope note

Files changed outside the task file lists, each needed and recorded in the task review:

- #46 review F2: `backend/app/core/errors.py` adds an optional `details` key to the shared error
  shape, so the 409 `possible_duplicates` answer can carry its list. Recorded in
  `Docs/Architecture.summary.md` (`cee1965`).
- #48 review F4: `frontend/src/components/ui/Detail.tsx`, `FilterBar.tsx`, `Misc.tsx`,
  `frontend/src/lib/api.ts` (`ApiError.details`), `frontend/src/lib/format.ts` and
  `frontend/src/lib/api.test.ts`. `look.test.ts` forbids screen-level look, and the duplicate list needs
  the server's details. All shared parts are in the `/dev/ui` gallery with gallery tests.
- T1 correction `aef99a5` (review #45 F1): `hide_parameters=True` on every engine
  (`backend/app/core/db.py`, `backend/app/ops/backup.py`, `backend/alembic/env.py`,
  `backend/tests/conftest.py`), so SQL parameters (names, mobiles) never reach an error message.
- `backend/tests/test_roles_matrix.py`: F-06 default-role rows added to F-02's expected matrix.
- R6 (Verify): the ten new columns with no legacy field carry "(added)" in the **Source** column of
  `Docs/DATA_DICTIONARY.md`; F-04 writes "(added)" in the Meaning column. Two conventions now exist;
  the choice is carried to #52 item 5 (repair review note N3).

## Gaps

In-scope gaps found at Verify (findings triage, comment 7828012088 on #44), each repaired with a
failing test first and reviewed by the fresh-context reviewer `f06-verify-rev-1` (verdict PASS, five
non-blocking notes N1 to N5, carried to #52); merged in `f8cb5af`. The trigger findings of the task
reviews (#45 F1, #48 F1) were fixed in the task corrections.

| Gap | Classification | Action taken / required |
|---|---|---|
| R1 Concurrent registrations with the same mobile could both save without a warning; a visit could land on a patient being closed or be charged twice (#46 F3, #47 F1) | in-scope | Repaired: `7248029` (test `bb2a784`): `open_visit` locks the patient; registration and a changed mobile take an advisory lock on organisation and mobile. Lock order mobile, patient, counter, consistent (repair review) |
| R2 PostgreSQL's own messages could quote a value into the log (#45 F1 residual, `7803383866`) | in-scope | Repaired: `e159d03` (test `595d811`): a database error is logged by class and SQLSTATE only |
| R3 A non-unique database refusal answered `field: ""` (#46 F5) | in-scope | Repaired: `0195ae4` (test `484a010`): the field is null |
| R4 With the close switch off, an invisible id answered 409 before 404 (#47 F4) | in-scope | Repaired: `61c506f` (test `ad0ed5d`) |
| R5 Isolation tests found the routes by path prefix (#47 F2) | in-scope | Repaired: `560ae07` (test `7d400f7`): discovery follows the patients router |
| R6 New columns had no source named (#45 F4) | in-scope | Repaired: `7f77bff` (test `11219bd`); convention note carried to #52 item 5 |
| R7 The OP slip printed the branch's date and the browser's time (#48 F2) | in-scope | Repaired: `0edac11` (test `b8869a1`): date and time from the server in the branch's zone |
| R8 "Closed into a patient at another branch" stated a reason the screen cannot know (#48 F3, #47 F3) | in-scope | Repaired: `23de540` (test `d3c7fee`): neutral wording |
| R9 The document link opened after an await and could be blocked as a pop-up (#48 F5) | in-scope | Repaired: `dda527f` (test `2254fb8`): the window opens at the click; edge cases carried to #52 item 4 |
| R10 The help text of `registration.mobile_duplicate_check` was stale (#46 F6, second half) | in-scope | Repaired: `913760b` (test `d2a5cf6`) |
| #46 F1 The charges windows include day N | decided | The Product Owner confirmed in session (17 Dec 2026) that day N is included, as built; pinned by `test_patient_rules.py::test_charges_due` |
| #46 F6 A migrated patient with an empty required field cannot be edited until it is supplied | out of scope (Product Owner direction) | Carried to #51 |
| #52 item 1 (wrapped database error in the uvicorn log, N1 and N2), item 2 (name-and-date-of-birth race), item 3 (no two-connection race test, N4), item 4 (document window edges, N5), item 5 (data-dictionary wording, N3), item 6 (desktop browser-test lane seed) | out of scope (non-blocking) | Carried to #52 |

Not carried and not a gap: the first T1 finding F2 (the closing check) was fixed in T3 (`1d12853`,
migration `8e2d5c1f7a43`, test in `ddc6308`), and F3 (age on the branch's date) in T2 (`7f05a89`,
`test_the_age_is_counted_on_the_branch_local_date`).

## Tests run

Feature-close integration was required (High-Risk lane). Code at the verified head equals the repair
head `f8cb5af` (`dda527f` plus the canonical documents); later commits change only documents and the
ledger.

- Full backend suite at the Feature head before the repairs (`aa8ac4f`, after T4's integration; coordinator, run alone, 24.5 min): **985 passed**, pytest exit 0, on `renew_f06_test` (A6 decision 7812004795: once per feature).
- Full backend suite at the repaired head (`f8cb5af`, code identical at `b35ccf3`; 25.3 min): **996 passed**, pytest exit 0, on `renew_f06_test`.
- Repair agent: focused set **589 passed**; Vitest **239 passed**; lint, typecheck and build clean.
- Repair reviewer `f06-verify-rev-1` (read-only): GREEN at `dda527f`: `test_patients_register.py`, `test_patients_close.py`, `test_db_privacy.py`, `test_isolation_patients.py`, `test_data_dictionary.py` and `test_patients_edit.py` **139 passed**; `reception.test.tsx` **53 passed**; `tsc -b --noEmit` exit 0; ruff and mypy clean on the changed backend files. RED: the base code `5213f16` was extracted and each repair's tests overlaid; every new or changed test failed by assertion. The full suite, the browser tests and a live two-connection race were not run by the reviewer.
- Alembic: head `8e2d5c1f7a43`; `upgrade head`, `downgrade -1`, `upgrade head` and `alembic check` clean on `renew_f06_test` at T3's head (T1 and T2 at their heads); no migration after that.
- Task-level focused runs, cited as reused: T1 full suite 830 then 839 passed; T2 914 passed; T3 focused 264 and full 985 passed; T4 Vitest 235 then 237 passed. Each task's K2 review: #45 comments 7802568704 and 7803383866; #46 7805529430; #47 7810737117; #48 7812414900 and 7812577616.
- Desktop Playwright: `e2e/reception.spec.ts` **passed** (T4 at `239f7c2` on the lane `renew_f06_dev`, API 8033, Vite 5183; again at Verify, `f06-verify-e2e`). `activity.spec.ts` and `masters.spec.ts` fail on the lane for missing seed rows (a bell notification, a "Cheque (sample)" payment mode), unrelated to F-06; carried to #52 item 6. The T4 correction `c0992f2` changes no markup; the Verify run covers the repaired head.
- Screenshots (desktop): `C:/Users/syam.kumar/AppData/Local/Temp/claude/s/374706570372/scratchpad/f06-shots-verify/` (`desktop-reception-1` to `desktop-reception-10`: register, details and visits, new patient form, OP slip, possible duplicates, new visit dialog, patients list, edit dialog, close dialog, closed duplicates), beside the prototype's Register and Patients screens.
- Named risks behind added tests (High-Risk): a NUL or control character in search text (never logged, never echoed); a database error that quotes a value; two registrations with the same mobile; a visit landing on a patient being closed; a close with the kept patient at another branch, outside the user's view or already closed (no chains); another organisation's and another branch's ids on every route; an outside-location patient in search, duplicates and close; a repeated submission; a stale copy on edit, close and reopen.
- **Product Owner sign-off given:** the desktop screenshots beside the prototype were verified (comment 7828297979 on #44, 18 Dec 2026), and all 17 differences below were accepted (comment 7828379247 on #44). The differences, as declared by the T4 implementer (tech spec D1 to D9 and T4's own list, quoted in the T4 review evidence for #48):
  1. D1: the new-patient form has a visit section (doctor, department, visit type, charges due) and ends with "Save and open visit", not "Save and start assessment";
  2. D2: gender comes from the F-04 master, not F / M / Other;
  3. D3: no "Corporate scheme" or "Place" field; address, country, alternate phone, email, date of birth or age and comments are shown;
  4. D4: the New visit dialog has doctor, department, visit type and the charges due only (no treatment or payment mode, no bill);
  5. D5: search results show the last visit, not treatments; the row panel shows details and past visits;
  6. D6: the Patients list has no Place or Treatments column and no "In treatment" chip;
  7. D7: Close as duplicate is on the Patients list row and in the details panel, with Reopen added (the profile page is F-18);
  8. D8: the OP slip is a printable view, not a toast;
  9. D9: the search placeholder and fields are name, mobile or patient number only (no place);
  10. the new-patient form has age and date of birth as two fields, the enquiry source as a Select, and adds Address, Country, Referral agent, Alternate phone, Email and Comments;
  11. an empty search shows recently seen patients;
  12. a Details button and panel sit under the results;
  13. the New visit button reads "Open visit" and then shows the slip, which has Done and Print, no logo and no total (no money is summed on the client);
  14. the Patients chips show a count only on the active chip; row actions are Details and Reopen; closed rows read "kept as <number>";
  15. the edit dialog has no "Earlier changes" timeline (it points to Activity history);
  16. the close dialog finds the kept record by a search box starting with the mobile and a Select;
  17. a closed record whose kept patient is not shown to the user reads "Closed as a duplicate of a record you cannot open here" (R8).
  Already approved in the tech spec: no search or filters in the URL; no bill, payment or PDF slip (F-11); no upload of documents (F-17, F-18); no treatments (F-10). Tablet in one later pass; mobile web paused.
- Left to the exact-head CI: `CI` / `Backend` (including `alembic upgrade head` on an empty PostgreSQL 15) and `CI` / `Frontend`: pending, starts when the PR is marked ready.

## Frozen planning documents and later decisions

`Docs/features/44/PRD.md` and `tech-spec.md` stay at their approved revisions (planning decision
7801064293). The build departs from, or settles points the spec left silent, in these documented ways,
each recorded in the task review or the Verify triage (7828012088); none changes a PRD requirement:

- **Charges rule per doctor** and the empty or 0 rules (S1), the same-mobile check always on and the setting not read (S2): the Product Owner's answers in decision 7801064293; the tech spec's open decision 3 records them.
- **Charges windows include day N**, and a visit dated after today is ignored (#46 F1, in-session decision).
- **The charges rule was built in T2**, not T1 as the tech spec's test table said (T1 declared decision 1; reviewed in #45).
- **The visit series `visit`** (format `OP{number}`) is added to F-03's series catalogue; F-05 or F-22 sets the format and next number at cutover (tech spec, Confidence and unknowns).
- **Age to date of birth** uses the branch's time zone (`service.branch_today`), as the tech spec states (#45 F3, fixed in T2).
- **`ck_patient_closed_together`** requires all four close columns together, as the tech spec states (#45 F2, fixed in T3).
- **Reopen works with the close switch off**; only close is gated. A kept patient may be at another visible branch; an invisible or missing kept patient answers 409 `kept_patient_not_found` (#47, declared decisions).
- **Extra shared error key `details`** (see *Scope note*).
- **Decision 7744215012 on #11:** desktop-only browser tests (cited above).

## External obligations

| Id | Obligation | Owner | Required before | Evidence / status | Blocks |
|---|---|---|---|---|---|
| `EXT-44-1` | F-04 (#25) merged into `develop`, and `develop` merged into `feature/F-06-patient-registration`: F-06's migration revises F-04's last migration (`fd9f6ab5856b`), and T1 to T4 use F-04's `doctor`, `doctor_branch`, `gender`, `enquiry_source`, `referral_agent`, `country`, `document_type`, `appointment_type` and `masters/service.active_options` | Product Owner (merge), coordinator (branch update) | implementation | **met**: F-04 squash-merged into `develop` as `6036bd1` (PR #42, 2026-12-17); `develop` merged into the Feature branch as `7576655`; tech spec updated `e4a2aaa`; Alembic head on `develop` was F-04's `fd9f6ab5856b` | — (met) |

## Estimate against actual

From the ledger only (`Docs/features/44/ledger.md`). Agent compute is compared with agent compute;
elapsed with elapsed. The two are never compared with each other. Approved figures are those of the
tech spec's *Estimate*.

| Task | Agent compute: approved P50 / P90 | Agent compute: actual | Elapsed: approved P50 / P90 | Elapsed: lane start to integration |
|---|---|---|---|---|
| T1 #45 | 0.75 h / 1.5 h | about 70 min (implementation 45 min, one correction 25 min, review 1.1 min): within P90 | 1 h / 2 h | 86 min, including one API usage-limit stop (waiting): within P90 |
| T2 #46 | 0.9 h / 1.75 h | about 65 min (implementation about 60 min, review 3.4 min): within P90 | 1.25 h / 2.5 h | 84 min, including a session restart: within P90 |
| T3 #47 | 0.4 h / 0.75 h | about 52 min (implementation about 50 min, review 2.3 min): above P90 | 0.75 h / 1.25 h | 188 min, including an account switch and a usage-limit wait of about 105 min (waiting): above P90 |
| T4 #48 | 1 h / 1.75 h | about 38 min (integrate row; see the note below): below P50 | 1.25 h / 2.25 h | 54 min: below P50 |
| Verify (not estimated per task) | — | about 75 min of agents: repairs 50.5 min, repair review 13.1 min, documents 3.0 min, e2e and screenshots 4.5 min, verification draft 3.8 min (harness-reported); plus two full-suite runs of 24.5 and 25.3 min (machine time, not agent compute) | tech spec: Verify and Release add about 0.5 / 1 h elapsed | Verify ran 17 Dec 17:24 to 18 Dec 02:40 UTC, of which about 8 h was waiting for the Product Owner's overnight approval of the repair merge (waiting, not work) |
| **Feature** | **3 h / 5.75 h** | **3.75 h** (about 225 min, tasks only): above P50, below P90 | critical path **4.75 h / 9 h** | **6.9 h** summed lanes (412 min, tasks only), including about 2.1 h of usage-limit, session-restart and account-switch waits: above P50, below P90 |

- **Forecast stop.** At T3's integration (17 Dec 15:22 UTC) the Feature forecast was agent compute 4.15 h (3.15 h actual for T1 to T3, plus 1 h for T4's P50) against the approved 3 h P50 / 5.75 h P90, and elapsed 7.25 h (6.0 h actual plus 1.25 h) against 4.75 h P50 / 9 h P90: both at or above P50 x 1.25. The coordinator stopped and posted the stop report on #44 (ledger "forecast stop", comment 7810784573); T4 was not started. The elapsed figure includes about 2.1 h of usage-limit and account-switch waits.
- **Accepted forecasts.** The Product Owner accepted (comment 7811361335, 17 Dec 15:41 UTC): agent compute 4.15 h and elapsed 7.25 h; continue with T4, no re-plan. After T4 the Feature stood at agent compute about 3.75 h and elapsed about 6.9 h, inside both accepted forecasts and below both P90 values (5.75 h and 9 h).
- **Waiting is not compute.** T3's elapsed (188 min) includes about 105 min waiting for an account switch and a usage limit; its compute (about 52 min) is above the task's P90 (0.75 h = 45 min) by 7 min. T1's elapsed includes one usage-limit stop, and T2's a session restart.
- **Attempts.** T1 and T4 each used one production-correctness or security-privacy correction attempt (T1 `aef99a5`; T4 `c0992f2`), each reviewed PASS on its delta. T2 and T3 passed on the first review.
- **Ledger note on T4's compute.** The T4 implementation row's "about 75 min" was an entry error: the harness reports 30.2 min (1,814,926 ms) for the implementation agent, 3.1 min for its correction and 3.2 + 1.0 min for its two reviews, about 38 min in all, as the integrate row says. A ledger correction row records this.

## Verdict

**Ready for final acceptance.** The Product Owner signed off the desktop Reception screenshots (comment 7828297979) and accepted the prototype differences listed above (comment 7828379247). Every requirement 1 to 12 and every
"Must include" and "Must not change" item traces to implementation and passing tests; the
departures from and clarifications of the frozen tech spec are cited; no in-scope gap is open; the
items carried to #51 and #52 are out of scope and non-blocking; the tests above were run at the
repaired head. The exact-head CI runs on the ready PR at its final head.
