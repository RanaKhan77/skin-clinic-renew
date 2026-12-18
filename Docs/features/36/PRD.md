# PRD — F-05 Migration framework and master load (#36)

Master PRD feature **F-05** (`Docs/MASTER-PRD.md` §17, MPRD-REN v0.1.4). Lane: **High-Risk** (it is the
only path by which real clinic data enters the new database; it adds schema through `backend/alembic/`,
reads an external database, and carries passwords and API keys over protected).

**Canonical documents.** Read at `develop` `bd0ea6720f9d96b13e752e1c4e0097128822cfed`:
`Docs/invariants.md`, `Docs/Architecture.summary.md`, `Docs/glossary.md`, `Docs/codebase-state.md`.
Architecture sections relied on: *Components* (Modules, Screens), *Data and integrations* (settings,
private file storage), *Runtime owners* (who may call an endpoint, which rows a user may see, change
history, schema). Invariants that apply: inv#2, inv#3, inv#4, inv#5, inv#6, inv#7, inv#8, inv#9,
inv#10, inv#11, inv#13, inv#14.

## Problem

The new build must start with the clinic's own masters and settings, not lists typed in by hand
(REQ-MD-001): its doctors, treatments and rates, tax, payment modes, users and roles, medicines,
suppliers and the rest of Appendix A.1. The current application keeps them in a SQL Server database
with 130 tables, some lists only as free text inside transactions, some values that break the new
rules, and passwords in plain text (Appendix A.3). Without a repeatable, checked master load, the
clinic cannot review its data before go-live, and the later history migration (F-22) has nothing to
link to.

## Who is affected

- The Product Owner, who runs migration trials and the final run.
- The organisation administrator and the clinic, who review the master review and sign it off.
- Every later feature, which uses the loaded masters; F-22, which links history to them by legacy key.

## Expected outcome

A migration run reads a copy of the current application's database read-only, checks that every table
and column with data has a destination, loads every master and setting of Appendix A.1 into the new
database (updating by legacy key on a repeat run), and reports counts only. The clinic opens
Admin › Migration › Master review, fills the added fields, checks the value maps and the seeded lists,
and signs the review off.

## Product requirements

1. **Read-only source connection (T01; REQ-MIG-101).** The migration connects to a restored copy of the
   current application's SQL Server database through ODBC, read-only. The connection is one setting
   given to the run (never committed, never logged); the run refuses to start without it. Nothing is
   ever written to the source.
2. **Table inventory check (T01; REQ-MIG-101).** Each run starts by reading the source's table list with
   row counts. A table that holds data and has no entry in Appendix A.4 stops the run before anything is
   loaded, naming the table.
3. **Column dispositions (T02; REQ-MIG-102).** Every column of every table with data has exactly one
   disposition: mapped, derived (with its comparison), archived, or protected as a secret. A column
   without one stops the run, naming the table and column.
4. **Run records (T03).** Tables `migration_run` (each run: kind trial, dry or final; started, finished,
   by whom, outcome, counts per table), `migration_map` (legacy table and key → new record),
   `migration_value_map` (old free-text value → new master value, reviewed) and `legacy_record` (source
   table, source key, linked patient where known, source row without secret columns; read-only).
5. **Master loaders (T04; REQ-MD-001 to 003, REQ-MIG-002, REQ-MIG-105, REQ-MIG-106, REQ-MIG-108).**
   Every master and setting of Appendix A.1 is loaded into its F-02, F-03 or F-04 home:
   - a repeat run finds each row by its legacy key and updates it, never adding it twice;
   - every value is loaded, inactive and unused ones included; values inactive in the source come in
     inactive;
   - a value that breaks a rule of the new system (for example a GST percentage that is not a valid GST
     rate) is loaded inactive and listed for the clinic; it is never dropped;
   - links are resolved by the current application's codes; a missing master gets an inactive legacy
     master built from what the referencing row holds;
   - times in local time are converted to UTC, the placeholder date 1 January 1900 becomes empty, and a
     date stored as text that cannot be parsed is listed;
   - treatment categories, procedures, rates, GST and HSN/SAC are loaded and listed for the clinic to
     check (REQ-MIG-002).
6. **Dry run (REQ-MIG-105).** A dry run does everything a trial does and then undoes it, keeping only its
   report and run record.
7. **Value maps (T05; REQ-MD-005).** Lists the source keeps as free text inside transactions (payment
   modes, genders, bill types, appointment types, purchase types, statuses) become masters built from
   the distinct values found; each old value is mapped to a new value in `migration_value_map`, which
   the clinic reviews and can change before the final run.
8. **Protected secrets (T06; REQ-MD-006, D-34).** Passwords are never stored, reported or logged in
   readable form: a trial brings users in with no usable password (the staged copy has none, Appendix
   A.3); the final run reads each password from the source and turns it into a one-way hash as it is
   read, and the user must change it at first sign-in (setting, default on). API keys and gateway
   credentials are stored encrypted (inv#7). No secret reaches `legacy_record`, a report or a log.
9. **Starting values (REQ-MD-007).** Values are seeded only for masters the current application does not
   have (§9.13.13); each seeded list is shown on the master review for the clinic to confirm.
10. **Admin › Migration › Master review (T07; REQ-MD-004, DM-Q-04).** One screen lists every loaded master
    with its counts, the values loaded inactive and why, the added fields the clinic must fill before
    go-live (for example the treatment category and consent requirement of each procedure, with the
    proposed category shown), the value maps, and the seeded lists. The clinic signs the review off; the
    sign-off records who and when, and a later run that changes a master clears it. Loading, empty and
    error states; keyboard access; responsive at every width, with browser tests and sign-off
    screenshots at desktop width (Product Owner decision 7744215012 on #11) (inv#13).
11. **Counts-only reports (REQ-MIG-110).** Every report, screen and log of a run shows record IDs and
    counts, never names, phone numbers or clinical text.
12. **Who may run and review.** Running a migration is an administrator command; the master review needs
    a migration permission, declared and synced like every other permission; the server checks every
    action (inv#3). Everything is limited to the organisation being loaded (inv#2).

## Must include

- Tests for requirements 1 to 12 on an **invented copy of the old table structure** (T08): a table with
  data missing from A.4 stops the run; a column without a disposition stops the run; a second run
  updates and adds nothing; an inactive or rule-breaking value is loaded inactive and listed; a missing
  linked master becomes an inactive legacy master; a dry run leaves no rows; reports contain counts
  only; no password or key appears in `legacy_record`, a report or a log; a final-run password becomes
  a hash that signs in and forces a change.
- No SQL Server and no real data in the tests or in CI.
- The schema through Alembic migrations only (inv#4, inv#14); money and rates as exact decimals (inv#10).
- New permission codes declared and synced; every new route declares its access rule (inv#3).
- At Verify: canonical documents updated for what F-05 changes, and a Master PRD version marking the
  F-05 task statuses.

## Must not change

- F-01 to F-04 behaviour and tests.
- Ports 8030 and 5180; the earlier app and its servers; the current application and its database.
- `develop` and `main`: only the Product Owner merges or pushes them (inv#1).
- No real data in code, tests, fixtures, screenshots, documents or commits (inv#8). The restored copy
  and its connection details never enter the repository.

## Product decisions (resolved in definition, folded into the requirements above)

| Question | Recommendation | Decision |
|---|---|---|
| How does the migration read the current application's data? | Directly and read-only from a restored copy of the SQL Server database through ODBC; tests and CI use an invented copy of the old table structure | Approved (Product Owner, 2026-12-16) |
| What counts as done for the first real master load? | F-05 builds and fully tests the tool and the master review with invented data only; the first real trial load is a separate step the Product Owner approves, run into its own local database with counts-only reports, and the merge does not depend on it | Recommended answer taken when the Product Owner asked to continue (2026-12-16) |

## Dependencies

- **F-02 (#11, merged):** organisation, branches, departments, users and roles, the homes of A.1 §9.13.1
  to §9.13.4.
- **F-03 (#19):** the settings registry and the number series engine (A.1 §9.13.1 and §9.13.2).
- **F-04 (#25):** the master tables of A.1 §9.13.5 to §9.13.11 that the loaders fill.
- Implementation starts after F-03 and F-04 are merged into `develop`; planning can proceed now.

## Deferred / out of scope

- History (patients, visits, case sheets, procedures, bills, payments, pharmacy, stock, appointments,
  documents, audit), journey linking (REQ-MIG-113, REQ-MIG-114), name mapping (REQ-MIG-107),
  reconciliation (REQ-MIG-103, REQ-MIG-104), Admin › Migration › Earlier records and the cutover runbook:
  F-22 (delivery phase 2, D-41).
- Running the first real trial load: a separate Product Owner–approved step (decision above).
- The Indian-region staging environment: F-23 (delivery phase 2).

---

*Frozen revision: <commit SHA, filled in once the planning package is approved>.*
