# PRD — F-14 Pharmacy purchasing and stock (#86)

Master PRD feature **F-14** (`Docs/MASTER-PRD.md` §17 and §6.11, CAP-11, stock part). Requirements
REQ-PHA-005 to REQ-PHA-009 (stock part), BR-PHA-039 to BR-PHA-042, BR-PHA-068, VR-042, VR-043, AC-PHA-02,
AC-PHA-03, decisions D-17, D-19, D-37; the stock note at cutover in §9. Tasks F-14-T01 to F-14-T07. Lane:
**High-Risk** (stock that must never go negative, expired stock that is never sold with no override,
money owed to suppliers and paid to them, GST on purchases).

**Canonical documents.** Read at `develop` `0deb16f`: `Docs/invariants.md`,
`Docs/Architecture.summary.md`, `Docs/glossary.md`, `Docs/codebase-state.md`. Architecture sections
relied on: *Components* (Modules, Screens, Command line, Development data), *Request path*, *Data and
integrations* (Settings, Master data, Number series, Dates are the branch's), *Runtime owners*.
Invariants that apply: inv#2, inv#3, inv#4, inv#5, inv#6, inv#8, inv#9, inv#11, inv#13, inv#14, inv#16,
inv#19, inv#20, inv#21.

## Problem

The pharmacy buys medicines and consumables from suppliers and sells or uses them, but the new build
has no stock at all: only the medicine, supplier and tax masters (F-04). Nobody can enter a supplier
invoice, see what is in stock by batch and expiry, find what to reorder, pay a supplier or know what is
owed, and nothing stops an expired batch from being handed out. Prescriptions, dispensing and pharmacy
sales (F-15) and the dashboards and reports (F-20) need this stock, and the batches it records, to
exist first.

## Who is affected

- The pharmacist, who enters supplier invoices into batches, returns stock to suppliers, pays
  suppliers, adjusts stock with a reason and watches the expiry, reorder and dead-stock lists.
- The receptionist, who may do the same at a small branch where permitted.
- The manager, who views stock, purchases and what is owed to suppliers.
- The administrator, who holds every right and maintains the masters (F-04).
- Later features: F-15 (dispensing and sales take stock out by batch, earliest expiry first), F-13
  (consumables used in procedures), F-11 (day close counts cash paid to suppliers), F-20 (reports),
  F-22 (opening stock and past purchases migrated).

## Expected outcome

The pharmacist opens **Pharmacy › Purchases** and enters a supplier invoice: supplier, invoice and
delivery numbers and dates, and one line per item with batch, expiry, quantity, free quantity, purchase
rate, MRP, discount and GST from the item master (CGST and SGST when the supplier is in the branch's
state, IGST otherwise); the previous purchase of each item is shown. Saving it raises that batch's stock
by quantity plus free quantity (AC-PHA-03) and adds the invoice to the supplier's ledger, due after the
supplier's credit period. **Pharmacy › Stock** shows the available stock per item and batch at the
branch, with expiry; an expired batch is marked and can never be sold (AC-PHA-02), and a batch nearing
expiry is flagged. The reorder list shows items below their reorder level, and the dead-stock list items
with no sale or other outward movement for a set number of days (a new purchase does not reset it). A stock adjustment needs a reason and a right; stock never
goes below zero. **Pharmacy › Suppliers** shows each supplier's invoices, payments, returns and balance;
a payment can settle several invoices at once, and a return of stock to a supplier lowers stock and
credits the supplier. Consumables are stocked the same way but never offered for sale.

## Product requirements

1. **Batches and stock per branch (T01; REQ-PHA-008, VR-042).** Stock is held per clinic branch, per
   item (the medicine master, F-04) and per batch: batch number, expiry date, purchase rate, MRP and the
   quantity on hand. A batch belongs to one item at one branch. Stock never goes below zero; every
   change is a stock movement (purchase, purchase return, adjustment, and later sale and sales return
   from F-15) with who, when, the quantity and the reason or source, and a batch's quantity always
   equals the sum of its movements. Transfers between branches are out of scope.
2. **Supplier invoice entry (T02; REQ-PHA-007, VR-042, D-19).** A supplier invoice records the supplier
   (active, from the supplier master), invoice number and date, delivery note number and date, the
   branch, and lines: item, batch, expiry, quantity, free quantity, purchase rate (PTR), MRP, discount
   and GST from the item master. GST splits into CGST and SGST when the supplier's state is the
   branch's state, and IGST otherwise. Totals round as the master's rules say (billing totals to the
   nearest rupee, half to even, CLAUDE.md). The previous purchase of each item (supplier, date, rate,
   MRP) is shown on entry. Saving raises each line's batch by quantity plus free quantity (AC-PHA-03);
   an existing batch of the same item, number and expiry at the branch is topped up, otherwise a new
   batch is made. A saved invoice is corrected only by a documented route the tech spec designs (for
   example cancel with a reason and re-enter), never by silent edit, and never so that stock goes below
   zero. The same supplier invoice number cannot be entered twice for one supplier.
3. **Expiry (T04; BR-PHA-039, BR-PHA-068, D-17, AC-PHA-02).** An expired batch (expiry before today on
   the branch clock) is marked expired and can never be sold or issued for sale, with no override; it
   stays visible on the expiry list until it is cleared through a stock adjustment or a return to the
   supplier. A batch expiring within `pharmacy.expiry_alert_days` is flagged near expiry. F-14 provides
   the rule and a batch-selection helper that offers non-expired batches earliest expiry first
   (BR-PHA-040); F-15 uses it at dispensing.
4. **Stock adjustment (T04; REQ-PHA-008, BR-PHA-041).** A user with the adjustment right adds or
   removes stock on a batch with a reason from a fixed or master list (for example damaged, expired
   written off, count correction, used in clinic for consumables) and an optional note. A removal larger
   than the quantity on hand is refused. Adjustments are audited and listed.
5. **Purchase returns (T03; REQ-PHA-008).** A quantity of a batch is returned to the supplier it was
   bought from, with a reason; stock goes down (never below zero) and the supplier ledger gets a credit
   (a debit note) for the returned value. A return never exceeds what is on hand.
6. **Supplier payments and ledger (T03; REQ-PHA-009).** A supplier payment records date, mode (from the
   payment mode master), reference, amount and the invoices it is applied to (one or more, part or
   full); an unapplied balance stays on account. The supplier ledger shows invoices (debits), payments
   and returns (credits), and the running balance; each invoice shows its due date from the supplier's
   credit period and its outstanding amount. F-11's day close later counts cash paid to suppliers from
   these records.
7. **Consumables (T02, T04).** Items flagged not for sale in the item master (consumables such as
   gloves and cotton) are purchased and stocked like medicines, with batches and expiry, and used up
   through an adjustment; they are never offered by the sale helper. F-13 later takes consumables used
   in procedures out of stock.
8. **Daily snapshot, reorder and dead stock (T05; REQ-PHA-008, BR-PHA-042).** A scheduled command
   records a daily stock snapshot per branch, item and batch (once per day, safe to run twice, run by
   Windows Task Scheduler and Ubuntu cron like F-08's missed job). The reorder list shows items whose
   stock at the branch is at or below their reorder level (from the item master). The dead-stock list shows
   items with stock and no outward movement (a sale, or for consumables an out adjustment) for
   `pharmacy.dead_stock_days`; an inward movement such as a new purchase does not reset the age (Product
   Owner, planning review S1).
9. **Patient-wise medicine history (REQ-PHA-005).** Patient-wise medicine history needs sales (F-15);
   F-14 builds no patient view. The requirement is recorded as delivered by F-15.
10. **Settings.** `pharmacy.expiry_alert_days` and `pharmacy.dead_stock_days` (declared Later stage for
    F-14) are built and read only through `get_setting` (inv#16). The current application has a
    pharmacy, so the CLAUDE.md switch rule does not apply and no new switch is added; the tech spec adds
    a setting only where a requirement needs a configurable value.
11. **Permissions and isolation (Master PRD §3; inv#2, inv#3).** New permission codes, decided in the
    tech spec, cover viewing stock, entering purchases, returns, adjustments, and supplier payments.
    Every route declares one rule; every query is scoped to the organisation and the user's branches;
    another organisation's or branch's records answer not found.
12. **Audit, idempotency and concurrency (inv#6, inv#11, inv#21).** Invoices, returns, adjustments and
    payments are audited. Saving an invoice, a return, an adjustment or a payment takes an
    `Idempotency-Key`; a repeat makes one record. Two simultaneous movements on one batch can never take
    it below zero (the batch row is locked for the change); a stale `version` answers 409.
13. **Screens (T06; UI standard).** Screens follow the approved prototype (`Renew-Prototype.html`):
    **Pharmacy › Purchases** (invoice list and entry with the previous-purchase panel), **Pharmacy ›
    Stock** (stock by item and batch, expiry, reorder and dead-stock lists, adjustments) and **Pharmacy ›
    Suppliers** (ledger, payments, returns). The tech spec compares them with the prototype and lists the
    differences for Product Owner approval. Loading, empty and error states on every data view;
    labelled, keyboard-accessible controls.

## Must include

- Tests for requirements 1 to 13 (T07), including: stock never negative (a removal, return or later
  sale larger than on hand is refused, also under two simultaneous movements on one batch); AC-PHA-03
  (an invoice raises the batch by quantity plus free quantity); AC-PHA-02 (an expired batch is never
  offered by the sale helper and cannot be issued for sale); a batch's quantity equals the sum of its
  movements; GST split by state (CGST and SGST inside the state, IGST outside) with rates from the item
  master; rounding of totals to the nearest rupee, half to even; a duplicate supplier invoice number
  refused; a payment applied across several invoices and the ledger balance; a purchase return lowering
  stock and crediting the supplier; consumables never offered for sale; the snapshot job idempotent;
  reorder and dead-stock lists; a stale `version` answers 409; a repeated save with one
  `Idempotency-Key` makes one record; another organisation's or branch's records answer not found;
  each permission code on its routes with the role defaults.
- Unit tests without a database (inv#9) of the GST split, line and invoice totals and rounding, the
  batch quantity from movements, the earliest-expiry batch order, the expiry and near-expiry rule, and
  payment allocation.
- The schema through Alembic migrations only (inv#4, inv#14): batches, stock movements, the daily
  snapshot, supplier invoices and lines, purchase returns, supplier payments and their allocations;
  shared columns, `version`, `branch_id`, legacy trace columns (F-22 loads past purchases and the
  opening stock into them). Times in UTC; "today" in the branch's time zone. Money as exact decimals.
- New permission codes declared and synced; every new route declares its access rule (inv#3); the
  isolation tests extended.
- The snapshot command and its scheduling steps (Windows Task Scheduler and Ubuntu cron) documented
  like F-08's missed job.
- Loading, empty and error states on every data view; desktop browser test and sign-off screenshots
  beside the prototype screens.
- Development data: invented suppliers' invoices, batches, a return, a payment and adjustments added
  to `seed-synthetic` (inv#8).
- At Verify: the canonical documents updated, and a Master PRD version that marks the F-14 task
  statuses and records stock per branch, supplier payments recorded here with the day close in F-11,
  purchase returns, opening stock left to F-22, consumables in the same stock, and the permission
  codes.

## Must not change

- F-01 to F-10 and F-21 behaviour and tests. F-04's masters are reused, not copied or altered beyond
  what F-14 reads (and building the two Later-stage pharmacy settings).
- Ports 8030 and 5180; the earlier app and its servers.

## Open product decisions

All five were decided by the Product Owner on 2026-12-20, at the tech spec (its Open architecture decisions), and are recorded in the decision log below.


1. How a saved supplier invoice is corrected: cancel with a reason and re-enter, or edit lines while no
   stock from it has been used (requirement 2).
2. The permission codes and role defaults, including whether reception may enter purchases
   (requirement 11).
3. The adjustment reasons: a fixed list or a master the clinic maintains (requirement 4).
4. Whether a purchase can be saved as a draft before stock is raised (requirement 2).
5. The snapshot's schedule time and what the reorder list shows when an item has no reorder level
   (requirement 8).

## Decision log

Decided with the Product Owner in definition (2026-12-20) and folded into the requirements above.

| Question | Recommendation | Decision |
|---|---|---|
| Which feature starts next, beside F-09? | F-11 Billing first, or F-14 | F-14 (Product Owner, 2026-12-20) |
| Where is pharmacy stock held? | Per branch | Each clinic branch has its own stock, purchases and adjustments; transfers later. Requirement 1 (Product Owner, 2026-12-20) |
| Supplier payments are money out, but cash and day close are F-11's. What does F-14 do? | Record now, day close later | F-14 records supplier payments and the supplier ledger; F-11's day close counts cash paid to suppliers from the same records. Requirement 6 (Product Owner, 2026-12-20) |
| Are returns to the supplier in scope? | Yes, purchase returns | Yes: return a batch quantity with a reason; stock down, supplier credited (debit note). Requirement 5 (Product Owner, 2026-12-20) |
| How does the opening stock get in at go-live? | An opening stock entry | Left to F-22 (history migration and the physical count, D-37); F-14 builds no opening-stock entry. Deferred (Product Owner, 2026-12-20) |
| Are consumables stocked? | Same stock, not for sale | Purchased and stocked like medicines, flagged not for sale, used up through an adjustment. Requirement 7 (Product Owner, 2026-12-20) |
| **At the tech spec.** Invoice correction; permissions; adjustment reasons; drafts; snapshot and reorder; the low-stock notice; stock unit; branch State; return and payment numbers | As the tech spec recommends | Cancel with a reason and re-enter, never edit, only while its stock is untouched and no payment or return applies; five codes `pharmacy.view`, `pharmacy.purchases.manage`, `pharmacy.purchases.cancel`, `pharmacy.stock.adjust`, `pharmacy.suppliers.pay` (reception none by default); a Stock adjustment reasons master with a direction, none seeded; no draft purchases; a daily snapshot at 00:30 of yesterday's closing stock, the reorder list at or below the level (items with no level counted); the `low_stock` notice raised by the snapshot job once per branch per day; stock in the item's sale unit; a State field on the branch form and number series for purchase returns and supplier payments. Requirements 2, 4, 8, 11 (Product Owner, 2026-12-20) |
| **Dead stock** (planning review S1). Does any movement reset the age, or only outward ones? | No sale or outward movement | Only outward movements count: stock with no sale (consumables: no out adjustment) for `pharmacy.dead_stock_days` is dead, even if new stock was bought; matches the setting text "Days without a sale". Requirement 8 (Product Owner, 2026-12-20) |

Inferred from the Master PRD and the repository, not asked, and open to correction at plan review:

- GST on purchases from the item master, split CGST and SGST inside the branch's state and IGST
  outside it (F-14-T02, D-19) (requirement 2).
- The daily snapshot runs as a scheduled command like F-08's missed job (requirement 8).
- Patient-wise medicine history (REQ-PHA-005) is delivered with sales in F-15 (requirement 9).
- The two pharmacy settings already declared for F-14 are built; no Settings switch (requirement 10).
- Lane High-Risk.

## Deferred / out of scope

- Prescriptions, the pharmacy queue, dispensing, walk-in sales, sales returns, partial dispensing
  (D-16) and patient-wise medicine history: F-15. Consumables used in procedures: F-13. Cash day close
  and its supplier outflow: F-11. Pharmacy dashboards and reports: F-20.
- Opening stock and past purchases: F-22 (D-37: the physical count decides the opening stock; expired
  batches migrate as they are).
- Stock transfers between branches.
- Tablet testing (a later pass); mobile web testing is paused (decision 7744215012 on #11).
