# Technical Specification — F-11 Billing, payments and bill prints (#95)

*Based on the PRD: `Docs/features/95/PRD.md` @ `f29bb3b`.*

Canonical documents read at `develop` `1e05948` (this worktree, branch `feature/F-11-billing` at
`73be2c1`): `Docs/Architecture.summary.md` (*Components*: Modules, Development data, Screens, Pipeline,
Containers; *Request path*; *Data and integrations*: Settings, Number series, Prints, Master data,
Patients and visits, Concurrency of patients, Dates are the branch's, Error shape and logging, Free
text, Appointments, Treatment journeys, Doctor consultation; *Runtime owners*: who may call an endpoint,
which rows a user may see, change history, settings, master data, patients and visits, number series,
print header and paper size, schema), `Docs/invariants.md`, `Docs/glossary.md` (Number series, Reset
rule, Print header, Locked value, Effective-dated rate, Visit, Charges due, Free revisit, OP slip,
Activity type, Idempotency key, Synthetic data), `Docs/codebase-state.md` (F-03 number series and print
settings; F-04 billing-side lists and bill series per branch; F-06 charges rule, patient ledger and OP
slip; *Built, not wired*: "bills and receipts (F-11) ... take their numbers from `next_number`", "print
header, paper size and footer texts ... F-11 and later print features use them", "`treatments.rate_on`
is the rate billing (F-11) uses and stores on the bill", "expense heads (F-11)"; *Known gaps*: "Bill
and stock generators come with F-11", "The OP slip is a simple browser print; the PDF print engine and
the bill for the charges come with F-11", "The case sheet is a browser print page until F-11's PDF
engine"). Master PRD read: §3.2 (Billing and payments row: Admin F, Manager A, Reception F), §5 BR-BIL-043
to 047 and 063 to 067, BR-PRC-028, §6.13 CAP-13 (REQ-BIL-001 to 008, AC-BIL-01 to 05), §6.20 CAP-20
(REQ-PRT-001 to 008), §10.1.1, 10.1.2, 10.1.4, 10.1.5, 10.1.7, §10.2.1 (Payment-head-wise and Day-wise
reports, for the payment head), §11 (Organisation and print, Numbering, Security, Procedures and
packages, Billing and payments rows), §12 4.13, A.1 9.13.12 (`tbl_ExpenseHead`), A.2 9.14.5, 9.14.6,
9.14.8, D-19, D-20, D-28, D-33, §17 F-11-T01 to T08 and F-12.

Code read on the same commit: `core/permissions.py` (`PERMISSIONS`, `MODULE_TITLES`, `DEFAULT_ROLES`,
`require`, `require_any`), `core/idempotency.run_once` (`jsonable_encoder(action())` turns a `Decimal`
into a JSON float: the defect F-14's review found, ledger #86 F1), `core/versioning.check_version`,
`core/scoping.scoped`, `core/errors.py`, `core/request_context.Actor` (no role ids on the actor),
`models/base.py` (`CoreColumns` with `version_id_col`, `BranchScoped`, `LegacyTrace`, `Money`
numeric(12,2), `Rate` numeric(7,3), `Quantity` numeric(12,3)), `audit/service.py` (`record_event`,
`__audit_masked__`), `audit/activity.py` (`bill_edited` = action `update` on `bill`, `bill_cancelled` =
action `cancel` on `bill`, `TABLE_LABELS`), `settings/catalogue.py` (`PRINTS` with
`consultation_bill`, `procedure_bill`, `consolidated_bill`, `receipt`, `refund_note`, `day_close`;
`billing.*` and `org.clinic_type` Later stage F-11; `procedures.discount_limit_percent` role-scoped,
`role_combine="max"`, default 0, Later stage F-12), `settings/service.get_setting` (role scope resolved
from `user_id` through the user's roles), `settings/numbering.py` (`SERIES["receipt"]`
`{branch}/RC/{fy}/{number}` reset each financial year; `bill_series(code)`
`{branch}/<code>/{fy}/{number}`; `next_number` locks the counter in the caller's transaction; a bill
series must exist, created by `masters/billing.ensure_bill_series`), `settings/printing.py`
(`print_header`, `header_for`, `paper_size`, `footer_texts`), `masters/catalogue.py` (`payment-modes`
locked Cash; `bill-categories` with an immutable code and `on_activate=billing.ensure_bill_series`, **no
locked values**; `tax-rates` with `cgst_pct`, `sgst_pct`, `igst_pct`, `is_cess`, validity, cess offered
only while `billing.cess_on_new_bills` is on; `corporate-discounts` name and percent; `treatments` =
`ProcedureMaster` with `tax_rate_id`, `hsn_sac`, `clinical_type`), `masters/models/doctors.py`
(`consultation_fee`, `registration_fee`: **no tax rate or HSN/SAC on the doctor**),
`masters/treatments.rate_on`, `masters/system_values.ensure_system_values` (creates a locked value with
a name only), `masters/billing.py`, `org/models.Department.is_payment_head` (F-05),
`patients/models.py` (`Visit.consultation_fee_due`, `registration_fee_due` and their notes;
`PatientLedger` with `LEDGER_KINDS = ("opening_balance",)` "F-11 widens the check"),
`patients/service.py` (`active_clinic_branch`, `branch_zone`, `branch_today`, `lock_patients`,
`check_open`, `clinic_patients`, `_slip`, `SLIP_PRINT = "consultation_bill"`), `patients/schemas.py`
(`PlainText`), `appointments/models.py` (`Appointment.visit_id`, `journey_id`), `journeys/access.py`
(`enabled`, `journeys`), `journeys/service.start`, `consultations/` (routes with `run_once` and the
callable status code, `access.locked_for_write`, the separate `notes_router`), `files/service.py`
(`file_viewed` audit written by a read, then commit), `migration/columns.py` (`tbl_ExpenseHead` archived
"home built by F-11"; `paymentheadmandatory` → `billing.payment_head_required`), `devdata/synthetic.py`;
`frontend/src/components/ui/PrintSheet.tsx`, `Detail.tsx` (`AmountRow`, `SummaryBox`),
`features/reception/OpSlip.tsx`, `ReceptionDialogs.tsx`, `features/appointments/AppointmentsPage.tsx`
(both show `OpSlipDialog`), `lib/api.ts` (`responseType: 'blob'`, `downloadFile`),
`components/layout/menu.ts`, `app/App.tsx`, `styles/theme.css`; `.github/workflows/ci.yml` (job
`Backend` on `ubuntu-latest`), `backend/Dockerfile` (`python:3.12-slim`), `backend/requirements*.txt`.
F-14's branch `feature/F-14-pharmacy-stock` (`fcc5508`) was read for its migration `332107916db9`
(revises `17952f8a08c1`) and its money rules (`pharmacy/rules.py`: `paise`, `round_total` reading
`billing.rounding`, `line_amounts`). The prototype `D:/skin_clinic/renew_reference/Renew-Prototype.html`
(`PAGES.billing` "Invoices and payments", `ACT.settle`, `billHTML` with `id="bill-print"`, `ACT.editBill`,
`ACT.cancelBill`, `PAGES.dayclose`, the menu group "Money"; `c-bill` is the consultation's "Note for the
desk (billing)" field, built by F-09). Alembic head on `develop`: **`5b2e9c7d4a1f`** (F-09). No real bill,
receipt or patient was read: the design uses the Master PRD's column names and invented examples only
(inv#8).

Applicable invariants: inv#2, inv#3, inv#4, inv#5, inv#6, inv#8, inv#9, inv#10, inv#11, inv#12, inv#13, inv#14,
inv#16, inv#17, inv#18, inv#19, inv#20, inv#21, inv#22.

## Architecture

F-11 adds one back-end module in the existing one-folder-per-area pattern, `backend/app/modules/billing/`
(bills, payments, refunds, expenses, day close, the print data and the print record), and screens and
print pages under `frontend/src/features/billing/`. **Prints are browser print pages** built with the
shared `PrintSheet`, like the F-06 OP slip and the F-09 case sheet, until the Product Owner chooses the
server PDF engine after phase 2 (Open architecture decision 1; a departure from REQ-PRT-001 for now). It
changes F-03 in one declared place (a settings entry may refer to a master row, for the fee tax rates of
decision 2), F-04 in two (bill categories get locked values; payment modes get a "needs a reference"
flag), F-06 in two (the patient ledger's kinds; the reception dialogs offer the consultation bill where the
OP slip was), and core in one (`run_once` encodes a `Decimal` as a string; Open architecture decision 13). F-01 to F-10 and F-21 keep
their behaviour; F-11 adds entries to their declaration points (permissions, settings stages, activity
labels and types, menu, gallery, routers, model registry, synthetic data).

**Request path (unchanged).** Screen → `lib/api.ts` → route with its one declared rule (inv#3) → service
→ `scoped(...)` query (inv#2) → PostgreSQL. Each write runs in one transaction with its audit rows (the
session hook, inv#6). Every write goes through `core/idempotency.run_once`; a change to an existing
record carries `version` (`core/versioning.check_version`) (inv#11). **Money travels as decimal strings
in both directions**: request amounts are typed `MoneyText` (a string matching `^\d{1,10}(\.\d{1,2})?$`,
converted to `Decimal`; a JSON number is refused 422 `invalid_value`), and every answer formats money with
`rules.money_text` (two places, `format(..., "f")`), so neither the screen nor the idempotency store ever
holds a float (inv#10). Write answers carry ids, numbers, statuses, amounts and `version`, never a
patient name or free text, because `run_once` stores the answer body.

**Module layout.**

| File | Responsibility |
|---|---|
| `billing/models.py` | The tables below (Contracts) |
| `billing/rules.py` | Pure functions, no database (inv#9, unit-tested directly): `paise(x)` (to the paisa, half to even), `line_amounts(rate, quantity, entry_mode, discount, tax)` (gross, discount, taxable, CGST, SGST, IGST, cess, amount; see *GST and rounding*), `bill_totals(lines, rounding_rule)` (sums, `net`, `round_off`, `total`), `round_total(amount, rule)` (the rule named by `billing.rounding`; an unknown rule raises), `discount_check(gross, discount, limit_pct, corporate_pct)`, `status_of(total, allocated, refunded, cancelled)`, `allocation_check(payment_left, balances, wanted)`, `refund_check(received, already_refunded, amount, bill_date, today, limit_days)`, `cancel_check(window, bill_date, today, received)`, `edit_check(allocated)`, `expected_cash(opening, cash_in, cash_refunds, cash_expenses)`, `amount_in_words(amount)` (Indian numbering: thousand, lakh, crore; "Rupees Two Thousand Five Hundred Only", "... and Fifty Paise Only"), `money_text(x)`, technical caps (`MAX_LINES = 100` per bill, `MAX_MODES = 6` per payment, `MAX_ALLOCATIONS = 50`, `REASON_MAX = 500`) |
| `billing/access.py` | `discount_limit(db, actor)` (the setting `procedures.discount_limit_percent` read with `user_id`, so the highest of the user's roles applies; a user with no value has 0), `billing_branch(db, actor)` (re-uses `patients.active_clinic_branch`; outside locations bill nothing, D-32), `patient_scoped(query, model, actor)` (`scoped`, and only records whose patient is registered at a clinic branch the actor holds), `bill_for_write(db, actor, bill_id)` (the bill scoped and locked `FOR UPDATE`, read afresh), `bills_for_write(db, actor, ids)` (locked in id order) |
| `billing/daylock.py` | The day lock (*Day close*): `hold(db, branch_id, day, exclusive=False)` (a transaction advisory lock on the branch and day), `ensure_open(db, actor, branch_id, day)` (409 `day_closed`) |
| `billing/bills.py` | Consultation bill, procedure bill, the line builder (master lookups, rate in force, tax, discount, journey), bill reads, options, the visits to bill |
| `billing/changes.py` | Edit while unpaid (with `bill_version`), cancel; its own `changes_router` |
| `billing/payments.py` | Payments with mode lines, allocations, on account, applying on-account money later, statuses, the outstanding list, the patient's history; its own `payments_router` |
| `billing/refunds.py` | Refunds; its own `refunds_router` |
| `billing/dayclose.py` | Expenses, the day's figures and transactions, close, reopen; its own `dayclose_router` |
| `billing/ledger.py` | `post(db, actor, kind, ...)`: the patient-ledger entry of each money event, in the same transaction |
| `billing/prints.py` | The print data of each F-11 print, built only from stored values (never recalculated): header, paper size, footer, the document's stored amounts, the amount in words, the marks and the copy number |
| `billing/printlog.py` | `record_print(db, actor, kind, document_id, branch_id, purpose) -> copy_number`: the `document_print` row (audited by the session hook) under a transaction advisory lock on the document; copy 1 is the original, every later copy DUPLICATE |
| `billing/routes.py`, `schemas.py` | Bill routes and request shapes; `extra="forbid"`; free text through `PlainText` (control characters refused, inv#21) |
| `frontend/src/features/billing/prints/` | The print pages: `ConsultationBillPrint.tsx`, `ProcedureBillPrint.tsx`, `ConsolidatedBillPrint.tsx`, `ReceiptPrint.tsx` (also the refund layout), `RefundNotePrint.tsx`, `DayClosePrint.tsx`, each a `PrintSheet` with `SheetHeader` and `SheetSection`, rendering only the server's print data (no arithmetic in the browser) |

The billing module imports `patients.service` (branch, lock, open checks), `masters.treatments.rate_on`,
`masters.service.active_options`, `journeys.access`, `settings.service.get_setting`,
`settings.numbering.next_number` and `settings.printing`. No module imports `billing` except `devdata`,
so there is no import loop.

**Bills and lines (PRD req. 1; REQ-BIL-001, REQ-BIL-008, D-33).**
- A `bill` belongs to one patient, one visit (nullable only for `origin = 'migration'`, check), the
  visit's branch (`BranchScoped`), one bill category, the visit's doctor and department, and has a number
  from the category's series, a `bill_date` (the branch's date when it is saved) and `billed_at` (UTC). It
  carries `kind`, the category's locked code copied at save (`consultation` or `procedure` in F-11;
  `pharmacy`, `package` and `other` are allowed by the check ahead of F-12 and F-15), which the partial
  unique index on the consultation bill needs.
- A `bill_line` holds the item (`item_kind` `registration`, `consultation`, `procedure`; `package` and
  `medicine` allowed by the check ahead of F-12 and F-15), the item's master id, a name snapshot, the HSN/SAC,
  the clinical type (Medical or Cosmetic, printed as "type"), the tax rate id and the CGST, SGST, IGST and
  cess percentages copied at save, the entry mode, the rate, quantity, gross, discount (percent and amount),
  the corporate discount id and name snapshot, taxable amount, CGST, SGST, IGST, cess and amount, a comment,
  and `journey_id`. Medicine lines (F-15) add their batch through their own columns or table; the money
  columns do not change.
- **Journey on a line (Open architecture decision 6).** A procedure line needs a journey where journeys
  are on at the bill's branch (`journeys.access.enabled`; 422 `journey_required`): one of the patient's
  Active journeys at that branch (`scoped(TreatmentJourney)`, the F-09 link query; 409
  `journey_not_active`; 404 for another patient's). A registration or consultation line takes the journey
  of the appointment the visit came from (`appointment.visit_id`, `appointment.journey_id`) by default,
  reception may pick another Active journey of the patient, and it may stay empty (a first consultation has
  no journey yet). With journeys switched off no line carries one. A new journey is started on the screen
  through F-10's own route by a user holding `journeys.create` (reception does not by default); F-11 adds no
  journey route.

**Consultation bill (PRD req. 2; REQ-BIL-001; §10.1.1).** `POST /billing/bills/consultation {visit_id,
lines?, payment_head_id?}`: active clinic branch → the visit, scoped, at that branch, not in the future →
the patient locked and read afresh (`lock_patients`) and `check_open` (409 `patient_closed`,
`patient_inactive`) → an existing consultation bill of the visit that is not cancelled is returned with 200
(two clicks with two keys make one bill; the unique partial index `uq_bill_consultation_visit` is the
backstop, answered as the same 200, as F-09's start) → the lines: a registration fee line when
`visit.registration_fee_due > 0` and a consultation charge line when `visit.consultation_fee_due > 0`, the
amounts **read from the visit** (the charges rule stays in `patients/rules.charges_due`; F-11 never
recomputes it), each with the tax rate and SAC of its fee from the organisation settings
`billing.consultation_fee_tax_rate` and `billing.consultation_fee_sac`, or
`billing.registration_fee_tax_rate` and `billing.registration_fee_sac` (Open architecture decision 2: one
value for all doctors; an empty tax rate means no GST on that fee, an empty SAC prints none; a stored tax
rate that is no longer active or valid on the bill date is refused, 422 `fee_tax_rate_invalid` naming the
fee, never replaced by a default) → totals → the number → insert (201). A visit with nothing due answers 409 `no_charges_due` unless the body names the
lines to bill: reception may add the registration fee or the consultation charge of the visit's doctor at
the master amount (the "line the doctor master allows"), and the screen says that the visit is a free
revisit or within the registration validity. The visit's amounts due are never changed.

**Procedure bill (PRD req. 3; REQ-BIL-001, REQ-BIL-008; §10.1.2).** `POST /billing/bills/procedure
{visit_id, payment_head_id?, lines: [{procedure_master_id, journey_id, quantity, entry_mode, discount_pct |
discount_amount | corporate_discount_id, comment}]}`: the same visit and patient checks → each procedure
active (inv#19; 422 `invalid_value` naming the line) → its rate in force on the bill date
(`treatments.rate_on`; 422 `rate_missing`) → its tax rate (active and valid on the bill date) and HSN/SAC
from the master (422 `tax_rate_missing`, `hsn_sac_missing`) → the discount (*Discounts*) → the journey →
amounts → totals → the number → insert (201). A visit may have several procedure bills; F-12 later adds
confirmed procedures to the same bill type.

**GST and rounding (PRD req. 5 to 7; BR-BIL-043 to 045, 063 to 065, D-19, AC-BIL-01; inv#9, inv#10,
inv#20).** All in `rules.py`, on `Decimal`, with the percentages from the tax rate master row copied onto
the line:
- `gross = paise(rate × quantity)`; `discount = paise(gross × pct / 100)` for a percent, or the amount
  (not above `gross`, 422 `invalid_value`); `net = gross − discount`.
- **Exclusive entry**: `taxable = net`. **Inclusive entry** (the rate includes GST, as the current
  application allows): `taxable = paise(net × 100 / (100 + cgst% + sgst% + igst% + cess%))`.
- `cgst = paise(taxable × cgst% / 100)`; for exclusive entry `sgst = paise(taxable × sgst% / 100)`; for
  inclusive entry the tax is `net − taxable` and SGST takes what is left after CGST, IGST and cess, so the
  line amount equals the inclusive price exactly. IGST is zero in F-11 (bills are inside the state; the
  column is there for F-15's walk-in buyer). Cess is zero unless decision 12 applies. The halves come
  from the master's two percentages, never from "divide by two" in code; CGST plus SGST always equals the
  line tax. A fee line whose fee setting has no tax rate carries 0% (decision 2).
- `amount = taxable + cgst + sgst + igst + cess`. A zero-rated item (a tax rate of 0 and 0) gives zero tax
  and is allowed; a missing tax rate or HSN/SAC is refused, never defaulted.
- Bill: the sums of the lines; `net` = sum of amounts; `total = round_total(net, billing.rounding)` (the
  nearest rupee, an exact half to the even rupee); `round_off = total − net`, printed when not zero.
  2,500.50 → 2,500 and −0.50; 2,501.50 → 2,502 and +0.50 (AC-BIL-01).
- **Rates fixed at billing**: rate, tax percentages, HSN/SAC, names and the corporate discount name are
  copied onto the line at save; a later master, setting or rate change never alters a saved, cancelled or
  reprinted bill. **Prints read stored amounts only**, for every bill, new or migrated (REQ-PRT-007): there is one
  place where money is computed, the save.

**Discounts (PRD req. 8; REQ-PRC-011 limit only, BR-PRC-028 limit only, BR-BIL-066, D-28).** A line has at
most one discount: a manual percent or amount, or a corporate discount chosen from the master (its
percentage applied to the line's gross; its name printed). A manual discount's effective percent
(`discount / gross × 100`) must not exceed the user's limit (`access.discount_limit`, the highest of the
user's roles of `procedures.discount_limit_percent`; no value means 0): otherwise 422
`discount_over_limit` with the message "Your discount limit is 10%." (the limit stated, never the patient's
data). A corporate discount at its master percentage is allowed for any user who may bill (BR-PRC-028
limits only what goes above it); F-12 adds the approval request. The setting moves from stage Later
(F-12) to Built (F-11); `procedures.discount_approver_roles` stays F-12's. The Master PRD default "Manager
100%" is a stored value, not code (Open architecture decision 7).

**Numbers (PRD req. 9; BR-BIL-047, BR-BIL-067; inv#17).** A bill takes `next_number(key="bill.<category
code>", branch_id=bill.branch_id)` in the bill's transaction, after every check, so a refused or failed
save uses no number; a payment receipt and a refund note take `next_number(key="receipt")`; the day close
takes none. The bill categories "Consultation" and "Procedure" become **locked values** of the bill
categories master with system codes and codes `consultation` and `procedure` (Open architecture decision
3); `ensure_system_values` gives each organisation both and calls the master's `on_activate`, so every
active branch holds their series (`ensure_bill_series`). A category that is renamed keeps its code and
series; F-15's `pharmacy` and its series switch stay F-15's.

**Payments, allocation and on account (PRD req. 10, 11; REQ-BIL-002, REQ-BIL-003, D-20).**
- `POST /billing/payments {patient_id, modes: [{payment_mode_id, amount, reference}], allocations:
  [{bill_id, amount}], note}`: active clinic branch → the day lock, shared, for today (*Day close*; 409
  `day_closed`) → the patient locked (`lock_patients`; 409 `patient_closed`) → the bills to allocate locked
  `FOR UPDATE` in id order (`bills_for_write`; each the patient's, at the branch, not cancelled; 404
  otherwise) → each mode active (Cash is the locked `cash` value), the amount positive, a reference
  required where the mode's `needs_reference` is on (422 `required`) → `rules.allocation_check`: each
  allocation positive, not above the bill's balance (409 `allocation_over_balance`), their sum not above the
  payment (409 `allocation_over_payment`) → insert the payment with the receipt number, its mode lines and
  allocations → each bill's `allocated_amount`, `status`, `settled_by`/`settled_at` updated under its lock
  → the ledger entries. Whatever is not allocated stays **on account** (`payment.amount −
  payment.allocated_amount`). 201 `{id, receipt_number, amount, allocated, on_account, bills: [{id,
  status, balance, version}]}`.
- **Apply on-account money later** `POST /billing/payments/{id}/allocations {version, allocations}`: the
  day lock (shared, today) → the patient → the payment row `FOR UPDATE` (`check_version`) → the bills in id
  order → the same checks against the payment's on-account amount. An allocation is dated when it is made;
  collections count the payment's date, never the allocation's.
- A payment is never edited and has no cancel route (PRD req. 10); a mistake on a bill is a refund
  (requirement 15), then a cancel.
- **Status** (`rules.status_of`, held on the bill under its lock): `cancelled` when cancelled; else
  `received = allocated_amount − refunded_amount`; 0 → `unpaid`; below `total` → `part_paid`; else `paid`.
  `settled_by`/`settled_at` are set when the bill becomes Paid and cleared when it stops being Paid.
- **Outstanding** `GET /billing/outstanding?patient_id=&doctor_id=&from=&to=&page=`: unpaid and part-paid
  bills of the actor's branches with the balance, plus the on-account balance of each patient listed;
  paged by `patients.page_size`. A bill is settled from it by a payment on any later day (AC-BIL-02).

**Edit while unpaid (PRD req. 13; REQ-BIL-005, BR-BIL-046, REQ-PRT-005).** `PUT /billing/bills/{id}
{version, reason, payment_head_id?, lines}` (`billing.edit`): the patient → the bill `FOR UPDATE` →
`check_version` (409 `stale_record`) → not cancelled (409 `bill_cancelled`) → nothing allocated (409
`bill_not_editable`; `rules.edit_check`) → reason 1 to 500 characters (422 `required`) → the lines rebuilt
by the same line builder **at the bill's original date** (rate in force on `bill_date`) → insert
`bill_version` number n+1 with the full snapshot of the bill and its lines *before* the edit, the reason,
who and when → the old lines deactivated (inv#5), the new lines inserted, totals and `edited_at`,
`edited_by`, `edit_count` updated; the number never changes; the ledger posts the difference
(`bill_adjust`). The print shows "Edited on <date>". A consultation bill's lines are edited the same way
(registration and consultation lines only).

**Cancel (PRD req. 14; REQ-BIL-005, BR-BIL-046, AC-BIL-03).** `POST /billing/bills/{id}/cancel {version,
reason}` (`billing.cancel`): reason 1 to 500 characters (422 `required`, before anything else, so a cancel
without a reason never reaches the bill) → the day lock, shared, for today (409 `day_closed`) → the bill
`FOR UPDATE`, `check_version` → `rules.cancel_check`: `billing.cancel_window` (`same_day`: the bill's date
is today on the branch's calendar; 409 `cancel_window_passed`; an unknown window value raises, never
guessed), nothing received (`allocated − refunded = 0`; 409 `bill_has_payments`: refund first) → `status
= cancelled` with reason, who and when (`ck_bill_cancelled_together`) → an audit event `cancel` on table
`bill` (the §10.2.4 "Bill cancelled" activity type, reason masked) → the ledger reverses the bill. The
bill keeps its number, lines, payments' history and refunds; it is listed with the Cancelled filter and
prints CANCELLED with the reason and date. A cancelled bill frees its visit for a new consultation bill
(the partial index excludes cancelled bills).

**Refunds (PRD req. 15; REQ-BIL-005; PO decision 5; §10.1.7).** `POST /billing/bills/{id}/refunds {amount,
payment_mode_id, reference, reason}` (`billing.refunds.approve`; there is no request-and-wait step): reason
required → the day lock, shared, today → the bill `FOR UPDATE` → not cancelled → `rules.refund_check`:
the amount positive and not above `allocated − refunded` (409 `refund_over_received`), the bill's date
within `billing.refund_limit_days` of today (empty: no limit; 409 `refund_window_passed`) → insert the
refund with a number from the receipt series, `approved_by` = the user → the bill's `refunded_amount` and
status → the ledger. Because the check and the update happen under the bill's row lock, two simultaneous
refunds can never return more than was received. A refund of everything received leaves the bill Unpaid
for a cancel by the cancel right; a part refund leaves a balance due (Open architecture decision 8).

**Day close and the day lock (PRD req. 17; REQ-BIL-006; PO decision 6; §10.1.7).**
- **The day lock** (`daylock.py`): a transaction-level PostgreSQL advisory lock on a 64-bit key built from
  the branch id and the day's ordinal. Every payment, allocation, refund, expense and cancel dated to a day
  takes it **shared** and then checks that the day has no active close (409 `day_closed`, "This day is
  closed. An administrator can reopen it."); a close or a reopen takes it **exclusive**. So a close waits
  for writes in flight, and a write that waited sees the close. A payment, refund, expense or cancel is
  always dated today (the branch's date); nothing is back-dated.
- **Expenses**: `POST /billing/expenses {expense_head_id, amount, payment_mode_id, note}` (`billing.expenses`;
  dated today), edit `PUT /billing/expenses/{id} {version, ...}` and remove `POST
  /billing/expenses/{id}/deactivate {version, reason}` while the day is open (inv#5; Open architecture
  decision 15). Heads come from the new simple master **Expense heads** (`expense-heads`, Billing group;
  name, code, `type` text; managed with `masters.manage`, picked through `active_options`); F-22 loads
  `tbl_ExpenseHead`.
- **The day's figures** `GET /billing/day-close?date=` (`billing.view`): for the actor's active branch and
  the date: opening cash (entered, or carried: the counted cash of the latest active close before the date;
  0 when there is none), collections by payment mode (the mode lines of payments dated that day), refunds
  by mode, expenses by head and by mode, expected cash (`opening + cash collected − cash refunds − cash
  expenses`, Cash being the locked mode), the day's transactions (payments, refunds, cancels and expenses
  with times, numbers and amounts: the branch's day-wise list of REQ-BIL-006), the active close if any and
  the earlier closes of that date (history).
- **Close** `POST /billing/day-close {date, opening_cash?, counted_cash, difference_reason?}`
  (`billing.dayclose`): the date is today or an earlier day → the day lock exclusive → no active close of
  the branch and date (409 `day_already_closed`) → no earlier day of the branch with money activity and no
  active close (409 `earlier_day_open`, naming the date; Open architecture decision 11) → opening cash
  required when `billing.opening_cash_entry` is on (422 `required`), else carried → the figures recomputed
  under the lock → a reason (1 to 500) when `counted − expected ≠ 0` (422 `required`) → insert
  `day_close` (`status = closed`) with every figure stored (`by_mode` JSONB of decimal strings) for the
  print. A day with no payments closes as a zero day.
- **Reopen** `POST /billing/day-close/{id}/reopen {version, reason}` (`billing.dayclose.reopen`,
  administrator by default): reason required → exclusive day lock → the close `FOR UPDATE`,
  `check_version`, active → `status = reopened` with reason, who and when; the row stays as history; the
  next close inserts a new row. Audited by the hook (reason masked).

**Prints (PRD req. 16, 18, 19; REQ-PRT-002 to 008, AC-BIL-04; REQ-PRT-001 deferred; Open architecture
decision 1).** The Product Owner will choose the server PDF engine after phase 2. Until then every F-11
print is a **browser print page**: the server builds the print data from stored values and records the
copy; the screen renders it with the shared `PrintSheet` and the browser prints it; "download" is the
browser's Save as PDF. When the engine is chosen, it takes these layouts and the same print data over;
the print data route and the print record stay.
- `POST /billing/prints {kind, id, purpose}` (`billing.print`; `kind` in `consultation_bill`,
  `procedure_bill`, `consolidated_bill`, `receipt`, `refund_note`, `day_close`; `purpose` `print` or
  `download`): the document scoped (404 otherwise; the consolidated bill's `id` is the visit's) →
  `printlog.record_print` (copy number under the document's advisory lock; copy 1 is the original, every
  later copy, printed or downloaded, is marked **DUPLICATE**: Open architecture decision 9) →
  `billing.prints.<kind>` builds the print data from stored values → commit → JSON with
  `Cache-Control: no-store`. A POST, not a GET, so a browser prefetch never records a copy. The screen
  opens the print page `/reception/billing/print/:kind/:id?copy=n` with that data and calls the browser's
  print; for a download the page says "Choose Save as PDF". Opening the print page is the copy, whether
  or not the dialog is completed. Viewing a bill on its Bill page is not a copy.
- **Header** from `printing.print_header` (logo through the existing signed file link, clinic name,
  header lines, branch address, phone, email, GSTIN; `org.clinic_type` under the name) and **footer** from
  `printing.footer_texts` (declaration and terms), "This is a computer-generated document.", and prepared
  by (the bill's creator and time), billed by and on (the last saver and time), settled by and on
  (`settled_by`/`settled_at`) with times in the branch's zone (REQ-PRT-006). Nothing is written into a
  page (REQ-PRT-002).
- **Paper** per print from `printing.paper_size(<kind>)`: `PrintSheet paper="A4|A5"` and the `@page`
  rules in `theme.css`, as the OP slip and the case sheet (REQ-PRT-003). Page x of y through the `@page`
  margin boxes F-09 added (Chromium browsers).
- **Marks**: DUPLICATE on a copy after the first; CANCELLED with the reason and date on a cancelled bill (a
  cancelled bill printed for the first time shows CANCELLED only); "Edited on <date>" on an edited bill
  (REQ-PRT-005); drawn by a new shared part `PrintMark`.
- **Amounts**: line amounts to the paisa, the round-off line when not zero, the total to the rupee and in
  words (`rules.amount_in_words` on the server, Indian numbering, sent as text) (REQ-PRT-004). The page
  formats the server's decimal strings and adds nothing up.
- **Layouts**, every field of §10.1 in its order (AC-BIL-04): *Consultation bill* (§10.1.1; title "OP /
  CONSULTATION BILL"; patient; visit: OP number, bill number, date, department, doctor, consultation type
  (the visit type); charges; tax with CGST and SGST percentages and amounts and total GST; cess only when a
  line carries it; total and words; payment: each mode with its amount, or Unpaid with the part paid;
  footer; added: SAC code, round-off, balance due, the patient's next Scheduled appointment at the branch if
  booked). The OP ticket fields are this print's, so it replaces the OP slip for a billed visit (Open
  architecture decision 10). *Procedure bill* (§10.1.2; lines with serial, treatment with HSN/SAC, comments,
  type, rate, discount, rate after discount, GST %, GST amount, total; totals: total rate, total discount,
  non-taxable amount (lines at 0%), taxable amount, CGST, SGST, total GST, cess when present, final amount,
  words; added: journey name per line, corporate discount name, payments received with mode, balance due;
  "session n of m" and the package reference come with F-12 and F-13). *Consolidated bill* (§10.1.4; from
  the visit's bills that are not cancelled; consultation block, procedures block with journey names, the
  pharmacy block empty until F-15; total to pay in figures and words; declaration and terms; no number is
  taken and no row is written except the print record). *Receipt* (§10.1.5; receipt number, date,
  "Received with thanks the sum of Rupees ... Only", patient name, address, contact, the bills settled with
  the amount applied to each, mode and reference, amount in figures, the balance after the payment and the
  on-account amount). *Refund note* (§10.1.7; refund number, date, the original bill number and date,
  amount in figures and words, reason, mode, approved by). *Day close* (§10.1.7; opening cash, collections
  by mode, refunds, expenses by head, expected and counted cash, difference and reason, closed by and at;
  a reopened close prints REOPENED with the reopen reason).
- **Migrated bills** (PRD req. 19; REQ-PRT-007): the bill tables carry the legacy trace, `origin`, cess and
  every stored amount and snapshot; a migrated bill prints from them like any bill (there is no recompute
  path). F-22 loads them; F-11 builds no loader.
- **Later**: the F-09 case sheet and the F-12, F-13 and F-15 prints stay browser pages on the same pattern
  until the engine is chosen; F-24's WhatsApp sharing needs the engine.

**Patient ledger (PRD Must include; F-06 note).** `patient_ledger.entry_kind` widens to `opening_balance`,
`bill`, `bill_adjust`, `bill_cancel`, `payment`, `refund`, with nullable `bill_id`, `payment_id`,
`refund_id` (exactly the one its kind needs, check). Amounts are positive when the patient owes: a bill
+total, an edit ± the difference, a cancel −total, a payment −amount, a refund +amount. The ledger is a
posting of the bill, payment and refund rows in the same transaction, never their authority; the patient's
balance shown with the outstanding list is computed from the bills and payments, and a test reconciles the
two (opening balance + ledger = outstanding − on account). F-06's opening-balance index and read stay.

**Payment head (Open architecture decision 5).** `bill.payment_head_id` (a department with
`is_payment_head`), required at a bill save while `billing.payment_head_required` is on (422 `required`),
as the setting's text ("A bill cannot be saved without a payment head") and the Payment-head-wise report
(§10.2.1: bill rows with the head) put it on the bill.

**Audit and privacy (PRD req. 21; inv#6, inv#18, inv#21).** Every new table is audited by the session hook
in the write's transaction. Masked through `__audit_masked__`: `bill.cancel_reason`, `bill_line.comment`,
`bill_version.reason` and `snapshot`, `payment.note`, `payment_mode_line.reference`, `refund.reason` and
`reference`, `expense.note` and `deactivate_reason`, `day_close.difference_reason` and `reopen_reason`.
`audit/activity.py` gains the table labels and one activity type, "Document printed" (action `insert` on
`document_print`); the existing "Bill edited" and "Bill cancelled" types start showing rows. A print
writes who, what (kind and record id) and when, never a value from the bill (REQ-PRT-008). Patient
names, phone numbers and notes never reach a log or an error body; errors name the field; the print data
holds them and is sent only in the answer (`no-store`).

**Screens (PRD req. 22; prototype `PAGES.billing`, `billHTML`/`bill-print`, `ACT.settle`, `ACT.cancelBill`,
`ACT.editBill`, `PAGES.dayclose`).** A menu group "Money" with three entries; every action rendered only
when the user holds its permission and the server's `can` flags allow it; loading, empty and error states
on every data view; labelled, keyboard-reachable controls (inv#13).
1. **Reception › Billing** `/reception/billing` (menu "Billing", icon `bill`, `billing.view`): tabs **To
   bill** (today's visits at the branch with charges due and their bills; "Create consultation bill",
   "New procedure bill"), **Today**, **Outstanding** (filters patient, doctor, date; the on-account
   balance), **All** (filters; category and Cancelled filters); the aside "Today by payment mode" with
   Collected and a link to Day close.
2. **New procedure bill** `/reception/billing/new?visit=`: the visit and patient, lines with procedure
   (search), journey, quantity, inclusive or exclusive entry, discount (percent, amount or corporate),
   comment; live totals computed by the server (`POST /billing/bills/preview`, no write), payment head where
   required; Save and print.
3. **Bill** `/reception/billing/bills/:billId`: header, lines, totals with the round-off and words, status,
   payments applied, refunds, versions; **Print**, **Download**, **Take payment**, **Edit** (while unpaid,
   reason required), **Cancel** (reason required), **Refund** (dialog: amount, mode, reference, reason).
   Print and Download open the print page.
4. **Reception › Payments** `/reception/payments` (`billing.view`; take with `billing.collect`): find the
   patient, the outstanding bills with balances, mode lines with references, allocation per bill (filled
   oldest first, editable), the on-account rest; Save shows the receipt with Print and Download; today's
   payments and refunds lists; apply on-account money.
5. **Patient bills** `/reception/patients/:patientId/bills`: the patient's bills, payments and refunds with
   status and balance, each printable and downloadable (REQ-BIL-004), linked from F-06's patient summary.
6. **Reception › Day close** `/reception/day-close` (`billing.view`; close with `billing.dayclose`):
   expenses of the day (add, edit, remove while open), collections by mode, refunds, opening cash (entered
   or carried), expected cash, counted cash, difference and reason, **Close the day**; a closed day shows
   its badge, **Print**, **Reopen** (administrator, reason) and the earlier closes; the day's transaction
   list.

F-06 changes: `ReceptionDialogs.tsx` and `AppointmentsPage.tsx`, after a visit opens or a patient
arrives, offer **Create consultation bill** (and print it) where the visit has charges due; the browser OP
slip stays for a visit without a bill (decision 10). New shared parts, added to the gallery `/dev/ui`,
`components.test.tsx` and `look.test.ts` first (inv#13): `MoneyInput` (an amount field that keeps the
decimal string), `TotalsBox` (money lines with a total, the round-off and the words), `PrintActions` (Print
and Download, which record the copy and open the print page), `PrintMark` (the DUPLICATE, CANCELLED and
REOPENED marks). `PrintSheet`, `SheetHeader` and `SheetSection` are reused for every print. The look goes
into `theme.css` only.

**Differences from the prototype, for the Product Owner's approval with this plan.** The screens F-11
builds: Billing (To bill, Today, Outstanding, All), New procedure bill, Bill, Payments, Patient bills, Day
close, and the six print pages, which replace the prototype's `bill-print` modal.

| # | Prototype | F-11 | Reason |
|---|---|---|---|
| P1 | One page "Invoices and payments" (Today, Outstanding, All) holding settle, view, edit and cancel | Billing (with a **To bill** tab), a Bill page, a separate Payments page, Day close; menu group "Money" with three entries | PRD req. 22 names Billing, Payments and Day close; a bill needs its own page for versions, payments and refunds |
| P2 | No screen creates a bill | Consultation bill from the visit in one action; New procedure bill | PRD req. 2, 3 |
| P3 | Type filter Consultation, Procedure, Medicine | Bill categories from the master (Consultation, Procedure; Pharmacy with F-15) | REQ-RPT-005, inv#9 |
| P4 | Settle: one amount and one mode per bill | One payment with several modes and references, allocated across bills, the rest on account; a receipt | REQ-BIL-002, D-20, PRD req. 10 |
| P5 | "View / print" modal printed by the browser; "Download PDF" asks for Save as PDF | A print page per document from the server's stored print data, printed by the browser (download through Save as PDF, as the prototype); DUPLICATE on later copies; each copy recorded and audited | REQ-PRT-002 to 008; the server PDF engine (REQ-PRT-001) after phase 2 (decision 1) |
| P6 | One generic "BILL / RECEIPT" layout marked "Original" | The §10.1 layout of each bill type, receipt, refund note and day close; no "Original" word, DUPLICATE on copies | AC-BIL-04, §10.1 |
| P7 | Edit issues a corrected bill with a new number and cancels the original | Edit in place while unpaid, with a reason; the earlier versions kept; the number unchanged; "Edited on" printed | PRD req. 13, REQ-PRT-005 |
| P8 | Reception cancels or edits with a manager's PIN | Rights per user: cancel by the cancel right (Manager, Admin), edit by the edit right; no shared PIN | PRD req. 14, 20; rights belong to named users |
| P9 | Cancel and refund in one step | Refund first by the approve-refunds right, then cancel | PRD req. 14, 15 |
| P10 | Fixed list of cancel and edit reasons | A required free-text reason | PRD req. 13, 14 ("a reason") |
| P11 | WhatsApp button on the bill | Not built | REQ-BIL-007 deferred to F-24 |
| P12 | Day close: opening cash from a setting value | Entered on the close where `billing.opening_cash_entry` is on, else carried from the previous close | PRD req. 17 |
| P13 | A closed day: "new expenses go to tomorrow" | Payments, refunds, expenses and cancels for a closed day refused; an administrator reopens with a reason; earlier closes kept | PO decision 6 |
| P14 | Cash refunds and returns include pharmacy returns | Bill refunds only | Returns are F-15's |
| P15 | Closing prints the summary automatically | A Print button on the closed day (print page) | A print is an explicit, recorded and audited act (REQ-PRT-008) |
| P16 | "replaces" / "replaced by" lines on bills | Not built | No replacement bills (P7) |
| P17 | Expense rows with "Paid by" mode, Edit and Remove | Kept: mode, edit and remove (deactivate) while the day is open | Decision 15; the expected cash needs the mode |
| P18 | No patient bill history | Patient bills page | REQ-BIL-004 |

All names, numbers and amounts on screens, in tests and in screenshots are invented (inv#8).

**Task plan outline (for `task-plan`).** Eight tasks; the Master PRD's F-11-T01 to T08 map as shown. Two
lanes for three stretches where the files are disjoint.

| Task | Work (Master PRD task) | Main files | Needs |
|---|---|---|---|
| T1 | Schema and the one migration; permissions; settings stages and the four fee tax settings (with the settings entry that refers to a master row); locked bill categories, payment mode flag, expense heads master; `rules.py` (all pure money rules and words); `access.py`, `daylock.py`, `ledger.py`; the `run_once` Decimal fix; the test factory; routers registered (F-11-T01, T02 rules) | `billing/models.py`, `rules.py`, `access.py`, `daylock.py`, `ledger.py`, migration, `core/permissions.py`, `core/idempotency.py`, `settings/catalogue.py`, `settings/registry.py`, `settings/service.py`, `frontend/src/features/settings/` (the master picker of a setting), `masters/catalogue.py`, `masters/models/*`, `masters/system_values.py`, `patients/models.py`, `models/registry.py`, `audit/activity.py`, `tests/billing_factory.py` | — |
| T2 | Consultation and procedure bills, the line builder, discounts, numbers, the preview, bill reads, options, visits to bill (F-11-T02) | `billing/bills.py`, `routes.py`, `schemas.py` | T1 |
| T3 | Prints: the print record (`printlog.py`, `document_print`), the print data of the consultation, procedure and consolidated bills, `POST /billing/prints`; the three print pages and `PrintMark`, `PrintActions` in the gallery (F-11-T06 part) | `billing/printlog.py`, `billing/prints.py`, `prints_router`, `frontend/src/features/billing/prints/` (three pages), `components/ui/PrintMark.tsx`, `PrintActions.tsx`, gallery, `theme.css` (marks) | T1 (uses factory-made bills) |
| T4 | Payments, mode lines, allocations, on account, statuses, outstanding, patient history, refunds; receipt and refund note print data and pages (F-11-T03, T06 part) | `billing/payments.py`, `refunds.py`, their routers and schemas, two print pages | T2, T3 |
| T5 | Edit while unpaid with versions; cancel (F-11-T04) | `billing/changes.py`, `changes_router`, schemas | T2 |
| T6 | Expenses, day figures and transactions, close, reopen, the lock refusals across payments, refunds, expenses and cancels; day close print data and page; invented billing data (F-11-T05, T06 part) | `billing/dayclose.py`, `dayclose_router`, the day close print page, `devdata/synthetic.py` | T4, T5 |
| T7 | Screens (Billing, New procedure bill, Bill, Payments, Patient bills, Day close), `MoneyInput`, `TotalsBox`, F-06 dialog changes; Vitest; desktop browser test and screenshots (F-11-T07) | `frontend/src/features/billing/*` except `prints/`, shared parts, menu, App, reception dialogs | T6 |
| T8 | Acceptance and adversarial sweep: AC-BIL-01 to 05 end to end, concurrency (two sessions), route-table isolation, ledger reconciliation, print order of every §10.1 block (F-11-T08) | `tests/test_billing_acceptance.py`, `test_isolation_billing.py`, `test_billing_concurrency.py` | T6 |

Stretches: T1 → (T2 ∥ T3) → (T4 ∥ T5) → T6 → (T7 ∥ T8). T2 and T3, T4 and T5, T7 and T8 have disjoint
files and own routers; T1 holds the only migration and every shared declaration.

**Deferred and known items.** Refunding or moving on-account money that is on no bill, and a payment
cancel, are not built (PRD req. 10, 15 name refunds against a bill only); a wrong on-account payment is
applied to a later bill. Changing a payment mode after the fact (§10.2.1 Day-wise) and every report are
F-20. "Session n of m" and the package reference on procedure lines come with F-12 and F-13.

## Reuse

| Need | Reused | Notes |
|---|---|---|
| Organisation and branch scoping | `core/scoping.scoped` | Every new table `BranchScoped` except `expense_head` (`OrgScoped` simple list) (inv#2) |
| Access rules | `core/permissions.require`, `require_any`; `PERMISSIONS`, `DEFAULT_ROLES`, `MODULE_TITLES`; `sync-permissions` | Ten new codes (Contracts) |
| Shared columns, legacy trace, money types | `models/base.CoreColumns`, `BranchScoped`, `LegacyTrace`, `Money`, `Rate`, `Quantity` | inv#10, inv#14 |
| Repeated submissions, outdated copies | `core/idempotency.run_once` (callable status code for "the existing consultation bill"), `core/versioning.check_version` | inv#11; one fix to `run_once` (decision 13) |
| Audit and masking | The session hook; `__audit_masked__`; `audit.service.record_event` for the cancel event; `audit/activity.py` types | inv#6, inv#18 |
| Branch, patient locks, open checks, today | `patients.service.active_clinic_branch`, `lock_patients`, `check_open`, `branch_today`, `branch_zone`, `clinic_patients`, `page_size`; `PlainText` | No rule copied |
| The charges due | `Visit.registration_fee_due`, `consultation_fee_due` (written by `patients/rules.charges_due`) | Read, never recomputed (PRD req. 2) |
| Procedure rates, masters, pickers | `masters.treatments.rate_on`; `masters.service.active_options` (tax rates valid today, cess rule applied); the masters framework for the Expense heads list and the three new master fields | inv#19, inv#20 |
| Locked values | `masters/system_values.ensure_system_values` | Extended to set a required code and call `on_activate` |
| Number series | `settings/numbering.next_number`, `ensure_series`, `masters/billing.ensure_bill_series`, `ensure_bill_series_for_branch` | inv#17; no series code changes |
| Settings | `settings.service.get_setting` (role scope from `user_id`) | inv#16 |
| Print header, paper, footer | `settings.printing.print_header`, `paper_size`, `footer_texts` | No header text in a page |
| Print pages | `PrintSheet`, `SheetHeader`, `SheetSection` and the `@page` rules in `theme.css` (the OP slip and case sheet pattern) | Every F-11 print until the server engine (decision 1) |
| Journeys | `journeys.access.enabled`; the F-09 Active-journey query; F-10's start route on the screen | No F-10 change |
| Logo | `files` signed link (`GET /files/{id}/link`) | As the OP slip shows it |
| Invented data | `devdata/synthetic.Synthetic` | `Synthetic.billing(...)`: bills, payments, refunds, expenses, closes |
| Screens | `Card`, `Badge`, `Button`, `Dialog`, `Select`, `TextField`, `DataTable`, `States`, `Detail` (`AmountRow`, `SummaryBox`), `Tabs`, `FilterBar`, `Pager`, `StatCard`, `VersionList`, `Note`; `idempotency.ts` | New `MoneyInput`, `TotalsBox`, `PrintActions`, `PrintMark` in the gallery first |

Considered and not built:
- One bill per visit holding every charge (REQ-BIL-008 read literally): the Product Owner chose separate
  bill types with a consolidated print (PRD decision log).
- Computing totals at print time: rejected; prints read stored amounts, so a migrated bill and a new one
  follow one path (REQ-PRT-007).
- A payment status derived on every read from allocations: rejected; the status is held on the bill under
  its lock, so lists and the outstanding filter use an index.
- Counting earlier prints from `audit_log` for DUPLICATE: rejected; the audit log is change history, not
  a business authority; `document_print` is the counter and is itself audited.
- A `printed_count` column on each document: rejected; every update bumps `version` and would turn an
  open edit into a stale copy.
- Reusing F-14's `pharmacy/rules.py`: not on `develop`; F-11 keeps its own rules (decision 14).
- A number-to-words library (`num2words`): not needed; Indian numbering to crores is a short pure
  function with unit tests.
- A request-and-approve flow for refunds or discounts: the Product Owner chose rights (PRD decisions);
  F-12 builds the discount approval.

**Build / Reuse / Buy — the server-side PDF print engine (REQ-PRT-001). Deferred: the Product Owner
decides the engine after phase 2 (2026-12-21, Open architecture decision 1); F-11 builds no engine and
adds no dependency, and prints through browser print pages (reuse of `PrintSheet`). The comparison below
is kept as the record for that later decision.** A nontrivial new capability:
every print produced on the server as a PDF from a template, A4 or A5 per print, header and footer from
the print settings, DUPLICATE and CANCELLED marks, the amount in words, and later the case sheet's page x
of y and the pharmacy A5 bill. Nothing in the project produces a PDF today (`PrintSheet` is a browser
print). Installed in the API's environment (`backend/.venv`, checked on 2026-12-21 with `pip list`): no
PDF or template library (no WeasyPrint, Jinja2, ReportLab or Playwright for Python); Pillow 13.0.0 is
installed. The development machine has no Pango, GTK or MSYS2 (`C:\msys64` absent; no `libpango` DLL on
`PATH`). The front end's `@playwright/test` 1.65.2 is a development dependency of the browser tests only.

| Option | Capability fit | Integration effort (Windows development, Ubuntu production) | Licence and cost | Maintenance and security | Deployment and lock-in |
|---|---|---|---|---|---|
| **Internal build** (write PDF objects directly) | Poor: text layout, tables, fonts and page breaks would be rebuilt | Very high | None | Our own PDF writer to maintain | None |
| **WeasyPrint 70.0 with Jinja2 3.1.6** (HTML and CSS templates to PDF) | Strong: HTML tables and CSS for the §10.1 layouts; `@page` size A4 or A5, page margin boxes and page counters for headers, footers and page x of y; a watermark is CSS | Python wheel `py3-none-any`; **needs Pango**: on Windows MSYS2 with `mingw-w64-ucrt-x86_64-pango` and `WEASYPRINT_DLL_DIRECTORIES`; on Ubuntu `libpango-1.0-0 libharfbuzz0b libpangoft2-1.0-0 libharfbuzz-subset0` (CI step and Dockerfile `apt-get`) | BSD (both); no cost | Active (70.0 uploaded 2026-09-08); WeasyPrint's own security advice: untrusted HTML can reach `file://` and slow rendering, mitigated by a URL fetcher that refuses all but our assets, our own templates and CSS, and escaped values | Plain HTML and CSS templates; another HTML-to-PDF renderer could take them; about eight small pure-Python dependencies plus the system Pango |
| **ReportLab 5.1.3** (Python drawing and Platypus flowables) | Good for fixed tables; layouts are Python code, not templates; page x of y needs a two-pass canvas; watermark by canvas drawing | Pure Python wheel `py3-none-any`, needs only Pillow (≥ 13.0.0, already installed) and `charset-normalizer`: no system library on Windows or Ubuntu | BSD; no cost (the commercial RML tools are not needed) | Active (5.1.3 uploaded 2026-12-01); paragraph mark-up must be escaped; no URL fetching | Layouts tied to ReportLab's API; moving away rewrites every print |
| **Headless Chromium through Playwright 1.66.1** (HTML to PDF with the browser) | Strong HTML and CSS fidelity, like the screen | Python package plus a downloaded Chromium (`playwright install --with-deps chromium`) on every machine and in the API image; a browser process per render | Apache-2.0; no cost | Active (1.66.1 uploaded 2026-12-18); a full browser in the API process tree is a large attack and memory surface | Heavy image and start-up; browser updates with every release |

Sources (all read on 2026-12-21): WeasyPrint on PyPI, `https://pypi.org/pypi/weasyprint/70.0/json`
(version, upload 2026-09-08, BSD, dependencies `pydyf`, `cffi`, `tinyhtml5`, `tinycss2`, `cssselect2`,
`Pyphen`, `Pillow>=9.1.0`, `fonttools[woff]`); WeasyPrint installation and security,
`https://doc.courtbouillon.org/weasyprint/stable/first_steps.html` (Windows MSYS2 Pango steps,
`WEASYPRINT_DLL_DIRECTORIES`, the Ubuntu packages, the Security section on `file://`, long renderings and
the custom URL fetcher); WeasyPrint API, `https://doc.courtbouillon.org/weasyprint/stable/api_reference.html`
(page size, page margin boxes, page-based counters, `url_fetcher`); Jinja2 on PyPI,
`https://pypi.org/pypi/jinja2/3.1.6/json` (upload 2025-03-05, BSD, `MarkupSafe>=2.0`); ReportLab on PyPI,
`https://pypi.org/pypi/reportlab/5.1.3/json` (upload 2026-12-01, BSD, `py3-none-any` wheel, `pillow>=13.0.0`,
`charset-normalizer`); Playwright on PyPI, `https://pypi.org/pypi/playwright/1.66.1/json` (upload
2026-12-18, Apache-2.0) and `https://playwright.dev/python/docs/browsers` (`playwright install
--with-deps chromium`, Linux system dependencies). `pip index versions` from the venv on 2026-12-21:
weasyprint 70.0, jinja2 3.1.6, reportlab 5.1.3, playwright 1.66.1, pypdf 7.4.2.

**Recommendation recorded for the later decision (deferred, not built in F-11): WeasyPrint with Jinja2.**
The prints are documents whose acceptance is "every field of §10.1 in its order" (AC-BIL-04); HTML
templates with one CSS file state that order directly and carry A4, A5 and page x of y in CSS, and F-11's
print pages (HTML with `theme.css`) translate to them almost one to one. Its cost is the system library
(Pango on Windows through MSYS2, two `apt` lines in CI and the image) and a restricted URL fetcher.
**ReportLab is the materially different viable option** (no system library; layouts as Python code). The
headless-browser option and an internal build are rejected. The facts above are dated 2026-12-21 and are
re-checked when the Product Owner takes the decision after phase 2. Until then the reuse is `PrintSheet`.

## Contracts / schema / data changes

**Migration** `f_11_billing` (one Alembic revision, `down_revision = "5b2e9c7d4a1f"`, the `develop` head,
inv#4). No data is written by the migration (locked values and series are created by
`ensure_system_values` in `bootstrap`, `sync-permissions` and `seed-synthetic`, inv#8). Table names follow
Master PRD §12 4.13 (`bill`, `bill_line`, `payment`, `payment_allocation`, `refund`, `day_close`,
`expense_head`, `expense`); F-11 adds `bill_version`, `payment_mode_line` and `document_print`, which the
Master PRD version at Verify records. Every table has the shared columns, `version`, `branch_id` (except
the organisation-wide `expense_head`) and the legacy trace with its unique index (inv#14); times are UTC;
money numeric(12,2), rates and percentages numeric(7,3), quantities numeric(12,3) (inv#10); every foreign
key `ON DELETE RESTRICT`.

1. `bill`: `patient_id` FK not null; `visit_id` FK (nullable only for `origin = 'migration'`, check);
   `bill_category_id` FK not null; `kind` varchar(20) check in (`consultation`, `procedure`, `pharmacy`,
   `package`, `other`); `bill_number` varchar(30) not null; `bill_date` date not null; `billed_at`
   timestamptz not null; `doctor_id` FK, `department_id` FK (nullable for migration); `payment_head_id` FK
   `department`; `gross`, `discount`, `taxable`, `cgst`, `sgst`, `igst`, `cess`, `net`, `round_off`, `total`
   numeric(12,2) not null; `allocated_amount`, `refunded_amount` numeric(12,2) not null default 0; `status`
   varchar(20) check in (`unpaid`, `part_paid`, `paid`, `cancelled`); `settled_by` FK `app_user`,
   `settled_at`; `edited_by`, `edited_at`, `edit_count` integer not null default 0; `cancel_reason`
   varchar(500), `cancelled_by`, `cancelled_at` (all three set exactly when `status = 'cancelled'`, check);
   `origin` varchar(20) check in (`clinic`, `migration`). Checks: amounts ≥ 0 except `round_off`;
   `origin = 'migration' OR total = net + round_off`; `refunded_amount <= allocated_amount`;
   `allocated_amount - refunded_amount <= total`. Unique (`branch_id`, `bill_number`); unique partial
   `uq_bill_consultation_visit` (`visit_id`) `WHERE kind = 'consultation' AND status <> 'cancelled' AND
   is_active`; indexes (`patient_id`, `bill_date`), (`branch_id`, `bill_date`), (`visit_id`), partial
   (`branch_id`, `bill_date`) `WHERE status IN ('unpaid', 'part_paid')`. Source: `Tbl_PatientBills`
   (9.14.6).
2. `bill_line`: `bill_id` FK not null; `line_no` integer ≥ 1; `item_kind` varchar(20) check in
   (`registration`, `consultation`, `procedure`, `package`, `medicine`); `procedure_master_id` FK;
   `doctor_id` FK (fee lines); `item_name` varchar(150) not null; `hsn_sac` varchar(20); `clinical_type`
   varchar(20); `tax_rate_id` FK; `cgst_pct`, `sgst_pct`, `igst_pct`, `cess_pct` numeric(7,3) not null
   default 0; `entry_mode` varchar(10) check in (`exclusive`, `inclusive`); `rate` numeric(12,2);
   `quantity` numeric(12,3) check > 0; `gross`, `discount`, `taxable`, `cgst`, `sgst`, `igst`, `cess`,
   `amount` numeric(12,2) not null; `discount_pct` numeric(7,3); `corporate_discount_id` FK,
   `corporate_discount_name` varchar(150); `comment` varchar(500); `journey_id` FK `treatment_journey`.
   Checks: `discount <= gross`; `amount = taxable + cgst + sgst + igst + cess`; percentages 0 to 100.
   Indexes (`bill_id`), (`journey_id`), (`procedure_master_id`). Source: 9.14.5, 9.14.6.
3. `bill_version`: `bill_id` FK not null; `number` integer ≥ 1; `snapshot` JSONB not null (the bill and
   its lines before the edit, amounts as decimal strings); `reason` varchar(500) not null. Unique
   (`bill_id`, `number`). Append-only.
4. `payment`: `patient_id` FK not null; `receipt_number` varchar(30) not null; `paid_at` timestamptz not
   null; `paid_on` date not null (the branch's date); `amount` numeric(12,2) check > 0;
   `allocated_amount` numeric(12,2) not null default 0, check `<= amount`; `note` varchar(500); `origin`
   (`clinic`, `migration`). Unique (`branch_id`, `receipt_number`); indexes (`patient_id`), (`branch_id`,
   `paid_on`). Source: `Tbl_PaymentDetails` BillSettle and PaymentEntry (9.14.8).
5. `payment_mode_line`: `payment_id` FK not null; `payment_mode_id` FK not null; `amount` > 0;
   `reference` varchar(60). Index (`payment_id`), (`payment_mode_id`). The sum equals the payment (checked
   by the service; a test).
6. `payment_allocation`: `payment_id` FK not null; `bill_id` FK not null; `amount` > 0; `allocated_on`
   date not null. Indexes (`bill_id`), (`payment_id`).
7. `refund`: `bill_id` FK not null; `patient_id` FK not null; `refund_number` varchar(30) not null;
   `refunded_at` timestamptz, `refunded_on` date; `amount` > 0; `payment_mode_id` FK not null; `reference`
   varchar(60); `reason` varchar(500) not null; `approved_by` FK `app_user` not null. Unique (`branch_id`,
   `refund_number`); indexes (`bill_id`), (`branch_id`, `refunded_on`).
8. `expense_head`: a simple list of the masters framework (organisation; name, code, sort order,
   `system_code`; case-insensitive unique name and code) plus `type` varchar(60). Source:
   `tbl_ExpenseHead` (9.13.12; `branchid` stays archived: heads are organisation-wide).
9. `expense`: `expense_head_id` FK not null; `spent_on` date not null; `amount` > 0; `payment_mode_id` FK
   not null; `note` varchar(500); `deactivate_reason` varchar(500) (set when `is_active` is cleared). Index
   (`branch_id`, `spent_on`).
10. `day_close`: `business_date` date not null; `status` varchar(20) check in (`closed`, `reopened`);
    `opening_cash` numeric(12,2) not null; `opening_source` check in (`entered`, `carried`);
    `collected`, `refunded`, `expenses`, `expected_cash`, `counted_cash`, `difference` numeric(12,2) not
    null; `by_mode` JSONB not null; `difference_reason` varchar(500) (required when `difference <> 0`,
    check); `reopen_reason` varchar(500), `reopened_by`, `reopened_at` (all three exactly when `reopened`,
    check). Unique partial `uq_day_close_branch_date` (`branch_id`, `business_date`) `WHERE status =
    'closed'`; index (`branch_id`, `business_date`).
11. `document_print`: `document_kind` varchar(30) check in the six F-11 kinds; `document_id` bigint not
    null; `copy_number` integer ≥ 1; `purpose` check in (`print`, `download`). Unique (`organisation_id`,
    `document_kind`, `document_id`, `copy_number`).

Changes to existing tables (same migration): `patient_ledger` — the `entry_kind` check widened (Patient
ledger), `bill_id`, `payment_id`, `refund_id` nullable FKs with a check matching the kind; `payment_mode` —
`needs_reference` boolean not null default false. `Docs/DATA_DICTIONARY.md` is regenerated (`backend/scripts/gen_data_dictionary.py`).

**Reconciling F-11's and F-14's migrations.** F-11's revision follows `5b2e9c7d4a1f`; F-14's
`332107916db9` (on its own branch) follows `17952f8a08c1`, which F-09's `5b2e9c7d4a1f` already follows, so
F-14 must be re-pointed whatever F-11 does. The rule is one linear chain with no Alembic merge revision:
**the Feature that merges second re-points its own revision's `down_revision` to the `develop` head at its
rebase** (F-14 to F-11's revision if F-11 merges first, or F-11 to `332107916db9` if F-14 does), then runs
upgrade, downgrade and upgrade again and the data dictionary test. The two migrations touch no common
table (F-14 creates the pharmacy tables and the stock adjustment reasons; F-11 the billing tables and
columns on `patient_ledger` and `payment_mode`), so re-pointing changes nothing else. CI's `alembic upgrade head` fails
on two heads, so a missed re-point cannot merge. Text conflicts in the shared declaration files
(`core/permissions.py`, `settings/catalogue.py`, `models/registry.py`, `audit/activity.py`,
`devdata/synthetic.py`, `app/main.py`) are resolved by the second Feature at its rebase.

**Settings (inv#16).** From Later stage to Built, read only through `get_setting`: `billing.cancel_window`,
`billing.refund_limit_days`, `billing.rounding`, `billing.payment_head_required`,
`billing.cess_on_new_bills`, `billing.opening_cash_entry`, `org.clinic_type`;
`procedures.discount_limit_percent` (stage F-12 → F-11, its help text unchanged). `print.paper.*`,
`print.declaration_text` and `print.terms_text` are already built and are now read.

**Four new settings (Open architecture decision 2; Product Owner 2026-12-21)**, area Billing and payments,
organisation scope, permission `admin.settings.billing`, default empty, Built (F-11):

| Key | Type | Meaning |
|---|---|---|
| `billing.consultation_fee_tax_rate` | `master_ref` to `tax-rates`, nullable | The tax rate of every consultation charge line; empty: no GST |
| `billing.consultation_fee_sac` | text, max 20, nullable | The SAC printed on the consultation charge line |
| `billing.registration_fee_tax_rate` | `master_ref` to `tax-rates`, nullable | The tax rate of every registration fee line; empty: no GST |
| `billing.registration_fee_sac` | text, max 20, nullable | The SAC printed on the registration fee line |

`master_ref` is a new setting type (F-03 change in `settings/registry.py` and `service.py`): the value is
the id of a row of the named master of the same organisation, checked on save to be active (422
`setting_invalid` otherwise) and shown on Admin › Settings as a select of the master's active rows (the
settings screen's `SettingRow` gains the select). At a bill save the stored row must still be active and
valid on the bill date (422 `fee_tax_rate_invalid`). `tests/test_settings_registry.py` covers the type's
consistency (the named master exists). `procedures.discount_approver_roles` stays Later (F-12). No
Settings switch is added (PRD req. 23).

**Permissions (inv#3; module `billing`, title "Billing and payments"; Open architecture decision 4).**

| Code | Meaning | Default roles |
|---|---|---|
| `billing.view` | Read bills, payments, refunds, the outstanding list, a patient's bills, the day's figures and closes | admin, manager, reception |
| `billing.print` | Print the bill, consolidated bill, receipt, refund note and day close (print pages; Save as PDF through the browser) | admin, manager, reception |
| `billing.create` | Create consultation and procedure bills | admin, reception |
| `billing.edit` | Edit a bill that has no payment, with a reason | admin, manager, reception |
| `billing.collect` | Take payments, allocate them and apply on-account money | admin, reception |
| `billing.cancel` | Cancel a bill with a reason within the cancel window | admin, manager |
| `billing.refunds.approve` | Record a refund against a bill (the approve-refunds right; PO decision 5) | admin, manager |
| `billing.expenses` | Record, edit and remove the day's petty expenses | admin, manager, reception |
| `billing.dayclose` | Close the day | admin, manager, reception |
| `billing.dayclose.reopen` | Reopen a closed day with a reason | admin |

Expense heads are managed through Admin › Masters with `masters.manage` like every master. §3.2's Billing
row (Admin F, Manager A, Reception F) is followed; the pharmacist's medicine billing comes with F-15.
`tests/test_roles_matrix.py`'s `SPEC_DEFAULTS` gains the ten codes.

**Routes** (prefix `/api/v1`; every error is `{error: {code, message, field, request_id, details?}}`;
amounts are decimal strings; each route has an organisation and a branch isolation case; another
organisation's or branch's record answers 404; every write takes an `Idempotency-Key`).

| Method and path | Rule | Purpose and errors |
|---|---|---|
| `GET /billing/options` | `require("billing.view")` | Bill categories, payment modes with `needs_reference`, corporate discounts, payment heads, expense heads, the user's discount limit, `payment_head_required`, `opening_cash_entry`, `journeys_enabled`, today, `can` flags |
| `GET /billing/visits` | `require("billing.view")` | `?date=&q=&page=`: visits at the active branch with charges due and their bills (To bill) |
| `POST /billing/bills/consultation` | `require("billing.create")` | `{visit_id, lines?, payment_head_id?}`; 201 new, 200 existing; 409 `no_charges_due`, `patient_closed`, `patient_inactive`, `outside_location`; 422 `tax_rate_missing`, `hsn_sac_missing`, `payment_head_required`, `invalid_value` |
| `POST /billing/bills/preview` | `require("billing.create")` | The same body as a procedure bill; the computed lines and totals; writes nothing (no key) |
| `POST /billing/bills/procedure` | `require("billing.create")` | `{visit_id, payment_head_id?, lines}`; 201; 409 `journey_not_active`, `patient_closed`; 422 `rate_missing`, `tax_rate_missing`, `hsn_sac_missing`, `discount_over_limit`, `journey_required`, `too_many`, `invalid_value`, `required` |
| `GET /billing/bills` | `require("billing.view")` | `?tab=today|all&category=&status=&patient_id=&doctor_id=&from=&to=&page=` |
| `GET /billing/bills/{id}` | `require("billing.view")` | The bill, lines, allocations, refunds, versions list, `can` flags |
| `GET /billing/bills/{id}/versions/{number}` | `require("billing.view")` | One earlier version |
| `PUT /billing/bills/{id}` | `require("billing.edit")` | `{version, reason, payment_head_id?, lines}`; 409 `stale_record`, `bill_not_editable`, `bill_cancelled`; 422 as the create |
| `POST /billing/bills/{id}/preview` | `require("billing.edit")` | `{payment_head_id?, lines}`, lines as the edit; the answer of `POST /billing/bills/preview`, built at the bill's own `bill_date` as the edit's save; writes nothing (no key); 404; 409 `bill_not_editable`, `bill_cancelled` as the edit; 422 as the create (Verify R3) |
| `POST /billing/bills/{id}/cancel` | `require("billing.cancel")` | `{version, reason}`; 409 `stale_record`, `bill_cancelled`, `cancel_window_passed`, `bill_has_payments`, `day_closed`; 422 `required` |
| `POST /billing/bills/{id}/refunds` | `require("billing.refunds.approve")` | `{amount, payment_mode_id, reference, reason}`; 201 `{id, refund_number, bill: {status, balance, version}}`; 409 `refund_over_received`, `refund_window_passed`, `bill_cancelled`, `day_closed`; 422 `required` |
| `GET /billing/outstanding` | `require("billing.view")` | Unpaid and part-paid bills and on-account balances |
| `POST /billing/payments` | `require("billing.collect")` | `{patient_id, modes, allocations, note}`; 201; 409 `allocation_over_balance`, `allocation_over_payment`, `bill_cancelled`, `day_closed`, `patient_closed`; 422 `required`, `invalid_value`, `too_many` |
| `POST /billing/payments/{id}/allocations` | `require("billing.collect")` | `{version, allocations}`; 409 `stale_record`, `allocation_over_balance`, `allocation_over_payment`, `day_closed` |
| `GET /billing/payments` | `require("billing.view")` | `?date=&patient_id=&page=` |
| `GET /billing/payments/{id}` | `require("billing.view")` | One payment with modes and allocations |
| `GET /billing/patients/{patient_id}/history` | `require("billing.view")` | Bills, payments, refunds and the on-account balance (REQ-BIL-004) |
| `POST /billing/prints` | `require("billing.print")` | `{kind, id, purpose}`; records the copy; the print data with `copy_number` (`Cache-Control: no-store`); 404; 422 `invalid_value` |
| `GET /billing/day-close` | `require("billing.view")` | `?date=`: the day's figures, transactions, expenses, the active close and the history |
| `POST /billing/expenses` | `require("billing.expenses")` | `{expense_head_id, amount, payment_mode_id, note}`; 201; 409 `day_closed` |
| `PUT /billing/expenses/{id}` | `require("billing.expenses")` | `{version, ...}`; 409 `stale_record`, `day_closed` |
| `POST /billing/expenses/{id}/deactivate` | `require("billing.expenses")` | `{version, reason}`; 409 `stale_record`, `day_closed` |
| `POST /billing/day-close` | `require("billing.dayclose")` | `{date, opening_cash?, counted_cash, difference_reason?}`; 201; 409 `day_already_closed`, `earlier_day_open`; 422 `required`, `invalid_value` (a future date) |
| `POST /billing/day-close/{id}/reopen` | `require("billing.dayclose.reopen")` | `{version, reason}`; 409 `stale_record`, `day_not_closed`; 422 `required` |

There is no `DELETE` route; a test reads the route table.

**For F-12, F-13, F-15, F-20, F-22 and F-24 (contracts F-11 leaves).** F-12 adds lines of confirmed
procedures and packages to procedure bills through the line builder (`item_kind` `package` is allowed) and
the discount approval above the limit. F-15 adds the `pharmacy` category, medicine lines and its series
switch, without changing the money columns. F-13 reads billed lines. F-20 reads `bill`, `bill_line` (with
`journey_id`: revenue by treatment), `payment_mode_line`, `refund`, `expense`, `day_close`. F-22 loads
bills, lines, payments, allocations and receipts with `origin = 'migration'`, the stored amounts, cess and
snapshots, and the counters of the receipt and bill series. The server PDF engine (after phase 2) takes
over the print pages from the same print data; F-24 sends its PDF.

**Changes to F-04 code:** `masters/catalogue.py` (bill categories' locked values `consultation`,
`procedure`; the payment mode's `needs_reference`; the Expense heads
simple list), `masters/system_values.py` (a locked value whose model requires a code gets its system code
as code, and the master's `on_activate` runs), the models. **F-06 code:** `patients/models.py`
(`LEDGER_KINDS`, three columns), `frontend/src/features/reception/ReceptionDialogs.tsx`,
`features/appointments/AppointmentsPage.tsx` (the bill action beside the slip), `PatientSummary.tsx` (a
link to the patient's bills). **F-03 code:** `settings/registry.py`, `settings/service.py` (the
`master_ref` type), `frontend/src/features/settings/` and `components/ui/SettingRow.tsx` (its select).
**Core:** `core/idempotency.py` (decision 13).

## Security implications

- **Isolation.** Every new table is scoped to the organisation and the actor's branches (inv#2); bills,
  payments and closes are written only at the actor's active clinic branch; reads cover the actor's
  branches. Another organisation's or branch's bill, payment, refund, expense, close or print answers 404.
  **The patient's branch decides** (Product Owner decision 2026-12-21): a bill, payment, refund, visit to
  bill or patient print is also refused (404) or left out of a list for an actor who does not hold the
  clinic branch where its patient is registered (`access.patient_scoped`). The day's figures still count all
  the branch's money; a transaction of such a patient is listed with a null `patient`.
  A payment allocates only to the same patient's bills at the same branch.
- **Server-side rights** on every route (inv#3) and the money rules in the service: the discount limit,
  the cancel window and right, the refund right, limit and amount, the day lock. A refund is recorded only
  by a holder of `billing.refunds.approve`, who is named on the refund note; there is no PIN or shared
  approval secret.
- **Money integrity.** One lock order everywhere: day lock (shared; exclusive for close and reopen) →
  patient row (`lock_patients`) → payment row → bill rows in id order (`FOR UPDATE`) → the series counter
  (`next_number`). No billing path takes a bill lock and then waits for a patient or day lock, and billing
  never takes an appointment, journey (only a plain read) or doctor-day lock, so no cycle exists with F-06,
  F-08, F-09 or F-10. Two payments to one bill cannot over-apply it, two refunds cannot exceed what was
  received, and the checks in the schema (`allocated <= amount`, `refunded <= allocated`, `received <=
  total`) are the backstop. Numbers come from `next_number` in the transaction (inv#17); idempotency keys
  replay repeated clicks (inv#11); `version` refuses stale edits; nothing is deleted (inv#5).
- **No float on the money path.** Requests refuse JSON numbers for amounts; answers and the stored
  idempotent answers carry decimal strings (decision 13; a test reads `idempotency_request.response_body`).
- **Prints.** The print data is built from stored values only and answered with `Cache-Control:
  no-store`; the page renders it with React (escaped by default) and computes nothing; the logo comes
  through the existing signed, expiring file link (inv#12). No new dependency and no system library is
  added.
- **Privacy.** Patient names, mobiles, addresses and notes never reach a log, an error body, a URL or an
  audit row; free text is masked in the audit row; the print record holds only the kind, the id, the copy
  and the purpose (REQ-PRT-008, inv#21). Card references are asked as the last four digits on the screen.
- **No real data** in seeds, tests, templates or screenshots (inv#8).

## Rollback

- **Before real use** (no bill or payment recorded by the clinic, no F-22 load): revert the merge commit,
  then `alembic downgrade 5b2e9c7d4a1f`. The downgrade drops the eleven tables and the new columns of
  `payment_mode` and `patient_ledger` and restores the ledger's kind check (development and test
  rows only). The locked bill categories and their series stay as ordinary master rows and series; the
  permission rows added by `sync-permissions` stay without routes (existing behaviour); the setting stages
  return to Later with the code, and the values of the four fee tax settings stay as unused
  `setting_value` rows. The OP slip page has stayed in place throughout (decision 10), so
  reception keeps its slip.
- **After the clinic has recorded bills or payments:** no downgrade: bills, payments and refunds are
  financial records (inv#5). Fix forward with a new migration (inv#4). A wrong bill is cancelled or
  refunded with a reason; a wrong close is reopened by an administrator. A wrong print layout is fixed
  forward in the page; stored amounts are never touched by a print.

## Testing

Risk-proportionate. The high-risk parts get direct and adversarial tests with two real database sessions
(threads on `renew_test`, not mocks): one consultation bill per visit, no shared or skipped numbers,
payments and refunds under concurrency, the day lock against a racing payment, the money rules, the
discount limit, the rights, isolation of every route, and the float-free money path. Pure rules get unit
tests without a database (inv#9). Prints get content tests on the server's print data (stored values,
words, marks, copy numbers) and component tests of each print page for its blocks and fields in the §10.1
order. Screens get component tests and one desktop browser
journey.

| Task | Focused tests (run while building) |
|---|---|
| T1 | `tests/test_billing_rules.py` (no database): `line_amounts` exclusive and inclusive (the same price gives the same stored taxable and tax either way), a zero-rated line, CGST plus SGST equal the line tax for odd paise, the master's two percentages used (not a halving), discount percent and amount, discount above gross refused; `round_total` 2,500.50 → 2,500 and −0.50, 2,501.50 → 2,502 and +0.50, 2,500.49, 2,500.51, an unknown rule refused; `bill_totals`; `discount_check` (above the limit refused with the limit; corporate percent allowed; no limit means 0); `status_of` (unpaid, part paid, paid, cancelled; after a refund); `allocation_check` (over the balance, over the payment, on account); `refund_check` (over received, outside the limit days, empty limit); `cancel_check` (same day, next day, with payments, unknown window); `expected_cash`; `amount_in_words` (0, 1, 15, 100, 1,000, 1,00,000, 10,00,000, 1,00,00,000, 12,34,56,789.50 with paise); `money_text`. Migration up, down and up; data dictionary test; `tests/test_permissions_declared.py` and the role matrix with the ten codes; settings registry (the stages, no new key); locked bill categories and their series on every branch (`ensure_system_values` run twice changes nothing); the payment mode field through the masters framework; the four fee tax settings and the `master_ref` type (an inactive or another organisation's tax rate refused on save; the select's options; the registry check); the Expense heads master (create, deactivate, no delete); `run_once` stores `"2500.50"` not `2500.5` (the core fix, and the existing idempotency tests unchanged); `daylock` shared and exclusive with two sessions |
| T2 | `tests/test_billing_bills.py`: consultation bill from the charges due (registration and consultation lines with the tax rate and SAC of the fee settings; an empty fee tax rate gives a 0% line; a stored tax rate deactivated later refused 422 `fee_tax_rate_invalid`; a settings change after billing leaves the saved bill unchanged); a repeated click with one key and two simultaneous creates (two sessions) give one bill (200 for the second); a free revisit refused 409 `no_charges_due` and billed when reception names a master line;  procedure bill with the rate in force (a later rate added after billing changes nothing: inv#20), inclusive and exclusive lines, a zero-rated item, a missing rate 422, an inactive procedure 422, the discount limit by role (the highest role wins; above it 422 with the limit; none means 0), corporate discount at the master percent with its name stored; journeys: required with journeys on, an On hold journey 409, another patient's journey 404, empty allowed on fee lines, the appointment's journey as default, journeys off; numbers from the category's series per branch with the financial-year label, two simultaneous bills get two numbers, a refused bill leaves no gap; payment head required by the setting; the preview writes nothing; options; reads; the audit rows; a value never in an error body or the log (`caplog`) |
| T3 | `tests/test_billing_prints.py`: the print data of the consultation, procedure and consolidated bills carries the header from `print_header` (with a branch override), the paper size from `print.paper.<kind>` (A4 and A5), the footer texts and the computer-generated line, prepared, billed and settled by and on, the stored amounts, the round-off only when not zero, the amount in words, CANCELLED with the reason and date, "Edited on", journey names on lines; the consolidated bill of a visit with a hair-loss consultation and an acne procedure, a cancelled bill left out; a factory-made migrated bill with cess gives its stored amounts (a stored total that the rules would not give comes back as stored); the copy counter: copy 1 original, DUPLICATE on the second copy and on a download after a print, two simultaneous first copies (two sessions) give copies 1 and 2; each copy writes one `document_print` row and its audit row with no bill text; another organisation's or branch's document 404. Vitest `features/billing/prints/*.test.tsx`: each of the three pages renders every §10.1 block and field in order, A4 and A5 (`data-paper`), the DUPLICATE and CANCELLED marks, page counter on; `PrintMark` and `PrintActions` in `components.test.tsx`, the gallery and `look.test.ts` |
| T4 | `tests/test_billing_payments.py`: several modes with references (a mode needing one refuses none), part payment, a payment across two bills and on account, applying on-account money later, over-balance and over-payment refused, a cancelled bill refused; statuses and `settled_by`/`at`; AC-BIL-02 (a part-paid bill is listed outstanding, then settled on a later day); a repeated click gives one payment and one receipt number; two simultaneous payments to one bill (two sessions) never over-apply it; the receipt and its number series; the patient history; ledger entries. `tests/test_billing_refunds.py`: refund by the right holder with a reason; without the right 403; without a reason 422; over received 409; outside `billing.refund_limit_days` 409, empty limit allowed; a repeated click gives one refund; two simultaneous refunds never exceed what was received; a full refund leaves the bill Unpaid; the refund note names the approver; receipt and refund note print data and pages in §10.1.5 and §10.1.7 order (Vitest) |
| T5 | `tests/test_billing_changes.py`: edit while unpaid with a reason keeps version 1 readable with who, when and why, the number unchanged, rates of the original date; edit refused after a payment (409) and without the right (403); a stale `version` 409; AC-BIL-03 (cancel without a reason 422 and the bill unchanged; the cancelled bill stays listed and readable); cancel refused after the same-day window (branch calendar, a clock fixed in the test), without the right, with a payment not refunded; the "Bill edited" and "Bill cancelled" activity types show the rows; a cancelled consultation bill lets the visit be billed again |
| T6 | `tests/test_billing_dayclose.py`: expenses add, edit, remove (deactivated, not deleted); the day's figures by mode, refunds, expenses, expected cash with entered and carried opening cash; a zero day; a difference without a reason 422; one close per branch and day; closing with an earlier open day refused; a closed day refuses payments, allocations, refunds, expenses and cancels dated to it (each 409 `day_closed`); a payment racing a close (two sessions) either lands before the close's figures or is refused; reopen only by the administrator and with a reason, the earlier close kept as history, the close redone; the day close print data and page; `tests/test_synthetic.py` with invented billing data |
| T7 | Vitest `features/billing/*.test.tsx`: To bill, the consultation bill action, the procedure bill form (journey picker, discount kinds, the limit message, preview totals), bill detail (edit, cancel, refund dialogs with required reasons, versions), payments (modes, allocation, on account, receipt), patient bills, day close (expenses, close, closed state, reopen), loading, empty and error states; `MoneyInput` never produces a float; the reception dialogs' bill action; `MoneyInput` and `TotalsBox` in `components.test.tsx`, the gallery and `look.test.ts`. Playwright `e2e/billing.spec.ts` at desktop width: an invented patient arrives, reception bills the consultation and an acne procedure under a journey, takes a part payment in two modes, opens the bill and consolidated bill print pages, settles the balance, refunds as a manager, closes the day; screenshots with `E2E_SCREENSHOTS` beside the prototype's billing and day close screens and the bill print |
| T8 | `tests/test_billing_acceptance.py`: AC-BIL-01 to AC-BIL-05 end to end (AC-BIL-05 on the stored lines: the consultation line on the hair-loss journey and the procedure line on the acne journey split the revenue); the ledger reconciliation; every print's blocks in order (AC-BIL-04) for consultation, procedure, consolidated, receipt, refund note and day close. `tests/test_isolation_billing.py`: every billing route from the route table with an organisation and a branch case (404). `tests/test_billing_concurrency.py`: the two-session cases gathered (bill create, payments, refunds, numbers, prints, close against a payment) |

**Deliberate changes to existing tests (the only ones):** the role-defaults matrix (`SPEC_DEFAULTS`) gains
the ten codes; the settings registry's stage list; `tests/test_masters_*` gain the new fields and the
locked bill categories; the F-06 reception component test gains the bill action beside the slip. F-06's
slip and charges tests are unchanged.

Following the Product Owner's A6 decision, the full backend suite runs once per Feature, after the last
integration, not per task. Vitest and the desktop browser tests run at Feature Verify and in CI.

## Material scope

- `backend/app/modules/billing/` (new: `__init__.py`, `models.py`, `rules.py`, `access.py`, `daylock.py`,
  `ledger.py`, `bills.py`, `changes.py`, `payments.py`, `refunds.py`, `dayclose.py`, `prints.py`,
  `printlog.py`, `routes.py`, `schemas.py`)
- `backend/alembic/versions/<date>_<rev>_f_11_billing.py` (new)
- `backend/app/main.py` (routers), `backend/app/models/registry.py` (models)
- `backend/app/core/permissions.py` (ten codes, defaults, module title), `backend/app/core/idempotency.py`
  (Decimal as a string)
- `backend/app/modules/settings/catalogue.py` (stages, the four fee tax settings), `settings/registry.py`,
  `settings/service.py` (the `master_ref` type)
- `backend/app/modules/masters/catalogue.py`, `masters/models/lists.py`,
  `masters/models/billing.py` (Expense heads), `masters/system_values.py`
- `backend/app/modules/patients/models.py` (ledger kinds and columns)
- `backend/app/modules/audit/activity.py` (table labels, "Document printed")
- `backend/app/devdata/synthetic.py` (invented bills, payments, refunds, expenses, closes)
- `backend/tests/` (the files above and the deliberate changes)
- `Docs/DATA_DICTIONARY.md` (regenerated)
- `frontend/src/features/billing/` (new, with `prints/`), `frontend/src/features/settings/` and
  `frontend/src/components/ui/SettingRow.tsx` (the master select), `frontend/src/features/reception/ReceptionDialogs.tsx`,
  `PatientSummary.tsx`, `receptionApi.ts`, `frontend/src/features/appointments/AppointmentsPage.tsx`,
  `frontend/src/app/App.tsx` (routes), `frontend/src/components/layout/menu.ts` (group Money),
  `frontend/src/components/ui/MoneyInput.tsx`, `TotalsBox.tsx`, `PrintActions.tsx`, `PrintMark.tsx`,
  `frontend/src/features/dev/GalleryPage.tsx`, `frontend/src/components/components.test.tsx`,
  `frontend/src/styles/theme.css`, `look.test.ts` if it lists parts
- `frontend/e2e/billing.spec.ts` (new)
- At Verify: `Docs/codebase-state.md` (F-11 section; Known gaps: the server PDF engine (REQ-PRT-001) after phase 2, with
  F-24's sharing, on-account refunds, payment cancel, session numbers on lines), `Docs/Architecture.summary.md`
  (Modules, a Billing data paragraph with the lock order and the day lock, Prints as browser print pages, Runtime owners),
  `Docs/glossary.md` (Bill, Bill line, Consolidated bill, Payment,
  Allocation, On account, Receipt, Refund note, Round-off, Day close, Day lock, Expense head, Duplicate
  copy, Print record), `Docs/invariants.md` (a new rule: money is never over-applied or over-refunded and a
  closed day takes no money movement), `Docs/MASTER-PRD.md` (new version: F-11 task statuses and the
  decisions of PRD #95 and of this spec, including REQ-PRT-001 deferred after phase 2),
  `Docs/features/95/ledger.md`

## Estimate

### Effort

Calibrated on the measured actuals of **F-09 (#78)**, the newest High-Risk feature, from its ledger:
agent compute per task about 49, 30, 38, 25, 44 and 47 minutes, elapsed lane start to integration 27 to 55
minutes without usage-limit waits, all at or below the approved P50s of 0.5 to 1.1 h compute; the full
backend suite 88.6 min (slowed by parallel lanes; F-07 55.8 min). F-11 has eleven tables (F-09 twelve)
but more money rules, three concurrency hot spots (payments, refunds, the day lock), a new setting type,
six print pages and a larger set of screens. No new dependency (the PDF engine is deferred, decision 1).
Eight tasks.

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 8.5 h | 15 h |
| Agent compute | 8 h | 15 h |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| T1 (F-11-T01, T02 rules) Schema and migration (eleven tables, two column changes), ten permissions, setting stages, the four fee tax settings and the `master_ref` type with its select, locked bill categories, payment mode flag, Expense heads master, `rules.py` with words, `access.py`, `daylock.py`, `ledger.py`, the `run_once` fix, the factory, routers registered | 1.2 / 2.2 | 1.4 / 2.6 |
| T2 (F-11-T02) Consultation and procedure bills (fee tax from the settings), line builder, GST, discounts and the role limit, journeys, numbers, preview, reads, options, visits to bill | 1 / 1.9 | 1.2 / 2.3 |
| T3 (F-11-T06 part) Print record and copy counter, print data of the three bill prints, the prints route, the three print pages, `PrintMark`, `PrintActions` | 0.8 / 1.6 | 1 / 1.9 |
| T4 (F-11-T03, T06 part) Payments, mode lines, allocations, on account, statuses, outstanding, history, refunds, receipt and refund note print data and pages | 1.1 / 2 | 1.3 / 2.4 |
| T5 (F-11-T04) Edit while unpaid with versions, cancel | 0.6 / 1.2 | 0.8 / 1.5 |
| T6 (F-11-T05, T06 part) Expenses, the day's figures, close, reopen, the lock refusals, day close print data and page, invented billing data | 0.9 / 1.7 | 1.1 / 2 |
| T7 (F-11-T07) Billing, New procedure bill, Bill, Payments, Patient bills, Day close; `MoneyInput`, `TotalsBox`; reception dialog changes; Vitest, desktop browser test, screenshots | 1.6 / 3 | 1.9 / 3.6 |
| T8 (F-11-T08) Acceptance, isolation and concurrency sweep; ledger reconciliation; print data of every print in order | 0.8 / 1.5 | 1 / 1.8 |

The critical path runs T1 → (T2 ∥ T3) → (T4 ∥ T5) → T6 → (T7 ∥ T8): 1.4 + 1.2 + 1.3 + 1.1 + 1.9 = 6.9 h
elapsed at P50 (12.9 h at P90), plus the full backend suite once (about 1.5 h) and re-anchor delta reviews
for the second task of each parallel pair. On one lane it is about 2.3 h longer. Feature Verify and Release
add about 1.5 / 2.5 h elapsed.

### Proof and validation cardinality

- **Configuration:** one: Python 3.12 with PostgreSQL 15 (CI service and the local machine), Node 22;
  prints in a Chromium browser (the page counter uses `@page` margin boxes, as F-09's case sheet).
- **Focused local tests per task:** as in *Testing*. T1 also runs the permissions, roles, settings
  registry, settings screen, masters, number series and idempotency tests; T2 the journeys and treatments
  rate tests; T3, T4 and T6 their print pages' Vitest files.
- **Concurrency tests:** two real sessions on `renew_test` (threads): two consultation bill creates, two
  bills on one series, two payments to one bill, two refunds of one bill, two first copies of a print, a
  payment against a close, two closes.
- **Largest expensive node:** the full local backend suite, about 60 to 90 min, once per Feature (A6).
  The CI `Backend` job takes about 5 min.
- **Intermediate remote proof:** no `dia-ci-full` run is needed (no new dependency or system package).
- **Feature-close integration:** the full backend suite once, with the F-03, F-04 and F-06 suites green
  apart from the listed changes; Vitest; Playwright at desktop width with screenshots beside the
  prototype's billing and day close screens and the print pages, shown to the Product Owner before merge
  (tablet in the later pass; mobile web paused).
- **Mandatory selected CI at PR readiness:** `CI` / `Backend` and `CI` / `Frontend` green at the exact
  head.

### Confidence and unknowns

MEDIUM. Unknowns:
- the `master_ref` setting type is the first setting that points at a master row (a small F-03 change and
  its select on the settings screen);
- the browser's print of A5 pages and the page counter outside Chromium browsers (screenshots and tests use
  Chromium);
- the rebase against F-14 (migration re-point and declaration-file conflicts) if F-14 merges first;
- the server PDF engine decided after phase 2 will rework the print layouts into its templates (outside
  this estimate);
- the exact §10.1 field order is from the Master PRD; the clinic's declaration and terms texts and the fee
  tax settings are entered before go-live (EXT-95-1, EXT-95-2).

### Cheaper safe alternative

Bills, payments and day close with no DUPLICATE copies and no print record, no edit (cancel and rebill
only), and payments applied to one bill each with no on-account money. P50 5 h / P90 9.5 h compute. It is
not chosen: it leaves REQ-PRT-005 and 008 (the marks, the print audit), PRD requirement 13 (edit while
unpaid with versions) and the on-account part of requirement 10 unmet. Reusing `PrintSheet` is already
the chosen path for prints; buying an engine is deferred (decision 1).

### Actuals and forecast

Not applicable yet: no task is past Ready.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-95-1` | Before go-live the clinic sets the four fee tax settings (the tax rate and SAC of the consultation fee and of the registration fee, Admin › Settings › Billing; decision 2), the HSN/SAC and tax rate of every procedure, the payment modes that need a reference, and the expense heads in Admin › Masters; development data is invented | Product Owner, clinic administrator | open | deployment |
| `EXT-95-2` | Before go-live the clinic enters the declaration and terms texts (`print.declaration_text`, `print.terms_text`), the branch GSTIN, and checks each role's discount limit (`procedures.discount_limit_percent`) in Admin › Settings | Product Owner, clinic administrator | open | deployment |

## Execution recommendation

Recommended: two lanes for three stretches, T1 → (T2 ∥ T3) → (T4 ∥ T5) → T6 → (T7 ∥ T8). The sequential
order T1 → T2 → T3 → T4 → T5 → T6 → T7 → T8 is the fallback if the Product Owner prefers one lane.
- T2 and T3 need T1's tables, rules, factory and registered routers. They are disjoint: T2
  `billing/bills.py`, `routes.py`, `schemas.py`; T3 `billing/printlog.py`, `billing/prints.py` with its
  own router, `features/billing/prints/` and two new shared parts. Neither adds a migration (T1 holds the
  only one) or changes a shared interface, authorization or data-access path, configuration or fixture
  used by the other (T3 builds its bills with T1's factory, not T2's service).
- T4 and T5 need T2's bills (T4 also T3's print record and page pattern for its two prints). Disjoint: T4
  `payments.py`, `refunds.py`, their routers and two print pages; T5 `changes.py` and its router. Both call
  T1's `daylock` and `access.bills_for_write` unchanged.
- T6 needs T4 and T5 (the lock refusals cover payments, refunds and cancels).
- T7 and T8 need the whole API; T7 is front end only (outside `prints/`), T8 back-end tests only.

```dia-concurrency
{"v": 1, "maxParallelTasks": 2}
```

T1, T2, T4, T5, T6 and T8 get the Opus reviewer: money rules, locks, numbers, rights and the isolation of
every route. T3 and T7 fit the Sonnet lane under the approved mixed-model rule (print data from stored
values and screens; T3's copy counter has its two-session test). Implementation can start once the
planning package is approved: `EXT-95-1` and `EXT-95-2` block only deployment.

## Open architecture decisions

The Product Owner decided every decision below on 2026-12-21, in session; the sections above are written
to these decisions. Decisions 1 and 2 differ from the recommendation.

| Question | Recommendation | Decision |
|---|---|---|
| 1. The server PDF engine (Build / Reuse / Buy) — **PO** | **WeasyPrint 70.0 with Jinja2 templates**; alternative ReportLab 5.1.3 (no system library, layouts as code). | **Decided by the Product Owner, 2026-12-21:** not chosen now; decided after phase 2. Until then every F-11 print is a browser print page built with `PrintSheet` (A4 or A5 per `print.paper.*`, header and footer from the print settings, DUPLICATE and CANCELLED marks, the amount in words in Indian numbering, every copy recorded and audited; download through the browser's Save as PDF). A departure from REQ-PRT-001 for now (PRD req. 18, Deferred); the engine takes the layouts over. No dependency, CI or Docker change. |
| 2. Where the tax rate and SAC of the registration fee and the consultation charge live (the doctor master has none) — **PO** | Four optional fields on the doctor master; alternative one organisation-wide setting pair. | **Decided by the Product Owner, 2026-12-21:** one organisation setting for all doctors: `billing.consultation_fee_tax_rate`, `billing.consultation_fee_sac`, `billing.registration_fee_tax_rate`, `billing.registration_fee_sac`; an empty tax rate means no GST on that fee (Contracts, Settings; PRD req. 2). |
| 3. How F-11 knows the consultation and procedure bill categories | Locked values `consultation` and `procedure` of the bill categories master, with their series. | **Decided by the Product Owner, 2026-12-21:** as recommended. |
| 4. Permission codes and role defaults, including the edit right — **PO** | Ten codes as in Contracts; edit an unpaid bill by admin, manager and reception. | **Decided by the Product Owner, 2026-12-21:** as recommended: ten codes in a Billing module; view and create (admin, manager, reception as listed); edit an unpaid bill (admin, manager, reception); cancel and approve refunds (admin, manager); payments and expenses (as listed); close the day (admin, manager, reception); reopen a closed day (admin only). |
| 5. The payment head: on the bill or on the payment — **PO** | On the bill, required at the bill's save while `billing.payment_head_required` is on. | **Decided by the Product Owner, 2026-12-21:** on the bill; PRD req. 10 reworded. |
| 6. The journey of a registration or consultation line | Optional, defaulted from the appointment's journey; required on procedure lines where journeys are on. | **Decided by the Product Owner, 2026-12-21:** as recommended. |
| 7. The "Manager 100%" discount limit | Stored role values written once (Manager 100%, Admin 100%), others 0; no limit in code. | **Decided by the Product Owner, 2026-12-21:** as recommended. |
| 8. A part refund on a bill | As the PRD states: the bill goes back to Part paid with a balance due. | **Decided by the Product Owner, 2026-12-21:** as recommended. |
| 9. Which copy is the original and which DUPLICATE | The first copy printed or downloaded is the original; every later copy of the same document is DUPLICATE, counted in `document_print`. | **Decided by the Product Owner, 2026-12-21:** as recommended (copies are print pages until the engine). |
| 10. The F-06 OP slip — **PO** | The consultation bill print replaces the slip for a billed visit; the browser OP slip stays for a visit with no bill. | **Decided by the Product Owner, 2026-12-21:** as recommended; F-06 unchanged. |
| 11. "Open draft" that blocks a day close — **PO** | A day cannot be closed while an earlier day of the branch has money activity and no close. | **Decided by the Product Owner, 2026-12-21:** as recommended; days with no activity need no close; PRD req. 17 reworded. |
| 12. Cess on new bills when the setting is on | A second, cess-type tax rate on the line. | **Decided by the Product Owner, 2026-12-21:** as recommended. |
| 13. Decimals through `run_once` (core change) | Fix in core: a `Decimal` stored as its exact decimal string; billing also returns strings. | **Decided by the Product Owner, 2026-12-21:** as recommended. |
| 14. Money rules shared with F-14 | F-11 keeps `billing/rules.py`; a follow-up after both merge moves the shared functions to `app/core/money.py`. | **Decided by the Product Owner, 2026-12-21:** as recommended. |
| 15. Expenses: payment mode, edit and remove before the close | Mode recorded; editable and deactivatable while the day is open. | **Decided by the Product Owner, 2026-12-21:** as recommended. |
| 16. The data model | Eleven tables as in Contracts. | **Decided by the Product Owner, 2026-12-21:** as recommended. |
| 17. The day lock | A transaction advisory lock per branch and day, shared for money writes, exclusive for close and reopen. | **Decided by the Product Owner, 2026-12-21:** as recommended. |
| 18. Screens and differences from the prototype — **PO** | Differences P1 to P18 for approval; sign-off with desktop screenshots at Verify. | **Decided by the Product Owner, 2026-12-21:** listed for the Product Owner's screenshot sign-off at Verify; not approved yet. |

## Design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Master PRD CAP-13 (REQ-BIL-001 to 006 and 008, BR-BIL-043 to 047 and 063 to 067, AC-BIL-01 to 05, D-19, D-20, D-33), CAP-20 (REQ-PRT-001 to 008), D-28 (the limit only), §10.1.1, 10.1.2, 10.1.4, 10.1.5, 10.1.7, §11, §3.2 Billing row; the six Product Owner decisions in PRD #95 and the decisions of 2026-12-21 on this spec (REQ-PRT-001's server PDF deferred after phase 2: prints are browser print pages for now). The Project has no product principles document. Hard boundaries: inv#2, inv#3, inv#4, inv#5, inv#6, inv#10, inv#11, inv#14, inv#16, inv#17, inv#18, inv#19, inv#20, inv#21. Implementation preferences, not blockers: the technical caps, the advisory-lock form of the day lock, the bundled font, `document_print` as the counter, the three shared screen parts, the To bill tab. |
| **2. Current runtime owner(s)** | Bills, payments, refunds, expenses, day close, bill prints: none (no table, route or screen on `develop`). The charges due: live in F-06 (`patients/rules.charges_due`, stored on the visit) — read, kept. The OP ticket: live in F-06 (`GET /visits/{id}/slip`, `OpSlip.tsx`, browser print) — kept for unbilled visits (decision 10). The case sheet print: live in F-09 as a browser print page — kept until its own move. Bill and receipt series: built-but-unwired (`numbering.py`, `ensure_bill_series`). Print header, paper size per print, footer texts: live for the slip and case sheet, unwired for bills. `billing.*` settings and `org.clinic_type`: declared, Later stage, unread. The discount limit setting: declared, Later (F-12), unread. The patient ledger: live for the migrated opening balance only. Payment heads (`department.is_payment_head`): loaded by F-05, unread. `tbl_ExpenseHead`: archived by F-05. The "Bill edited" and "Bill cancelled" activity types: built-but-unwired (no rows). The current application: reference only, not read (inv#8). F-14's money rules: on an unmerged branch (not runtime). |
| **3. Relevant historical evidence** | F-14's review finding F1 (amounts as JSON floats) and the `run_once` encoder (decision 13); F-09's one-per-visit start with `run_once`'s callable status code; F-06's patient row lock and Verify R1; F-03's `next_number` (inv#17) and its Verify O3; F-01's `file_viewed` audit written by a read; F-04's effective-dated rates (inv#20) and locked values (inv#19). |
| **4. Prior failure / superseded approach** | (a) The current application stores a payment mode name ("UNSETTLED", "MULTIPLE") as a bill's status (9.14.6), mixing money received with status. (b) Its reports note that "minor variations may occur due to rounding" (REQ-RPT-003). (c) Its payment rows were "Deleted" (1,622, 9.14.8) instead of reversed. (d) The prototype's edit issues a new bill and cancels the old one, and reception's cancel and edit use a shared manager PIN. (e) The prototype and the F-06 slip print through the browser with no copy counted and nothing audited. |
| **5. Why this design does not repeat it** | (a) Status comes from allocations and refunds by one rule held under the bill's lock; modes are payment mode lines. (b) Money is computed once, at save, by one set of pure rules with half-to-even rounding, and stored; prints and reports read stored amounts. (c) Nothing is deleted: payments are never edited, corrections are refunds and cancels with reasons, closes are reopened as history. (d) Edit keeps the number and versions; rights belong to named users, so the refund note and the audit name the approver. (e) Every print takes its data from the server, which counts the copy and audits it; only the rendering stays in the browser until the server engine is chosen after phase 2 (an accepted, recorded departure from REQ-PRT-001). |
| **6. Responsibility-boundary test** | There is no probabilistic component in F-11. Each meaning has one authority: the charges due (`patients/rules.charges_due`, read only); a rate on a date (`treatments.rate_on`); line and bill amounts and rounding (`billing/rules`); the user's discount limit (`get_setting` role scope through `access.discount_limit`); a bill's status (`rules.status_of`, held on the bill); whether a day takes money (`daylock.ensure_open` and the close row); numbers (`numbering.next_number`); the header, paper and footer (`settings.printing`); the copy number (`document_print`); access (`require` per route); scoping (`scoped`); change history (the audit hook). The ledger and the prints reconstruct from stored rows; the screens show and ask, and their totals come from the server's preview, never from browser arithmetic. |

**Responsibility classification**

| Responsibility | Class |
|---|---|
| Line amounts, totals, rounding, amount in words, statuses, outstanding balances, the day's figures, ledger postings, print data and print pages, copy numbering | RECONSTRUCTION / MECHANICS |
| Choosing items, journeys, discounts and modes; deciding to cancel, refund, reopen; counting the cash and explaining a difference | REASONING (the staff member's judgement) |
| Scoping, permissions, the discount limit, the cancel window, the refund limit and amount, no over-allocation, one consultation bill per visit, the day lock, numbers never repeated, idempotency, stale copies, append-only versions, no deletion, masking, the restricted URL fetcher | HARD ENFORCEMENT |

**Displaced owners**

| Owner | Disposition |
|---|---|
| F-06 OP slip (`GET /visits/{id}/slip`, `OpSlip.tsx`) as the visit's only print | REUSE / MODIFY: kept for a visit without a bill; a billed visit prints the consultation bill (decision 10) |
| F-06 reception dialogs showing the slip after a visit opens | REUSE / MODIFY: they also offer the consultation bill |
| `PrintSheet` browser print | REUSE / MODIFY as a TEMPORARY BRIDGE for every F-11 print (and still the slip and the F-09 case sheet); removal condition: the Product Owner's server PDF engine decision after phase 2 and the feature that builds it |
| `patient_ledger` with the opening balance only | REUSE / MODIFY: kinds and links widened; the opening balance and its read unchanged |
| `masters/system_values.ensure_system_values` (name-only locked values) | REUSE / MODIFY: sets the code where the model needs one and runs `on_activate` |
| F-14's `pharmacy/rules.py` money functions (unmerged) | KEEP on its branch; unified after both merge (decision 14) |
| `core/idempotency.run_once` encoder | REUSE / MODIFY: Decimal as a string (decision 13) |
| F-05 archive of `tbl_ExpenseHead` | KEEP: rows stay archived; the home is the Expense heads master, loaded by F-22 |

**Historical mechanisms**

| Mechanism | Principle it protected | Protected now by | Disposition |
|---|---|---|---|
| The current application's three bill types with their own numbers | Staff and patients recognise each bill and its series | Separate consultation and procedure bills with their series (PRD decision) and the consolidated print | REUSE |
| UNSETTLED bills settled later | A patient may pay later (D-20) | Statuses, the outstanding list and on-account money | REUSE |
| The "Final report" print | One paper for the whole visit | The consolidated bill print, no new number | REUSE |
| Bill-level discount percent on old bills | A clinic-wide discount on a bill | Line discounts within the role limit and corporate discounts (§10.1.2 lines) | SIMPLIFY (old bills keep their stored values) |
| The prototype's manager PIN for cancel and edit | A second person agrees to a risky change | The cancel and refund rights held by named managers; F-12's approval request for discounts | REPLACE |
| The prototype's corrected-bill-on-edit | The original is never lost | Edit in place while unpaid with append-only versions (REQ-BIL-005) | REPLACE |
| The prototype's automatic day-summary print on close | The closing count is on paper | The day close print page on demand and stored figures | SIMPLIFY |


## Departures recorded at Verify

The decisions above stay as approved. What the build did differently, or where the spec was silent, is
recorded here and in `Docs/features/95/verification.md`; the Master PRD 0.1.14 scope note repeats the ones
that matter to a requirement.

- **The patient's branch decides** (Product Owner comment 7917306639, decision 1). The spec's Security
  implications line, "Another organisation's or branch's bill, payment, refund, expense, close or print
  answers 404", is widened as the Isolation paragraph above now says: the user must also hold the clinic
  branch where the patient is registered (`access.patient_scoped`, Verify repair R2). The day's figures
  count all the branch's money and hide only the patient's identity. Tests: `test_isolation_billing.py`
  (the branch matrix over every billing route).
- **Preview of an edit** (comment 7917306639, decision 2). The edit form previews through
  `POST /billing/bills/{bill_id}/preview` (`billing.edit`, body `{payment_head_id?, lines}`), built at the
  bill's own date by the code that saves the edit, so Total to pay equals the saved total after a rate
  change. The new-bill preview `POST /billing/bills/preview` (`billing.create`) is unchanged (T7 review
  finding F8; Verify repair R3).
- **T1, F3.** Document numbers are `varchar(100)`, not 30 (the default pattern is already 31 characters).
  `status_of` gives Paid for a total of 0 or less (the spec said a bill with nothing received is Unpaid; a
  bill with no amount to pay has nothing to pay). The check `ck_bill_cancelled_together` is waived for
  `origin = 'migration'`, as well as `total = net + round_off` (the spec waived only the second).
- **T2, F2.** A save without a payment head while `billing.payment_head_required` is on answers 422
  `required` with the field `payment_head_id`, on both bill routes. The Contracts table's
  `payment_head_required` for `POST /billing/bills/consultation` is not used; `required` is the canonical
  code.
- **T5, F4: known limit.** An edit rebuilds the lines at the bill's own date, but only the rate and the tax
  rate's validity are dated. The fee tax rate and SAC settings, a procedure's tax rate, HSN/SAC and clinical
  type, and the doctor-master fee are today's. This follows "rate in force on `bill_date`" in the spec and is
  a known limit, not a defect. The "Bill edited" activity type also lists the update rows written by a
  cancel or a payment.
- **Hold-over from the spec's open items.** Refunding or moving on-account money that is on no bill and a
  payment cancel are not built, as the spec's *Deferred and known items* say.
- **Starting a journey from the bill form (PRD requirement 3).** Built at Verify (R8): a user holding
  `journeys.create` starts one from the procedure bill form through F-10's own `POST /journeys`; F-11 adds no
  journey route. The new journey goes on the lines that have none.

---

*Frozen revision: <commit SHA, filled in once the planning package that binds this spec is approved
by the one planning `dia-decision`>.*
