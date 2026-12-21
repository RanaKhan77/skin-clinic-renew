# Technical Specification — F-14 Pharmacy purchasing and stock (#86)

*Based on the PRD: `Docs/features/86/PRD.md` @ `bb18846`.*

Canonical documents read at `develop` `0deb16f` (this worktree, branch
`feature/F-14-pharmacy-stock` at `bb18846`): `Docs/Architecture.summary.md` (*Components*: Modules,
Command line, Development data, Screens; *Request path*; *Data and integrations*: Settings, Number
series, Master data, Dates are the branch's, Error shape and logging, Free text, Appointments
(*Command-line job pattern*), Initial assessment (lock orders); *Runtime owners*),
`Docs/invariants.md`, `Docs/glossary.md` (Master, Number series, Role, Notification kind),
`Docs/codebase-state.md` (F-03 number series, F-04 pharmacy and billing-side masters, Built not wired,
Known gaps). Code read on the same commit: `masters/models/pharmacy.py` (`Medicine`: `kind` in
`medicine`, `consumable`, `retail`; `reorder_level`, `gst_rate_id`, `hsn_code`, `sale_unit_id`,
`purchase_unit_id`, `units_per_pack`, `last_purchase_rate`; `Supplier`: `state_id`, `credit_days`,
`gstin`; `State.gst_state_code`), `masters/models/billing.py` (`GstRate.percent`, `TaxRate`),
`masters/models/lists.py` (`PaymentMode` with the locked Cash value, `PurchaseType`, the
`AppointmentType` pattern of a simple list with flag columns), `masters/catalogue.py`
(`_PHARMACY_MASTER`, `masters.pharmacy.manage`), `masters/service.active_options` (no masters
permission needed; the calling feature checks access), `masters/pharmacy.py`; `org/models.py`
(`Branch.state_id` nullable, `Branch.time_zone`, `gstin`); `settings/catalogue.py`
(`pharmacy.dead_stock_days`, `pharmacy.expiry_alert_days`, both `_later("F-14")`, default 90),
`settings/numbering.py` (`SERIES`: `purchase` "Purchase entry", per branch,
`{branch}/PE/{fy}/{number}`, financial-year reset; `next_number`, `ensure_series`),
`migration/loaders/numbers.py` (`purchasecode` → `purchase`); `core/` (`permissions.py`
`PERMISSIONS`, `MODULE_TITLES`, `DEFAULT_ROLES`, `require`, `require_any`; `idempotency.run_once`;
`versioning.check_version`; `scoping.scoped`; `errors`); `models/base.py` (`Money` numeric(12,2),
`Rate` numeric(7,3), `Quantity` numeric(12,3), `CoreColumns`, `OrgScoped`, `BranchScoped`,
`LegacyTrace`); `patients/service.py` (`branch_today`, `branch_zone`, `active_clinic_branch`);
`appointments/missed.py` and `cli.py` (`mark-missed`: try-advisory transaction lock, organisation
savepoints, system actor, counts only), `deploy/cron/renew-mark-missed`, `README.md` (Daily schedule,
Missed appointments job); `audit/activity.py` (`stock_edited` names a table `stock_batch` that does
not exist; `purchase_return` names `purchase_return`); `notifications/kinds.py` (`low_stock`, role
pharmacist, raised by F-14); `devdata/synthetic.py`; `tests/test_settings.py` (line 322, the
Later-stage list), `tests/test_number_series.py` (line 117, a subset check);
`frontend/src/components/ui`, `components/layout/menu.ts`, `features/masters/`, `features/look.test.ts`;
the F-07 and F-08 tech specs and the F-07 ledger (`0deb16f:Docs/features/70/`, `55/`); the prototype
`Renew-Prototype.html` (`PAGES.stock`, `ACT.adjust`, `PAGES.purchase`, `purLine`, `purTotals`,
`ACT.savePurchase`, `ACT.openStock`, `ACT.supEdit`, the pharmacist menu, `NAV_COUNT`). Alembic head on
`develop`: **`17952f8a08c1`** (F-07). No real data was read; every example is invented (inv#8).

Applicable invariants: inv#2, inv#3, inv#4, inv#5, inv#6, inv#8, inv#9, inv#10, inv#11, inv#13,
inv#14, inv#16, inv#17, inv#18, inv#19, inv#21.

## Architecture

F-14 adds one back-end module, `backend/app/modules/pharmacy/`, in the existing pattern of one folder
per business area, one command-line command (`stock-snapshot`) with a cron sample, and screens under
`frontend/src/features/pharmacy/`. It adds entries to existing declaration points: one master to the
F-04 catalogue (stock adjustment reasons), two number series to F-03's `SERIES`, the two Later-stage
pharmacy settings built, permission codes, activity labels, the menu and the gallery. F-01 to F-10 and
F-21 keep their behaviour.

**Request path (unchanged).** Screen → `lib/api.ts` → route with its one declared rule (inv#3) →
service → `scoped(...)` query (inv#2) → PostgreSQL. Each write runs in one transaction with its audit
rows (session hook, inv#6). Creates go through `core/idempotency.run_once`; changes to an existing
record carry `version` (`core/versioning.check_version`) (inv#11).

**Module layout.**

| File | Responsibility |
|---|---|
| `pharmacy/models.py` | The ten tables below |
| `pharmacy/rules.py` | Pure functions, no database (inv#9, unit-tested directly): `line_amounts(qty, rate, discount_pct, gst_pct, mode)` and `invoice_totals(lines)` (GST split, paise rounding, rupee rounding half to even with the round-off); `gst_mode(supplier_state_id, branch_state_id)`; `return_amounts(...)`; `is_expired(expiry, today)`, `near_expiry(expiry, today, alert_days)`; `sale_order(batches)` (earliest expiry first, then batch id); `quantity_from(movements)`; `allocate_check(payment_amount, allocations, outstanding_by_invoice)`; `outstanding(grand_total, allocated, returned)`; `due_date(invoice_date, credit_days)`; `dead_since(last_outward, first_received)` |
| `pharmacy/stock.py` | **The one writer of stock**: `apply_movement(db, actor, batch, kind, quantity, source, ...)` locks nothing itself but requires the batch row already locked by the caller (`lock_batches(db, ids)`, `FOR UPDATE` in id order, read afresh), refuses a result below zero (409 `stock_insufficient`), refuses kind `sale` on an expired batch or a not-for-sale item (409 `batch_expired`, `item_not_for_sale`; no override, D-17), inserts the `stock_movement` with `quantity_after`, moves `medicine_batch.quantity` and its `version`. `find_or_create_batch(...)` (insert on conflict do nothing, then lock). `sellable_batches(db, actor, branch_id, medicine_id, today)`: the helper F-15 uses (BR-PHA-040) |
| `pharmacy/purchases.py` | Supplier invoice preview, save, cancel; the previous purchase of an item |
| `pharmacy/returns.py` | Purchase returns |
| `pharmacy/payments.py` | Supplier payments, allocation of an on-account balance, cancel |
| `pharmacy/ledger.py` | `post(...)` (insert a `supplier_ledger` entry; called by the three writers above only) and the ledger reads with the running balance computed on read |
| `pharmacy/adjustments.py` | Stock adjustments with a reason |
| `pharmacy/reads.py` | Options, stock by item and batch, batch detail with movements, expiry, reorder and dead-stock lists, invoice, return, payment and supplier lists |
| `pharmacy/snapshot.py` | The `stock-snapshot` job; called only by the command line |
| `pharmacy/routes/` | One router file per area (`purchases.py`, `returns.py`, `payments.py`, `adjustments.py`, `stock.py`, `suppliers.py`), all registered in T1 so later tasks fill only their own file; `schemas.py` with `extra="forbid"`, free text through `PlainText` |

The ledger is written only through `ledger.post`, stock only through `stock.apply_movement`: one
authority each for "what is owed" and "what is on hand".

**Batches and movements (PRD req. 1; REQ-PHA-008, VR-042, BR-PHA-041).**
- A `medicine_batch` belongs to one branch and one medicine, identified by batch number
  (case-insensitive) and expiry: unique `(branch_id, medicine_id, lower(batch_number), expiry)`.
  It carries `purchase_rate` and `mrp` (those of the latest invoice line that raised it; each line
  keeps its own), `quantity` and `version`.
- **The quantity is a stored column kept equal to the sum of the batch's movements** (Open
  architecture decision 7). It changes only inside `apply_movement`, under the batch row lock, in the
  same transaction as the movement row. A check constraint `quantity >= 0` is the backstop if the
  lock is ever bypassed. A test asserts, after every write path, that each batch's quantity equals
  `rules.quantity_from` of its non-historical movements.
- Stock is counted in the item's **sale unit** (decision 8): purchase quantity, free quantity, rate
  and MRP are per sale unit, as in the prototype; `units_per_pack` is shown, not applied.
- A `stock_movement` is append-only: kind `purchase`, `purchase_cancel`, `purchase_return`,
  `adjustment`, and, allowed ahead of their features so F-15 and F-22 need no schema change for the
  kind, `sale`, `sale_return` and `opening`; signed `quantity` (never zero), `quantity_after`,
  `moved_at` (UTC), the user (`created_by`), and exactly one source by kind
  (`supplier_invoice_line_id`, `purchase_return_id`, `stock_adjustment_id`; F-15 adds its own
  foreign key). F-14 writes no `sale`, `sale_return` or `opening` movement. `historical` (default
  false) marks F-22's migrated edit history (`Tbl_EditStockHistory`), which never changes today's
  quantity (§9.14.10) and is excluded from the sum; a check requires a legacy id on a historical row.
- Transfers between branches are not built.

**Supplier invoice (PRD req. 2, 7; REQ-PHA-007, VR-042, D-19, AC-PHA-03).**
- `POST /pharmacy/purchases` (`pharmacy.purchases.manage`, Idempotency-Key) at the actor's active
  clinic branch (`active_clinic_branch`): supplier active; invoice number and date (not after today
  on the branch clock); delivery number and date optional; optional purchase type (F-04 master,
  shown and stored, it drives nothing); one to 200 lines (technical cap). Each line: an active
  medicine (any kind; consumables included, req. 7), batch number (1 to 40 characters), expiry (not
  before today on the branch clock: 422 `expiry_passed`, as the prototype refuses), quantity > 0,
  free quantity ≥ 0, rate ≥ 0, MRP ≥ 0, discount percent 0 to 100. The GST rate is the medicine's
  `gst_rate.percent` at entry, snapshotted on the line with the HSN code and the item name; a
  medicine without a GST rate is refused (422 `gst_rate_missing`, field `lines[i].medicine_id`).
- **GST split (decision 9).** `rules.gst_mode`: `intra` when the supplier's state equals the
  branch's state (CGST and SGST, each half the rate), `inter` otherwise (IGST at the full rate). A
  supplier without a state answers 422 `supplier_state_missing`; a branch without a state 409
  `branch_state_missing`. No guess is made (inv#9). The halving is the structure of GST (CGST and SGST
  are equal halves of the item's rate), not a business value; the rate itself is master data.
- **Amounts and rounding (decision 10; inv#10, BR-BIL-065).** Per line: gross = quantity × rate;
  discount = gross × discount % ; taxable = gross − discount, rounded to the paisa half to even;
  CGST, SGST or IGST = taxable × the rate share, each rounded to the paisa half to even; line amount
  = taxable + tax. Per invoice: the sums, then the grand total rounded to the nearest rupee, half to
  even, with `round_off` stored and shown. Free quantity carries no amount. The rounding rule is the
  one `billing.rounding` names (F-03 setting, its only choice `nearest_rupee_half_even`); F-14 reads
  it through `get_setting` and refuses an unknown choice, so it never hard-codes the rule.
- **Preview is the one authority for the totals.** `POST /pharmacy/purchases/preview` runs the same
  validation and `rules` and returns the lines and totals; the entry screen shows the server's
  figures and never computes GST itself.
- **Duplicate number.** One saved invoice per supplier and invoice number (case-insensitive) in the
  organisation: unique partial index `uq_supplier_invoice_number`
  (`organisation_id`, `supplier_id`, `lower(invoice_number)`) `WHERE status = 'saved'`; a second
  answers 409 `invoice_duplicate`. A cancelled invoice's number may be entered again.
- **Saving** takes the next `purchase` number (F-03 series, per branch, continuing the migrated
  counter; inv#17) as `entry_number`, inserts the invoice and its lines, then for each line finds or
  creates the batch, locks the batches in id order, applies a `purchase` movement of quantity + free
  quantity (AC-PHA-03), sets the batch's `purchase_rate` and `mrp`, and posts one ledger debit for
  the grand total. `due_date` = invoice date + the supplier's `credit_days`; a supplier with no credit
  period gives no due date, shown as "No credit period" (decision 15).
  `medicine.last_purchase_rate` is not written (an F-04 master value; the previous-purchase panel
  reads the lines instead).
- **Previous purchase** `GET /pharmacy/purchases/previous?medicine_id=` (`pharmacy.purchases.manage`):
  the latest saved line of the item at the branch: supplier, invoice date, rate, MRP, discount, batch.
- **No draft** (decision 4): the entry form is held in the page until saved; save is one
  transaction.
- **Correction by cancel and re-entry** (decision 1). `POST /pharmacy/purchases/{id}/cancel`
  (`pharmacy.purchases.cancel`, Idempotency-Key, `{version, reason}`): invoice row locked and its
  `version` checked (409 `stale_record`); refused while any active payment allocation or purchase
  return exists against it (409 `invoice_has_payments`, `invoice_has_returns`; cancel the payment
  first); then each line's batch locked and, **conservatively (planning review S1)**, the cancel is
  refused with 409 `invoice_stock_used` if the batch has had **any outward movement** (sale, purchase
  return, adjustment out, purchase cancel of another invoice; any kind with a negative quantity) recorded
  after the invoice's own `purchase` movement on that batch. Batches are topped up by several invoices,
  so "the batch still holds the quantity" would not prove that this invoice's stock is untouched: after
  invoice A adds 10, 10 go out and invoice B adds 10 to the same batch, A must not be cancellable. With
  no later outward movement the stock this invoice added is provably still there; then a
  `purchase_cancel` movement of −(quantity + free) is applied through `apply_movement`; a ledger
  credit reverses the debit; status `cancelled` with `cancelled_at`, `cancelled_by`,
  `cancelled_reason`. Nothing is edited in place and nothing is deleted (inv#5); the lines stay
  readable. The clinic then enters the corrected invoice.

**Expiry and the sale helper (PRD req. 3; BR-PHA-039, BR-PHA-040, BR-PHA-068, D-17, D-37,
AC-PHA-02).**
- Expired = expiry before today on the branch clock (`branch_today`); near expiry = not expired and
  expiry within `pharmacy.expiry_alert_days` (read through `get_setting` with the organisation,
  inv#16). Both are computed on read by `rules`; nothing is stored, so no job is needed to mark a batch.
- `stock.sellable_batches` returns the branch's batches of a medicine with quantity > 0, not expired,
  of a medicine whose kind is not `consumable`, ordered by `rules.sale_order`. `apply_movement` refuses
  a `sale` movement on an expired batch or a consumable, with no override, so F-15 cannot issue one even
  if a screen offered it. An expired batch stays on the expiry list while it holds stock, until an
  adjustment or a return clears it (D-37).

**Stock adjustment (PRD req. 4, 7; REQ-PHA-008, BR-PHA-041).** `POST /pharmacy/adjustments`
(`pharmacy.stock.adjust`, Idempotency-Key) `{batch_id, direction (in or out), quantity > 0,
reason_id, note?, version}`: batch locked and its `version` checked (409 `stale_record`: the count the
user saw has changed), the reason active and allowing the direction (422 `reason_direction`), a
removal larger than on hand refused (409 `stock_insufficient`); inserts `stock_adjustment` and an
`adjustment` movement. Reasons are the new master **Stock adjustment reasons** (decision 3): a simple
list with a `direction` column (`in`, `out`, `both`), declared in `masters/catalogue.py` with
`_PHARMACY_MASTER` rules. Consumables are used up through an `out` adjustment with a reason such as
"Used in clinic" (entered by the clinic, `EXT-86-2`).

**Purchase return (PRD req. 5; REQ-PHA-008).** `POST /pharmacy/returns` (`pharmacy.purchases.manage`,
Idempotency-Key) `{invoice_line_id, quantity > 0, reason (1 to 200 characters), batch_version}`: the
invoice is saved (not cancelled) and the line's batch is the one returned; invoice row then batch row
locked; the quantity is at most the line's quantity + free − already returned (422
`return_exceeds_line`) and at most on hand (409 `stock_insufficient`). Value (decision 11): quantity ×
the line's net rate (rate after discount), GST at the line's rate and mode, rupee rounding as above.
The return takes the next `purchase_return` number (new series, decision 14), applies a
`purchase_return` movement and posts a ledger credit (the debit note). The credit is applied to its
own invoice up to that invoice's outstanding (`applied_amount`); any rest stays on the supplier's
account. Returns are not cancelled in F-14.

**Supplier payments and the ledger (PRD req. 6; REQ-PHA-009).**
- `POST /pharmacy/supplier-payments` (`pharmacy.suppliers.pay`, Idempotency-Key) `{supplier_id,
  paid_on (not after today), payment_mode_id (active), reference?, amount > 0, notes?, allocations:
  [{invoice_id, amount > 0}]}` at the active branch: the invoices are the supplier's, saved, at the
  same branch; they are locked in id order and each allocation is at most the invoice's outstanding
  (422 `allocation_exceeds_outstanding`); the allocations sum to at most the amount (422
  `allocation_exceeds_payment`); the rest stays on account. Takes the next `supplier_payment` number
  and posts one ledger credit for the amount.
- `POST /pharmacy/supplier-payments/{id}/allocations` (`pharmacy.suppliers.pay`, Idempotency-Key,
  `{version, allocations}`) applies an on-account balance to invoices later, with the same checks.
- `POST /pharmacy/supplier-payments/{id}/cancel` (`pharmacy.suppliers.pay`, Idempotency-Key,
  `{version, reason}`) deactivates its allocations, posts a reversing ledger debit and sets status
  `cancelled` with who, when and why.
- An invoice's **outstanding** = grand total − its active allocations − the return credit applied to
  it (`rules.outstanding`), computed on read; its status on screen is Due, Overdue (past `due_date`),
  Part paid, Paid or Cancelled. The supplier's **balance** = Σ debits − Σ credits of the ledger at the
  user's branches; credit on account = payments and return credits not applied. The ledger read
  returns entries in date order with a running balance computed on read (window function), never
  stored.
- F-11's day close later reads cash paid to suppliers from `supplier_payment` (mode = the locked Cash
  value). F-14 builds no cash view.

**Daily snapshot, reorder and dead stock (PRD req. 8; REQ-PHA-008, BR-PHA-042, §7.3).**
- `python -m app.cli stock-snapshot [--date YYYY-MM-DD] [--dry-run]` calls `snapshot.run`, on the
  F-08 job pattern: one transaction under `pg_try_advisory_xact_lock(<ns "SS">, 0)` (an overlapping
  run prints "Another stock-snapshot run is in progress; nothing done." and exits 0; the lock is
  released at commit); each active organisation in its own savepoint as a system actor; counts only
  in its output; errors logged by class (inv#21).
- **What it records.** For each active clinic branch, the closing stock of each batch for a day: the
  sum of the batch's non-historical movements with `moved_at` up to the end of that day in the
  branch's time zone, one row per batch with quantity > 0, and the value (quantity × the batch's
  `purchase_rate`, rounded to the paisa). Because the figure is computed from the movements, the job
  can record a day after it has ended: the default day is **yesterday on the branch clock**, and the
  run **catches up** every day since the branch's last snapshot (up to 31 days back; a technical
  cap). Rows are inserted `ON CONFLICT DO NOTHING` on (`medicine_batch_id`, `snapshot_date`), so a
  second run of the same day changes nothing. `--date` records one given past day (any environment;
  it is safe because it is computed and idempotent).
- **Schedule** (decision 5): daily at 00:30, Windows Task Scheduler on the development machine and
  cron on the Ubuntu server:

  ```powershell
  schtasks /Create /TN "Renew stock snapshot" /SC DAILY /ST 00:30 /F /TR `
    "cmd /c cd /d D:\clinic\skin_clinic\skin-clinic-renew\backend && .venv\Scripts\python.exe -m app.cli stock-snapshot >> var\log\stock-snapshot.log 2>&1"
  schtasks /Query /TN "Renew stock snapshot"     # /Run runs it now, /Delete removes it
  ```

  ```cron
  # deploy/cron/renew-stock-snapshot (sample, /etc/cron.d format, placeholders; paths fixed by F-23)
  SHELL=/bin/sh
  30 0 * * * <app-user> cd <app-dir>/backend && .venv/bin/python -m app.cli stock-snapshot >> <log-dir>/stock-snapshot.log 2>&1
  # compose variant:
  # 30 0 * * * <app-user> cd <app-dir> && docker compose exec -T api python -m app.cli stock-snapshot >> <log-dir>/stock-snapshot.log 2>&1
  ```

  The README gains a "Daily stock snapshot (F-14)" section beside the missed job, with the same
  install steps (owner root, mode 0644, the job runs as the application user, `grep CRON
  /var/log/syslog`). The time only decides when yesterday is recorded; it is not a business rule.
- **Reorder list** (`GET /pharmacy/stock/reorder`): active items whose available stock at the branch
  (quantity of non-expired batches) is **at or below** the medicine's `reorder_level` (decision 5;
  §10.2.3 "at or below", the prototype's rule), consumables included, items with no stock included.
  Items without a reorder level are not listed; the list shows the count of active items without
  one, with a link to the medicine master filtered to them (`EXT-86-1`).
- **Dead-stock list** (`GET /pharmacy/stock/dead`): batches with quantity > 0 whose item has had no
  outward movement at the branch for `pharmacy.dead_stock_days` (decision 12): outward = `sale`, and
  for a consumable an `out` adjustment; with none yet, the age counts from the batch's first
  purchase. Columns as §10.2.3: item, batch, quantity, value, last outward date; value total.
- **Low-stock notification** (decision 6): after recording a branch's day, the job calls `notify`
  once per branch with kind `low_stock` (role pharmacist, already declared for F-14) when items fell
  to or below their reorder level since the previous snapshot day, carrying the count and a link to
  the reorder list (no item names in the title).

**Patient-wise medicine history (PRD req. 9; REQ-PHA-005).** Not built; delivered by F-15 with sales.

**Audit (PRD req. 12; inv#6).** Every new table is audited by the session hook. `audit/activity.py`:
the §10.2.4 type `stock_edited` changes from `("update", ("stock_batch",))` (a table that never
existed) to `("insert", ("stock_adjustment",))`; `purchase_return` already names the right table.
`TABLE_LABELS` gains the ten labels.

**Screens (PRD req. 13; prototype `PAGES.purchase`, `PAGES.stock`, `ACT.adjust`, the pharmacist
menu).** A new menu group **Pharmacy** with **Purchases** (`/pharmacy/purchases`), **Stock**
(`/pharmacy/stock`) and **Suppliers** (`/pharmacy/suppliers`), each shown with `pharmacy.view`. Every
action is rendered only when the user holds its permission; no disabled buttons. Loading, empty and
error states on every data view; labelled, keyboard-reachable controls (inv#13).
1. **Pharmacy › Purchases**: the invoice list (entry number, supplier, invoice number and date, lines,
   amount, outstanding, due date, status Due / Overdue / Part paid / Paid / Cancelled; filters by
   status and supplier; search) and **New supplier invoice**: header (supplier with its credit days
   and state, invoice number and date, delivery number and date, purchase type), an editable line
   grid (item, batch, expiry, quantity, free, rate, MRP, discount %, GST % from the item, amount;
   add and remove line by buttons), the **previous purchase** panel for the focused line's item, and
   the totals from the preview (taxable, CGST and SGST or IGST, round-off, total). **Save invoice and
   add stock**. Invoice detail with lines, returns, allocations, the ledger effect and **Cancel
   invoice** (reason).
2. **Pharmacy › Stock**: tabs **Stock** (item with code, category, GST, shelf, available quantity,
   reorder level, status; expandable batches with quantity, expiry, rate, MRP, Expired or Near-expiry
   badges; **Adjust** per batch), **Expiry** (expired and near-expiry batches; window from the
   setting, changeable on the screen for the view only), **Reorder**, **Dead stock**, **Adjustments**
   (history: item, batch, change, reason, note, who, when). The batch detail shows its movements.
3. **Pharmacy › Suppliers**: the supplier list (balance, overdue amount, credit on account) and the
   supplier page: the **ledger** with running balance, open invoices with due date and outstanding,
   **Record payment** (mode, reference, amount, allocation grid across open invoices with
   "settle oldest first" filling the amounts, which the user may change), payments with **Allocate**
   and **Cancel**, returns, and **Return to supplier** (choose an invoice line, quantity, reason).
   Supplier master details are edited in Admin › Masters (link), not here.

New shared parts, added to the gallery `/dev/ui` and `look.test.ts` first (inv#13): `LineGrid` (an
editable grid of rows with add and remove buttons and per-cell labels), `TotalsPanel` (labelled
money lines with a total and round-off), `MoneyText` (an amount in rupees with two decimals, from a
decimal string, never a float). `DataTable`, `Tabs`, `Badge`, `Dialog`, `Select`, `TextField`,
`Card`, `States`, `Detail`, `FilterBar`, `Pager`, `Note` are reused. Amounts travel as decimal
strings in JSON and are never parsed to floating point on the screen.

**Differences from the prototype, for the Product Owner's approval with this plan.** Screens F-14
builds: Pharmacy › Purchases (list, entry, detail), Pharmacy › Stock (five tabs, batch detail, adjust
dialog), Pharmacy › Suppliers (list, supplier page, payment, allocation, return and cancel dialogs).

| # | Prototype | F-14 | Reason |
|---|---|---|---|
| P1 | Menu group "Stock": Stock & expiry, Supplier invoices, Medicine master | Menu group "Pharmacy": Purchases, Stock, Suppliers; the medicine master stays in Admin › Masters (linked) | PRD req. 13; F-04 masters reused, not copied |
| P2 | "+ Opening stock" button and dialog on the stock page | No opening-stock entry | PO decision 2026-12-20: opening stock is F-22's |
| P3 | Filter "Expiring ≤ 60 days" | Expiry tab with expired and near-expiry batches; the window is `pharmacy.expiry_alert_days` | PRD req. 3; inv#9 (no hard-coded 60) |
| P4 | Adjust dialog: change + or −, reasons Damaged, Expired removed, Count correction, Used in procedure, Opening stock | Direction, quantity, reason from the clinic's master, optional note; the batch's count is checked against the one shown | PRD req. 4; decision 3; procedures are F-13 and opening stock F-22 |
| P5 | Invoice header: supplier, invoice number, date; lines without discount | Adds delivery number and date, purchase type, discount % per line, the CGST/SGST or IGST split, the previous-purchase panel, the internal entry number | PRD req. 2; VR-042; REQ-PHA-007 |
| P6 | Totals computed in the page | Totals from the server preview | One authority for GST and rounding |
| P7 | "Mark paid" sets an invoice fully paid | Record payment with mode, reference, amount and allocation across invoices; on-account balance; cancel with reason | PRD req. 6 |
| P8 | Suppliers card with + Supplier and Edit on the invoice page | Pharmacy › Suppliers with ledger, payments and returns; supplier details edited in Admin › Masters | PRD req. 6, 13; F-04 reused |
| P9 | No return to a supplier | Return to supplier from an invoice line, with reason and debit-note value | PO decision 2026-12-20, PRD req. 5 |
| P10 | Invoice statuses Due, Overdue, Paid | Adds Part paid and Cancelled; "No credit period" when the supplier has none | PRD req. 2, 6 |
| P11 | No cancel of a saved invoice | Cancel invoice with a reason while its stock is untouched (no outward movement on its batches since it was entered) and it has no payment or return | Decision 1, planning review S1 |
| P12 | Menu counts (items at or below reorder, overdue invoices) | Not built | Menu counts (BR-DSH-059) have no mechanism yet; dashboards are F-20 |
| P13 | Reorder "at or below" the level | The same rule (decision 5) | §10.2.3; the PRD's "below" is aligned at Verify |

All names, numbers, batches and amounts on screens, in tests and in screenshots are invented (inv#8).

## Reuse

| Need | Reused | Notes |
|---|---|---|
| Scoping | `core/scoping.scoped` | All new tables `BranchScoped` except the reasons master (`OrgScoped`) (inv#2) |
| Access rules | `core/permissions.require`, `require_any`; `PERMISSIONS`, `DEFAULT_ROLES`, `MODULE_TITLES`; `sync-permissions` | Five codes (Contracts) |
| Shared columns, legacy trace | `models/base.CoreColumns`, `BranchScoped`, `LegacyTrace`, `Money`, `Rate`, `Quantity` | inv#10, inv#14; F-22 loads §9.14.9 to 9.14.11 |
| Repeated submissions, stale copies | `core/idempotency.run_once`, `core/versioning.check_version` | inv#11 |
| Medicines, suppliers, GST rates, payment modes, purchase types, states | F-04 models and `masters/service.active_options` | Read only; no master copied |
| A master with a behaviour column | `SimpleList`, `table_args`, `unique_indexes`, the `AppointmentType` flag pattern, the generic master screens and import | The reasons master needs no screen code |
| Entry, return and payment numbers | `settings/numbering.next_number`; existing `purchase` series | Two new series entries (decision 14) |
| Branch date and zone, active branch | `patients/service.branch_today`, `branch_zone`, `active_clinic_branch` | No rule copied |
| Settings | `settings/service.get_setting` | `pharmacy.expiry_alert_days`, `pharmacy.dead_stock_days`, `billing.rounding` |
| Scheduled job | `appointments/missed.py` pattern, `cli.py` subcommand, `deploy/cron/` sample, README schtasks block | `stock-snapshot` |
| Notifications | `notifications/service.notify`, kind `low_stock` | Decision 6 |
| Audit | Session hook; `audit/activity.py` | One activity type corrected |
| Free text | `patients/schemas.PlainText` | Reasons, notes, references |
| Invented data | `devdata/synthetic.Synthetic` | `Synthetic.pharmacy(world)` |
| Screens | `DataTable`, `Tabs`, `Badge`, `Dialog`, `Select`, `TextField`, `Card`, `States`, `Detail`, `FilterBar`, `Pager`, `Note`; `idempotency.ts` | New `LineGrid`, `TotalsPanel`, `MoneyText` in the gallery first |

Considered and not built:
- A derived batch quantity (sum on every read): rejected; every list would aggregate the movement
  table, and the non-negative check needs a row lock anyway (decision 7).
- A stored running balance or a stored invoice outstanding: a second authority that can drift; both
  are computed on read.
- Draft purchases: decision 4.
- Editing a saved invoice's lines: decision 1.
- Pack-to-unit conversion on purchase: decision 8.
- Branch transfers, opening-stock entry, sales: out of scope (PRD).

**Build / Reuse / Buy.** F-14 introduces an inventory capability: batches with expiry per branch, a
movement ledger, supplier invoices with Indian GST, supplier payments and a ledger.

| | Internal build (recommended) | Odoo Community (Inventory and Purchase) | ERPNext (Frappe) | InvenTree |
|---|---|---|---|---|
| Capability fit | Exactly the PRD: batch and expiry per branch, D-17 with no override, GST split by state from our masters, payments across invoices | Broad warehouse, purchase and accounting; lots and expiry need configuration; Indian GST localisation is separate | Broad stock, purchase and accounts with India localisation | Parts and stock with batch codes and expiry; no GST or supplier ledger |
| Integration effort | One module in the existing pattern, on our masters, scoping, audit and RBAC | A second application with its own users, permissions, database and masters; synchronising items, suppliers, branches and sales (F-15) both ways | Same: a second application, MariaDB-first | A second application (Django) with its own users and database |
| Total cost of ownership | Agent time (Estimate) | Community free; hosting and upgrades a second system; Enterprise per user per month | Free; hosting and upgrades a second system | Free; hosting a second system |
| Licensing | Project code | LGPL-3.0 (Community) | GPL-3.0 | MIT |
| Maintenance | Ours, small surface | Yearly major versions to follow | Frequent releases to follow | Community releases |
| Security | Our server-side RBAC, branch scoping and audit (inv#2, inv#3, inv#6) apply unchanged | Separate authorisation model; patient-adjacent data in a second store | Same | Same |
| Deployment | No new dependency | A second server process and database | A second server, MariaDB | A second server, database and workers |
| Lock-in | None | Data in Odoo's model | Data in Frappe's model | Data in InvenTree's model |

Recommendation: the **internal build**. The scope is small and fixed (one clinic, a few hundred items,
one branch at go-live), and its hard rules (stock never below zero under a row lock, expired never
sold, GST split from our own masters, rupee rounding half to even, per-branch scoping, our audit and
RBAC) would all have to be rebuilt as an integration around any candidate, while F-15 must take stock
out in the same transaction as its bill. A second system would double users, permissions and masters
and break inv#2, inv#3 and inv#6 as single authorities. No materially different viable option exists
for this scope; a candidate's extra capability (warehouses, manufacturing, accounting) is not in scope.
Sources (fetched 2026-12-20): Odoo licence, https://raw.githubusercontent.com/odoo/odoo/master/LICENSE
("Odoo is published under the GNU LESSER GENERAL PUBLIC LICENSE, Version 3"); Odoo pricing,
https://www.odoo.com/pricing ("The Standard and Custom plans include all apps for a single fee",
priced per user per month); ERPNext, https://github.com/frappe/erpnext (GPL-3.0, "Free and Open Source
Enterprise Resource Planning", built on the Frappe Framework, installed with MariaDB); InvenTree stock
documentation, https://docs.inventree.org/en/latest/stock/ (batch code "If the part is tracked by batch
code", expiry when stock expiry is enabled, a tracking entry per adjustment) and
https://github.com/inventree/InvenTree (MIT).

## Contracts / schema / data changes

**Migration** `f_14_pharmacy_stock` (one Alembic revision, `down_revision = "17952f8a08c1"`, inv#4).
No data is written. Table names follow Master PRD §12 4.11 (`medicine_batch`, `stock_movement`,
`stock_snapshot`, `supplier_invoice`, `supplier_invoice_line`, `supplier_payment`,
`supplier_ledger`); F-14 adds `purchase_return`, `supplier_payment_allocation`, `stock_adjustment`
and `stock_adjustment_reason`, which the Master PRD version at Verify records. Every table has the
shared columns and the legacy trace with its unique index (inv#14); editable tables `version`; times
UTC; money numeric(12,2), rates and percentages numeric(7,3), quantities numeric(12,3) (inv#10).
Every foreign key `ON DELETE RESTRICT`.

1. `stock_adjustment_reason` (organisation): `SimpleList` + `direction` varchar(4) not null default
   `both`, check in (`in`, `out`, `both`). Case-insensitive unique name and code. No locked values.
2. `medicine_batch` (branch): `medicine_id` FK not null; `batch_number` varchar(40) not null;
   `expiry` date not null; `purchase_rate` Money not null check ≥ 0; `mrp` Money not null check ≥ 0;
   `quantity` Quantity not null default 0 check ≥ 0; `first_received_on` date. Unique index
   `uq_medicine_batch` (`branch_id`, `medicine_id`, `lower(batch_number)`, `expiry`); index
   (`branch_id`, `medicine_id`, `expiry`). Source: `Tbl_Godown` (9.14.10, F-22).
3. `stock_movement` (branch): `medicine_batch_id` FK not null; `kind` varchar(20) check in
   (`purchase`, `purchase_cancel`, `purchase_return`, `adjustment`, `sale`, `sale_return`,
   `opening`); `quantity` Quantity not null check ≠ 0; `quantity_after` Quantity not null check ≥ 0;
   `moved_at` timestamptz not null; `supplier_invoice_line_id`, `purchase_return_id`,
   `stock_adjustment_id` FKs; a check that the source column of the kind is set (purchase and
   purchase_cancel: invoice line; purchase_return: return; adjustment: adjustment); `historical`
   boolean not null default false, check `NOT historical OR legacy_id IS NOT NULL`. Index
   (`medicine_batch_id`, `moved_at`). Source: `Tbl_EditStockHistory` (historical), sale lines and
   returns (9.14.7) as `sale` and `sale_return` (F-22).
4. `stock_adjustment` (branch): `medicine_batch_id` FK not null; `reason_id` FK
   `stock_adjustment_reason` not null; `quantity` Quantity not null check ≠ 0 (signed); `note`
   varchar(500).
5. `stock_snapshot` (branch): `snapshot_date` date not null; `medicine_id` FK not null;
   `medicine_batch_id` FK (null only for a legacy item-level row: check `medicine_batch_id IS NOT NULL
   OR legacy_id IS NOT NULL`); `quantity` Quantity not null; `value` Money not null. Unique
   (`medicine_batch_id`, `snapshot_date`); index (`branch_id`, `snapshot_date`). Not editable (no
   `version`). Source: `Tbl_StockHistory` (F-22).
6. `supplier_invoice` (branch): `entry_number` varchar(30) not null (unique per organisation);
   `supplier_id` FK not null; `invoice_number` varchar(40) not null; `invoice_date` date not null;
   `delivery_number` varchar(40); `delivery_date` date; `purchase_type_id` FK; `gst_mode` varchar(5)
   check in (`intra`, `inter`); `gross_total`, `discount_total`, `taxable_total`, `cgst_total`,
   `sgst_total`, `igst_total`, `freight` (default 0; F-14 entry offers none, F-22 loads
   `Ruby_Charge`), `round_off`, `grand_total` Money not null; `due_date` date; `status` varchar(10)
   check in (`saved`, `cancelled`); `cancelled_at`, `cancelled_by`, `cancelled_reason` set together
   (check); `notes` varchar(500). Unique partial index `uq_supplier_invoice_number` as above; index
   (`branch_id`, `supplier_id`, `invoice_date`). Source: `Tbl_Purchase` (9.14.9).
7. `supplier_invoice_line` (branch): `supplier_invoice_id` FK not null; `line_no` integer;
   `medicine_id` FK not null; `medicine_batch_id` FK not null; `item_name` varchar(150) and
   `hsn_code` varchar(20) snapshots (REQ-DM-001); `quantity` Quantity check > 0; `free_quantity`
   Quantity check ≥ 0; `rate`, `mrp` Money check ≥ 0; `discount_pct` Rate check 0 to 100;
   `discount_amount`, `taxable`, `cgst`, `sgst`, `igst`, `amount` Money; `gst_pct` Rate. Unique
   (`supplier_invoice_id`, `line_no`). Source: `Tbl_PurchaseDetails`.
8. `purchase_return` (branch): `return_number` varchar(30) not null; `supplier_id`,
   `supplier_invoice_id`, `supplier_invoice_line_id`, `medicine_batch_id` FKs not null; `quantity`
   Quantity check > 0; `rate`, `taxable`, `cgst`, `sgst`, `igst`, `round_off`, `total`,
   `applied_amount` Money; `reason` varchar(200) not null; `returned_on` date not null.
9. `supplier_payment` (branch): `payment_number` varchar(30) not null; `supplier_id` FK not null;
   `paid_on` date not null; `payment_mode_id` FK not null; `reference` varchar(60); `amount` Money
   check > 0; `status` check in (`saved`, `cancelled`) with the three cancel columns; `notes`
   varchar(500). Source: `Tbl_PaymentDetails` supplier rows (9.14.8, F-22).
10. `supplier_payment_allocation` (branch): `supplier_payment_id`, `supplier_invoice_id` FKs not
    null; `amount` Money check > 0; `is_active`. Unique partial (`supplier_payment_id`,
    `supplier_invoice_id`) `WHERE is_active`.
11. `supplier_ledger` (branch): `entry_date` date not null; `supplier_id` FK not null; `entry_type`
    varchar(20) check in (`invoice`, `invoice_cancel`, `payment`, `payment_cancel`, `return`,
    `opening`); `debit`, `credit` Money not null default 0, check exactly one positive;
    `supplier_invoice_id`, `supplier_payment_id`, `purchase_return_id` FKs. Index (`supplier_id`,
    `entry_date`, `id`). Append-only. Source: `Tbl_SupplierCreditDetails` (9.14.11, F-22; `opening`
    for the confirmed cutover balance).

`Docs/DATA_DICTIONARY.md` is regenerated (`backend/scripts/gen_data_dictionary.py`).

**Settings (inv#16; PRD req. 10).** `pharmacy.expiry_alert_days` and `pharmacy.dead_stock_days` are
built: the `_later("F-14")` marker is removed, so they become changeable on Admin › Settings
(organisation scope, defaults 90, 1 to 3650). No new setting and no Settings switch.

**Number series (decision 14).** `SERIES` gains `purchase_return` ("Purchase return", per branch,
`{branch}/PR/{fy}/{number}`, 5, financial year) and `supplier_payment` ("Supplier payment", per
branch, `{branch}/SP/{fy}/{number}`, 5, financial year). Invoices use the existing `purchase` series.

**Permissions (inv#3; module `pharmacy`, title "Pharmacy and stock"; decision 2).**

| Code | Meaning | Default roles |
|---|---|---|
| `pharmacy.view` | See stock, batches, expiry, reorder and dead-stock lists, adjustments, invoices, returns, payments and supplier ledgers | admin, manager, pharmacist |
| `pharmacy.purchases.manage` | Enter supplier invoices and record returns to suppliers | admin, pharmacist |
| `pharmacy.purchases.cancel` | Cancel a saved supplier invoice with a reason | admin, pharmacist |
| `pharmacy.stock.adjust` | Adjust stock with a reason | admin, pharmacist |
| `pharmacy.suppliers.pay` | Record, allocate and cancel supplier payments | admin, pharmacist |

§3.2 "Pharmacy and stock" (Admin F, Manager V, Reception F* when also a pharmacist, Pharmacist F) is
followed: reception gets no code by default; a front-desk user who works the pharmacy is also given
the Pharmacist role (§3.1). The administrator may change any role. The doctor's "Prescribe" is F-15's.

**Routes** (prefix `/api/v1/pharmacy`; error body `{error: {code, message, field, request_id,
details?}}`; each route has an organisation and a branch isolation case; another organisation's or
branch's record answers 404).

| Method and path | Rule | Purpose and errors |
|---|---|---|
| `GET /options` | `require("pharmacy.view")` | Active branch, today on its clock, the two settings' values, `can` flags; active suppliers (with state and credit days), medicines (kind, GST %, HSN), payment modes, reasons, purchase types |
| `GET /purchases` | `require("pharmacy.view")` | Invoices with outstanding and status; filters `status`, `supplier_id`, `from`, `to`, `q`; paged |
| `GET /purchases/{id}` | `require("pharmacy.view")` | Invoice, lines, returns, allocations |
| `GET /purchases/previous` | `require("pharmacy.purchases.manage")` | `medicine_id`; latest saved line at the branch or none |
| `POST /purchases/preview` | `require("pharmacy.purchases.manage")` | Same body as save; lines and totals; same 422 and 409 codes; nothing saved |
| `POST /purchases` | `require("pharmacy.purchases.manage")` + `Idempotency-Key` | 201; 422 `required`, `invalid_value`, `expiry_passed`, `gst_rate_missing`, `supplier_state_missing`, `too_many`; 409 `branch_required`, `branch_state_missing`, `invoice_duplicate`, `outside_location` |
| `POST /purchases/{id}/cancel` | `require("pharmacy.purchases.cancel")` + `Idempotency-Key` | `{version, reason}`; 409 `stale_record`, `invoice_has_payments`, `invoice_has_returns`, `invoice_stock_used`, `invoice_cancelled` |
| `GET /stock` | `require("pharmacy.view")` | Items with available quantity and batches; `q`, `kind`, `hide_empty`; paged |
| `GET /stock/batches/{id}` | `require("pharmacy.view")` | Batch with its movements, newest first, paged |
| `GET /stock/expiry` | `require("pharmacy.view")` | Expired and near-expiry batches with stock; `days` (view only, default the setting) |
| `GET /stock/reorder` | `require("pharmacy.view")` | Reorder list and the count of items without a level |
| `GET /stock/dead` | `require("pharmacy.view")` | Dead-stock list with value total |
| `GET /adjustments` | `require("pharmacy.view")` | Adjustment history; paged |
| `POST /adjustments` | `require("pharmacy.stock.adjust")` + `Idempotency-Key` | 201; 422 `reason_direction`, `invalid_value`; 409 `stale_record`, `stock_insufficient` |
| `GET /returns` | `require("pharmacy.view")` | Returns; paged |
| `POST /returns` | `require("pharmacy.purchases.manage")` + `Idempotency-Key` | 201; 422 `return_exceeds_line`; 409 `stale_record`, `stock_insufficient`, `invoice_cancelled` |
| `GET /suppliers` | `require("pharmacy.view")` | Suppliers with balance, overdue and credit on account at the user's branches |
| `GET /suppliers/{id}/ledger` | `require("pharmacy.view")` | Entries with running balance, open invoices; `from`, `to`; paged |
| `GET /supplier-payments` | `require("pharmacy.view")` | Payments with allocations; paged |
| `POST /supplier-payments` | `require("pharmacy.suppliers.pay")` + `Idempotency-Key` | 201; 422 `allocation_exceeds_outstanding`, `allocation_exceeds_payment`, `invalid_value`; 409 `invoice_cancelled` |
| `POST /supplier-payments/{id}/allocations` | `require("pharmacy.suppliers.pay")` + `Idempotency-Key` | `{version, allocations}`; as above plus `stale_record` |
| `POST /supplier-payments/{id}/cancel` | `require("pharmacy.suppliers.pay")` + `Idempotency-Key` | `{version, reason}`; 409 `stale_record`, `payment_cancelled` |

There is no `DELETE` route; a test reads the route table. Amounts are decimal strings in JSON.

**Lock order (inv#11).** Payment row → invoice rows (id order) → batch rows (id order). Invoice save
creates batches then locks them in id order; cancel locks the invoice then its batches; a return
locks the invoice then the batch; an adjustment locks the batch only; a payment, allocation or
payment cancel locks the payment then the invoices. No path locks a batch and then waits for an
invoice or a payment, so no cycle exists. F-15 will lock its bill rows, then batches.

**Changes to other features' code (declaration points only):** F-04 `masters/catalogue.py` and
`masters/models/pharmacy.py` (the reasons master); F-03 `settings/catalogue.py` (two entries
built) and `settings/numbering.py` (two series); F-21 `audit/activity.py` (`stock_edited` mapping,
labels); F-02 branch form (decision 13: the State field added to the branch screen).

## Security implications

- **Isolation.** Every new table is scoped to the organisation and the actor's branches (inv#2);
  writes happen at the active clinic branch only (outside locations refused, BR-LOC-051). Supplier
  balances sum only the ledger rows of the user's branches. Another organisation's or branch's
  invoice, batch, return, payment or ledger answers 404.
- **Server-side permissions** on every route (inv#3); the screens hide actions without them and the
  server refuses anyway. Cancelling an invoice has its own code.
- **Integrity.** Stock never goes below zero: the batch row lock in `apply_movement` plus the check
  constraint. Expired batches and consumables can never be sold: enforced in the one stock writer,
  with no override (D-17). Unique indexes for batches and supplier invoice numbers; `version` refuses
  stale copies; idempotency keys replay repeated submissions (inv#11). Nothing is deleted: invoices
  and payments are cancelled with reasons and reversing ledger entries; movements, ledger entries and
  snapshots are append-only (inv#5). Numbers come from series in the same transaction (inv#17).
- **Audit.** All tables audited by the session hook (inv#6), read only through Activity history
  (inv#18). The job's actions show as "System".
- **No typed value in logs or errors** (inv#21): errors name the field; the job prints counts only;
  references and notes are `PlainText` (control characters refused).
- **Scheduler files** hold no secret; the job reads `SQLALCHEMY_DATABASE_URI` like the API.
- **No real data** in seeds, tests or screenshots (inv#8).

## Rollback

- **Before real use** (no invoices typed by the clinic, no F-22 load): remove the scheduled task
  (`schtasks /Delete /TN "Renew stock snapshot" /F`; remove `/etc/cron.d/renew-stock-snapshot`),
  revert the merge commit, then `alembic downgrade 17952f8a08c1`, which drops the eleven tables
  (development and test rows only). Permission rows added by `sync-permissions` stay without routes
  (existing behaviour). Values stored for the two pharmacy settings stay in `setting_value` and are
  refused on change again by the reverted Later-stage entries (409 `setting_later_stage`), which is
  harmless. Number series rows created for the two new keys stay unused.
- **After the clinic has recorded purchases or payments:** no downgrade; these are financial records
  (inv#5). Fix forward with a new migration (inv#4). There is no Settings switch (PRD req. 10).

## Testing

Risk-proportionate. The high-risk parts get direct, adversarial tests: never negative (also with two
real sessions on one batch), the batch quantity equal to its movements after every path, expired and
consumables never sold, GST split and rounding, duplicate invoice numbers, cancel rules, allocations
and balances, idempotency, stale versions, isolation, and the job's idempotency and catch-up. Pure
rules get unit tests without a database (inv#9). Screens get component tests and one desktop browser
journey.

| Task | Focused tests (run while building) |
|---|---|
| T1 | `tests/test_pharmacy_rules.py` (no database): `quantity_from`, `is_expired`, `near_expiry` (boundaries: expiry today, yesterday, today + alert days), `sale_order`. `tests/test_stock_core.py`: `apply_movement` refuses below zero; two simultaneous removals on one batch (two sessions, threads) give one success and one `stock_insufficient`; the check constraint refuses a direct negative update; `sale` on an expired batch or a consumable refused; historical movements excluded from the sum; `find_or_create_batch` under two sessions makes one batch; quantity equals the movement sum. `tests/test_permissions_declared.py` and the role-defaults test with the five codes; `tests/test_settings.py` (deliberate change below); `tests/test_number_series.py` with the two series; `tests/test_masters_framework.py` with the reasons master; migration up and down; data dictionary test; `tests/test_activity_history.py` |
| T2 | `tests/test_purchase_rules.py` (no database): line and invoice amounts, intra and inter mode, discount, paise rounding half to even, grand total to the rupee half to even (x.50 to even both ways), round-off. `tests/test_purchases.py`: AC-PHA-03 (quantity + free raises the batch); top-up of an existing batch versus a new batch (different expiry or number); GST from the item master, split by supplier and branch state; missing supplier or branch state refused; missing GST rate refused; expiry passed refused; inactive supplier or medicine refused; duplicate supplier invoice number refused, allowed after cancel; previous purchase; preview equals save; one Idempotency-Key makes one invoice; entry number from the series; ledger debit and due date (and none without a credit period); cancel: stale version, with payment, with return, with stock used, success reverses stock and ledger; the provenance case (planning review S1): invoice A adds 10 to a batch, 10 go out, invoice B adds 10 to the same batch, then cancelling A is refused `invoice_stock_used` and B's stock is unchanged; any outward movement after A's purchase movement on one of its batches refuses A's cancel even when the batch holds enough; consumables purchased like medicines |
| T3 | `tests/test_purchase_returns.py`: return lowers the batch and posts a credit; more than on hand or than the line refused; two simultaneous returns on one batch; credit applied to its invoice up to the outstanding, rest on account; value and rounding. `tests/test_supplier_payments.py` (and unit tests of `allocate_check`, `outstanding` in `test_purchase_rules.py`): a payment across several invoices, part and full; unapplied balance on account; later allocation; over-allocation refused; another supplier's or branch's invoice refused; cancel releases allocations and reverses the ledger; stale version; idempotency. `tests/test_supplier_ledger.py`: running balance and supplier balance after invoices, payments, returns and cancels |
| T4 | `tests/test_stock_adjustments.py`: in and out with a reason; direction not allowed by the reason refused; removal beyond on hand refused; stale batch version 409; inactive reason refused; note kept; consumable used up through an adjustment; audit row and the `stock_edited` activity type. `tests/test_stock_expiry.py`: `sellable_batches` offers non-expired, in-stock, for-sale batches earliest expiry first (AC-PHA-02: an expired batch never offered; a consumable never offered); expired batch still adjustable and returnable |
| T5 | `tests/test_stock_snapshot.py`: one row per batch with stock for yesterday on the branch clock; run twice gives the same rows; two runs in parallel (the second reports in progress); catch-up after a gap from movements (a movement after the day's end not counted); `--date`; per-organisation failure isolation; system actor; `low_stock` notified once per branch only for items newly at or below the level. `tests/test_stock_reads.py`: stock by item and batch, batch movements, expiry list (expired and near expiry by the setting), reorder (at or below, no level not listed and counted, zero stock listed), dead stock (by the setting, consumables by out adjustments, never-moved from first purchase). `tests/test_isolation_pharmacy.py`: every route of the module from the route table has an organisation and a branch case; 404. `tests/test_synthetic.py` with the pharmacy data; a test that the README and `deploy/cron/renew-stock-snapshot` name the command |
| T6 | Vitest `features/pharmacy/*.test.tsx`: purchases list and entry (lines, previous purchase, preview totals, refusal on its field), invoice detail and cancel; stock tabs, adjust dialog; suppliers list, ledger, payment with allocation, return; loading, empty and error states; actions hidden without their permission. `LineGrid`, `TotalsPanel`, `MoneyText` in `components.test.tsx`, the gallery and `look.test.ts`. Playwright `e2e/pharmacy.spec.ts` at desktop width: enter an invented invoice, see stock, adjust a batch, return to the supplier, record a payment across two invoices, see the ledger; screenshots with `E2E_SCREENSHOTS` beside the prototype's stock and supplier-invoice pages |

**Deliberate changes to existing tests (the only ones):**
1. `tests/test_settings.py` (Later-stage list, line 322 area, and any change-refused case): the two
   pharmacy keys are no longer Later stage.
2. `tests/test_activity_history.py`, if it asserts the `stock_edited` table: the mapping becomes
   `stock_adjustment` inserts.

Following the Product Owner's A6 decision, the full backend suite runs once per Feature, after the last
integration. Vitest and the desktop browser tests run at Feature Verify and in CI.

## Material scope

- `backend/app/modules/pharmacy/` (new: `__init__.py`, `models.py`, `rules.py`, `stock.py`,
  `purchases.py`, `returns.py`, `payments.py`, `ledger.py`, `adjustments.py`, `reads.py`,
  `snapshot.py`, `schemas.py`, `routes/`)
- `backend/alembic/versions/<date>_<rev>_f_14_pharmacy_stock.py` (new)
- `backend/app/main.py` (router), `backend/app/models/registry.py` (models), `backend/app/cli.py`
  (`stock-snapshot`)
- `backend/app/core/permissions.py` (five codes, defaults, module title)
- `backend/app/modules/settings/catalogue.py` (two entries built), `settings/numbering.py` (two series)
- `backend/app/modules/masters/models/pharmacy.py`, `masters/catalogue.py` (reasons master)
- `backend/app/modules/audit/activity.py` (activity type, labels)
- `backend/app/devdata/synthetic.py` (`pharmacy(world)`: invented reasons, invoices, a near-expiry and
  an expired batch, a return, a payment, adjustments)
- `backend/tests/` (the files above; the deliberate changes)
- `deploy/cron/renew-stock-snapshot` (new sample), `README.md` (Daily stock snapshot section)
- `Docs/DATA_DICTIONARY.md` (regenerated)
- `frontend/src/features/pharmacy/` (new), `frontend/src/app/App.tsx` (routes),
  `frontend/src/components/layout/menu.ts` (Pharmacy group), `frontend/src/components/ui/LineGrid.tsx`,
  `TotalsPanel.tsx`, `MoneyText.tsx`, `frontend/src/features/dev/GalleryPage.tsx`,
  `frontend/src/components/components.test.tsx`, `frontend/src/styles/theme.css` (grid and totals look
  only), `features/look.test.ts` if it lists parts, the branch form under `frontend/src/features/admin/`
  (State field, decision 13)
- `frontend/e2e/pharmacy.spec.ts` (new)
- At Verify: `Docs/codebase-state.md`, `Docs/Architecture.summary.md` (Modules, Command line, a
  Pharmacy data paragraph with the lock order, Runtime owners), `Docs/glossary.md` (Batch, Stock
  movement, Supplier invoice, Purchase return, Supplier ledger, Near expiry, Reorder list, Dead stock,
  Stock snapshot), `Docs/invariants.md` (a new rule: stock changes only through `apply_movement`,
  never below zero, expired never sold), `Docs/MASTER-PRD.md` (new version: F-14 task statuses; stock
  per branch; supplier payments here with day close in F-11; purchase returns; opening stock left to
  F-22; consumables in the same stock; the permission codes; the four added tables; reorder "at or
  below"), `Docs/features/86/ledger.md`

## Estimate

### Effort

Calibrated on the measured actuals of **F-07 (#70)** from its ledger: implementation agents 28 to 38
min, reviews 1 to 8 min, corrections about 3 min (in two of four high-risk tasks), elapsed lane start
to integration 36 to 53 min against P50s of 0.8 to 1.4 h; the full backend suite 55.8 min. F-14 is
comparable in tables (eleven against eleven) but carries more money rules and one job, so its P50s sit
slightly above F-07's per task, with one correction round expected in about half the high-risk tasks.
The Master PRD's seven tasks map as shown; T07 (tests) is carried by each task.

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 7 h | 12 h |
| Agent compute | 5.5 h | 10 h |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| T1 (F-14-T01, T04 core) Schema and migration (eleven tables), the reasons master, five permissions, two series, the two settings built, `rules` (quantity, expiry, order), `stock.apply_movement`, `lock_batches`, `find_or_create_batch`, `sellable_batches`, routers registered, activity labels | 1 / 1.75 | 1.25 / 2.25 |
| T2 (F-14-T02) Supplier invoice preview, save, previous purchase, cancel; GST split and rounding rules; ledger debit; consumables purchase | 0.9 / 1.6 | 1.1 / 2 |
| T3 (F-14-T03) Purchase returns; supplier payments, allocation, cancel; ledger reads and balances | 0.8 / 1.5 | 1 / 1.9 |
| T4 (F-14-T04) Stock adjustments with reasons and version; expiry rules and the sale helper tests | 0.6 / 1.25 | 0.8 / 1.5 |
| T5 (F-14-T05) `stock-snapshot` job, cron sample, README, `low_stock`; stock, expiry, reorder and dead-stock reads; route-table isolation; invented data | 0.7 / 1.4 | 0.9 / 1.75 |
| T6 (F-14-T06) Pharmacy › Purchases, Stock, Suppliers; `LineGrid`, `TotalsPanel`, `MoneyText`; branch State field; Vitest, desktop browser test and screenshots | 1.2 / 2 | 1.6 / 2.75 |

Critical path T1 → T2 → T3 → T5 → T6 (5.85 / 10.65 h) plus the full backend suite once (about 1 /
1.5 h); T4 runs beside T2. Feature Verify and Release add about 1.5 / 2.5 h elapsed.

### Proof and validation cardinality

- **Configuration:** one: Python 3.12 with PostgreSQL 15 (CI service and the local machine), Node 22.
- **Focused local tests per task:** as in *Testing*. T1 also runs the permissions, settings, number
  series, masters and activity tests, because it changes their declaration points.
- **Concurrency tests:** two real sessions on the test database (threads), not mocks: two removals on
  one batch, two batch creations, two returns, two job runs.
- **Largest expensive node:** the full local backend suite, about 56 min (F-07: 55.8 min), once per
  Feature (A6). The CI `Backend` job takes about 5 min.
- **Intermediate remote proof:** no `dia-ci-full` run is needed.
- **Feature-close integration:** the full backend suite once; Vitest; Playwright at desktop width with
  screenshots beside the prototype's stock and supplier-invoice pages, shown to the Product Owner
  before merge (tablet later; mobile web paused).
- **Mandatory selected CI at PR readiness:** `CI` / `Backend` and `CI` / `Frontend` green at the exact
  head.

### Confidence and unknowns

MEDIUM. Unknowns:
- the Open architecture decisions marked **PO**; a different answer to 1, 3 or 8 changes T1 or T2 by
  under an hour each;
- the clinic's real units (strip or tablet) for items bought in packs, which decision 8 leaves to the
  item's sale unit;
- whether suppliers' printed totals round the same way (paise per line, rupee per invoice); a
  mismatch shows as a difference the pharmacist sees before saving;
- the F-22 load of past purchases and batches (73 batches hold more than received, §9.14.10), which
  the legacy columns and `historical` flag are designed for but which is not proven until F-22.

### Cheaper safe alternative

Purchases, stock, adjustments and expiry only: no supplier payments, no ledger, no returns, no
snapshot job (reorder and dead stock read live), no low-stock notification. P50 3.5 h / P90 6.5 h
compute. It is not chosen: it leaves PRD requirements 5, 6 and 8 and three Product Owner decisions of
2026-12-20 unmet. Buying is not the cheaper safe alternative (see Build / Reuse / Buy): every
candidate is a second system needing integration around the same rules.

### Actuals and forecast

Not applicable yet: no task is past Ready.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-86-1` | Before go-live the clinic fills, in Admin › Masters, each medicine's GST rate and reorder level and each supplier's state and credit period (purchases refuse a supplier without a state and an item without a GST rate; the reorder list skips items without a level) | Product Owner, clinic administrator | open | deployment |
| `EXT-86-2` | The clinic enters its stock adjustment reasons (for example damaged, expired written off, count correction, used in clinic) with their direction; development data invents them | Product Owner, clinic administrator | open | deployment |
| `EXT-86-3` | The branch's state is set (Branches & locations, decision 13) so the GST split can be decided | Product Owner, clinic administrator | open | deployment |
| `EXT-86-4` | Opening stock (physical count, D-37), past purchases, batches and supplier balances are loaded by F-22 and the balances confirmed by the clinic | F-22, Product Owner | open | deployment |
| `EXT-86-5` | Install the `stock-snapshot` cron entry on the Ubuntu server from `deploy/cron/renew-stock-snapshot`, with the paths, user and log location fixed by F-23 | F-23 (server setup), Product Owner | open | deployment |
| `EXT-86-6` | Create the Windows Task Scheduler entry "Renew stock snapshot" (daily 00:30) on the development machine from the README line | Coordinator, after release | open | none |

## Execution recommendation

Recommended: two lanes for one stretch, T1 → (T2 ∥ T4) → T3 → T5 → T6. The sequential order
T1 → T2 → T3 → T4 → T5 → T6 is the fallback if the Product Owner prefers one lane.
- T2, T3 and T4 need T1's tables, permissions and the stock writer.
- T3 needs T2's invoices (returns and allocations are against them).
- T2 and T4 meet the A8 safe class: no ordering dependency between them; disjoint files
  (`purchases.py`, `routes/purchases.py`, `test_purchase*.py` for T2; `adjustments.py`,
  `routes/adjustments.py`, `test_stock_adjustments.py`, `test_stock_expiry.py` for T4); neither adds a
  schema change or migration (T1 holds the only one, the reasons master included); neither changes a
  shared interface (both only call T1's `apply_movement`), an authorisation or data-access path (the
  codes are declared in T1, and each adds routes only in its own pre-registered router file), shared
  configuration, a dependency or a test fixture; neither is design-determining. Running them in
  parallel saves about 0.8 h elapsed; the trade-off is Feature-close integration at Verify, which the
  full backend suite once per Feature provides. Each lane uses its own test database.
- T5 needs T3's and T4's records to read and snapshot.
- T6 needs the whole API.

```dia-concurrency
{"v": 1, "maxParallelTasks": 2}
```

T1 to T5 get the Opus reviewer: T1 for the schema, permissions and the one stock writer with its lock,
T2 and T3 for money (GST, rounding, allocations, the ledger) and concurrency, T4 for the never-negative
and expired-never-sold rules, T5 for the scheduled job and the isolation of every route. T6 fits the
Sonnet lane under the approved mixed-model rule. Implementation can start once the planning package is
approved: every external obligation blocks only deployment.

## Open architecture decisions

These are recommendations for the planning review. Items marked **PO** answer the PRD's open product
decisions or go beyond the PRD and need the Product Owner's explicit decision.

| Question | Recommendation | Decision |
|---|---|---|
| 1. How a saved supplier invoice is corrected (PRD open decision 1, req. 2) — **PO** | **Cancel with a reason and re-enter; never edit in place.** Cancel is allowed only while each line's batch still holds the line's quantity + free, and no active payment allocation or return exists against the invoice (cancel the payment first); it writes reversing movements and a reversing ledger entry and keeps the invoice readable (inv#5). Alternative: edit lines while no stock from it has moved, which needs line-level diffs of stock and ledger and makes a saved financial record change. || **Decided by the Product Owner (2026-12-20):** as recommended. |
| 2. Permission codes and role defaults, and whether reception enters purchases (PRD open decision 2, req. 11) — **PO** | Five codes: `pharmacy.view` (admin, manager, pharmacist), `pharmacy.purchases.manage` (enter invoices and returns), `pharmacy.purchases.cancel`, `pharmacy.stock.adjust`, `pharmacy.suppliers.pay` (each admin, pharmacist). **Reception gets none by default**, as §3.2 says (F* only when also a pharmacist): a front-desk user who works the pharmacy is given the Pharmacist role too. Alternatives: give reception `pharmacy.view` and `pharmacy.purchases.manage` by default; or fold cancel into manage (four codes). || **Decided by the Product Owner (2026-12-20):** as recommended. |
| 3. Adjustment reasons: fixed list or master (PRD open decision 3, req. 4) — **PO** | **A master the clinic maintains** ("Stock adjustment reasons", a simple list with a direction: in, out or both). The reasons are clinic vocabulary, and the only behaviour they carry is which direction they allow, held as data (inv#9). No starting list is seeded; development data invents values (`EXT-86-2`). Alternative: a fixed code list in code (simpler, but a new reason needs a release). || **Decided by the Product Owner (2026-12-20):** as recommended. |
| 4. Draft purchases (PRD open decision 4, req. 2) — **PO** | **No draft.** The entry form stays on the page until saved; saving is one transaction that raises stock. A draft would add a status, a list filter, stale-draft rules and a second place where an unsaved invoice number could collide. Alternative: drafts that raise no stock until posted. || **Decided by the Product Owner (2026-12-20):** as recommended. |
| 5. Snapshot time; the reorder rule and items without a reorder level (PRD open decision 5, req. 8) — **PO** | The job runs **daily at 00:30** and records **yesterday's closing stock** from the movements (so a late or missed run catches up exactly). Reorder list: items whose available, non-expired stock is **at or below** the reorder level (§10.2.3 and the prototype; the PRD's "below" is aligned at Verify); items **without a reorder level are not listed**, and the list shows how many active items have none, linking to the master. Alternatives: run at 23:45 recording today (a run missed is lost); list items without a level as "level not set". || **Decided by the Product Owner (2026-12-20):** as recommended. |
| 6. The `low_stock` notification, declared for F-14 in F-21 but not in the PRD — **PO** | Raise it from the snapshot job: once per branch per day, to the pharmacist role, only when items newly fell to or below their reorder level, with the count and a link (no names). Alternative: not raised in F-14; move the declaration to F-20. || **Decided by the Product Owner (2026-12-20):** as recommended. |
| 7. Batch quantity: stored or derived | Stored on `medicine_batch`, changed only by `stock.apply_movement` under the batch row lock with its movement, a `quantity >= 0` check as backstop, and a test that it equals the movement sum after every path. | |
| 8. Unit of stock — **PO** | Stock, purchase quantities, rates and MRP in the item's **sale unit** (one quantity per line, as the prototype). `units_per_pack` is shown, not applied. Alternative: enter packs and convert by `units_per_pack` (two quantities per line, conversion rules, rounding of part packs). || **Decided by the Product Owner (2026-12-20):** as recommended. |
| 9. Which state decides the GST split | Supplier's `state_id` against the branch's `state_id`: equal → CGST + SGST (half each), different → IGST; either missing → refused with its own code, no guess. Alternative: compare the first two digits of the two GSTINs (a second authority for the same fact; not used). | |
| 10. Rounding | Line amounts to the paisa half to even; the invoice grand total to the rupee half to even with a stored round-off (BR-BIL-065, inv#10); the rule read from `billing.rounding`. | |
| 11. Value of a purchase return | Quantity × the line's net rate (after discount), GST at the line's rate and mode, total to the rupee; the credit applied to its own invoice up to the outstanding, the rest on account. | |
| 12. Dead stock definition | Batches with stock whose item had no outward movement for `pharmacy.dead_stock_days`; outward = sale, and for consumables an out adjustment; never moved counts from the first purchase. Until F-15 sells, medicines age from their purchase. | |
| 13. Branch state on the screen (cross-feature F-02 change) — **PO** | Add the State field to the branch form (Branches & locations) in T6: the API already accepts and checks `state_id`; F-02's waiver left the field off the screen, and the GST split needs it (`EXT-86-3`). Alternative: set it once through the API or the F-05 master review, leaving the screen unchanged. || **Decided by the Product Owner (2026-12-20):** as recommended. |
| 14. Numbers for returns and payments (cross-feature F-03 change) — **PO** (minor) | Invoices take the existing `purchase` series; add two series, `purchase_return` (`{branch}/PR/{fy}/{number}`) and `supplier_payment` (`{branch}/SP/{fy}/{number}`), editable in Number series. Alternative: no internal number for returns and payments (identified by date and supplier reference). || **Decided by the Product Owner (2026-12-20):** as recommended. |
| 15. Supplier without a credit period | No due date; shown as "No credit period" and never Overdue; the clinic fills credit periods (`EXT-86-1`). Alternative: treat it as due on the invoice date (a default of 0 days written into code). | |
| 16. Purchase line with an expiry already past | Refused (422 `expiry_passed`), as the prototype does; expired stock enters only through F-22 (D-37). | |
| 17. Screens and differences from the prototype | As listed under *Screens*, differences P1 to P13 for approval. | |

## Design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Master PRD CAP-11 (stock part): REQ-PHA-005 to 009, BR-PHA-039 to 042, BR-PHA-068, VR-042, VR-043, AC-PHA-02, AC-PHA-03, D-17, D-19, D-37; §7.3 nightly snapshot; §10.2.3 report definitions; §11 pharmacy settings; §12 4.11 tables; §9.14.9 to 9.14.11 for the legacy columns; §3.2 "Pharmacy and stock"; the definition decisions in PRD #86. Hard boundaries: inv#2, inv#3, inv#4, inv#5, inv#6, inv#10, inv#11, inv#14, inv#16, inv#17, inv#21. Implementation preferences, not blockers: the technical caps (200 lines, 31 catch-up days), the preview route, the three shared parts, the `historical` flag for F-22, the two new series (decision 14) and the low-stock notification (decision 6) for the Product Owner. |
| **2. Current runtime owner(s)** | Stock, batches, purchases, supplier payments and the ledger: none (no table, route or screen on `develop`). Medicines, suppliers, GST rates, payment modes, purchase types, states: live F-04 masters. The `purchase` number series: built-but-unwired (F-05 loads its counter). `pharmacy.expiry_alert_days`, `pharmacy.dead_stock_days`: declared Later stage, read by no code. `low_stock` notification kind: declared, raised by no code. Activity type `stock_edited`: live but names a non-existent table (stale). Branch `state_id`: column and API check live, no screen field. The current application: reference only, not read (inv#8). |
| **3. Relevant historical evidence** | §9.14.10: the current application lets stock be edited directly (73 batches hold more than received) and keeps an edit history beside the quantity; F-08's job pattern (try-advisory transaction lock, savepoints, show on read) and the lesson of F-05 Verify D1 (no lock outliving a transaction); F-07's lock-order discipline; F-04's rule that masters are never deleted (inv#19). |
| **4. Prior failure / superseded approach** | (a) The current application's direct stock edits let the quantity drift from what was received and sold, so the physical count must decide the opening stock (§9.14.10). (b) The prototype's "Mark paid" sets an invoice fully paid with no amount or mode, and its adjust dialog clamps at zero silently. (c) The prototype computes totals in the page. (d) F-21 declared `stock_edited` against a table name that was never designed. |
| **5. Why this design does not repeat it** | Stock changes only through movements written by one function under a row lock, with the quantity provably equal to their sum, so it cannot drift; a removal beyond on hand is refused, never clamped. Payments carry amount, mode and allocations, and the ledger is append-only with reversals. Totals come from the server preview. The activity type is mapped to the real table. |
| **6. Responsibility-boundary test** | There is no probabilistic component. Each user meaning has one authority: what is on hand (`medicine_batch.quantity`, written only by `stock.apply_movement`); whether a batch may be sold (`apply_movement` and `rules.is_expired`, used by `sellable_batches`); the GST split and amounts (`rules.gst_mode`, `line_amounts`, `invoice_totals`, shown through the preview); what is owed (`supplier_ledger`, written only by `ledger.post`; outstanding and balance computed on read); the reorder, expiry and dead-stock lists (`rules` and `reads`); the closing stock of a day (the movement sum to the day's end, recorded by the job); access (`require` per route); scoping (`scoped`); history (audit hook). The screens show and ask; they never recompute. |

**Responsibility classification**

| Responsibility | Class |
|---|---|
| GST split and amounts, totals and rounding, outstanding and balances, running balance, expiry and near-expiry, sale order, reorder and dead-stock lists, daily snapshot | RECONSTRUCTION / MECHANICS |
| Entering invoice lines, choosing to cancel, return, adjust or allocate, choosing reasons | REASONING (the pharmacist's or administrator's judgement) |
| Never below zero, expired and consumables never sold, duplicate invoice numbers, one stock writer and one ledger writer, scoping, permissions, idempotency, stale copies, no deletion, numbers from series | HARD ENFORCEMENT |

**Displaced owners**

| Owner | Disposition |
|---|---|
| Settings `pharmacy.expiry_alert_days`, `pharmacy.dead_stock_days` (Later stage, unread) | REUSE / MODIFY: built and read through `get_setting` |
| Activity type `stock_edited` (`update` on `stock_batch`) | REUSE / MODIFY: mapped to `insert` on `stock_adjustment` |
| Notification kind `low_stock` (declared, unraised) | REUSE: raised by the snapshot job (decision 6) |
| `purchase` number series (built, unwired) | REUSE: the invoice entry number |
| `Medicine.last_purchase_rate` (F-04 master column) | KEEP: not written by F-14; the previous purchase is read from the lines |
| Branch form without State (F-02 waiver) | REUSE / MODIFY: the field added (decision 13) |
| `tests/test_settings.py` Later-stage list | REUSE / MODIFY: the deliberate change |

**Historical mechanisms**

| Mechanism | Principle it protected | Protected now by | Disposition |
|---|---|---|---|
| The current application's direct stock edit with an edit history | Staff can correct a count | Adjustments with a reason, a right and a version (REQ-PHA-008, BR-PHA-041) | REPLACE |
| Its stored remaining quantity beside received quantity | Fast stock reads | The stored batch quantity equal to its movements (decision 7) | SIMPLIFY |
| Its stored supplier outstanding | Know what is owed | The ledger with balances computed on read (REQ-PHA-009) | REPLACE |
| Its daily stock history table | Stock on an earlier date | `stock_snapshot` from movements (§10.2.3 "Stock on a date") | REUSE (as a table; F-22 loads the old rows) |
| Opening stock entry (prototype) | Shelf stock at start | F-22 and the physical count (D-37) | DEFER: F-22; promoted if F-22's load design needs an entry screen |

---

*Frozen revision: <commit SHA, filled in once the planning package that binds this spec is approved
by the one planning `dia-decision`>.*
