---
verifiedRevision: 2352d45a8890a183fcc4c697b9ec46d4da6120d3
---

# Verification — F-03 Settings registry, number series and print settings (#19)

*Traceability of the approved scope through to implementation and tests.
Regenerated from live state on each `Verify Feature #19` run.*

## Verified revision

The `verifiedRevision` front-matter line above is the Feature-branch head this report was
produced against (`feature/F-03-settings-registry`, `daf614c`). `release` refuses to merge if
anything other than this file changed since.

Approved scope: `Docs/features/19/PRD.md` (`9f9dfe0`) and `Docs/features/19/tech-spec.md`
(`e9390e5`, EXT-19-1 met), approved by the planning decision (comment 7759398003 on #19,
accepting planning review 7759273838).

Task integration heads: T1 #21 `c945327` · T2 #22 `b99016e` · T3 #23 `3ace85f` · T4 #24 `3a04493`.
Canonical documents and Master PRD 0.1.5: `6d0544d`. Verify repairs merged in `645f116` (repair
head `8335162`). `8335162..daf614c` changes documents and the ledger only (no code or test).

Product Owner decisions that changed or narrowed requirements (cited, not waivers):

- **Installation-only settings** (comment 7760574233 on #19): settings read without an
  organisation (`security.password_min_length`, `security.sign_in_attempts_per_minute`,
  `backup.keep_sets`) are shown read-only with "Set by the server installation" and refused on
  change with 409 `setting_installation_only`. Narrows req. 5 and 11 for these three keys.
- **A4 or A5 for every print** (comment 7761814044 on #19): every print of Master PRD §10.1 may be
  set to A4 or A5, default A4. PRD req. 10's wording "the pharmacy bill may be switched to A5" is
  superseded by this decision and by the Master PRD 0.1.5 §11 row (Organisation and print, paper
  size per print).
- **Desktop-only browser tests** (comment 7744215012 on #11, for F-02 and later screen features):
  Playwright and sign-off screenshots at desktop width; tablet in a later pass; mobile web paused.
  Narrows req. 11's "desktop, tablet and mobile widths" and T4 AC5. Screens stay responsive.

## Traceability matrix

| Requirement (PRD) | Tech-spec element | Task (#) | Commit(s) | Test(s) | Status |
|---|---|---|---|---|---|
| 1 One settings registry (key, area, label, help, scope, type, default, range or choices, permission, stage; most generous value for role scope) | Architecture req. 1; `registry.py`, `catalogue.py` | #21 | `62ed79f` | `test_settings.py::test_ac2_each_entry_is_fully_declared`, `test_role_combine_min_takes_the_lowest`; `test_settings_registry.py::test_entries_are_frozen`, `test_the_real_catalogue_is_consistent` | **satisfied** |
| 2 Every §11 setting registered with its §11 starting value, plus F-01/F-02 keys; Later stage shown but not changeable | req. 2; settings catalogue table | #21, #23 | `62ed79f`, `7fa7bd5` | `test_settings.py::test_ac2_every_section_11_row_is_mapped`, `test_ac2_every_section_11_setting_is_in_the_catalogue_with_its_starting_value`, `test_later_stage_entries_name_their_owning_feature`, `test_later_stage_and_secret_settings_answer_409`; `settings.test.tsx` ("marks a Later-stage row and disables its control") | **satisfied** |
| 3 One scope per setting; unset uses the default; branch → organisation → default; several roles take the most generous value | req. 3 | #21 | `62ed79f` | `test_settings.py::test_organisation_value_else_default_and_never_another_organisations`, `test_branch_value_else_organisation_value_else_default`, `test_several_roles_take_the_most_generous_discount_limit`, `test_user_value_else_default`, `test_a_deactivated_value_is_not_used`, `test_targets_must_match_the_scope`, `test_setting_value_target_must_match_the_scope` | **satisfied** |
| 4 `get_setting` replaces the stub with the same signature; a change applies from save and never rewrites records | req. 4 | #21 (correction F1) | `62ed79f`, `1751c25` | `test_settings.py::test_unknown_key_raises_and_no_organisation_reads_the_default`, `test_lowered_lockout_limit_is_enforced_at_the_next_sign_in`, `test_a_change_never_rewrites_what_was_stored_before`; `test_files.py::test_viewing_copy_size_follows_the_organisation_setting`; `test_settings_registry.py::test_the_stub_is_gone` | **satisfied** |
| 5 Changing a setting: permission per setting (Manager may get Billing and Reports); type, range, choice, Later-stage and stale-copy refusals; audited old/new; secrets never in clear | req. 5; permission catalogue | #21, #24 (decision 7760574233), Verify R1 | `62ed79f`, `a5d8970`, `90d87f7` | `test_settings.py::test_values_of_the_wrong_type_outside_the_range_or_not_a_choice_answer_422`, `test_valid_values_of_each_type_are_stored`, `test_billing_only_user_cannot_change_a_security_setting`, `test_reports_only_user_changes_reports_settings_only`, `test_a_user_without_the_view_permission_cannot_change`, `test_an_outdated_version_answers_409`, `test_every_change_and_reset_is_audited_with_old_and_new_values`, `test_listing_masks_secret_values_and_needs_the_view_permission`, `test_decision_b_put_and_reset_on_installation_settings_answer_409_and_store_nothing`; `test_settings_registry.py::test_a_decimal_setting_accepts_a_json_number_without_binary_error` (R1) | **satisfied** — three installation-only keys are read-only by PO decision 7760574233 |
| 6 Registry check fails on an undeclared key and an inconsistent entry | req. 6 (Master PRD F-03-T02, carried by T1) | #21, #24 | `62ed79f`, `a5d8970` | `test_settings_registry.py::test_every_key_the_code_reads_is_in_the_registry`, `test_scan_fails_on_a_key_not_in_the_registry`, `test_check_fails_on_a_broken_entry`, `test_check_fails_when_the_dict_key_and_the_entry_key_differ`, `test_check_fails_when_a_setting_read_without_an_organisation_is_changeable` | **satisfied** |
| 7 Security defaults per §11 (8 chars letters and numbers; 5 attempts / 15 min; 30 min idle); existing passwords unaffected | req. 7 | #21 | `62ed79f` | `test_settings.py::test_security_defaults_follow_section_11`, `test_me_reports_the_idle_lock_from_the_registry`, `test_ac7_password_needs_a_letter_and_a_number`, `test_ac7_user_create_reset_and_change_refuse_letters_with_symbols`, `test_ac7_bootstrap_asks_again_for_a_password_without_a_number`; `test_auth.py::test_lockout_after_set_attempts_then_correct_password_refused` | **satisfied** |
| 8 Number series engine: §11 series, prefix, FY prefix moving on 1 April, padding, reset rule; continues after migrated numbers; number taken in the record's save, no repeats, no gaps | req. 8; `numbering.py` | #22, Verify R2, R4, R5, O3 | `908ac39`, `2c44d12`, `64fdc85`, `070b2f3`, `44fbf38` | `test_number_series.py::test_ac1_catalogue_holds_the_section_11_series`, `test_ac1_numbers_follow_the_pattern_and_padding`, `test_ac1_financial_year_series_moves_and_restarts_on_1_april_in_the_branch_time_zone`, `test_ac1_the_branch_time_zone_decides_the_period`, `test_ac1_start_month_comes_from_the_setting`, `test_ac1_a_never_reset_series_continues_across_the_year`, `test_ac2_a_rolled_back_save_releases_its_number`, `test_ac2_two_connections_never_get_the_same_number`, `test_ac2_on_an_existing_counter_two_connections_never_get_the_same_number`, `test_ac2_a_number_waiting_on_a_reset_rule_change_uses_the_new_period`, `test_ac4_numbering_continues_after_a_loaded_last_number`, `test_ac4_organisation_wide_and_branch_series_are_kept_apart`, `test_ac4_ensure_series_creates_a_bill_series_once` | **satisfied** |
| 9 Series administration: change format, raise but never lower the next number; applies to later numbers; audited | req. 9 | #22, #24, Verify R2, R3, N1 | `908ac39`, `a5d8970`, `2c44d12`, `4bcb216`, `3a6becb` | `test_number_series.py::test_ac3_lowering_the_next_number_is_refused_and_changes_nothing`, `test_ac3_raising_the_next_number_is_accepted_and_audited`, `test_ac3_a_next_number_beyond_the_allowed_range_is_refused`, `test_ac3_a_format_change_applies_to_the_next_number_only`, `test_ac3_an_outdated_copy_is_refused`, `test_ac3_a_raise_waiting_on_a_reset_rule_change_is_refused_as_stale`, `test_ac3_simultaneous_opposite_reset_rule_switches_both_finish`, `test_ac3_changing_the_reset_rule_never_repeats_a_number`; `settings.test.tsx` ("edits a series and shows the server refusal when the next number is lowered") | **satisfied** |
| 10 Print header from one source per field; paper size per print; declaration and terms text; nothing stored twice | req. 10; `printing.py` | #23 | `7fa7bd5` | `test_print_settings.py::test_header_takes_name_logo_and_header_lines_from_the_branch_when_set`, `test_header_falls_back_to_the_organisation_but_contact_fields_stay_the_branch`, `test_a_blank_branch_value_falls_back_to_the_organisation`, `test_every_print_of_section_10_1_has_a_paper_size_setting_defaulting_to_a4`, `test_a5_is_accepted_for_every_print`, `test_any_other_paper_size_is_refused`, `test_declaration_and_terms_are_organisation_text_settings`, `test_nothing_of_the_header_is_stored_twice` | **satisfied** — A4 or A5 for every print per PO decision 7761814044 (supersedes the PRD's pharmacy-bill-only wording; Master PRD 0.1.5 §11) |
| 11 Admin › Settings: prototype look, one tab per §11 area, value/default/last change, Later-stage badge, per-target values, Organisation and print (branding, licence, print), Numbering; permission-limited; loading/empty/error; keyboard; widths; screenshots | req. 11 | #24, Verify R6, R7, R8, D1, O1 | `a5d8970`, `e64879d`, `a7c3eeb`, `3858474`, `79a31ac`, `8335162` | `settings.test.tsx` (29 tests, among them: "shows the areas as tabs in the server order…", "shows value, default and last change on each row", "saves a number at once with the loaded version and shows the new last change", "a switch, a choice, a time, a text and a list each save at once", "shows the loading state, then an empty area", "shows an error state with a retry", "shows a setting set by the server installation read-only with the note", "shows no control on rows the user may not change", "sets a branch-scoped setting per branch", "saves the organisation branding and a branch branding", "saves the licence details", "shows the print header preview of a branch", "lists each series with its next number", R6/R7/D1 cases); `components.test.tsx` ("gallery: components added in F-03 › shows the setting rows, the switch and the tabs"); Playwright `e2e/settings.spec.ts` ("admin settings: tabs, rows, branding, licence, print header and number series", desktop) | **satisfied** at desktop; tablet and mobile per PO decision 7744215012 on #11. Desktop screenshots beside the prototype's Settings screen go to the Product Owner for sign-off (see *Tests run*) |
| 12 Isolation, audit and concurrency (`version`, idempotent creates) | req. 12 | #21–#24 | `62ed79f`, `908ac39`, `7fa7bd5` | `test_isolation_acc.py::test_every_admin_route_has_an_isolation_case`, `test_ac_acc_04_admin_route_keeps_to_the_organisation` (the 7 new F-03 routes); `test_settings.py::test_targets_of_another_organisation_answer_404`, `test_a_branch_the_user_cannot_see_answers_404`, `test_a_repeated_first_value_put_creates_one_row`; `test_number_series.py::test_ac5_another_organisations_series_answer_not_found`, `test_ac5_a_branch_the_user_cannot_see_answers_not_found`, `test_ac3_repeating_the_same_first_save_changes_nothing`, `test_ac3_a_simultaneous_identical_first_save_is_a_repeat`; `test_print_settings.py::test_another_organisations_branch_answers_404`, `test_an_invisible_branch_answers_404` | **satisfied** |
| Must include: tests for req. 1–12 (range refusal; branch → organisation → default; most generous role value; Later-stage refusal; concurrent numbers never shared; series never lowered; FY prefix on 1 April; registry check on an undeclared key; other organisations not found) | Testing T1–T4 | #21–#24 | as above | each named in rows 2, 3, 5, 6, 8, 9 and 12 | **satisfied** |
| Must include: schema through Alembic only | Contracts (migration) | #21 | `62ed79f` (`471d29e1a728`, revises `b3f1c2a9d0e4`) | `test_settings.py::test_migration_creates_the_f03_schema`, `test_f03_migration_round_trips`; `alembic upgrade/downgrade/upgrade` and `alembic check` clean at `73c65ea` | **satisfied** |
| Must include: new permission codes declared and synced; every route declares its rule | Permission catalogue | #21 | `62ed79f` | `test_permissions_declared.py::test_every_route_declares_exactly_one_access_rule`, `test_permission_codes_are_namespaced`; `test_settings.py::test_ac2_billing_and_reports_settings_carry_their_own_permission`, `test_manager_views_settings_but_may_change_none_by_default`; `test_number_series.py::test_ac5_routes_without_the_permission_answer_forbidden`; `test_print_settings.py::test_without_admin_settings_view_the_route_answers_403` | **satisfied** |
| Must include: `settings_stub` removed; callers read through the registry unchanged | Displaced owners | #21 | `62ed79f` | `test_settings_registry.py::test_the_stub_is_gone`, `test_every_key_the_code_reads_is_in_the_registry`; F-01/F-02 tests green (full suite) | **satisfied** |
| Must include: canonical documents (Settings in *Data and integrations*, *Runtime owners*) and a Master PRD version marking F-03 statuses and the §11 security defaults | Verify | Verify | `6d0544d` | — (documents) | **satisfied** — Master PRD 0.1.5 |
| Must not change: `get_setting` signature and caller behaviour (except req. 7) | req. 4 | #21 | `62ed79f` | `test_settings.py::test_unknown_key_raises_and_no_organisation_reads_the_default`; full backend suite | **satisfied** |
| Must not change: F-01 sign-in, lock-out, tokens, sessions and F-02 administration (limits now from the registry) | — | all | — | `test_auth.py`, `test_admin_*.py`, `test_roles_matrix.py` green in the full suite | **satisfied** |
| Must not change: F-01 and F-02 tests stay green | — | all | — | full backend 364 passed; Vitest 113 passed (F-01 and F-02 included) | **satisfied** |
| Must not change: ports 8030 and 5180; earlier app untouched; develop/main untouched; no real data, production or DNS | — | all | — | servers on 8030/5180 only; invented data only; no push to `develop` or `main` | **satisfied** |

## Gaps

In-scope gaps found at Verify (findings triage, comment 7764891121 on #19), each repaired with a
failing test first and reviewed by fresh-context reviewers (`f03-verify-rev-1` CHANGES_REQUIRED,
`-rev-2` and `-rev-3` PASS); merged in `645f116`.

| Gap | Classification | Action taken / required |
|---|---|---|
| R1 A decimal setting refused a JSON number (#21 F3) | in-scope | Repaired: `90d87f7` (test `fab2e0a`) |
| R2 Two simultaneous first saves of a series answered 500 (#22 F2) | in-scope | Repaired: `2c44d12` (test `182cea0`) |
| R3 Next number had no upper bound (overflow, 500) (#22 F3) | in-scope | Repaired: `4bcb216` (test `d100d06`) |
| R4 Opposite reset-rule switches could deadlock (#22 F4) | in-scope | Repaired: `64fdc85` (test `b83b8a1` reproduced `DeadlockDetected`), formatting `73c65ea` |
| R5 No race test on an existing counter row (#22 F1) | in-scope | Repaired: test `070b2f3` |
| R6 After a refused save the same value could not be retried (#24 F1) | in-scope | Repaired: `e64879d` (test `859d468`) |
| R7 Reset label wrong for the whole-organisation target (#24 F2) | in-scope | Repaired: `a7c3eeb` (test `cc53bc4`) |
| R8 Unused `useSettings` export (#24 F3) | in-scope | Repaired: `3858474` (lint and type checks) |
| D1 Conflict notice lost on reload; did not name the saved and the refused value | in-scope (found in the repair review) | Repaired: `79a31ac` (test `390728f`) |
| N1 A raise waiting on a reset-rule change landed on the old counter | in-scope (found in the repair review) | Repaired: `3a6becb` (test `6457056`) |
| O1 A conflict over the same value said "not saved" | in-scope (found in the repair review) | Repaired: `8335162` (test `8979bed`) |
| O3 A number taken while a reset-rule change committed could be issued twice | in-scope (found in the repair review) | Repaired: `44fbf38` (test `2c72d23` reproduced the duplicate); invariant 17 |
| #21 F2 Settings read without an organisation shown as changeable | in-scope, decided by the Product Owner | Built in T4 `a5d8970` per decision 7760574233 |
| #21 F4 `procedures.discount_limit_percent` duplicates `Role.discount_limit_percent`; §11 "Manager 100%" not represented | out of scope (Later-stage setting read by nothing) | Carried to #37, to be decided in F-12 |

The #21 F1 trigger finding (`files.preview_max_px` read without an organisation) was corrected
inside T1 (`1751c25`, test `a952a2e`, delta review 7760311022). Non-trigger findings noted
without change (#22 F5, #23 F1, #23 F3, #24 F4) are listed with their reasons in the triage
comment.

## Tests run

Feature-close integration was required (High-Risk lane). Code at `daf614c` equals the repair head
`8335162`; later commits change only documents and the ledger.

- At `8335162`: `cd backend && ruff check . && ruff format --check . && mypy app && python -m pytest`: all clean; **364 passed**.
- At `8335162`: `npm --prefix frontend run lint && run typecheck && test`: oxlint and `tsc -b` clean; **Vitest 113 passed**.
- At `73c65ea` (before D1, N1, O1, O3): `alembic upgrade head`, `downgrade -1`, `upgrade head` and `alembic check` clean; frontend build OK; Playwright desktop **4 passed** (`settings.spec.ts` and the earlier specs).
- At `daf614c` (repairs merged): `alembic upgrade head`, `downgrade -1`, `upgrade head` and `alembic check` on renew_test clean (471d29e1a728 ↔ b3f1c2a9d0e4); `npm run build` OK; Playwright desktop **4 passed** (`admin.spec`, `settings.spec`, two `shell.spec` tests) on the lane database renew_f03_dev with `E2E_SCREENSHOTS`: 25 screenshots, the 15 Settings tabs (`desktop-settings-01-organisation` to `desktop-settings-15-migration`) for the Product Owner's sign-off beside the prototype's Settings screen. Later commits change only documents and the ledger.
- CI at `c5f41a2`: `Backend` **failed** one test, `test_settings.py::test_ac2_every_section_11_row_is_mapped`, because the Verify edit of the Master PRD had renamed the §11 paper-size row the test reads. The row name was restored (the A4/A5 wording kept in its value cell); `test_settings.py` 52 passed and the **full backend suite 364 passed** on that tree; `Frontend` passed.
- Cited as reused: each task's focused tests and its K2 review (#21 7760242915 and 7760311022, #22 7760819535, #23 7761452025, #24 7762665002 and 7762712751).
- Named risks behind added tests (High-Risk): parallel `next_number` on two real connections (new and existing counter rows); parallel first saves of a series; opposite reset-rule switches (deadlock); a raise and a number waiting on a reset-rule change; cross-organisation and invisible-branch access on every F-03 route (`test_isolation_acc.py`); a billing-only user changing a Security key.
- Left to the exact-head CI: `CI` / `Backend` (including `alembic upgrade head` on an empty PostgreSQL 15) and `CI` / `Frontend` — pending at PR readiness.

## Frozen planning documents and later decisions

`Docs/features/19/PRD.md` and `tech-spec.md` stay at their approved revisions (planning decision 7759398003). Two later Product Owner decisions supersede parts of them:
- **7760574233** (installation-only settings): `security.password_min_length`, `security.sign_in_attempts_per_minute` and `backup.keep_sets` are shown read-only and refused with 409 `setting_installation_only`. Recorded in the Architecture summary, the codebase state, invariant 16 and the Master PRD 0.1.5 §11 note.
- **7761814044** (A4 or A5 for every print, default A4): supersedes PRD req. 10's "pharmacy bill A4 or A5" wording. Recorded in the Master PRD 0.1.5 §11 row and REQ-PRT-003 (`3d3c6ed`).

## External obligations

| Id | Obligation | Owner | Required before | Evidence / status | Blocks |
|---|---|---|---|---|---|
| `EXT-19-1` | F-02 (#11) merged into `develop`, and `develop` merged into `feature/F-03-settings-registry` | Product Owner (merge), coordinator (branch update) | implementation | **met**: F-02 squash-merged as `db51217` (PR #18, 2026-12-16); `develop` merged into the Feature branch as `336f684`; tech spec updated `e9390e5` | — (met) |

## Estimate against actual

From the ledger only. Agent compute is compared with agent compute; elapsed with elapsed.

| Task | Agent compute: approved P50 / P90 | Agent compute: actual | Elapsed: approved P50 / P90 | Elapsed: lane start to integration |
|---|---|---|---|---|
| T1 #21 | 2.5 h / 4.5 h | 36.2 min (one correction) | 3 h / 5.5 h | 40 min |
| T2 #22 | 1.5 h / 3 h | 22.0 min | 2 h / 3.5 h | 26 min |
| T3 #23 | 1 h / 2 h | 18.1 min, plus a first agent stopped by an API rate limit (not timed) | 1.5 h / 2.5 h | 31 min |
| T4 #24 | 3 h / 5 h | 41.7 min (one re-anchor review) | 3.5 h / 6 h | 59 min |
| Verify (not estimated per task) | — | repair agent 68.5 min; review agents 18.2 min (three rounds); documents agent 3.9 min | — | — |
| **Feature** | **8 h / 14.5 h** | **2.0 h** (118.0 min, tasks only) | critical path **10 h / 17.5 h** | **2.6 h** summed lanes |

From the first lane start (16 Dec 04:46 UTC) to the last verify push (09:01 UTC) is about 4.3 h; the
difference from the summed lanes is coordination and Verify. Every task stayed below its forecast
threshold.

## Verdict

**Ready for final acceptance**, with the Product Owner's sign-off of the desktop Settings screenshots still to come. Every requirement and "Must include" item traces to
implementation and passing tests; the decisions that narrowed requirements are cited; no in-scope
gap is open; #37 is out of scope. The exact-head CI starts when the PR is marked ready.
