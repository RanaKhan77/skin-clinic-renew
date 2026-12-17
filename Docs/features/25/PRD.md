# PRD — F-04 Master data (#25)

Master PRD feature **F-04** (`Docs/MASTER-PRD.md` §17, MPRD-REN v0.1.2). Lane: **High-Risk** (the
change surface includes the schema of about 30 master tables through `backend/alembic/`, the rates
and tax that billing will use, and a file import).

**Canonical documents.** Read at `develop` `791fe221a9b4a6a31ffc6ddc88900b05114a982b`:
`Docs/invariants.md`, `Docs/Architecture.summary.md`, `Docs/glossary.md`,
`Docs/codebase-state.md`. Architecture sections relied on: *Components* (Modules, Screens),
*Request path*, *Data and integrations* (settings, private file storage), *Runtime owners* (who may
call an endpoint, which rows a user may see, change history, schema). Invariants that apply:
inv#1, inv#2, inv#3, inv#4, inv#5, inv#6, inv#8, inv#9, inv#10, inv#11, inv#12, inv#13, inv#14.

## Problem

Every later module chooses from lists, rates and profiles that the clinic must be able to change
without a release (§6.16): doctors and their fees and timings, treatments and their rates and tax,
payment modes and bill categories, referral agents and discounts, clinical lists, medicines and
suppliers. None of these exist yet. Registration (F-06), appointments (F-08), consultation (F-09),
procedures (F-10), billing (F-11) and pharmacy (F-14, F-15) cannot start without them, and the
migration (F-05) needs their tables to load the current application's masters into.

## Who is affected

- The organisation administrator, who maintains the masters.
- Reception, doctors, procedure staff and the pharmacist, who choose from them on every record.
- The Manager / Owner, who reviews rates and discounts.
- The migration (F-05), which loads every master by legacy key into these tables.

## Expected outcome

An administrator maintains every master assigned to F-04 from Admin › Masters: adds, edits,
deactivates and imports from Excel. A deactivated value stays on the records that used it and is
no longer offered for new ones; nothing is deleted; every change is audited; rate changes apply to
new bills only.

## Product requirements

1. **Shared master rules (T08; REQ-MST-007, BR-MST-054 to 056).** Every master supports add, edit
   and deactivate. Master values are **never deleted** (inv#5): a mistake is corrected by editing
   or hidden by deactivating (decided in definition). A deactivated value stays on the records that
   used it and is not offered for new ones. Values the system needs are **locked** and cannot be
   deactivated. Each list shows where a value is used ("Used in") where that is known. Every change
   is audited (inv#6); an edit from an outdated copy is refused and a repeated create makes one
   record (inv#11). Codes and names are unique where the master has them.
2. **Doctors and weekly timings (T01; REQ-MST-002, §9.13.5).** A doctor has display name,
   designation, department, consultation fee, free revisit days, registration fee and validity,
   consultation and procedure commission percentages, registration number, qualification, photo
   and signature (private files, inv#12), the branches where they work, and an optional link to
   the doctor's user account. Weekly timings per branch: day, start, end, slot length, break, valid
   from and valid to. Slots, holidays, leave and booking are F-08 (decided in definition).
   Departments are F-02's.
3. **Treatments and rates (T02; REQ-MST-004, §9.13.6).** Treatment categories. The treatment
   (procedure master) has code, name, description, category, clinical type (Medical or Cosmetic),
   whether it is clinical, tax rate, HSN/SAC, duration, default sessions, consent required and
   consent form, photos required, required details, and the procedure-flow options of §9.13.6. Its
   rate has an effective date: a new rate applies from its date to new bills only; saved bills keep
   their rate (inv#10).
4. **Tax, payment modes and bill categories (T03; REQ-MST-004, REQ-MST-006, §9.13.7).** Tax rates
   with CGST, SGST and IGST percentages, cess flag and valid from / to; the cess type is kept for old
   bills and is not offered for new ones. The GST rate list offered on items. Payment modes. Bill
   categories; adding a bill category creates its number series through F-03's engine.
5. **Referral agents, corporate discounts, enquiry sources (T04; §9.13.8).** Referral agents with
   type, contact details and commission (percent or fixed amount); corporate discount schemes with
   their percentage; enquiry sources.
6. **Clinical masters (T05; REQ-MST-005, §9.13.9).** Clinical fields (vitals: label, unit, field
   type, normal range, order, required); diagnosis keywords; document types (name, applies to);
   investigation categories and investigations (name, description, cost, rate, reference range).
7. **Pharmacy masters (T06; REQ-MST-005, §9.13.10, §9.13.11).** Medicines and items (item code,
   name, kind, category, brand, sale and purchase units, units per pack, reorder level, sales
   margin, last purchase rate, HSN, GST rate, barcode, generic name, prescription defaults, shelf,
   schedule and prescription required, minimum stock, maximum discount); item categories, brands,
   units, shelves, generic names; suppliers (code, name, type, ledger name, address, place, state,
   country, phone, email, contacts, credit days, GSTIN, PAN, old tax numbers, drug licence number,
   bank details); places, states (with GST state code) and countries.
8. **Simple lists without another home (decided in definition).** Appointment types, genders and
   purchase types are maintained here, with the same simple-list screen as payment modes and bill
   categories. Notification templates (F-24), checklists and concerns (F-07) and expense heads
   (F-11) are built with the features that use them.
9. **Excel import (REQ-MST-007, D-26; decided in definition).** Every master can be imported from
   Excel: download the master's template, fill it, upload it, see every row's errors before saving,
   then save the valid rows together. Rows are matched to existing records by code (or name where
   the master has no code), so a repeated import updates rather than duplicates. The import follows
   the same rules as the screen (required fields, ranges, lookups, locked values, permissions) and
   is audited. It is behind the Settings switch `masters.excel_import` (default **on**), because the
   current application has no Excel import.
10. **Admin › Masters (T07; prototype).** Following the approved prototype's "Masters & pricing":
    one entry per master, a list with search and status filters (all, active, inactive), inline add
    for simple lists, an edit form for rich masters (doctor, treatment, medicine, supplier, referral
    agent, corporate discount), deactivate and reactivate, "Used in" counts, locked values marked,
    and Import. The menu shows the screen only to users with the masters permission; the server
    checks every action (inv#3). Loading, empty and error states; keyboard access; responsive at
    every width, with browser tests and sign-off screenshots beside the prototype at desktop width
    (Product Owner decision 7744215012 on #11: tablet in one later pass, mobile web paused) (inv#13).
11. **Isolation.** Masters belong to the organisation; doctor branches and timings follow the
    user's branches (inv#2). No master of one organisation is read or changed by another.

## Must include

- Tests for requirements 1 to 11, including the T08 rules: a deactivated value still shows on the
  record that used it and is not offered for a new one; a locked value cannot be deactivated; no
  master row can be deleted through any route; a rate change leaves an earlier rate for earlier
  dates; an import previews errors and saves nothing invalid; another organisation's masters answer
  not found.
- The schema through Alembic migrations only (inv#4, inv#14); every master table with the shared
  columns and legacy trace (REQ-DM-002, REQ-DM-005) and every field of its source (REQ-DM-004).
- Money and rates as exact decimals (inv#10).
- New permission codes declared and synced; every new route declares its access rule (inv#3).
- The `masters.excel_import` setting in F-03's registry.
- At Verify: canonical documents updated for what F-04 changes, and a Master PRD version marking
  the F-04 task statuses and the masters moved to F-07, F-08, F-11 and F-24.

## Must not change

- F-01, F-02 and F-03 behaviour and tests.
- Ports 8030 and 5180; the earlier app and its servers.
- `develop` and `main`: only the Product Owner merges or pushes them (inv#1).
- No real data: development and test masters are invented; the current application's masters
  arrive only through migration F-05 (inv#8). No production environment, no DNS.

## Product decisions (all resolved in definition, folded into the requirements above)

| Question | Recommendation | Decision |
|---|---|---|
| Excel import (REQ-MST-007, D-26) is in no F-04 task | One generic import for every master, driven by each master's field list, behind `masters.excel_import` (default on) | Approved (Product Owner, 2026-12-15) |
| Doctor timings and leave are listed in both F-04-T01 and F-08-T01 | F-04: doctor master and weekly timings (migration loads them); F-08: slots, holidays, leave and booking | Approved (Product Owner, 2026-12-15) |
| May a never-used master value be deleted (BR-MST-054)? | No: deactivate only, fix mistakes by editing, lock values the system needs (inv#5) | Approved (Product Owner, 2026-12-15) |
| Masters named in REQ-MST-006 and §9.13.13 but in no F-04 task | Appointment types, genders and purchase types here; notification templates F-24, checklists and concerns F-07, expense heads F-11 | Approved (Product Owner, 2026-12-15) |

## Dependencies

- **F-02 (#11):** departments, users (doctor's user link), roles and the default-roles mechanism
  for the new permission codes.
- **F-03 (#19):** the settings registry (`masters.excel_import`) and the number series engine
  (`ensure_series` for each bill category).
- Implementation starts after both are merged into `develop`; planning can proceed now.

## Deferred / out of scope

- Slots, holidays, leave and booking: F-08.
- Checklists and concerns: F-07. Notification templates: F-24. Expense heads: F-11.
- Loading the current application's masters and the master review sign-off: F-05.
- Using the masters on records (registration, bills, prescriptions): the features that own them.

---

*Frozen revision: <commit SHA, filled in once the planning package is approved>.*
