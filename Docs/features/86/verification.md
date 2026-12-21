---
verifiedRevision: df9b8a2e1ce4909e1d090d22b2fc7c2ea6bab63b
---

# Verification — F-14 Pharmacy purchasing and stock (#86)

*Traceability of the approved scope through to implementation and tests.
Regenerated from live state on each `Verify Feature #86` run.*

## Verified revision

The `verifiedRevision` front-matter line above is the Feature-branch head this report was
produced against (`feature/F-14-pharmacy-stock`; the line holds a placeholder that the coordinator
replaces with the verified head). `release` refuses to merge if anything other than this file changed
since. The code and tests at the verified head equal the merged repair head `de65a30` (the merge of the
Verify repairs R0 to R5) plus the canonical documents merged at `631e20a` (Master PRD 0.1.13,
Architecture summary, glossary, codebase state, invariant inv#28 added): the commits after `631e20a`
(`bbca24e`, `df9b8a2`) change the ledger only.

Approved scope: `Docs/features/86/PRD.md` and `Docs/features/86/tech-spec.md`, approved by the planning
decision 7884091317 (planning re-review 7880137521, package `221f8cab…`), the define decisions in the PRD
decision log, and the decisions listed below.

Task integration heads: T1 #87 `a6b936b` (after correction) · T2 #88 `cf5253a` · T4 #90 `06c9a24` (after
correction and two re-anchors) · T3 #89 `3f6f066` (reviewed at its re-anchored head) · T5 #91 `afe4798`
(after correction) · T6 #92 `edb9a64`. T2 and T4 ran in two lanes in parallel (dia-concurrency 2, A8), T3
and T4 overlapped for a short stretch; T4 was held until T2 integrated and was re-anchored twice (`5782faa`,
`dd2f8e3`, both conflict-free and patch-identical, each delta reviewed PASS), and T3 was re-anchored once
before its review (`1a17800`). Verify: repairs R0 to R5 merged into the Feature branch at `de65a30`, each
reviewed PASS by a fresh reviewer (`f14-verify-rev-1` on R0 to R3, `f14-verify-rev-2` on R4 and R5); the
canonical documents merged at `631e20a`. The full backend suite ran once at `1b74289` (after R3, before R4
and R5; see Tests run). Later commits change the ledger only.

Migration: one, `332107916db9` (`f_14_pharmacy_stock`, created in T1; re-pointed in R1 (`650f75d`) to
revise F-09's `5b2e9c7d4a1f` after F-09 merged into `develop`, so the Alembic history has one head). It
creates eleven tables: `medicine_batch`, `stock_movement`, `stock_snapshot`, `stock_adjustment_reason`,
`stock_adjustment`, `supplier_invoice`, `supplier_invoice_line`, `purchase_return`, `supplier_payment`,
`supplier_payment_allocation` and `supplier_ledger`, with the shared columns, keys, indexes, checks
(including `quantity >= 0` on the batch), `ON DELETE RESTRICT` foreign keys and the legacy trace columns F-22
loads (§9.14.9 to 9.14.11). No data is written. No later task changed the schema.

Product Owner decisions that set or narrowed requirements (cited, not waivers):

- **Definition decisions** (PRD decision log, 20 Dec 2026): F-14 starts next beside F-09; stock per clinic
  branch; supplier payments and the supplier ledger recorded in F-14, with F-11's day close counting cash paid
  to suppliers from the same records; purchase returns in scope; opening stock left to F-22; consumables in
  the same stock, not for sale.
- **Tech spec decisions** (planning decision 7884091317, all as recommended): (1) a saved invoice is
  corrected by cancel with a reason and re-enter, never edited, and only while its stock is untouched and no
  payment or return applies; (2) five codes `pharmacy.view`, `pharmacy.purchases.manage`,
  `pharmacy.purchases.cancel`, `pharmacy.stock.adjust`, `pharmacy.suppliers.pay`, reception none by default;
  (3) adjustment reasons are a master with a direction, none seeded; (4) no draft purchases; (5) a daily
  snapshot at 00:30 of yesterday's closing stock, the reorder list at or below the level; (6) the `low_stock`
  notice raised by the snapshot job once per branch per day to the pharmacist role; (8) stock in the item's
  sale unit; (13) a State field on the branch form (F-02 cross-feature change); (14) number series for
  purchase returns and supplier payments (F-03 cross-feature change); the other decisions as recommended.
- **Planning review S1** (resolved in the planning decision): an invoice cancel is refused after any outward
  movement on any of its batches since its own purchase movement (`b5f22ba`; the A/B provenance case is
  tested in T2); dead stock counts outward movements only, so a new purchase does not reset the age
  (`fa05c08`).
- **Returned free units, 7892553583** (raised by the T3 review F1): each returned unit is valued at the
  line's cost divided by quantity plus free quantity, so a return never credits more than the line cost.
  Applied as Verify repair R2. It overtakes tech spec decision 11.
- **Returns valued to the paisa, 7900491676 then 7900908941** (the second supersedes the first): a purchase
  return is a debit note, not a patient bill, so it is valued exactly to the paisa (half to even) with no
  rupee rounding and no round-off line; a line's returns add up exactly to its cost (the last return takes the
  paisa remainder). `billing.rounding` stays for bills. Applied as Verify repair R4.
- **Directed path A6** (the full backend suite runs once per Feature, after the last integration, not per
  task).
- **Desktop-only browser tests** (comment 7744215012 on #11): Playwright and sign-off screenshots at
  desktop width; tablet in a later pass; mobile web paused.
- **Screenshot sign-off, comment 7899532379:** the desktop screenshots, the prototype differences P1 to P13
  and the eight found in T6 (status chips without counts; batches nested in the stock list with History and
  Adjust; the stock badges, Dead stock as its own tab and Near expiry as a per-batch mark; an Adjustments tab
  and a view-only expiry window; the invoice detail page, batch history dialog, per-supplier pages with
  "Apply to invoices" and "Cancel payment"; the entry card only with the purchases right, a Disc % column and
  a previous-purchase note; "Medicine master" and "+ Supplier invoice" buttons by right; the branch State
  field only with masters access) are approved.
- **Canonical documents** (commit `631e20a`): Master PRD 0.1.13 marks the F-14 task statuses and records the
  differences from the tech spec listed under Later decisions below.

## Traceability matrix

Test names are given as `file::test` (backend) or by test title (Vitest). "T1" to "T6" are the tasks #87 to
#92 (Master PRD F-14-T01 and the core of T04 in T1, T02 in T2, T03 in T3, T04 in T4, T05 in T5, T06 in T6; T07
is carried by each task's tests). Commits give the stub commit, then the failing-test commit (RED), then the
implementation; "R" rows are Verify repairs (failing-test commit, then fix); "C" is a review correction (RED,
then fix). The backend files are in `backend/tests/`: `test_pharmacy_rules.py` and `test_purchase_rules.py`
(no database, inv#9), `test_stock_core.py`, `test_purchases.py`, `test_purchase_returns.py`,
`test_supplier_payments.py`, `test_supplier_ledger.py`, `test_stock_adjustments.py`, `test_stock_expiry.py`,
`test_stock_snapshot.py`, `test_stock_reads.py`, `test_isolation_pharmacy.py`, with `test_synthetic.py`,
`test_settings.py`, `test_number_series.py`, `test_roles_matrix.py`, `test_masters_framework.py`,
`test_activity_history.py` and the support modules `pharmacy_support.py` and `supplier_support.py`. The
Vitest files are `frontend/src/features/pharmacy/purchases.test.tsx`, `stock.test.tsx` and
`suppliers.test.tsx`, `frontend/src/components/components.test.tsx` and `frontend/src/features/look.test.ts`;
the browser test is `frontend/e2e/pharmacy.spec.ts`. Tech-spec elements are the headings of its Architecture
section and its Contracts. The PRD has thirteen numbered requirements and two named acceptance criteria
(AC-PHA-02, AC-PHA-03); each is a row. Commits by task:

- T1 #87: schema `df80b98`, RED `d8bd704`, implementation `0f507dd`; correction C `42fb966` (RED), `054d0f5`
  (fix).
- T2 #88: stubs `d99d8b7`, RED `2eb3fcc`, implementation `49b3da4`.
- T4 #90: RED `83e0b3e`, implementation `bc2a50e`; correction C `89568c5` (RED), `1d0dda2` (fix).
- T3 #89: stubs `960783c`, `28ad622`, RED `528cde0`, implementation `a8516bb`.
- T5 #91: stub `53a1c14`, RED `aa63a18`, implementation `42953bd`, `610dbf6`; correction C `02237b6` (RED),
  `8290d80` (fix).
- T6 #92: stubs `c6e3297`, RED `f0965e8`, implementation `aa9cd4b`, browser test and layout `ce2e345`.
- Verify: R0 `b99b1a3`; R1 `650f75d`; R2 `688f73b` (RED), `5a8e122`; R3 `d790388` (RED), `1b74289`; R4
  `95cc15c` (RED), `266f29d`; R5 `de65a30`; documents `618f940`, `631e20a`.

| Requirement (PRD) | Tech-spec element | Task (#) | Commit(s) | Test(s) | Status |
|---|---|---|---|---|---|
| 1 Batches and stock per branch: stock per branch, item and batch; never below zero; every change a movement with who, when, quantity and source; a batch's quantity equals the sum of its movements; no transfers (REQ-PHA-008, VR-042) | `pharmacy/stock.py` (the one writer); Contracts (the migration); Locks | #87 (T1), #90 (T4) | `df80b98`, `d8bd704`, `0f507dd`; C `42fb966`, `054d0f5`; `83e0b3e`, `bc2a50e` | `test_stock_core.py::test_the_models_declare_the_eleven_tables_with_shared_columns_and_legacy_trace`, `test_the_migration_creates_the_tables_with_their_keys_checks_and_indexes`, `test_the_migration_round_trips`, `test_a_movement_moves_the_batch_and_records_who_when_and_the_quantity_after`, `test_a_removal_beyond_the_stock_on_hand_is_refused_and_changes_nothing`, `test_a_removal_to_exactly_zero_is_allowed`, `test_the_check_constraint_refuses_a_direct_negative_update`, `test_apply_movement_needs_the_batch_locked_in_the_transaction`, `test_the_quantity_equals_the_sum_of_its_movements_and_historical_rows_are_excluded`, `test_a_quantity_finer_than_the_quantity_scale_is_refused_and_changes_nothing` (C), `test_a_quantity_with_three_decimals_moves_and_keeps_the_sum_equal` (C), `test_two_simultaneous_removals_on_one_batch_give_one_success_and_one_stock_insufficient`, `test_find_or_create_batch_under_two_sessions_makes_one_batch`, `test_another_branchs_or_organisations_batch_answers_not_found`; `test_pharmacy_rules.py::test_quantity_from_sums_the_signed_movements`, `test_quantity_from_excludes_historical_movements`, `test_each_movement_kind_carries_its_sign_and_never_zero`; `test_stock_adjustments.py::test_the_batch_quantity_equals_the_sum_of_its_movements_after_adjustments`; review #87 comment 7889468755 (correction delta PASS) | **satisfied** — transfers between branches are out of scope; sale and sales return movements are written by F-15 through the same writer |
| 2 Supplier invoice entry: active supplier, invoice and delivery numbers and dates, lines with batch, expiry, quantity, free quantity, PTR, MRP, discount and GST from the item master, CGST and SGST inside the branch's state and IGST outside, totals to the rupee half to even, previous purchase shown, top-up or new batch, corrected only by cancel with a reason, same supplier invoice number not twice (REQ-PHA-007, VR-042, D-19) | Supplier invoices (`purchases.py`, `rules.line_amounts`, `rules.invoice_totals`); Routes; Open decisions 1, 4, 9, 10, 15, 16 | #88 (T2), #92 (T6), R3 | `d99d8b7`, `2eb3fcc`, `49b3da4`; `f0965e8`, `aa9cd4b`; R3 `d790388`, `1b74289` | `test_purchase_rules.py::test_paise_rounds_half_to_even`, `test_gst_mode_by_state`, `test_line_amounts_intra_split_in_halves`, `test_line_amounts_inter_is_igst_at_the_full_rate`, `test_line_discount_then_taxable_to_the_paisa_half_even`, `test_line_tax_each_part_to_the_paisa_half_even`, `test_round_total_to_the_rupee_half_even_both_ways`, `test_invoice_totals_sum_lines_and_round_off`, `test_invoice_totals_half_rounds_up_to_the_even_rupee`, `test_due_date_from_the_credit_period`; `test_purchases.py::test_gst_from_the_item_master_split_inside_the_state`, `test_gst_is_igst_from_another_state`, `test_missing_supplier_state_branch_state_or_gst_rate_refused`, `test_rounding_paise_and_rupee_half_even_with_round_off`, `test_an_unknown_rounding_rule_is_refused`, `test_preview_equals_save_and_saves_nothing`, `test_duplicate_supplier_invoice_number_refused_and_allowed_after_cancel`, `test_inactive_supplier_medicine_or_purchase_type_refused`, `test_expiry_passed_refused_and_expiry_today_allowed`, `test_values_out_of_range_refused_naming_the_field`, `test_writes_only_at_a_clinic_branch`, `test_entry_number_from_the_purchase_series`, `test_previous_purchase_of_an_item`, `test_same_item_number_and_expiry_tops_up_otherwise_a_new_batch`, `test_two_lines_of_one_batch_on_one_invoice`, `test_cancel_reverses_stock_and_ledger`, `test_cancel_stale_version_and_missing_reason`, `test_cancel_refused_with_a_payment_allocation`, `test_cancel_refused_with_a_return`, `test_cancel_refused_once_stock_went_out_even_with_enough_left`, `test_cancel_provenance_case`, `test_a_later_inward_movement_does_not_block_a_cancel`, `test_each_purchase_route_declares_its_rule_and_there_is_no_delete_or_edit`; Vitest (purchases) "shows the item's GST, the previous purchase of the item and the server's totals", "splits CGST and SGST when the server says the invoice is inside the state", "adds and removes lines, and keeps at least one", "saves with one request id, shows the entry number and refreshes the list", "asks for the missing fields before saving", "shows a refusal on its own field", "shows the duplicate invoice number on the number field", "names a branch without a state", "cancels with a reason, the version it saw and one request id", "says why a cancel is refused", "says not found for an invoice address that is not a number, instead of loading forever" (R3); `pharmacy.spec.ts` (enters invoices); review #88 comment 7890026701 (PASS) | **satisfied** — an invoice whose total is 0 posts no ledger entry; no state is refused 422 `branch_required` (spec said 409); both recorded in Master PRD 0.1.13 |
| 3 Expiry: an expired batch (before today on the branch clock) is marked, never sold or issued for sale with no override, stays visible on the expiry list until cleared by an adjustment or a return; near expiry within `pharmacy.expiry_alert_days`; the batch-selection helper offers non-expired batches earliest expiry first (BR-PHA-039, BR-PHA-040, BR-PHA-068, D-17) | `rules.is_expired`, `near_expiry`, `sale_order`; `stock.sellable_batches`; the expiry read | #87 (T1), #90 (T4), #91 (T5), #92 (T6) | `0f507dd`; `83e0b3e`, `bc2a50e`, C `89568c5`, `1d0dda2`; `42953bd`; `aa9cd4b` | `test_pharmacy_rules.py::test_a_batch_expiring_today_is_not_expired_and_one_that_expired_yesterday_is`, `test_near_expiry_boundaries`, `test_near_expiry_follows_the_alert_days_given`, `test_sale_order_is_earliest_expiry_first_then_the_oldest_batch`; `test_stock_core.py::test_a_sale_from_an_expired_batch_is_refused_with_no_override`, `test_a_sale_from_a_batch_expiring_today_is_allowed`, `test_sellable_batches_are_in_stock_not_expired_for_sale_earliest_expiry_first`; `test_stock_expiry.py::test_an_expired_batch_is_never_offered_and_the_rest_come_earliest_expiry_first`, `test_a_batch_expiring_today_is_still_offered_and_yesterday_is_not`, `test_near_expiry_follows_the_alert_window`, `test_an_expired_batch_is_not_near_expiry`, `test_the_alert_window_is_the_organisation_setting`, `test_an_expired_batch_stays_listed_until_an_adjustment_clears_it`, `test_an_expired_batch_accepts_a_purchase_return_movement` (C, closes review #90 F2); `test_stock_reads.py::test_the_expiry_list_shows_expired_and_near_expiry_batches_with_stock`, `test_the_expiry_window_defaults_to_the_setting`; Vitest (stock) "lists expired and near-expiry batches and changes the window for the view only", "lets an expired batch be cleared by an adjustment" | **satisfied** — F-15 calls the helper at dispensing |
| 4 Stock adjustment: right, reason from the master with a direction, optional note; a removal beyond on hand refused; audited and listed (REQ-PHA-008, BR-PHA-041) | `adjustments.py`; the reasons master; Routes | #87 (T1), #90 (T4), #92 (T6) | `0f507dd`; `83e0b3e`, `bc2a50e`, C `89568c5`, `1d0dda2`; `aa9cd4b` | `test_stock_adjustments.py::test_an_adjustment_out_lowers_the_batch_and_records_its_movement`, `test_an_adjustment_in_raises_the_batch`, `test_the_note_is_kept_and_is_optional`, `test_a_direction_the_reason_does_not_allow_is_refused`, `test_a_reason_for_both_directions_allows_each`, `test_an_inactive_reason_is_refused`, `test_another_organisations_reason_answers_not_found`, `test_a_removal_beyond_on_hand_is_refused_and_changes_nothing`, `test_the_whole_quantity_may_be_removed_but_not_one_more`, `test_a_stale_batch_version_answers_409_and_changes_nothing`, `test_a_quantity_that_is_not_a_positive_amount_is_refused`, `test_the_adjustment_is_audited_and_listed_as_stock_edited`, `test_the_history_lists_adjustments_of_the_branch_only`, `test_the_post_answers_quantities_as_decimal_strings_and_its_replay_and_the_get_agree` (C); `test_masters_framework.py` (the reasons master, added cases); `test_activity_history.py` (the activity label, added cases); Vitest (stock) "offers only the reasons that allow the direction, and sends the count the user saw", "asks for the quantity and the reason", "shows a removal larger than on hand on the quantity field", "tells the user when the count changed since they looked", "lists the adjustments with their reason, note and who made them" | **satisfied** — no reason is seeded (EXT-86-2) |
| 5 Purchase returns: a quantity of a batch back to its supplier with a reason; stock down, never below zero; the supplier ledger credited (debit note); never more than on hand (REQ-PHA-008) | `returns.py`, `rules.return_amounts`; Open decision 11 as changed by 7892553583 and 7900908941 | #89 (T3), #92 (T6), R2, R4 | `960783c`, `28ad622`, `528cde0`, `a8516bb`; `f0965e8`, `aa9cd4b`; R2 `688f73b`, `5a8e122`; R4 `95cc15c`, `266f29d` | `test_purchase_returns.py::test_a_return_lowers_the_batch_and_posts_a_credit`, `test_return_numbers_follow_the_series`, `test_more_than_the_line_is_refused`, `test_more_than_on_hand_is_refused_and_changes_nothing`, `test_the_credit_is_applied_up_to_the_outstanding_and_the_rest_is_on_account`, `test_value_from_the_net_rate_exact_to_the_paisa` (R4), `test_returned_free_units_are_valued_at_the_lines_average_cost` (R2), `test_a_line_with_no_free_quantity_is_valued_at_its_net_rate_as_before`, `test_partial_returns_of_a_line_never_credit_more_than_its_cost`, `test_a_no_free_line_returned_one_at_a_time_credits_its_exact_cost` (R4), `test_small_partial_returns_of_a_discounted_line_with_free_units_have_no_round_off` (R4), `test_a_fully_returned_invoice_rounded_up_is_settled_by_paying_its_round_off`, `test_a_fully_returned_invoice_rounded_down_is_paid_and_its_round_off_is_on_account`, `test_inter_state_return_uses_igst`, `test_a_cancelled_invoice_cannot_be_returned_and_a_returned_one_cannot_be_cancelled`, `test_stale_batch_version_and_bad_values_refused`, `test_two_simultaneous_returns_on_one_batch_keep_the_stock_non_negative`; `test_purchase_rules.py::test_return_amounts_from_the_net_rate_and_line_gst_intra_exact_to_the_paisa`, `test_return_amounts_inter_are_not_rounded_to_the_rupee`, `test_return_amounts_paise_half_even_and_unknown_mode`, `test_returned_free_units_are_valued_at_the_lines_average_cost` (R2), `test_a_line_with_no_free_quantity_is_valued_at_its_net_rate`, `test_the_last_return_of_a_no_free_line_is_exact_to_the_paisa`, `test_partial_returns_never_credit_more_than_the_line_the_last_takes_the_remainder`, `test_partial_returns_that_fall_short_are_made_up_by_the_last`, `test_a_return_is_capped_at_what_is_left_of_the_line`; Vitest (suppliers) "chooses an invoice line, shows what can be returned, and sends the batch count it saw", "shows a quantity above the line or the stock on its field", "opens with the line chosen from the invoice page"; `pharmacy.spec.ts` (returns to the supplier); reviews #89 comment 7892508535 (PASS), Verify reviews `f14-verify-rev-1` (R2) and `f14-verify-rev-2` (R4) PASS | **satisfied** — a full return can leave an invoice's own round-off outstanding (tested; #105 item 11) |
| 6 Supplier payments and ledger: date, mode from the payment mode master, reference, amount, applied to one or more invoices part or full, unapplied balance on account; ledger with invoices as debits, payments and returns as credits, running balance, due date from the credit period, outstanding per invoice (REQ-PHA-009) | `payments.py`, `ledger.py`, `rules.allocate_check`, `rules.outstanding`; Routes; Open decision 15 | #89 (T3), #92 (T6) | `960783c`, `528cde0`, `a8516bb`; `f0965e8`, `aa9cd4b` | `test_supplier_payments.py::test_a_payment_across_several_invoices_part_and_full_with_the_rest_on_account`, `test_payment_numbers_follow_the_series`, `test_unapplied_balance_is_allocated_later`, `test_later_allocation_with_a_stale_version_is_refused`, `test_over_allocation_is_refused_and_saves_nothing`, `test_another_suppliers_branchs_or_organisations_invoice_is_refused`, `test_a_cancelled_invoice_is_refused`, `test_payment_values_are_checked`, `test_an_inactive_supplier_can_still_be_paid`, `test_cancel_releases_the_allocations_and_reverses_the_ledger`, `test_cancel_twice_stale_or_allocate_after_cancel_is_refused`, `test_two_simultaneous_payments_cannot_over_allocate_one_invoice`; `test_supplier_ledger.py::test_running_balance_after_invoices_payments_returns_and_cancels`, `test_balance_with_credit_on_account_from_payments_and_returns`, `test_open_invoices_status_due_overdue_part_paid_oldest_first`, `test_date_filter_carries_the_opening_balance`, `test_pages_keep_the_running_balance`, `test_balances_count_only_the_users_branches`; `test_purchase_rules.py::test_outstanding_is_total_less_allocations_less_applied_returns`, `test_applied_credit_up_to_the_outstanding_rest_on_account`, `test_allocate_check_accepts_part_and_full_within_the_payment`, `test_allocate_check_refusals_name_the_allocation`, `test_invoice_status_on_read`; Vitest (suppliers) "shows the balance, the ledger with its running balance, open invoices, payments and returns", "settles the oldest invoices first, lets the user change the amounts, and sends them with one request id", "refuses an amount that is not a number, and allocations above the payment, before sending", "shows the server's refusal on the invoice it names", "applies what is on account to invoices, with the payment's version", "cancels a payment with a reason and its version"; `pharmacy.spec.ts` (pays two invoices, reads the ledger) | **satisfied** — F-11's day close counts cash paid from these records; a return's on-account credit cannot be allocated later (#105 item 4) |
| 7 Consumables: items flagged not for sale are purchased and stocked like medicines with batches and expiry, used up through an adjustment, never offered by the sale helper | `stock.apply_movement` (kind `sale`); `sellable_batches`; Open decision on the item flag | #87 (T1), #88 (T2), #90 (T4) | `0f507dd`; `49b3da4`; `bc2a50e` | `test_stock_core.py::test_a_sale_of_a_consumable_is_refused_with_no_override`; `test_purchases.py::test_consumables_are_purchased_like_medicines`; `test_stock_expiry.py::test_a_consumable_is_never_offered`, `test_a_sale_of_a_consumable_is_refused`; `test_stock_adjustments.py::test_a_consumable_is_used_up_through_an_adjustment`; Vitest (stock) "shows each item with its available quantity, reorder level and status, and its batches" (Not for sale badge) | **satisfied** — F-13 takes consumables used in procedures out of stock later |
| 8 Daily snapshot, reorder and dead stock: a scheduled command records a snapshot per branch, item and batch once a day and is safe to run twice; reorder list at or below the level (items without a level counted, not listed); dead-stock list by `pharmacy.dead_stock_days`, outward movements only (REQ-PHA-008, BR-PHA-042) | `snapshot.py` and the `stock-snapshot` command; `reads.py`; `deploy/cron/renew-stock-snapshot`; README steps; Open decisions 5, 6, 12 | #91 (T5), #92 (T6) | `53a1c14`, `aa63a18`, `42953bd`, `610dbf6`; C `02237b6`, `8290d80`; `aa9cd4b` | `test_stock_snapshot.py::test_one_row_per_batch_with_stock_for_yesterday_on_the_branch_clock`, `test_a_second_run_gives_the_same_rows`, `test_a_late_run_catches_up_every_missed_day_from_the_movements`, `test_the_catch_up_goes_back_at_most_31_days`, `test_a_given_date_records_that_day_only_and_twice_changes_nothing`, `test_a_dry_run_counts_and_stores_nothing`, `test_one_organisation_failing_leaves_the_others_recorded`, `test_the_job_acts_as_the_system_in_the_audit`, `test_a_run_while_another_holds_the_lock_reports_in_progress_and_changes_nothing`, `test_two_runs_in_parallel_one_works_and_the_other_reports_in_progress`, `test_low_stock_is_raised_once_to_the_pharmacists_for_items_newly_at_or_below`, `test_an_emptied_branch_is_not_notified_again_for_items_already_low` (C), `test_the_command_prints_counts_and_exits_0`, `test_the_cron_sample_names_the_command_in_both_variants`, `test_the_readme_gives_the_windows_task_and_the_ubuntu_cron_steps`, `test_at_or_below_counts_the_level_itself_and_skips_items_without_one`; `test_stock_reads.py::test_the_reorder_list_is_at_or_below_the_level_and_counts_items_without_one`, `test_dead_stock_counts_only_outward_movements`, `test_dead_stock_follows_the_setting`; Vitest (stock) "lists the items to reorder and how many have no level", "lists dead stock with its value" | **satisfied** — the real cron and Windows task are EXT-86-5 and EXT-86-6 (see Tests run, Not run) |
| 9 Patient-wise medicine history needs sales (REQ-PHA-005): F-14 builds no patient view; recorded as delivered by F-15 | Out of scope (PRD) | — | — | Nothing is built; the requirement is recorded in Master PRD 0.1.13 and the PRD as delivered by F-15 | **satisfied** — as scoped, no work in F-14; completes in F-15 |
| 10 Settings: `pharmacy.expiry_alert_days` and `pharmacy.dead_stock_days` built and read only through `get_setting`; no new switch (inv#16) | Settings; Reuse | #87 (T1), #90 (T4), #91 (T5) | `d8bd704`, `0f507dd`; `bc2a50e`; `42953bd` | `test_settings.py` (the two settings leave the Later-stage list and keep default 90, deliberate change), `test_settings_registry.py` unchanged and re-run after the merge; `test_stock_expiry.py::test_the_alert_window_is_the_organisation_setting`; `test_stock_reads.py::test_the_expiry_window_defaults_to_the_setting`, `test_dead_stock_follows_the_setting` | **satisfied** — no Settings switch added (the current application has a pharmacy) |
| 11 Permissions and isolation: five codes with role defaults; every route one rule; every query scoped to the organisation and the user's branches; another organisation's or branch's record answers not found (Master PRD §3; inv#2, inv#3) | Permissions; Routes; Security implications | #87 (T1), #88 (T2), #89 (T3), #90 (T4), #91 (T5) | `d8bd704`, `0f507dd`; `2eb3fcc`; `528cde0`; `83e0b3e`; `aa63a18` | `test_stock_core.py::test_the_five_pharmacy_codes_are_declared_with_their_defaults_and_module_title`, `test_every_pharmacy_route_uses_a_pharmacy_code_and_none_deletes`, `test_another_branchs_or_organisations_batch_answers_not_found`; `test_purchases.py::test_each_purchase_route_declares_its_rule_and_there_is_no_delete_or_edit`, `test_permissions_on_the_purchase_routes`, `test_another_branch_or_organisation_answers_not_found`; `test_purchase_returns.py::test_permissions_and_list`, `test_another_branch_or_organisation_answers_not_found`; `test_supplier_payments.py::test_permissions_and_list`, `test_another_branch_or_organisation_answers_not_found`; `test_supplier_ledger.py::test_permissions_on_the_supplier_reads`; `test_stock_adjustments.py::test_the_pharmacist_may_adjust_and_the_front_desk_and_manager_may_not`, `test_the_manager_may_view_the_history_but_not_adjust`, `test_another_organisations_batch_answers_not_found`, `test_a_batch_of_another_branch_answers_not_found`, `test_there_is_no_delete_or_edit_route`; `test_isolation_pharmacy.py::test_the_route_table_is_covered_by_the_cases_of_this_file`, `test_another_organisation_cannot_reach_this_organisations_records`, `test_a_user_of_one_branch_cannot_reach_another_branchs_records`; `test_roles_matrix.py` (SPEC_DEFAULTS for the five codes, deliberate change); `test_permissions_declared.py`; Vitest (purchases) "hides the entry form without the purchases right", "hides the cancel and return buttons without their rights, and for a cancelled invoice"; (stock) "does not offer Adjust without the adjust right"; (suppliers) "hides the payment, return, allocate and cancel actions without their rights"; (components) "the menu has a Pharmacy group with Purchases, Stock and Suppliers for pharmacy.view" | **satisfied** — reception holds no pharmacy code by default; a front-desk user who works the pharmacy is also given the Pharmacist role (decision 2) |
| 12 Audit, idempotency and concurrency: invoices, returns, adjustments and payments audited; one `Idempotency-Key` makes one record; two simultaneous movements on one batch never take it below zero; a stale `version` answers 409 (inv#6, inv#11, inv#21) | Writes and locks; Audit and privacy | #87 (T1), #88 (T2), #89 (T3), #90 (T4), #91 (T5) | `0f507dd`, C `054d0f5`; `49b3da4`; `a8516bb`; `bc2a50e`, C `1d0dda2`; `42953bd` | `test_stock_core.py::test_two_simultaneous_removals_on_one_batch_give_one_success_and_one_stock_insufficient`, `test_find_or_create_batch_under_two_sessions_makes_one_batch`; `test_purchases.py::test_one_idempotency_key_makes_one_invoice`, `test_cancel_stale_version_and_missing_reason`; `test_purchase_returns.py::test_one_idempotency_key_makes_one_return`, `test_two_simultaneous_returns_on_one_batch_keep_the_stock_non_negative`, `test_stale_batch_version_and_bad_values_refused`; `test_supplier_payments.py::test_one_idempotency_key_makes_one_payment_and_one_cancel`, `test_two_simultaneous_payments_cannot_over_allocate_one_invoice`, `test_later_allocation_with_a_stale_version_is_refused`; `test_stock_adjustments.py::test_one_idempotency_key_makes_one_adjustment`, `test_a_missing_idempotency_key_is_refused`, `test_a_stale_batch_version_answers_409_and_changes_nothing`, `test_the_adjustment_is_audited_and_listed_as_stock_edited`; `test_stock_snapshot.py::test_the_job_acts_as_the_system_in_the_audit`; `test_activity_history.py` (activity labels, added cases); Vitest (purchases) "saves with one request id, shows the entry number and refreshes the list"; (suppliers) "settles the oldest invoices first, lets the user change the amounts, and sends them with one request id" | **satisfied** — a rare deadlock when two invoices create the same new batches in the opposite order is carried to #105 item 3 (not a stock error: one transaction fails whole) |
| 13 Screens follow the prototype: Pharmacy › Purchases (list, entry with the previous-purchase panel), Stock (by item and batch, expiry, reorder, dead stock, adjustments), Suppliers (ledger, payments, returns); the branch State field; loading, empty and error states; labelled, keyboard-accessible controls; prototype differences approved (UI standard) | Screens; Reuse; Differences from the prototype P1 to P13 | #92 (T6), R3, R5 | `c6e3297`, `f0965e8`, `aa9cd4b`, `ce2e345`; R3 `d790388`, `1b74289`; R5 `de65a30` | Vitest (purchases) "lists the invoices with their amount, outstanding, due date and status", "asks the server for one status, one supplier or a search text", "shows loading, empty and error states", "shows the lines, the totals, the returns and the payments applied", "shows a loading and an error state, and not found for an unknown invoice"; (stock) "asks the server for a kind, a search text and nothing when empty", "shows loading, empty and error states", "shows the batch history: its movements", "moves between the tabs by their addresses", "shows empty and error states on a list tab"; (suppliers) "shows each supplier with its credit period, balance, overdue amount and credit on account", "shows loading, empty and error states", "shows an error when the ledger cannot be loaded, and not found for an unknown supplier"; (components) "MoneyText, TotalsPanel and LineGrid" (and the gallery entries), the Pharmacy menu group; `look.test.ts`; `pharmacy.spec.ts` "pharmacy: enter invoices, see the stock, adjust a batch, return to the supplier, pay two invoices, read the ledger" and "the branch form has a State field that decides the GST split" (2/2 at desktop width); screenshots in `D:/clinic/skin_clinic/F-14-signoff-screenshots` signed off in comment 7899532379; review #92 comment 7899172686 (PASS) | **satisfied** — P1 to P13 and the eight T6 differences approved by the PO (comment 7899532379); tablet paused (decision on #11) |
| AC-PHA-02 An expired batch is never sold or issued for sale | `stock.apply_movement` (refuses kind `sale`); `stock.sellable_batches`; D-17, no override | #87 (T1), #90 (T4) | `d8bd704`, `0f507dd`; `83e0b3e`, `bc2a50e` | `test_stock_core.py::test_a_sale_from_an_expired_batch_is_refused_with_no_override`, `test_a_sale_from_a_batch_expiring_today_is_allowed`, `test_sellable_batches_are_in_stock_not_expired_for_sale_earliest_expiry_first`; `test_stock_expiry.py::test_an_expired_batch_is_never_offered_and_the_rest_come_earliest_expiry_first`, `test_a_sale_from_an_expired_batch_is_refused_with_no_override`; `test_pharmacy_rules.py::test_a_batch_expiring_today_is_not_expired_and_one_that_expired_yesterday_is` | **satisfied** — the sale caller is F-15; the rule is enforced in the one stock writer, so it holds for every later caller |
| AC-PHA-03 A supplier invoice raises the batch by quantity plus free quantity | `purchases.py` through `apply_movement` | #88 (T2) | `2eb3fcc`, `49b3da4` | `test_purchases.py::test_invoice_raises_a_new_batch_by_quantity_plus_free`, `test_same_item_number_and_expiry_tops_up_otherwise_a_new_batch`, `test_two_lines_of_one_batch_on_one_invoice`; `test_stock_core.py::test_the_quantity_equals_the_sum_of_its_movements_and_historical_rows_are_excluded` | **satisfied** |

## Frozen planning documents and later decisions / departures

`Docs/features/86/PRD.md` and `tech-spec.md` stay as approved. What changed after approval, or where the
spec was silent (all recorded in Master PRD 0.1.13, commit `618f940`, and in `Docs/codebase-state.md`):

- **Returns at average cost to the paisa (R2, R4):** the spec's decision 11 (quantity times the line's net
  rate, total to the rupee) is overtaken by Product Owner decisions 7892553583 (average cost) and 7900908941
  (to the paisa, no round-off; supersedes 7900491676). `rules.return_amounts` and `returns.py` changed with
  their own failing tests first (`688f73b`, `95cc15c`).
- **Branch required answers 422, not 409 (T2):** a write with no active clinic branch answers 422
  `branch_required`, the shared `active_clinic_branch` convention across features; the spec's table said 409
  (review #88 F1, triage 7905236201 "noted").
- **`stock_snapshot` has a `version` column (T1):** `test_model_rules` requires the shared columns on every
  business table; the spec said none (review #87 F2, noted).
- **Return and payment numbers unique per organisation (T1):** the unique key is per organisation while the
  series is per branch; a series pattern without `{branch}` could collide, carried to #105 item 1 (review #87
  F3).
- **Split schema files (T2, T4):** request and answer models live in separate schema files, for example
  `adjustment_schemas.py`, beside `routes/schemas.py` (reviews #88 F3, #90 F3, noted and carried to #105 item
  5).
- **Invoice reads built in T5, not T2:** the invoice list and detail reads were scheduled with the stock reads
  (review #88 F3).
- **An invoice total of 0 posts no ledger entry (T2):** the ledger carries no zero entry and the invoice has
  no due amount (review #88 F3, noted).
- **An invoice's own round-off can stay outstanding after a full return (R4):** with returns exact to the
  paisa, a fully returned invoice that was rounded up keeps its round-off outstanding, settled by paying it,
  and one rounded down leaves it on account; the balance is right, tested
  (`test_a_fully_returned_invoice_rounded_up_is_settled_by_paying_its_round_off`,
  `test_a_fully_returned_invoice_rounded_down_is_paid_and_its_round_off_is_on_account`); carried to #105 item
  11 (Verify review R4 N2).
- **R0 and R1 (Verify):** `develop` gained F-09 after the Feature branched; `b99b1a3` merged it in and
  `650f75d` re-pointed the migration `332107916db9` to follow F-09's `5b2e9c7d4a1f`, so there is one Alembic
  head.
- **R3 (Verify):** an invoice address that is not a number showed a loading state forever; it now shows not
  found (`d790388` RED, `1b74289`; review #92 F1).
- **R5 (Verify):** the pharmacy screen tests wait for a list's choices before choosing, so they no longer
  fail under load (`de65a30`).
- **Invariant inv#28** is added to `Docs/invariants.md` at Verify (stock changes only through
  `apply_movement`; the supplier ledger only through `ledger.post`; canonical documents `631e20a`).
- **Deliberate changes to existing tests** (the ones the tech spec lists): `test_settings.py` (the two
  settings leave the Later-stage list), `test_number_series.py` (the two new series), `test_roles_matrix.py`
  (the five codes), `test_masters_framework.py` (the reasons master), `test_activity_history.py` (the
  activity labels) and `test_synthetic.py` (the pharmacy data); each is additions or the listed edit only.
- **Cross-feature changes, approved in the tech spec:** the State field on the branch form (F-02, decision
  13; T6) and the two number series (F-03, decision 14; T1).
- **Prototype differences** P1 to P13 and the eight T6 additions: approved by the PO, comment 7899532379.

## Gaps

None open in scope. Items carried forward (the non-trigger review findings and the Verify review notes left
open by choice) are in follow-up issue #105: per-organisation unique numbers from per-branch series
(item 1), lock tracking after a rolled-back savepoint (2), the rare deadlock on two invoices creating the same
new batches (3), a return's on-account credit that cannot be allocated later (4), private helper imports, the
test scene and the schema file layout (5), a tautological version assertion (6), `--date` for a recent day
moving the catch-up start (7), a low-stock notice that reached nobody leaves no marker (8), the return dialog
listing only the first page of invoices (9), the State select showing a dash while loading (10) and a fully
returned invoice keeping its round-off outstanding (11).

Findings triage: every non-trigger finding of tasks #87 to #92 and the non-blocking notes of the Verify
repair reviews were triaged one by one in comment 7905236201 (fixed, noted, or carried to #105). The trigger
findings were fixed in their task corrections and passed delta reviews: #87 F1 (`054d0f5`; 7889468755), #90 F1
and F2 (`1d0dda2`; 7890001653) and #91 F1 (`8290d80`; 7893235542). No finding waives an acceptance criterion,
an approved behaviour, or a security or data-access property.

## Feature-close integration

Required (A9.1): the Feature is High-Risk, and T2 and T4 (and T3 and T4 for a stretch) ran in parallel.

**What ran, once, at the Feature head (A6):**

- **Full backend suite** at `1b74289` on `renew_test` (after R3, before R4 and R5), once per Feature:
  **2464 passed**; 3 setup errors from the argon2 "Memory allocation error" on a memory-short machine
  (environmental), and the three tests were re-run alone and passed. It took 109 min.
- **Files touched after the full run:** R4 and R5 changed `test_purchase_returns.py`, `test_purchase_rules.py`,
  `test_stock_reads.py`, `test_supplier_ledger.py`, `test_supplier_payments.py`, `test_isolation_pharmacy.py`
  and the three Vitest files; `test_purchase_returns` and `test_purchase_rules` re-ran (48 passed);
  `test_stock_reads`, `test_supplier_ledger`, `test_supplier_payments` and `test_isolation_pharmacy` re-ran
  (82 passed, plus one memory error re-run and passed); the Vitest pharmacy files ran 47 passed, six runs in
  a row (R5 repairs a load-dependent failure, so the repeated runs are its proof).
- **After the canonical documents (`631e20a`):** `test_settings`, `test_settings_registry`,
  `test_data_dictionary` and `test_isolation_pharmacy`: 140 passed (9.6 min).
- **Browser:** Playwright desktop `e2e/pharmacy.spec.ts` 2/2 at T6 (the invoice-to-ledger journey and the
  branch State field), with lint, typecheck and build clean and Vitest 588 passed at T6.

**Cited as reused (still valid, files unchanged since):** the per-task focused runs and the K2 reviews of
T1 to T6 (see Tests run) for every backend module R2 to R5 did not touch: stock core, purchases, payments and
ledger rules, adjustments, expiry, snapshot, the route-table isolation and the three screens' behaviour. The
full run covers them again at `1b74289`.

**Added tests and the named risk behind each** (High-Risk, A9.1):

- Concurrency on real sessions (threads, not mocks), added in the tasks and part of the full run: two
  simultaneous removals, returns and payments on one batch or invoice, two batch creations, two snapshot runs
  (`test_two_simultaneous_removals_on_one_batch_give_one_success_and_one_stock_insufficient`,
  `test_two_simultaneous_returns_on_one_batch_keep_the_stock_non_negative`,
  `test_two_simultaneous_payments_cannot_over_allocate_one_invoice`,
  `test_find_or_create_batch_under_two_sessions_makes_one_batch`,
  `test_two_runs_in_parallel_one_works_and_the_other_reports_in_progress`). Risk: stock below zero, an invoice
  over-paid, a duplicate batch or a double snapshot under concurrency.
- Provenance of a cancel (`test_cancel_provenance_case`,
  `test_cancel_refused_once_stock_went_out_even_with_enough_left`). Risk: an invoice cancel that reverses
  stock which another invoice's purchase made up, hiding that stock had gone out.
- The expired-batch and consumable rules (`test_a_sale_from_an_expired_batch_is_refused_with_no_override`,
  `test_a_sale_of_a_consumable_is_refused_with_no_override`). Risk: expired or not-for-sale stock handed out
  (AC-PHA-02).
- The route-table isolation (`test_isolation_pharmacy.py`, one case per route for another organisation and
  another branch). Risk: a record of another tenant or branch readable or writable.
- Verify R2 and R4 (`test_returned_free_units_are_valued_at_the_lines_average_cost`,
  `test_partial_returns_never_credit_more_than_the_line_the_last_takes_the_remainder`,
  `test_small_partial_returns_of_a_discounted_line_with_free_units_have_no_round_off`). Risk: a supplier
  credited more than a line cost (free goods credited at the net rate; a last-return round-off reaching
  rupees).
- Verify R3 (`says not found for an invoice address that is not a number, instead of loading forever`). Risk:
  an unreachable error state on an invoice page.

**Left to the exact-head CI at readiness:** the `CI` / `Backend` and `CI` / `Frontend` jobs at the verified
head. The remote corpus was not re-run in Verify.

## Tests run

- **Full backend suite**, once per Feature (A6), at `1b74289`: **2464 passed**, 3 setup errors from argon2
  memory allocation (environmental), the three re-run and passed (109 min).
- **After R4 and R5:** `test_purchase_returns` and `test_purchase_rules` **48 passed**; `test_stock_reads`,
  `test_supplier_ledger`, `test_supplier_payments`, `test_isolation_pharmacy` **82 passed** plus 1 memory
  error re-run and passed; Vitest pharmacy **47 passed**, six runs in a row.
- **After the documents (`631e20a`):** `test_settings`, `test_settings_registry`, `test_data_dictionary`,
  `test_isolation_pharmacy`: **140 passed**.
- **Per-task focused runs** (ledger `Docs/features/86/ledger.md`): T1 focused 232 and consumers 237 passed,
  correction 54 passed; T4 126 passed, correction 75 passed, 153 passed at the re-anchor; T2 105 passed; T3 57
  and 91 passed, 196 passed after the re-anchor; T5 focused 29, 23 and 46 and consumers 297 passed,
  correction 86 passed; T6 **Vitest 588 passed**, lint, typecheck and build clean, **Playwright desktop
  `pharmacy.spec` 2/2**. Verify repairs: backend 818 passed before R2, then 140 and 45; frontend 200.
- **Not run:** tablet widths (paused by the Product Owner decision 7744215012 on #11); mobile web; the real
  cron entry on Ubuntu and the real Windows Task Scheduler entry (EXT-86-5, EXT-86-6: the command, its
  catch-up and lock, the cron sample and the README steps are tested; the installed schedule is not).
- **Left to the exact-head CI:** the backend and frontend jobs at readiness.

## External obligations

| Id | Obligation | Owner | Required before | Evidence / status | Blocks |
|---|---|---|---|---|---|
| EXT-86-1 | Before go-live the clinic fills, in Admin › Masters, each medicine's GST rate and reorder level and each supplier's state and credit period (purchases refuse a supplier without a state and an item without a GST rate; the reorder list skips items without a level) | Product Owner, clinic administrator | deployment | open | deployment |
| EXT-86-2 | The clinic enters its stock adjustment reasons (for example damaged, expired written off, count correction, used in clinic) with their direction; development data invents them | Product Owner, clinic administrator | deployment | open | deployment |
| EXT-86-3 | The branch's state is set (Branches & locations, decision 13) so the GST split can be decided | Product Owner, clinic administrator | deployment | open | deployment |
| EXT-86-4 | Opening stock (physical count, D-37), past purchases, batches and supplier balances are loaded by F-22 and the balances confirmed by the clinic | F-22, Product Owner | deployment | open | deployment |
| EXT-86-5 | Install the `stock-snapshot` cron entry on the Ubuntu server from `deploy/cron/renew-stock-snapshot`, with the paths, user and log location fixed by F-23 | F-23 (server setup), Product Owner | deployment | open | deployment |
| EXT-86-6 | Create the Windows Task Scheduler entry "Renew stock snapshot" (daily 00:30) on the development machine from the README line | Coordinator, after release | after release | open | none |

## Estimate against actual

From the ledger `Docs/features/86/ledger.md` only. Agent compute is implementation, correction and review
agents; elapsed is lane start to integration. Compute is compared only with compute and elapsed only with
elapsed. T2 and T4 ran in two lanes in parallel, so their elapsed times overlap (an overlap, never an
estimation error). The account usage limit stopped T3's implementation agent (waiting not measured, inside its
elapsed figure), the coordinator session sat idle between T6's implementation and its review (about 5.7 h),
and T4 was held about 25 min so that T2 integrated first and then re-anchored twice; none of these is an
estimation error.

| Task | Agent compute actual | Approved P50 / P90 | Elapsed actual | Approved P50 / P90 |
|---|---|---|---|---|
| T1 (#87) | about 51 min (0.85 h), with one correction round | 1 / 1.75 h | 57 min (0.95 h) | 1.25 / 2.25 h |
| T2 (#88) | about 32 min (0.53 h) | 0.9 / 1.6 h | 33 min (0.55 h); in parallel with T4 | 1.1 / 2 h |
| T4 (#90) | about 31 min (0.52 h), with one correction round and two re-anchor reviews | 0.6 / 1.25 h | 114 min (1.9 h) including the 25 min hold and the re-anchors, about 89 min (1.5 h) without the hold; in parallel with T2 and T3 | 0.8 / 1.5 h |
| T3 (#89) | about 25 min (0.42 h) | 0.8 / 1.5 h | 158 min (2.6 h) including the usage-limit wait (not measured) | 1 / 1.9 h |
| T5 (#91) | about 44 min (0.73 h), with one correction round | 0.7 / 1.4 h | 46 min (0.77 h) | 0.9 / 1.75 h |
| T6 (#92) | about 41 min (0.68 h) | 1.2 / 2 h | 381 min (6.35 h) including about 5.7 h of coordinator idle time, about 41 min (0.68 h) without it | 1.6 / 2.75 h |
| **Feature** | about 224 min (3.7 h), the sum of the six tasks | 5.5 / 10 h | critical path T1, T2 and T4, T3, T5, T6 from the first lane start (20 Dec 14:38) to the last integration (21 Dec 02:01) 683 min (11.4 h); 341 min (5.7 h) without the idle 5.7 h, still holding the T4 hold and T3's unmeasured wait | critical path 7 / 12 h |

Agent compute came in below the approved P50 for every task except T4, which was at about P50 (0.52 h
against 0.6 h), and T5, which fell between P50 and P90 (0.73 h against 0.7 / 1.4 h). Elapsed was below P50
for T1, T2 and T5; T4 (above P90) and T3 (above P90) are explained by the hold, the re-anchors and the
usage-limit wait, and T6 by the idle coordinator; without them T4 sits between P50 and P90 (1.5 h against
0.8 / 1.5 h) and T6 is below P50. The Feature's compute (3.7 h) is below the approved P50 of 5.5 h. The full
backend suite took 109 min (1.8 h) against the estimated "about 1 / 1.5 h": above P90, because the suite has
grown to 2464 tests, and part of it ran on a memory-short machine.

**Verify time**, separate from the tasks (from the ledger): repair agent R0 to R3 54.5 min (Opus), repair
review 19.3 min (Opus), repair agent R4 and R5 about 15 min (Opus, split over a stopped agent and a fresh
one), review of R4 and R5 not measured (Sonnet, stopped once by the usage limit and resumed), docs agent not
measured (Sonnet, stopped once by the usage limit and resumed): about 89 min of measured agent compute, plus
the two unmeasured agents. The full backend suite took 109 min, the post-merge run 9.6 min, and the usage
limit and the earlier session's close cost about 2 h of waiting (10:50 to 12:45), not agent compute. The
approved Feature Verify and Release allowance (about 1.5 / 2.5 h elapsed) is in the tech spec estimate; Verify
elapsed is shown here as its parts because its start is not recorded in the ledger.

## Screenshots

`D:/clinic/skin_clinic/F-14-signoff-screenshots` (desktop, 1440 px): `desktop-pharmacy-purchases-list.png`,
`desktop-pharmacy-purchases-entry.png`, `desktop-pharmacy-stock.png`, `desktop-pharmacy-stock-adjust.png`,
`desktop-pharmacy-stock-expiry.png`, `desktop-pharmacy-suppliers.png`, `desktop-pharmacy-suppliers-ledger.png`,
`desktop-pharmacy-suppliers-payment.png`, `desktop-pharmacy-suppliers-return.png` and `desktop-pharmacy-branch-state.png`,
beside the prototype pages `prototype-stock.png` and `prototype-supplier-invoice.png`; signed off by the Product
Owner in comment 7899532379, with the prototype differences P1 to P13 and the eight T6 additions listed above.

## Verdict

Every numbered requirement of the PRD (1 to 13) and the acceptance criteria (AC-PHA-02 and AC-PHA-03) is
**satisfied** by the tests and commits cited in the matrix; requirement 9 is satisfied as scoped (no work in
F-14, delivered by F-15), and AC-PHA-02 is enforced in the one stock writer for every later caller (F-15). No
row is PO-waived. No gap is open in scope; EXT-86-1 to EXT-86-5 block deployment only, EXT-86-6 blocks
nothing. The exact-head CI jobs are left to readiness, and tablet, mobile web and the installed schedules are
not run.

**Ready for final acceptance.**
