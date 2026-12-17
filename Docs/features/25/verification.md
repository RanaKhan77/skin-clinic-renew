---
verifiedRevision: 6f219dc60d0fec8ddb6a1f3dfbf8fa1c7a81854b
---

# Verification — F-04 Master data (#25)

*Traceability of the approved scope through to implementation and tests.
Regenerated from live state on each `Verify Feature #25` run.*

## Verified revision

The `verifiedRevision` front-matter line above is the Feature-branch head this report was
produced against (`feature/F-04-master-data`, `6f219dc`). `release` refuses to merge if anything
other than this file changed since.

Approved scope: `Docs/features/25/PRD.md` and `Docs/features/25/tech-spec.md` (EXT-25-1 met),
approved by the planning decisions 7765994005 (second planning review 7765500382: S1 rejected,
open architecture decisions 1 to 5 accepted as recommended) and 7768103681 (third review
7768008564: only change, EXT-25-1 met).

Task integration heads: T1 #30 `9b67ce3` · T2 #31 `1af1ab3` · T3 #32 `f67bbec` · T4 #33
`c27024c` · T5 #34 `228dbd3`. Canonical documents and Master PRD 0.1.6: `bf5de8a`. Verify repairs
R1 to R9 merged in `0a257ac` (repair head `5e90454`). `5e90454..6f219dc` changes the ledger only
(`6f219dc` and `c97c53a` are ledger commits; no code or test).

Migrations (revising F-21's `c7e5a1f0b921`): `a4c7e2f91b35` (masters core) → `750b07c3d450`
(clinical and pharmacy) → `fd9f6ab5856b` (doctors and treatments). Head: `fd9f6ab5856b`.

Product Owner decisions that changed or narrowed requirements (cited, not waivers):

- **Desktop-only browser tests** (comment 7744215012 on #11, folded into PRD req. 10): Playwright
  and sign-off screenshots at desktop width; tablet in a later pass; mobile web paused. Screens
  stay responsive.
- **Definition decisions of 15 Dec 2026** (PRD "Product decisions"): Excel import for every master
  behind `masters.excel_import`; doctor master and weekly timings here, slots, holidays, leave and
  booking in F-08; no deletion of master values; appointment types, genders and purchase types
  here, the other masters to F-07, F-11 and F-24.
- **Forecast accept** (comment 7793096249): see *Estimate against actual*.

## Traceability matrix

Test names are given as `file::test` (backend) or by test title (Vitest). "T1" to "T5" are the
tasks #30 to #34. Commits give the failing-test commit first, then the implementation.

| Requirement (PRD) | Tech-spec element | Task (#) | Commit(s) | Test(s) | Status |
|---|---|---|---|---|---|
| 1 Shared master rules: add, edit, deactivate; never deleted; deactivated value stays on records and is not offered for new ones; locked values; "Used in"; audited; stale copy refused; repeated create makes one record; unique codes and names | Architecture (`MasterDef`, framework, locked values, "Used in"); open decisions 1, 3; Testing T1 | #30 (T1), R1 | `732c5f4`, `1c56bef`; R1 `fec5ef8`, `076d5c3` | `test_masters_framework.py::test_catalogue_check_passes_on_the_real_catalogue`, `test_catalogue_check_fails_on_a_broken_entry`, `test_create_edit_deactivate_reactivate`, `test_outdated_version_answers_409`, `test_repeated_create_with_the_same_key_makes_one_row`, `test_names_and_codes_are_unique_case_insensitively`, `test_no_route_under_admin_masters_deletes`, `test_delete_request_is_refused_and_the_row_stays`, `test_locked_values_exist_and_cannot_be_deactivated_or_renamed`, `test_ensure_system_values_twice_changes_nothing`, `test_ensure_system_values_adopts_a_value_typed_by_hand`, `test_deactivated_value_stays_on_its_record_and_is_refused_for_a_new_one`, `test_every_write_is_audited_with_before_and_after`, `test_flush_maps_check_violation_to_422_invalid_value`, `test_flush_still_maps_unique_violation_to_409_duplicate_value`; `test_masters_clinical_pharmacy.py::test_used_in_counts_the_medicines_of_a_category`, `test_inactive_state_stays_on_its_branch_and_is_refused_for_another`; `test_masters_doctors_treatments.py::test_a_deactivated_department_stays_on_its_doctor_and_is_refused_for_a_new_one` | **satisfied** |
| 2 Doctors and weekly timings: every §9.13.5 field, photo and signature as private files, branches, optional user link; timings per branch (day, start, end, slot, break, valid from/to) | Architecture (doctor); Contracts (migration 3); Testing T3 | #32 (T3), R4 | `f05b275`, `18d5ff8`, `d55bc80`, `5a55bb6`, `b90aa27`; R4 `7686187`, `3770f8c` | `test_masters_doctors_treatments.py::test_a_doctor_is_saved_with_every_field_photo_and_signature`, `test_the_two_doctor_file_categories_are_private_images`, `test_doctor_files_must_be_of_their_own_category`, `test_doctor_values_are_checked`, `test_the_user_link_is_kept_on_the_user_and_is_unique`, `test_another_organisations_user_cannot_be_linked`, `test_the_database_refuses_two_users_on_one_doctor`, `test_doctor_branches_are_replaced`, `test_branch_limited_admin_sets_branches_only_within_their_own`, `test_weekly_timings_are_replaced_per_branch`, `test_overlapping_timings_and_a_break_outside_are_refused`, `test_timings_need_a_branch_the_doctor_works_at`, `test_removing_a_branch_deactivates_the_doctors_timings_there` (R4), `test_branch_limited_admin_cannot_read_or_write_another_branchs_timings`, `test_a_link_held_by_a_user_the_actor_cannot_see_is_not_changed`, `test_doctor_writes_are_audited` | **satisfied** |
| 3 Treatments and rates: categories; every §9.13.6 field; rate with an effective date applies to new bills only, earlier rate kept for earlier dates (inv#10) | Architecture (treatment); Contracts (migration 3); open decision 4; Testing T3 | #32 (T3) | `f05b275`, `18d5ff8`, `5a55bb6`, `b90aa27` | `test_masters_doctors_treatments.py::test_a_treatment_takes_its_categorys_defaults`, `test_a_treatment_is_saved_with_every_field`, `test_rate_on_gives_the_rate_in_force_on_each_date`, `test_adding_a_later_rate_changes_no_saved_value`, `test_rate_rules`, `test_a_rate_not_yet_in_force_may_be_withdrawn_but_one_in_force_may_not`, `test_a_rate_dated_today_is_in_force_and_cannot_be_withdrawn`, `test_required_details_are_replaced_as_a_set_with_version`, `test_required_details_are_checked` | **satisfied** — consent form picker is reserved (`consent_form_id`, `STUB(F-13)`) by accepted open decision 4 |
| 4 Tax rates (CGST, SGST, IGST, cess flag, validity; cess type kept for old bills, not offered for new); GST rate list; payment modes; bill categories creating their number series through F-03's engine | Architecture; Contracts (migration 1); open decision 5; Testing T1 | #30 (T1) | `732c5f4`, `1c56bef`, `b3d077f`, `1e9f78d` | `test_masters_billing.py::test_new_bill_category_creates_its_series_on_every_active_branch`, `test_a_branch_created_later_gets_every_active_categorys_series`, `test_reactivated_category_gets_series_on_branches_added_meanwhile`, `test_reactivated_branch_gets_the_series_of_categories_added_while_it_was_inactive`, `test_bill_category_code_is_required_valid_and_cannot_change`, `test_tax_rate_validity_dates_are_checked`, `test_tax_rates_offered_for_new_records_follow_validity_and_the_cess_setting`, `test_gst_rate_percent_is_unique`; `test_masters_framework.py::test_money_and_rates_are_exact`, `test_locked_values_exist_and_cannot_be_deactivated_or_renamed` (`cash`); `test_masters_import.py::test_ac2_bill_category_import_creates_its_series` | **satisfied** |
| 5 Referral agents (type, contact, commission percent or fixed amount); corporate discount schemes (percentage); enquiry sources | Contracts (migration 1); Testing T1 | #30 (T1) | `732c5f4`, `1c56bef` | `test_masters_billing.py::test_referral_commission_is_a_percent_or_an_amount`, `test_corporate_discount_percent_is_between_0_and_100`; `test_masters_framework.py::test_create_edit_deactivate_reactivate` (parametrised over the T1 masters, enquiry sources included) | **satisfied** |
| 6 Clinical masters: clinical fields, diagnosis keywords, document types, investigation categories and investigations | Contracts (migration 2); Testing T2 | #31 (T2) | `cd9f99b`, `e6ac764` | `test_masters_clinical_pharmacy.py::test_each_t2_master_is_created_with_every_field_and_read_back_exactly`, `test_catalogue_declares_every_t2_master_soundly`, `test_clinical_field_type_accepts_only_number_or_text`, `test_migration_creates_the_t2_master_tables`, `test_t2_migration_round_trips` | **satisfied** |
| 7 Pharmacy masters: medicines and items, categories, brands, units, shelves, generic names; suppliers; places, states (GST state code) and countries | Contracts (migration 2); Testing T2 | #31 (T2), R3 | `cd9f99b`, `e6ac764`; R3 `9a726da`, `61489e1`, `566c479` | `test_masters_clinical_pharmacy.py::test_money_margin_and_gst_are_exact_decimals`, `test_blank_item_code_takes_the_next_item_code_number`, `test_the_series_skips_a_number_already_typed_by_hand`, `test_item_and_supplier_codes_are_unique_per_organisation`, `test_schedule_and_kind_accept_only_their_choices`, `test_a_state_carries_its_gst_state_code`, `test_branch_state_must_be_a_state_of_the_organisation`, `test_pharmacist_maintains_pharmacy_masters_and_only_reads_geography`, `test_a_series_item_code_longer_than_the_field_answers_item_code_too_long` (R3) | **satisfied** |
| 8 Simple lists without another home: appointment types, genders, purchase types, with the payment-mode screen; notification templates, checklists, concerns and expense heads left to F-24, F-07 and F-11 | Contracts (migration 1); open decision 2; Master PRD 0.1.6 | #30 (T1), Verify | `732c5f4`, `1c56bef`; `bf5de8a` | `test_masters_framework.py::test_catalogue_route_lists_the_t1_masters_with_fields_and_counts`, `test_create_edit_deactivate_reactivate`, `test_pharmacist_cannot_write_a_tax_rate_and_keeps_to_pharmacy_masters` (purchase types); `masters.test.tsx` "shows a loading state, then the master list with counts, the picker and the chosen list"; Master PRD 0.1.6 records the moves (documents) | **satisfied** |
| 9 Excel import: template, preview with every row's errors, save the valid rows together; matched by code or name so a repeat updates; same rules as the screen; audited; behind `masters.excel_import` (default on) | Reuse (openpyxl with defusedxml); Security implications; Testing T4 | #33 (T4), R5, R6 | `466e302`, `a0ee4b5`, `247f1e3`, `27f404d`, `2a379cb`, `e03d956`; R5 `61e3702`, `caba9c8`, `67d6846`, `ae5ba80`; R6 `786c3b1` | `test_masters_import.py::test_setting_masters_excel_import_is_in_the_registry_default_on`, `test_ac1_template_headers_equal_the_importable_fields`, `test_ac1_template_lists_allowed_values_and_escapes_formula_text`, `test_ac2_preview_reports_a_bad_gst_rate_and_saves_nothing`, `test_ac2_save_stores_the_valid_rows_and_a_repeat_adds_nothing`, `test_ac2_a_repeated_save_with_the_same_request_id_saves_once`, `test_ac2_every_rule_of_the_screen_applies`, `test_ac2_medicine_without_an_item_code_takes_the_next_number_and_a_repeat_adds_nothing`, `test_ac2_a_blank_item_code_matching_several_medicines_is_ambiguous`, `test_ac3_matching_by_code_then_by_name`, `test_ac3_matching_by_name_where_the_master_has_no_code`, `test_ac3_a_locked_value_cannot_be_renamed_by_import`, `test_ac3_an_inactive_reference_is_refused_for_a_new_row_and_kept_on_an_old_one`, `test_ac4_a_formula_cell_is_refused_as_a_row_error`, `test_ac4_a_macro_workbook_is_refused`, `test_ac4_a_file_over_the_upload_limit_is_refused`, `test_ac4_a_file_that_is_not_a_workbook_is_refused`, `test_ac4_a_zip_bomb_is_refused`, `test_ac4_an_entity_expansion_workbook_is_refused`, `test_ac5_the_setting_off_answers_409`, `test_ac5_a_user_without_the_masters_manage_permission_is_refused`, `test_ac5_the_import_is_audited`, `test_treatment_rate_columns_add_a_dated_rate`, `test_doctor_timings_import`, `test_o1_api_create_refuses_every_bad_number_or_id`, `test_o1_import_refuses_every_bad_number_or_id_and_keeps_the_valid_row`, `test_o2_any_exception_on_a_row_is_that_rows_error` (R6: re-enables `app.masters.import`, asserts no cell content is logged), `test_o3_a_non_unique_key_matching_several_records_is_ambiguous`; `test_huge_ids.py::test_a_huge_id_never_answers_a_server_error`, `test_a_huge_id_in_a_body_never_answers_a_server_error` (R5); `masters.test.tsx` "previews the file with every row error, then saves the valid rows and reports the counts", "is hidden when the setting masters.excel_import is off" | **satisfied** — AC-MST-01 proven by `test_ac2_preview_reports_a_bad_gst_rate_and_saves_nothing`; upload size is checked after the body is received (carried to #43 item 1, app-wide, as in F-01) |
| 10 Admin › Masters per the prototype's "Masters & pricing": one entry per master, search and status filters, inline add for simple lists, edit form for rich masters, deactivate and reactivate, "Used in", locked values marked, Import; menu entry by permission; server checks every action; loading, empty and error states; keyboard; widths; desktop browser tests and screenshots | Architecture (screens); Testing T5; design preflight | #34 (T5), R7, R8 | `66ae31b`, `eec6801`, `5c9e9c7`; R7 `0968b98`, `c4c5be2`; R8 `9a3f5aa`, `5841e9f` | `masters.test.tsx`: "is shown for masters.view or masters.pharmacy.manage and hidden without both", "a Pharmacist holding only masters.pharmacy.manage sees it and the pharmacy masters", "a user without either permission gets neither the entry nor the screen", "marks the locked value without actions and shows \"Used in\"", "searches and filters by status on the server, with the counts on the chips", "adds a value inline with a request id", "renames a value with the version it loaded", "deactivates and reactivates a value", "shows an empty state, and \"Nothing matches\" after a search", "shows an error state with a retry when the list fails, and when the catalogue fails", "hides every change action from a user who may only view", "the picker and the master list are keyboard reachable links and a labelled select", "renders every field type from metadata and creates a record with typed values", "checks the required fields before sending and shows a server error on its field", "saves branches, weekly timings and the linked user with the moving version", "shows the rate history, adds a dated rate, withdraws a planned one and saves required details", "says truthfully when the changes were saved but the deactivation failed, and keeps the form in step" (R7); `components.test.tsx` "gallery: components added in F-04 › shows the side list with groups, counts and the current entry", "gallery: SubText narrow variant (F-04)"; Playwright `e2e/masters.spec.ts` "masters and pricing: simple list, procedures, doctors, corporate discounts, import" (desktop; R8 adds the no-sideways-scroll check on the weekly timings table); server checks by `test_masters_framework.py::test_manager_reads_but_cannot_write`, `test_user_without_a_masters_permission_is_refused` | **satisfied** at desktop; tablet and mobile per decision 7744215012. The Product Owner's sign-off of the desktop screenshots beside the prototype is still to come (see *Tests run*) |
| 11 Isolation: masters belong to the organisation; doctor branches and timings follow the user's branches (inv#2); another organisation's masters answer not found | Security implications; Testing (adversarial) | #30 to #33, R5 | `1c56bef`, `e6ac764`, `18d5ff8`, `a0ee4b5`, `caba9c8` | `test_isolation_acc.py::test_every_admin_route_has_an_isolation_case`, `test_ac_acc_04_admin_route_keeps_to_the_organisation` (the new masters routes, run for a simple list, a rich master and the doctor and treatment child routes); `test_masters_clinical_pharmacy.py::test_another_organisations_rows_answer_not_found`, `test_branch_state_must_be_a_state_of_the_organisation`; `test_masters_doctors_treatments.py::test_another_organisations_doctor_and_treatment_answer_not_found`, `test_references_to_another_organisation_are_refused`, `test_branch_limited_admin_cannot_read_or_write_another_branchs_timings`, `test_a_department_of_another_branch_is_refused_for_a_branch_limited_admin`; `test_masters_import.py::test_ac3_references_by_name_or_code`, `test_doctor_timings_at_another_organisations_branch_are_unknown`; `test_masters_billing.py::test_active_options_keep_to_the_organisation` | **satisfied** |
| Must include: tests for req. 1 to 11, including a deactivated value still shown on its record and not offered for a new one; a locked value cannot be deactivated; no master row can be deleted by any route; a rate change leaves the earlier rate for earlier dates; an import previews errors and saves nothing invalid; another organisation's masters answer not found | Testing T1 to T5 | #30 to #34 | as above | each named in rows 1, 3, 9 and 11: `test_deactivated_value_stays_on_its_record_and_is_refused_for_a_new_one`, `test_locked_values_exist_and_cannot_be_deactivated_or_renamed`, `test_no_route_under_admin_masters_deletes`, `test_rate_on_gives_the_rate_in_force_on_each_date`, `test_ac2_preview_reports_a_bad_gst_rate_and_saves_nothing`, `test_another_organisations_doctor_and_treatment_answer_not_found` | **satisfied** |
| Must include: schema through Alembic migrations only (inv#4, inv#14); every master table with the shared columns and legacy trace and every field of its source | Contracts (migrations 1 to 3) | #30, #31, #32 | `1c56bef`, `7814b33`, `e6ac764`, `18d5ff8` | `test_masters_framework.py::test_migration_creates_the_t1_master_tables`, `test_t1_migration_round_trips`; `test_masters_clinical_pharmacy.py::test_migration_creates_the_t2_master_tables`, `test_t2_migration_round_trips`; `test_masters_doctors_treatments.py::test_migration_creates_the_t3_tables_and_the_user_link_key`, `test_t3_migration_round_trips`; `test_model_rules.py` (F-04 source assertions per master table); `alembic upgrade/downgrade/upgrade` and `alembic check` clean at Feature close; `gen_data_dictionary --check` clean | **satisfied** |
| Must include: money and rates as exact decimals (inv#10) | Contracts | #30, #31, #32 | `1c56bef`, `e6ac764`, `18d5ff8` | `test_masters_framework.py::test_money_and_rates_are_exact`; `test_masters_clinical_pharmacy.py::test_money_margin_and_gst_are_exact_decimals`; `test_masters_doctors_treatments.py::test_adding_a_later_rate_changes_no_saved_value` | **satisfied** |
| Must include: new permission codes declared and synced; every new route declares its access rule (inv#3) | Permission catalogue | #30 | `1c56bef` | `test_permissions_declared.py::test_every_route_declares_exactly_one_access_rule`, `test_permission_codes_are_namespaced`; `test_roles_matrix.py` (`masters.view`, `masters.manage`, `masters.pharmacy.manage` default roles), `test_grant_changes_are_audited_with_before_and_after`; `test_masters_framework.py::test_manager_reads_but_cannot_write`, `test_pharmacist_cannot_write_a_tax_rate_and_keeps_to_pharmacy_masters` | **satisfied** |
| Must include: the `masters.excel_import` setting in F-03's registry | Reuse; Contracts | #33 | `a0ee4b5` | `test_masters_import.py::test_setting_masters_excel_import_is_in_the_registry_default_on`, `test_catalogue_tells_the_screen_whether_import_is_on`, `test_ac5_the_setting_off_answers_409` | **satisfied** — permission `admin.settings.reports` (see *Frozen planning documents and later decisions*) |
| Must include: at Verify, canonical documents updated and a Master PRD version marking the F-04 task statuses and the masters moved to F-07, F-08, F-11 and F-24 | Verify | Verify | `bf5de8a` | — (documents) | **satisfied** — Master PRD 0.1.6, codebase state, Architecture summary, glossary, invariants 19 and 20 |
| Must not change: F-01, F-02 and F-03 behaviour and tests | — | all | — | full backend 729 passed and Vitest 167 passed include F-01 to F-03 tests; R9 (`5e90454`) only orders the audit rows in F-02's `test_roles_matrix.py::test_grant_changes_are_audited_with_before_and_after` (a flaky test, not a behaviour change) | **satisfied** |
| Must not change: ports 8030 and 5180, the earlier app and its servers | — | all | — | no port or server configuration in the diff against `origin/develop`; Playwright ran on the lane database `renew_f04_dev` | **satisfied** |
| Must not change: `develop` and `main` untouched; no real data, production, DNS | — | all | — | work on `feature/F-04-master-data` only; masters in tests and seeds are invented (`test_synthetic.py::test_the_synthetic_world_gets_invented_masters`); no migration of real data | **satisfied** |

## Gaps

In-scope gaps found at Verify (findings triage, comment 7797682027 on #25), each repaired with a
failing test first and reviewed by the fresh-context reviewer `f04-verify-rev-1` (verdict PASS,
four non-blocking defects, noted below); merged in `0a257ac`.

| Gap | Classification | Action taken / required |
|---|---|---|
| R1 CHECK violations at flush answered 409 `duplicate_value` (#30 F3) | in-scope | Repaired: `076d5c3` (test `fec5ef8`): only unique violations map to 409; CHECK and other integrity errors answer 422 `invalid_value` |
| R2 No invented masters in the synthetic data (#31 F1) | in-scope | Repaired: `caeac58` (test `2246033`) |
| R3 An over-long series item code (#31 F3) | in-scope | Repaired: `61489e1` (test `9a726da`), type error `566c479` |
| R4 Removing a doctor's branch left its timings active (#32 F4) | in-scope | Repaired: `3770f8c` (test `7686187`) |
| R5 Huge path and body ids answered 500 app-wide (#33 final review F1) | in-scope | Repaired: `caba9c8` and `ae5ba80` (tests `61e3702`, `67d6846`; sweep of all integer-id routes) |
| R6 The import log test could never fail (#33 final review F2) | in-scope | Repaired: `786c3b1` (test only; a logged cell makes it fail) |
| R7 A half-failed save showed a misleading error (#34 F2) | in-scope | Repaired: `c4c5be2` (test `0968b98`) |
| R8 The doctor form's weekly timings table was cut off at desktop width (#34 F5) | in-scope | Repaired: `5841e9f` (failing browser check `9a3f5aa`, 509 px over): new shared Dialog size shown in the UI gallery, and Break and Valid from/to paired in one column each |
| R9 F-02's audit test was flaky (unordered rows), found at Verify | in-scope | Repaired: `5e90454` |
| #43 item 1: upload size checked after the body is received (#33 F5) | out of scope (app-wide, as in F-01) | Carried to #43 |
| #43 item 2: pickers capped at 200 values (#34 F1) | out of scope | Carried to #43 |
| #43 item 3: one extra request per list row (#34 F3) | out of scope | Carried to #43 |
| #43 item 4: defaults hard-coded in the screens (#34 F4) | out of scope | Carried to #43 |
| #43 from the repair review (comment 7797676682): the doctor form's version after a partial save; the huge-id check runs before sign-in; out-of-range errors are not logged | out of scope (non-blocking) | Carried to #43 |

Noted, very low: typing during the reload after a partial save is replaced by the server's values.
T4's review comment 7775777809 was discarded as malformed (finding ids N1 to N3) and holds no
recorded findings.

## Tests run

Feature-close integration was required (High-Risk lane). Code at `6f219dc` equals the repair head
`5e90454`; later commits change only documents and the ledger.

- At `5e90454` (coordinator, run alone): backend full suite **729 passed**.
- At `5841e9f` and `5e90454`: `ruff check`, `ruff format --check`, `mypy app scripts` and `gen_data_dictionary --check` clean.
- Alembic: head `fd9f6ab5856b`; `upgrade head`, `downgrade -1`, `upgrade head` and `alembic check` clean on `renew_test`.
- Frontend: lint and typecheck clean; **Vitest 167 passed**; `npm run build` OK.
- Playwright desktop: **6 passed** (activity, admin, masters, settings, shell x2) on the lane database `renew_f04_dev` with `E2E_SCREENSHOTS`: 39 screenshots in `C:/Users/syam.kumar/AppData/Local/Temp/claude/s/374706570372/scratchpad/f04-verify-shots/`, for the Product Owner's sign-off beside the prototype's "Masters & pricing" screens (simple list, procedures and pricing, doctor, corporate discount).
- Cited as reused: each task's focused tests and its K2 review (#30 comments 7769635675 and 7771102774; #31 7772023191; #32 7773653560 and 7774280406; #33 f04-T4-rev-2 7780164054, rev-3 7780934360 and rev-4 7781996489; #34 7793857347) and the Verify repair review `f04-verify-rev-1`.
- Named risks behind added tests (High-Risk): a crafted workbook (formula, macro part, oversized, zip bomb, entity expansion, over-wide sheet); huge ids in path and body; a rate already in force; a locked value deactivated by API and by import; another organisation's ids and references on every new route; a branch-limited administrator on another branch's timings.
- **Product Owner sign-off still to come:** the desktop screenshots of the Masters screens beside the prototype. The differences awaiting approval, as declared by T5 (decision 10, reviewed in #34 comment 7793857347) and R8:
  1. the side list is grouped by catalogue group and lists 29 masters (the prototype has a flat list of 21);
  2. the procedures filter is All / Active / Inactive (PRD req. 10) instead of category chips;
  3. rates show paise (₹ 3,500.00);
  4. the tax column shows the tax-rate name ("GST 18%");
  5. the doctor list's "Consults at" shows branch codes without the timings line;
  6. the doctor and procedure forms add sections (branches, weekly timings, linked user; rate history, add a dated rate, withdraw a planned rate, required details), shown after a first "Save and continue";
  7. no Rate field on the procedure create form (the rate is added as a dated rate);
  8. headings "Add procedure", "Add doctor", "Add scheme", "Add entry";
  9. an Import button on rich masters too;
  10. the doctor form opens in a full-width dialog (a new shared Dialog size) with Break and Valid from/to paired in one column each (R8).
  Already approved in the tech spec: no Delete button; templates, concerns, follow-up intervals and expense heads not built here; departments stay on Branches & locations; room and machine are text fields. Tablet in one later pass; mobile web paused.
- Left to the exact-head CI: `CI` / `Backend` (including `alembic upgrade head` on an empty PostgreSQL 15) and `CI` / `Frontend`: pending at PR readiness.

## Frozen planning documents and later decisions

`Docs/features/25/PRD.md` and `tech-spec.md` stay at their approved revisions (planning decisions
7765994005 and 7768103681). The build departs from the tech spec in these documented ways, each
recorded in the task review or the Verify triage (7797682027) and in the codebase state; none
changes a PRD requirement:

- **404 instead of 422** for a foreign or missing reference: the task's AC6 requires 404 (#30 F2).
- **Doctor `name` column**, not `display_name` (`d55bc80`; #32 F3).
- **Extra routes** for the doctor's user, branches and requirements (#32 F3).
- **Rate-date index on active rows** only, and the error code `rate_in_past` (#32 F3).
- **`masters.excel_import` uses the permission `admin.settings.reports`**, as F-03's rule for the "Reports and data" area requires (#33 F6).
- **Stricter checks** than the spec: GSTIN and PAN formats and a 3650-day credit cap on suppliers (#31 F2). F-05 loads rule-breaking legacy values inactive and lists them (REQ-MD-003).
- **Declared decision 6 of T4 replaced by matching by name:** a medicine row with a blank item code matches an existing medicine by name (one match updates, none adds with the next series number, several answer `ambiguous_match`), so a repeat import adds nothing (#33 F3, correction `e03d956` and `27f404d`). The T4 rule is one matching rule for every key.
- **Decision 7744215012 on #11:** desktop-only browser tests (cited above).

## External obligations

| Id | Obligation | Owner | Required before | Evidence / status | Blocks |
|---|---|---|---|---|---|
| `EXT-25-1` | F-03 (#19) merged into `develop`, and `develop` merged into `feature/F-04-master-data` | Product Owner (merge), coordinator (branch update) | implementation | **met**: F-03 squash-merged as `b8086fd` (PR #27, 2026-12-16); `develop` merged into the Feature branch as `99771ef`; tech spec updated `ce328ce`; planning decision 7768103681 | — (met) |

## Estimate against actual

From the ledger only (`Docs/features/25/ledger.md`). Agent compute is compared with agent compute;
elapsed with elapsed. The two are never compared with each other.

| Task | Agent compute: approved P50 / P90 | Agent compute: actual | Elapsed: approved P50 / P90 | Elapsed: lane start to integration |
|---|---|---|---|---|
| T1 #30 | 0.9 h / 1.75 h | about 55 min (one correction, stopped twice by API usage limits) | 1.25 h / 2.25 h | 105 min |
| T2 #31 | 0.5 h / 1 h | 29.2 min | 0.75 h / 1.5 h | 30 min |
| T3 #32 | 0.75 h / 1.5 h | 71.7 min (one correction) | 1 h / 2 h | 75 min |
| T4 #33 | 0.6 h / 1.25 h | 113.7 min (two correction agents after a discarded review, see below): above P90 | 0.75 h / 1.5 h | 257 min, including API usage-limit waits: above P90 |
| T5 #34 | 1 h / 1.75 h | 35.8 min | 1.25 h / 2.25 h | 37 min |
| Verify (not estimated per task) | — | repair agent 49.0 min; review agent 5.8 min; documents agent 4.0 min (58.8 min in all, listed separately from the tasks) | — | — |
| **Feature** | **3.75 h / 7.25 h** | **5.1 h** (305.4 min, tasks only) | critical path **5.5 h / 10.5 h** | **8.4 h** summed lanes (504 min) |

- **Forecast stop.** At T4's integration (16 Dec 18:52 UTC) the Feature forecast was agent compute 5.5 h against 3.75 h P50 and elapsed 9.0 h against 5.5 h P50, both at or above P50 x 1.25. The coordinator stopped and posted the stop report on #25 (ledger "forecast stop", comment 7782025226); T5 was not started.
- **Accepted forecasts.** The Product Owner accepted (comment 7793096249, 17 Dec 02:43 UTC): agent compute 5.5 h and elapsed 9.0 h; continue with T5, no re-plan. After T5 the Feature stood at agent compute about 5.1 h and elapsed about 8.4 h, inside both accepted forecasts and below both P90 values (7.25 h and 10.5 h).
- **T4's elapsed** (257 min) includes waits for API usage limits (the ledger records one stop during the second review) and the interval between rounds; its compute (113.7 min) is the sum of the implementation agent (40.3 min), two correction agents (22.8 and 31.3 min), four review rounds and the technical lead's advice, and is above the task's P90 (1.25 h). The technical lead's advice (comment 7780976481, 1.0 min) before the third correction adopted "one bounded parse, a row backstop, one matching rule".
- **One correction attempt was consumed on a discarded malformed review:** T4's first review (comment 7775777809) used finding ids N1 to N3 instead of F<n> and was discarded; the coordinator had opened a correction before checking the outcome and returned the lane to active with no repair, so attempt 1 of production-correctness was consumed without a change. The two correction agents that followed ran as attempts 2 and 3 (ledger).
- T1's compute (about 55 min) and elapsed (105 min) include API usage-limit stops (two, in the correction) and a re-anchor of the lane onto the Feature head after `develop` gained F-21 (`835cca2`); T1's compute is within P90, its elapsed is below the P90 (2.25 h = 135 min).

## Verdict

**Ready for final acceptance**, with the Product Owner's sign-off of the desktop Masters screenshots
(and the prototype differences listed by T5 and R8) still to come. Every requirement 1 to 11 and
every "Must include" and "Must not change" item traces to implementation and passing tests; the
departures from the frozen tech spec are cited; no in-scope gap is open; the carried items in
#43 are out of scope and non-blocking. The exact-head CI starts when the PR is marked ready.
