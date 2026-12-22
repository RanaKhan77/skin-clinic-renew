# PRD — F-11 Billing, payments and bill prints (#95)

Master PRD feature **F-11** (`Docs/MASTER-PRD.md` §17, §6.13 CAP-13 and CAP-20). Requirements
REQ-BIL-001 to REQ-BIL-006 and REQ-BIL-008, REQ-PRT-001 to REQ-PRT-008 (REQ-BIL-007 is deferred),
BR-BIL-043 to BR-BIL-047, BR-BIL-063 to BR-BIL-067, AC-BIL-01 to AC-BIL-05, decisions D-19, D-20,
D-28 (the limit only), D-33; print layouts §10.1.1, §10.1.2, §10.1.4, §10.1.5 and §10.1.7 (refund note,
day close); the F-06 scope note "visit now, bill later". Tasks F-11-T01 to F-11-T08. Lane:
**High-Risk** (money is posted, with payments, refunds and cancels that must never be lost or doubled,
a day close that locks a branch's records, tax and rounding rules, a number series that must never
repeat, and the print pages that every later bill and receipt print builds on; the server PDF engine
is decided after phase 2, Product Owner 2026-12-21).

**Canonical documents.** Read at `develop` `1e05948`: `Docs/invariants.md`,
`Docs/Architecture.summary.md`, `Docs/glossary.md`, `Docs/codebase-state.md`. Architecture sections
relied on: *Components* (Modules, Development data, Screens), *Request path*, *Data and integrations*
(Settings, Number series, Prints, Master data, Patients and visits, Dates are the branch's, Error shape
and logging), *Runtime owners* (who may call an endpoint, which rows a user may see, change history,
number series, print header and paper size, schema). Invariants that apply: inv#2, inv#3, inv#4,
inv#5, inv#6, inv#8, inv#9, inv#10, inv#11, inv#13, inv#14, inv#16, inv#17, inv#18, inv#19, inv#20,
inv#21.

## Problem

Reception opens a visit (F-06) and the new build records what the patient owes, the registration fee
and the consultation charge, as amounts due on the visit, but nothing turns them into a bill. There
is no bill, no payment, no receipt, no outstanding list, no way to cancel a wrong bill or refund a
patient, and no day close for the branch's cash. The OP slip is a browser print page, and the case
sheet from F-09 is the same, while Master PRD REQ-PRT-001 requires every print to be a server-made
PDF with the clinic's header, a DUPLICATE mark on a reprint and a record of who printed it. The
clinic's procedures, packages (F-12), medicines (F-15), reports (F-20) and WhatsApp sharing (F-24)
all need a bill with lines that keep their treatment journey, so that revenue by treatment is
correct (D-33). Until F-11 exists, the clinic cannot take money in the new build.

## Who is affected

- Reception, who bill the consultation and procedures of a visit, take payments (several modes in one
  payment, part payments, advance on account), settle outstanding bills on a later visit, print
  bills and receipts, and close the day.
- Managers, who cancel bills with permission, approve refunds, give larger discounts as their role
  limit allows, and read the day's collections.
- The administrator, who sets the billing and print settings, holds every billing right by default,
  and reopens a closed day with a reason.
- Patients, who receive the bill, the consolidated bill, the receipt and the refund note.
- Later features: F-12 (procedure confirmation feeds confirmed procedures into the same bills; packages;
  the discount approval request; payment before the procedure queue), F-13 (procedure execution
  reads the billed lines), F-15 (medicine lines and the pharmacy bill, which also moves the F-09 case
  sheet and F-12's prints onto the same print pages), F-20 (revenue by treatment and the report
  catalogue), F-22 (the clinic's past bills, receipts and payments reprinted from stored amounts),
  F-24 (WhatsApp sharing, which needs the server PDF engine decided after phase 2).

## Expected outcome

Reception opens **Reception › Billing** for a visit and sees the amounts due from F-06. One action
creates the **consultation bill** (the registration fee and the consultation charge of the visit's
doctor, with GST per line from the master rate and HSN/SAC) and prints it. Reception also creates a
**procedure bill** by picking procedures from the pricing master, each line tagged to one of the
patient's journeys, with a discount per line (limited by the user's role, with the corporate
discount from the master where it applies). Each bill type has its own per-branch number series with
a financial-year prefix. Totals round to the nearest rupee, half to even, with the round-off shown
(a bill of 2,500.50 rounds to 2,500 with a round-off of minus 0.50).

Reception takes a payment on **Reception › Payments**: one or several modes with references, a part
amount, or money on account; one payment can settle several bills and shows how much went to each. A
bill is Unpaid, Part paid or Paid; an unpaid or part-paid bill stays on the outstanding list and can be
settled on a later visit. A bill is edited only while unpaid and cancelled with permission and a reason
within the same-day window; the original stays visible, marked Cancelled. A refund is recorded by a
user holding the new approve-refunds right, with a reason, against a paid bill within the refund time
limit. **Reception › Day close** records the day's opening cash, collections by mode, refunds, petty
expenses with their heads, the counted cash and the difference with a reason; once closed, payments,
refunds, expenses and cancels dated to that day are refused until an administrator reopens it.

The consultation bill, the procedure bill, the consolidated bill of the visit (built from them), the
payment receipt, the refund note and the day close print as browser print pages (the shared print
component, like the OP slip and the case sheet; Product Owner 2026-12-21) on A4 or A5 as the print
settings say, with the header and footer from settings, the amount in words in Indian numbering, a
DUPLICATE mark on a reprint and a CANCELLED mark on a cancelled bill; every print and download is in
the audit log. The F-06 OP slip is replaced by the consultation bill print. A visit with a hair-loss
consultation and an acne procedure shows both treatments on its consolidated bill, and the lines keep
their journeys for the revenue by treatment (AC-BIL-05).

## Product requirements

1. **Bills and lines (T01; REQ-BIL-001, REQ-BIL-008, D-33).** A bill belongs to one patient, one visit
   (F-06), one branch and one bill category (consultation or procedure in F-11, from the bill
   categories master), and holds lines. Every line carries its journey (where the visit has one),
   the item, its HSN/SAC, rate, quantity, discount, taxable amount, tax rate and GST amounts, and is
   stored with these values. The tables are designed so that treatment (package) and medicine lines
   and the pharmacy bill of F-12 and F-15 fit without changing the money columns. A bill may carry no
   journey only where journeys are switched off for the branch (`journeys.enabled`, F-10).
2. **Consultation bill (T02, T07; REQ-BIL-001; F-06 charges rule; §10.1.1).** From a visit with
   amounts due, reception creates the consultation bill: a registration fee line and a consultation
   charge line, each with the tax rate and SAC that one organisation setting gives for that fee for all
   doctors (empty: no GST on that fee; Product Owner 2026-12-21), the amounts taken from the visit's
   due amounts (the charges rule stays in `patients/rules.charges_due`; F-11 does not recompute it).
   A visit has at most one consultation bill that is not cancelled; two clicks make one bill.
   A visit with no amounts due (a free revisit) gets no bill unless reception adds a line the doctor
   master allows, and the screen says so.
3. **Procedure bill (T02, T07; REQ-BIL-001, REQ-BIL-008; §10.1.2).** Reception picks procedures from
   the procedure master and prices them from the rate in force on the bill date (`treatments.rate_on`),
   each line tagged to one of the patient's Active journeys (or a new journey started through F-10's
   service), with a quantity, a comment, a discount and the line's GST. A visit may have several
   procedure bills. F-12 later adds lines for confirmed procedures to the same bill type.
4. **Separate bills, one consolidated print (T06; REQ-BIL-001, REQ-BIL-008; §10.1.4).** Consultation
   and procedure bills keep their own number series and prints. The **consolidated bill** of a visit
   is a print made from the visit's bills that are not cancelled (consultation, procedures, and later
   medicines): it creates no new bill, takes no number from a bill series, and shows the consultation,
   procedures (with journey names) and totals as §10.1.4 lays out, with the total to pay in figures
   and words. One payment can settle several bills of a visit or of the patient.
5. **GST per line (T02; REQ-BIL-001, BR-BIL-043, BR-BIL-064, D-19, inv#9).** GST is worked out per line
   from the item's tax rate and HSN/SAC in the masters, shown as CGST and SGST (half each), on
   amounts held in paise. The entry may be GST-inclusive or exclusive for a line, as in the current
   application, and the stored taxable amount and tax are the same either way. A rate or HSN/SAC
   missing from the master blocks the line with a clear message; no rate is written into code. Cess
   appears only on a migrated bill unless the setting `billing.cess_on_new_bills` is on.
6. **Rates fixed at billing (T02; BR-BIL-044, BR-BIL-063, inv#20).** The rate, tax rate and HSN/SAC are
   copied onto the line when the bill is saved; a later rate or master change never alters a saved
   bill, a cancelled bill or a reprint.
7. **Rounding (T02; BR-BIL-045, BR-BIL-065, AC-BIL-01, inv#10).** Line amounts are exact decimals in
   paise; the bill total rounds to the nearest rupee, an exact half to the even rupee, and the
   difference is stored and printed as a round-off line when it is not zero. 2,500.50 gives 2,500 and
   minus 0.50; 2,501.50 gives 2,502 and plus 0.50.
8. **Discounts (T02; REQ-PRC-011 limit only, BR-PRC-028 limit only, BR-BIL-066, D-28).** A line
   discount (percent or amount) is accepted up to the user's role limit, the highest of the user's
   roles, from the role setting `procedures.discount_limit_percent` (Master PRD default: Manager 100%;
   its stage moves from F-12 to F-11, and no limit is written into code). A **corporate discount**
   from the corporate-discounts master is chosen by name and applies its percentage to the line, and
   the bill prints its name. A discount above the user's limit is refused with a message that says the
   limit; there is no approval request in F-11 (REQ-PRC-011, the approver roles and the request are
   F-12's). A user with no limit setting has a limit of zero.
9. **Numbers (T01; BR-BIL-047, BR-BIL-067, inv#17).** Each bill category has its own per-branch series
   with a financial-year prefix, taken with `numbering.next_number` in the same transaction as the
   bill, so a failed save leaves no gap and two saves never share a number; payment receipts and
   refund notes use the receipt series. The pharmacy series switch stays F-15's.
10. **Payments (T03; REQ-BIL-002, D-20).** A payment records the patient, the date and time, one or
    more modes (from the payment modes master, Cash locked) each with an amount and a reference
    (card or UPI reference, as the mode needs), and the user. The payment head is on the bill: while
    `billing.payment_head_required` is on, a bill cannot be saved without one (Product Owner 2026-12-21). The
    payment is allocated to one or more bills of the patient, each with the amount
    applied; any part left over is **on account** for the patient and is applied to later bills by a
    later payment or allocation. Allocating more than a bill's balance, or more than the payment,
    is refused. A payment is never edited; a mistake is a refund or a cancel (requirement 14 and 15).
    A payment takes an `Idempotency-Key`; a repeated click gives one payment and one receipt number.
11. **Statuses and outstanding list (T03; REQ-BIL-003, AC-BIL-02, D-20).** A bill's status is Unpaid
    (nothing applied), Part paid, Paid, or Cancelled, worked out from the allocations less refunds
    and held on the bill under the bill's lock. **Reception › Billing › Outstanding** lists the
    unpaid and part-paid bills with the balance, filterable by patient, doctor and date, and a
    bill is settled from it on a later visit. The patient's on-account balance shows with it.
12. **Patient bill history (T07; REQ-BIL-004).** The patient's bills, payments and refunds are listed
    with status and balance, each printable (and saved as PDF through the browser's print).
13. **Edit while unpaid (T04; REQ-BIL-005, BR-BIL-046).** A bill can be edited only while it has no
    payment applied, by a user with the edit right, with a reason. Each edit keeps the earlier
    version of the bill and its lines (who, when, why) and the print shows the edit date
    (REQ-PRT-005); the number does not change.
14. **Cancel (T04; REQ-BIL-005, BR-BIL-046, AC-BIL-03).** A bill is cancelled only by a user with the
    cancel right (Manager and Admin by default), with a reason (required), within the window of
    `billing.cancel_window` (same day, on the branch's calendar). The cancelled bill stays visible and
    keeps its number, lines and payments' history; it prints CANCELLED with the reason and date. A bill
    with a payment applied is cancelled only when its payments are refunded first (requirement 15).
    A cancel dated to a closed day is refused (requirement 17).
15. **Refunds (T03; REQ-BIL-005; PO decision 5).** A refund is recorded by a user holding the new
    **approve-refunds** right (Admin and Manager by default), with a reason (required), a mode and an
    amount not above what the bill has received, against a bill that has a payment and is within
    `billing.refund_limit_days` of the bill's date (empty means no limit). There is no request-and-wait
    step; the refund note prints the original bill, amount, reason, mode and the approver's name
    (§10.1.7). A refund takes an `Idempotency-Key` and a refunded amount can never exceed the
    amount received, also under two simultaneous refunds. A refund of the whole of a bill leaves it
    for cancel by the cancel right.
16. **Receipt (T06; REQ-BIL-002, §10.1.5).** Every payment prints a receipt: receipt number, date,
    "Received with thanks the sum of rupees ... " in words, the patient, the mode and reference, each
    bill settled with the amount applied, the balance after the payment; a refund prints in the same
    layout as the refund note.
17. **Day close (T05; REQ-BIL-006; PO decision 6).** One close per branch per day, in the branch's
    calendar: opening cash (entered where `billing.opening_cash_entry` is on, else carried from the
    previous close), collections by mode from the day's payments, refunds, petty expenses (recorded
    with an expense head, amount, date and note, the heads kept in a new simple master), counted cash,
    and the difference to expected cash with a reason when it is not zero. A closed day is **locked**:
    payments, refunds, expenses and cancels dated to it are refused with a message; reception cannot
    close a day while an earlier day of the branch had money activity (payments, refunds or expenses) and
    was never closed; a day with no activity needs no close (Product Owner 2026-12-21). An administrator
    reopens a closed day with a reason (required),
    the reopen is audited, and the close is redone and keeps the earlier close as history. A branch's
    day-wise collection and transaction list is shown on the Day close screen (REQ-BIL-006); the wider
    report catalogue is F-20.
18. **Prints (T06; REQ-PRT-002 to REQ-PRT-008, AC-BIL-04; REQ-PRT-001 deferred).** Until the server PDF
    engine is chosen after phase 2 (Product Owner 2026-12-21), every F-11 print is a browser print page built
    with the shared print component (`PrintSheet`), like the F-06 OP slip and the F-09 case sheet, from print
    data the server builds from stored values; "download" is the browser's Save as PDF. This is a departure
    from REQ-PRT-001 (server-made PDF) for now; the engine, when chosen, takes the layouts over. One print
    service
    produces every print listed in §10.1 that F-11 owns: consultation bill (replaces the F-06 OP
    slip, with the OP ticket fields), procedure bill, consolidated bill, receipt, refund note and
    day close. The same page is printed and saved as PDF. The header comes from `printing.print_header`
    (logo, clinic name, header lines, branch address, phone and GSTIN) and the footer from the declaration
    and terms texts, a computer-generated line, and who prepared, billed and settled the bill with the
    times (REQ-PRT-006); the paper is A4 or A5 per print from `printing.paper_size`; line amounts are in
    paise and the total in the bill's rounding with the round-off line; the amount in words uses Indian
    numbering (lakh, crore) (REQ-PRT-004). A reprint is marked DUPLICATE and a cancelled bill prints
    CANCELLED with the reason and date (REQ-PRT-005). Each print and download writes an audit row with
    who, what and when and nothing typed from the bill (REQ-PRT-008). The layouts keep every field of the
    current print in its order, and the shaded additions of §10.1; the old vendor's branding is not
    carried over. The F-09 case sheet and the F-12 and F-15 prints move onto the engine in their own
    features; F-11 provides it as a shared service.
19. **Migrated bills (T01, T06; REQ-PRT-007).** The bill tables hold the columns a migrated bill needs
    (legacy trace columns, cess, stored amounts and snapshots, an origin of clinic or migration), and
    the print service reprints a migrated bill from its stored amounts and never recalculates it. The
    loading of the clinic's bills, payments and receipts is F-22; F-11 builds no loader.
20. **Permissions and isolation (Master PRD §3; inv#2, inv#3).** New permission codes, decided in the
    tech spec, cover viewing bills, creating and editing bills, taking payments, cancelling,
    approving refunds, closing the day, reopening a closed day, managing expense heads and expenses,
    and printing. Reception creates bills, takes payments and closes the day; the Manager cancels and
    approves refunds; only the administrator reopens a closed day. Every route declares one rule;
    every query is scoped to the organisation and the user's branches; another organisation's or
    branch's bill, payment or close answers not found.
21. **Audit, idempotency, concurrency and privacy (inv#6, inv#11, inv#18, inv#21).** Every bill, line,
    payment, allocation, refund, expense and day close is audited in the same transaction with before
    and after values; audit rows stay read-only. Bill create, payment and refund take an
    `Idempotency-Key`; a stale `version` on an edit answers 409; payment allocation and refund lock
    the bill rows in id order so two payments to one bill cannot over-apply it. Patient names,
    phone numbers and notes never appear in a log or error body.
22. **Screens (T07; UI standard).** Screens follow the approved prototype (`Renew-Prototype.html`):
    **Reception › Billing** (visit and patient bills, create consultation and procedure bills,
    outstanding list, bill detail with its print), **Reception › Payments** (take a payment, allocate,
    receipt, refund) and **Reception › Day close**. The tech spec compares them with the prototype and
    lists the differences for Product Owner approval. Loading, empty and error states on every data
    view; labelled, keyboard-accessible controls.
23. **Settings and switches (CLAUDE.md rule).** The F-11 settings already declared (`billing.cancel_window`,
    `billing.refund_limit_days`, `billing.rounding`, `billing.opening_cash_entry`,
    `billing.cess_on_new_bills`, `billing.payment_head_required`, `print.*`, `org.clinic_type`) move
    from the Later stage to Built, and `procedures.discount_limit_percent` is read by F-11. Four settings
    are added for requirement 2 (Product Owner 2026-12-21): the tax rate and the SAC of the consultation
    fee and of the registration fee, one value each for all doctors, empty meaning no GST on that fee. All are
    read only through `get_setting` (inv#16). **No new Settings switch is proposed**: the CLAUDE.md
    rule asks for one for a feature the current application lacks; the day close lock, the refund
    right and the prints are rules and rights of a feature the current application has (billing),
    controlled by permissions and by the existing settings, and a switch that turns the lock off
    would defeat it. The tech spec adds a setting only where a requirement needs a configurable value
    (for example the day close lock's cut-off), and the plan review may overrule this.

## Must include

- Tests for requirements 1 to 23 (T08), including: AC-BIL-01 (2,500.50 rounds to 2,500 with a
  round-off of minus 0.50, and the half-to-even cases both ways); AC-BIL-02 (a part-paid bill is on
  the outstanding list and settled on a later day); AC-BIL-03 (a cancel without a reason is refused,
  and the cancelled bill stays visible); AC-BIL-04 (each print shows the §10.1 blocks and fields in
  order); AC-BIL-05 (a visit with an acne procedure and a hair-loss consultation gives lines whose
  journeys split the revenue by treatment, checked on the stored lines). Tax and rounding cases for
  inclusive and exclusive entry, a zero-rated item, a missing rate, CGST and SGST halves summing to the
  line tax, and a rate change after billing leaving the saved bill unchanged. A repeated click makes
  one bill, one payment and one refund (REQ-NFR-006); two simultaneous payments to one bill never
  over-apply it; two simultaneous refunds never refund more than was received; two numbers are never
  equal and a failed save leaves no gap. A discount above the role limit is refused with the limit
  stated; the corporate discount applies its master percentage. Edit refused after a payment; cancel
  refused after the same-day window, without the right and without a reason; a refund refused without
  the approve-refunds right, without a reason, over the amount received and outside
  `billing.refund_limit_days`; a payment allocated across two bills and on account. A closed day
  refuses payments, refunds, expenses and cancels dated to it; reopen needs the administrator and a
  reason, and the close is redone with the earlier close kept. DUPLICATE on a reprint, CANCELLED on a
  cancelled bill, edit date on an edited bill, amount in words in Indian numbering, A4 and A5, and
  the audit row for every print and download. A migrated bill reprints from stored amounts without
  recomputing. Another organisation's or branch's records answer not found; the isolation tests are
  extended.
- Unit tests without a database (inv#9) of the GST split, inclusive and exclusive entry, the rounding,
  the amount in words, the status from allocations, the allocation rule, the refund limit, the cancel
  window, and the discount limit by role.
- The schema through Alembic migrations only (inv#4, inv#14): bill, bill line (with journey), bill
  version or edit history, payment, payment mode lines, payment allocation, refund, expense head
  master, expense, day close (with its reopen history); shared columns, `version`, `branch_id`,
  legacy trace columns, money as decimal(12,2), rates decimal(7,3), quantities decimal(12,3) (inv#10).
  Times in UTC; "today" in the branch's time zone. The patient ledger's kinds are widened for the
  entries F-11 posts (F-06's note).
- New permission codes declared and synced; every new route declares its access rule (inv#3). The
  bill category series exist for each active branch through the existing `ensure_bill_series_for_branch`.
- The print pages built with the shared print component and the server's print data (the server PDF
  engine is decided after phase 2; no new dependency in F-11) ("no
  unnecessary dependencies"), the print templates, and the print and download audit.
- Loading, empty and error states on every data view; desktop browser test and sign-off screenshots
  beside the prototype screens.
- Development data: invented bills, payments, refunds, expenses and day closes added to
  `seed-synthetic` (inv#8).
- At Verify: the canonical documents updated, and a Master PRD version that marks the F-11 task
  statuses and records the decisions of this feature (what is billed now, separate bills with a
  consolidated print, the role limit without approval, the refund right, the day close lock and
  reopen).

## Must not change

- F-01 to F-10 and F-21 behaviour and tests. F-06's visits and its charges rule, F-08, F-09's case
  sheet print page, F-10's journeys and F-04's masters are reused, not copied or altered beyond what
  F-11 calls. The visit's amounts due are read, not changed, except for the link to their bill.
- The F-03 number series engine, the print header and paper size services, and the audit design.
- The Master PRD statuses of requirements not in this feature, and F-12's discount approval request.
- Ports 8030 and 5180; the earlier app and its servers. The current application at `localhost:8090`
  is a reference only; no name, number or clinical text from it enters code, tests, seeds, screenshots
  or documents.

## Open product decisions

None open. The six decisions below were taken by the Product Owner in definition on 2026-12-21.

## Decision log

Decided with the Product Owner in definition (2026-12-21) and folded into the requirements above. The rows
headed "Tech spec decision" were decided on the tech spec's Open architecture decisions the same day,
before the planning review, and corrected requirements 2, 10, 17, 18 and 23.

| Question | Recommendation | Decision |
|---|---|---|
| Which feature first? F-12 was asked first but depends on F-11's bills, payments and PDF engine | F-11 first | Define F-11 first (Product Owner, 2026-12-21) |
| What should reception be able to bill when F-11 ships, given procedure confirmation (F-12) and dispensing (F-15) come later? | Consult + procedure | Consultation bills (registration fee and consultation charge from the doctor master, by F-06's charges rule) and procedure bills where reception picks procedures from the pricing master as in the current application, each line tagged to a journey; F-12 later feeds confirmed procedures into the same bills and adds packages; F-15 adds medicine lines and the pharmacy bill. Requirements 2, 3 (Product Owner, 2026-12-21) |
| How are a visit's charges put into bills: separate bill types with their own numbers and a "Final report", or one bill (REQ-BIL-008)? | Separate + consolidated | Separate consultation and procedure bills, each with its own per-branch number series and print; a consolidated bill for the visit printed from them (§10.1.4); one payment can settle several bills; every line keeps its journey, so revenue by treatment is correct (AC-BIL-05). Requirements 1, 4, 9, 10 (Product Owner, 2026-12-21) |
| What should F-11 do about discounts until F-12's approval (REQ-PRC-011, D-28)? | Role limit now, approval in F-12 | The discount limit per role (a setting; Master PRD default Manager 100%) and the corporate discount from the master are built now; a discount above the user's limit is refused with a clear message; F-12 adds the approval request. Requirement 8 (Product Owner, 2026-12-21) |
| F-11-T03 says refunds need approval. Who approves and how? | Refund right, no request | A refund is recorded only by a user holding a new approve-refunds right (Admin and Manager by default), with a reason, against a paid bill within `billing.refund_limit_days`; no request-and-wait step; the refund note names the approver. Requirement 15 (Product Owner, 2026-12-21) |
| What happens to a branch's day once it is closed? | Locked, admin reopens | One close per branch per day; a closed day is locked for payments, refunds, expenses and cancels dated to it; an administrator reopens it with a reason and the close is redone. Requirement 17 (Product Owner, 2026-12-21) |
| Tech spec decision 1: which server PDF engine? | WeasyPrint (ReportLab the alternative) | Decide later, after phase 2. Until then every F-11 print is a browser print page built with the shared print component (A4 or A5 per setting, header and footer from print settings, DUPLICATE and CANCELLED marks, amount in words, every print audited; download through the browser's Save as PDF); a departure from REQ-PRT-001 for now. Requirement 18, Deferred (Product Owner, 2026-12-21) |
| Tech spec decision 2: where do the consultation and registration fees take their GST rate and SAC? | Fields on the doctor master | One organisation setting for all doctors: the tax rate and SAC of the consultation fee and of the registration fee; empty means no GST on that fee. Requirements 2, 23 (Product Owner, 2026-12-21) |
| Tech spec decision 5: is the payment head on the payment or on the bill? | On the bill | On the bill: while `billing.payment_head_required` is on, a bill cannot be saved without one. Requirement 10 (Product Owner, 2026-12-21) |
| Tech spec decision 11: what is the "open draft" that blocks a day close? | An earlier day with activity and no close | A day cannot be closed while an earlier day of the branch had money activity and no close; days with no activity need no close. Requirement 17 (Product Owner, 2026-12-21) |
| Tech spec decision 10: what prints once a visit is billed? | Bill, slip if unbilled | A billed visit prints the consultation bill; the browser OP slip stays for a visit with nothing to bill; F-06 unchanged. Requirement 18 (Product Owner, 2026-12-21) |

Inferred from the Master PRD and the repository, not asked, and open to correction at plan review:

- Lane High-Risk (requirements above; money, locks, numbering, the prints).
- A bill is edited only while unpaid and cancelled with permission and a reason within the same-day
  window, the original kept (REQ-BIL-005, BR-BIL-046; requirements 13, 14). Statuses Unpaid, Part paid,
  Paid, Cancelled (requirement 11).
- The outstanding list and later settlement (D-20); payments split across modes, on account, and
  allocated to bills (requirements 10, 11).
- Every F-11 print is a browser print page (the server PDF engine after phase 2) with DUPLICATE and CANCELLED marks, paper size
  per print setting, header and footer from print settings, the amount in words in Indian numbering,
  and every print and download audited (requirement 18); the F-06 OP slip is replaced by the
  consultation bill print.
- GST per line from the master rate and HSN/SAC, inclusive or exclusive entry, CGST and SGST; rates
  fixed at billing; totals to the rupee half to even with a round-off line; cess only on migrated
  bills unless the setting is on (requirements 5 to 7).
- Migrated bills reprint from stored amounts and are never recalculated; the migration loader is
  F-22 (requirement 19).
- Bill numbers are per-branch series with a financial-year prefix, receipts and refund notes on the
  receipt series (requirement 9).
- The consolidated bill creates no bill row and no number; it is a print of the visit's bills
  (requirement 4).
- A day close with no payments is allowed (a zero day), and an expense dated to a closed day is
  refused (requirement 17).
- New permission codes and the "bill with no journey where journeys are switched off" rule are left to
  the tech spec (requirements 1, 20).
- No new Settings switch is proposed, with the reason in requirement 23.
- Reports only as far as AC-BIL-05 needs (the revenue split is checked on the stored lines); the
  report catalogue is F-20.

## Deferred / out of scope

- Share an invoice through WhatsApp (REQ-BIL-007, Should): the WhatsApp feature (F-24), which sends
  the invoice once the server PDF engine exists.
- The server PDF engine (REQ-PRT-001: every print produced on the server as a PDF from a template): the
  Product Owner decides the engine after phase 2 (2026-12-21); until then F-11's prints are browser print
  pages, and the engine takes their layouts over.
- Procedure confirmation, "Procedures to confirm", packages and package payment, payment before the
  procedure queue, and the discount approval request and approver roles (REQ-PRC-011): F-12.
- Medicine lines, the pharmacy bill, its series switch and A5 layout, drug licence numbers, and the
  pharmacy money rules: F-14 and F-15.
- The report catalogue, dashboards and revenue by treatment reports: F-20. Moving the F-09 case
  sheet and the later F-12, F-13 and F-15 prints onto the server PDF engine: after the engine decision
  (phase 2).
- Loading the clinic's past bills, payments, receipts and ledger balances, and the cess on them:
  F-22.
- Outside-location billing (`locations.outside_billing`, D-32): F-19.
- Tablet testing (a later pass); mobile web testing is paused (decision 7744215012 on #11).

## External obligations

None identified: F-11 calls no external service. The GST rates and HSN/SAC come from the clinic's
own masters (D-30), and the GSTIN is entered on the master review (§11); the clinic must supply the
declaration and terms texts (`print.declaration_text`, `print.terms_text`) and the expense heads
before go-live.
