# Technical Specification — F-05 Migration framework and master load (#36)

*Based on the PRD: `Docs/features/36/PRD.md` @ `5cdecef622e37a289dd081b32836f217abc298de`.*

Lane: High-Risk. Canonical documents read at `develop` `bd0ea67` (F-01 and F-02 merged):
`Docs/Architecture.summary.md` (sections *Components*, *Request path*, *Data and integrations*,
*Runtime owners*), `Docs/invariants.md`, `Docs/glossary.md`, `Docs/codebase-state.md`. Not merged
yet and read from their branches: F-03's code and tech spec on
`origin/feature/F-03-settings-registry` @ `75b991e` (settings registry, `get_setting`,
`set_setting`, number series engine; migration head `471d29e1a728`), and F-04's tech spec on
`origin/feature/F-04-master-data` (planned, not built: the `MasterDef` catalogue, `validate_row`,
the master tables and `system_code` locked values; see `EXT-36-1`, `EXT-36-2`). The source
database is described only from Master PRD Appendix A.1, A.3 and A.4 (structure and counts); no
copy of the current application's data was opened. Applicable invariants: inv#1, inv#2, inv#3,
inv#4, inv#5, inv#6, inv#7, inv#8, inv#9, inv#10, inv#11, inv#13, inv#14, inv#15.

## Architecture

F-05 adds one backend module, `backend/app/modules/migration/`, one command-line command
(`migrate`), and one screen, Admin › Migration › Master review
(`frontend/src/features/migration/`). Loaders never write tables directly when a service exists:
they call the F-02, F-03 and F-04 services and models, so the rules of the new system are checked
by the same code as on the screens. The request path of the review screen is the standard one
(*Request path*: screen → `lib/api.ts` → declared rule → service → `scoped` query → PostgreSQL,
audited in the same transaction).

**Run flow (one command, one transaction).**

```
python -m app.cli migrate --kind trial|dry|final --organisation <code> --operator <username>
        [--source-label "<text>"] [--confirm-final]
  1. read MIGRATION_SOURCE_ODBC from the environment (refuse if empty; never logged)
  2. operator = an active user of the organisation holding migration.manage (else refuse)
  3. take pg_try_advisory_xact_lock(organisation) (refuse a second concurrent run)
  4. migration_run row created and committed (status running)
  5. connect read-only; refuse unless the source is read-only for this login (Security)
  6. inventory check (A.4)            -> stop: unmapped table with rows
  7. column check (dispositions)     -> stop: column without a disposition
  8. SAVEPOINT; loaders in A.1 order; counts and issues collected in memory
  9. dry: ROLLBACK TO SAVEPOINT       trial/final: RELEASE
 10. migration_run updated (status, counts, issues), sign-off cleared if a master changed; COMMIT
```

A run loads everything or nothing: any stop or error rolls the savepoint back and leaves only the
run record with its outcome. The same savepoint mechanism works on the test database, whose
fixture already runs every test inside an outer transaction (`tests/conftest.py`,
`join_transaction_mode="create_savepoint"`).

**Module layout.**

| File | Responsibility |
|---|---|
| `source.py` | `SourceReader` protocol (`tables() -> {name: rows}`, `columns(table)`, `rows(table, columns)`, `distinct(table, column) -> [(value, count)]`, `check_read_only()`); `OdbcReader` (pyodbc, SQL Server) and `SqliteReader` (stdlib `sqlite3`, tests only). Both build the same `SELECT [col], … FROM [table]` text from identifiers taken from the source's own catalogue; no other statement exists in the module. |
| `inventory.py` | The A.4 table registry: every table name with its class (`data` with destination section and owning feature F-05 or F-22, `empty`, `framework` by the `aspnet_` prefix) and `check_inventory(reader)`. |
| `columns.py` | The column disposition registry: per table, per column, exactly one of `mapped(target)`, `derived(comparison)`, `archived`, `secret`, and `check_columns(reader, tables)`. |
| `models.py` | `MigrationRun`, `MigrationMap`, `MigrationValueMap`, `LegacyRecord`, `MasterReviewSignoff` |
| `engine.py` | the run flow above; `RunContext` (run, actor, reader, counts, issues, organisation, branch map); `upsert_by_legacy`; `ensure_legacy_master`; `archive_row`; error scrubbing |
| `convert.py` | source value conversions: local time → UTC in the branch's time zone, 1 Jan 1900 → empty, dates stored as text (accepted formats listed in the module; an unparseable one is an issue), Yes/No and 0/1 → bool, decimals exact (`Decimal(str(v))`, never float) |
| `loaders/` | one module per A.1 section: `organisation.py` (9.13.1, 9.13.2), `access.py` (9.13.3, 9.13.4), `doctors.py` (9.13.5), `treatments.py` (9.13.6), `billing.py` (9.13.7, 9.13.8), `clinical.py` (9.13.9), `pharmacy.py` (9.13.10, 9.13.11), `archive_only.py` (9.13.9 questionnaire, 9.13.12; Open architecture decisions 2) |
| `value_maps.py` | value-map kinds (below), distinct-value collection, proposal rules, resolution used by the loaders |
| `starting_values.py` | the starting values of §9.13.13 (treatment categories with their proposal keywords, enquiry sources), seeded only where absent |
| `review.py` | the master review: per master counts, values loaded inactive with the reason, added fields to fill, value maps, seeded lists, sign-off |
| `routes.py`, `schemas.py` | the Admin › Migration API |

**How each requirement is met.**

| PRD req. | Design |
|---|---|
| 1 Read-only source | `OdbcReader` connects with the string in the environment variable `MIGRATION_SOURCE_ODBC`, read only inside the `migrate` command (it is not an application setting, so the API process never holds it) and with `ApplicationIntent=ReadOnly`. The run refuses to start without it. The reader can only issue `SELECT`; it never commits; `check_read_only()` refuses the run unless the database is `READ_ONLY` (`DATABASEPROPERTYEX(DB_NAME(), 'Updateability')`) or the login has no `INSERT`, `UPDATE`, `DELETE` or `ALTER` permission on it (`HAS_PERMS_BY_NAME`). Identifiers are taken from `INFORMATION_SCHEMA` of the source and quoted with `[]`; no value is ever placed in SQL text. |
| 2 Table inventory | `check_inventory`: reads `INFORMATION_SCHEMA.TABLES` (base tables) and an exact `COUNT(*)` per table. Names are compared case-insensitively. A table with rows that is not in the registry, or an `empty` table that now has rows, stops the run naming the table and its count; a registry table missing from the source is reported (not a stop). The registry holds the 130 tables of A.4; a test reads the A.4 tables of `Docs/MASTER-PRD.md` and fails if the registry and the appendix differ. |
| 3 Column dispositions | `check_columns`: for every table the run reads (Open architecture decisions 1), every source column must have exactly one disposition; a missing one stops the run naming table and column. A registry entry for a column the source does not have is allowed (the staged copy has no `tbl_Login.password`, A.3). `derived` names its comparison (for example `Tbl_ItemRate.Ruby_Rate` compared with `Tbl_Item.Ruby_PurchaseRate`, a difference listed; `tbl_Hospital.billyearprefix` compared with the financial-year label). `secret` columns are never selected except by the final run (req. 8). |
| 4 Run records | Tables below. Every row read is kept whole, minus `secret` columns, in `legacy_record` (REQ-MIG-112), which is what makes `archived` columns safe: nothing is dropped. |
| 5 Master loaders | Each loader reads its tables, converts values (`convert.py`), resolves links through `migration_map` by the source codes, and writes through `upsert_by_legacy(ctx, model, legacy_table, legacy_id, values)`: it finds the row by `migration_map` (organisation, legacy table, legacy key, target table), else inserts with the legacy trace set (`legacy_source = "medica360"`); on a repeat run it updates **only the fields that come from the source** — added fields the clinic has filled are never overwritten — and counts inserted, updated and unchanged. Rules: every row is loaded, inactive ones inactive (REQ-MD-002); each row passes F-04's `validate_row` for its `MasterDef` (the single authority for what a master allows), called with references to inactive rows allowed; a row that fails a rule is loaded **inactive** with an issue (rule code, field, legacy key), never dropped (REQ-MD-003): a required text that is empty gets `(missing <field>)`, a value that would break a unique index gets the legacy key appended. A GST percentage outside the setting `masters.valid_gst_rates` is such a rule. A code that points to a missing master calls `ensure_legacy_master(ctx, master, code, snapshot)`, which creates an inactive row from what the referencing row holds (REQ-MIG-106); the four deleted treatments of 9.13.6 are built this way from the distinct `tid`, `tname`, `type`, `hsncode` and rate of `Tbl_OPTreatment` lines (those columns only). Times: `convert.py` (REQ-MIG-108). Treatments, rates (`procedure_rate` effective from the run date), tax type, GST and HSN/SAC are listed on the review (REQ-MIG-002). Order (REQ-MIG-109, masters part): organisation and branch → departments → roles → starting values and value maps → tax and GST → referral, corporate, enquiry → clinical → pharmacy, suppliers and places → treatments → doctors and timings → users → number series → settings. |
| 6 Dry run | `--kind dry`: the whole run inside the savepoint, then `ROLLBACK TO SAVEPOINT`; the run record (counts and issues) is written afterwards, so it is the only row left. |
| 7 Value maps | `migration_value_map` rows, one per kind and distinct old value, with the number of source rows that carry it. Kinds built in F-05, each with an F-04 or F-02 home: `payment_mode` (`Tbl_PaymentDetails.mode`; `NIL` mapped to "not a mode", 9.13.13), `gender` (`Tbl_Patient.gender`, `Tbl_WalkInPatient.gender`; empty → "Not stated"), `bill_category` (`Tbl_PatientBills.billtype`, plus Consumables when `Tbl_PatientBillsConsumables` has rows), `appointment_type` (`Tbl_AppointmentEntry` type column), `purchase_type` (`Tbl_Purchase.purchasetype`, `Tbl_PurchaseDetails.purchasetype`), `referral_source` (`Tbl_Patient.reference` → an enquiry source, a referral agent or Other, 9.13.8), `bill_series` (`Tbl_Codes` names `BillNo`, `BillNoCons`, `BillNoPharma`, `BillNoConsPharma` → a bill category), `role_template` (each user type → the seeded role whose default permissions the new role starts from, 9.13.3) and `treatment_category` (each treatment → its proposed category, DM-Q-04). Only `distinct(table, column)` is read from transaction tables: values and counts, never rows. Proposal: an old value whose normalised text (trimmed, case-folded) equals an existing value or a locked value's default name (`system_code`, F-04) maps to it; otherwise a new master value is created from the old text (the list is "built from the distinct values found", REQ-MD-005); a treatment's category is proposed by the keywords of the starting list; an unmatched user type gets no template (role without permissions, listed). A row the clinic changed (`reviewed_at` set) is never re-proposed by a later run. Free-text statuses: Open architecture decisions 2. |
| 8 Protected secrets | Trial and dry runs never select a `secret` column. The final run (`--kind final --confirm-final`) selects `tbl_Login.password` only, and the users loader turns it into an Argon2id hash with the existing `core.security.hash_password` in the same expression that reads it; the plain value is never assigned to the run context, a report, an issue, `legacy_record` or a log. `must_change_password` follows `security.require_change_after_migration` (F-03, default on; its stage becomes `built`). An empty source password leaves no usable password (null hash) and is listed by legacy key. A final run against a source without the password column stops. A trial never touches an existing `password_hash`. API keys: Open architecture decisions 3. Audit rows of `app_user` already mask `password_hash` (F-01 `__audit_masked__`). |
| 9 Starting values | `starting_values.py`: the treatment categories of 9.13.6 (with their proposal keywords), the enquiry sources Walk-in, Phone, Website, WhatsApp, Other (only those not already present, 9.13.8), "Not stated" gender. Each is created only where absent, marked in the run's counts as seeded, and listed on the review for the clinic to confirm. Permissions per role start from F-02's defaults; settings keep F-03's defaults. |
| 10 Master review | Screen and API below. Sign-off: `POST /admin/migration/review/sign-off` records who and when for the latest completed trial or final run; it is refused (409 `review_incomplete`) while a value map has no target or a required added field is empty. A later trial or final run that inserts or updates any master row or value map, or a value-map change on the screen, deactivates the current sign-off (it stays in the table as history, with the run or user that cleared it). |
| 11 Counts only | Run output, `migration_run.counts` and `issues`, and log lines carry table names, legacy keys, new record ids, rule codes and counts only. Exceptions are logged by type, table and legacy key: driver and database messages can quote values (for example a unique-violation detail), so their text is never logged or stored; the constraint name is kept instead. See Open architecture decisions 5 for what the review screen shows. |
| 12 Who may run and review | Permissions below. The command checks that the operator holds `migration.manage`; every route declares its rule (inv#3); every query is scoped to the actor's organisation, and a run touches only the organisation named on the command (inv#2). |

**Masters and settings loaded, by A.1 section (homes from F-02, F-03, F-04).**

| A.1 | Source tables | Home and notes |
|---|---|---|
| 9.13.1 | `tbl_Hospital` | the run's organisation (name; `legacy_id`), its branch matched by `branchcode` (else created) with name and address; `billheader`, `billheader1` → the organisation's `bill_header_lines` (F-02 branding); settings `org.clinic_type`, `billing.pharmacy_separate_series`, `pharmacy.gst_enabled`, `billing.payment_head_required`; `photopath`, `idate`, `storageingb` archived (the logo file is copied at cutover, F-22) |
| 9.13.2 | `Tbl_Codes` | last numbers into F-03 counters: `PatientId` → `patient`, `BillNo*` → `bill.<category code>` through the `bill_series` map, `TransId` → `receipt`, `PurchaseCode` → `purchase`, `PharItemCode` → `item_code`, `EmpId` → `employee_code`; the financial-year period from `billyearprefix`; never lowered. Master-code counters archived. Rows of legacy branches 2 and 3 are listed and loaded only when a branch with that legacy key exists (the clinic confirms the branch first) |
| 9.13.3 | `tbl_Usertype`, `tbl_Login` | `role` (code `legacy_<id>`, permissions copied once from the `role_template` map), `app_user` (username, full name, status, last sign-in in UTC, employee flag and code, doctor link), `user_role`, `user_branch`; photo archived (cutover) |
| 9.13.4 | `Tbl_Department` | `department` of the branch (all active, D-38), code `D<legacy id>` when created; `paymentheadstatus` → new column `department.is_payment_head` (REQ-DM-004) |
| 9.13.5 | `Tbl_Doctor`, `Tbl_AppointmentSettings` | `doctor`, `doctor_branch`, `doctor_schedule` (time part only; weekday converted) |
| 9.13.6 | `tbl_Treatment` (+ deleted treatments from `Tbl_OPTreatment`) | `procedure_master`, `procedure_rate`, `tax_rate` link from `type`, proposed `treatment_category`; `is_clinical` off for the money entries is an added field the clinic sets on the review |
| 9.13.7 | `Tbl_Tax`, `Tbl_GSTper` | `tax_rate` (cess type inactive), `gst_rate` |
| 9.13.8 | `tbl_Agent`, `tbl_CorporateDiscount`, `tbl_Enqsource` | `referral_agent`, `corporate_discount`, `enquiry_source`; `Tbl_Patient.reference` through `referral_source` |
| 9.13.9 | `Tbl_VitalMaster`, `Tbl_Diagnosis`, `Tbl_DocumentType`, `tbl_LabCategory`, `tbl_Labtest` | `clinical_field`, `diagnosis_keyword`, `document_type`, `investigation_category`, `investigation`. `Tbl_Questionnaire`: archive only (decision 2) |
| 9.13.10 | `Tbl_Item`, `Tbl_ItemRate`, `Tbl_TradingCategory`, `Tbl_Brand`, `Tbl_Uom`, `Tbl_Shelf`, `Tbl_Drug`, `tbl_Category`, `tbl_Material` | `medicine` (generic name matched, unmatched text kept), `item_category` (`tbl_Category` merged: its key mapped in `migration_map` to the category of the same name), `item_brand`, `unit`, `shelf`, `generic_name`; `tbl_Material` → `medicine` kind consumable, inactive; `Tbl_ItemRate` derived (compared) |
| 9.13.11 | `Tbl_TradingSupplier`, `Tbl_Place`, `Tbl_State`, `Tbl_Country`, `Tbl_City` | `supplier`, `place`, `state`, `country`, `city`; `outstandingamt` archived (compared in F-22) |
| 9.13.12 | `tbl_CommunicationSettings`, `tbl_ExpenseHead`, `Tbl_ApiSettings` | `messages.clinic_name`, `front_desk_number`, `sender_email`, `copy_number` (F-03 settings, stage Later F-24: the value is stored now and read when F-24 is built); templates, expense heads and the API settings archive only (decisions 2, 3) |

Settings are written through a new F-03 function `load_setting_value(db, *, organisation_id, key,
value, target)`: the same type, range and choice checks as `set_setting`, allowed for Later-stage
entries, refused for `secret` entries, audited by the hook, with no route. Last numbers through a
new F-03 function `load_last_number(db, *, organisation_id, branch_id, key, period, last_number)`,
which creates the series and counter as `ensure_series` does and never lowers a counter. F-04's
`validate_row` gains a keyword `allow_inactive_refs` (default off, so screens are unchanged).

**Permissions (new module `migration`, title "Migration"; §3.1 lists migration under the
Organisation admin; §3.2 has no migration row).**

| Code | Description | Default roles |
|---|---|---|
| `migration.view` | View migration runs and the master review | admin, manager |
| `migration.manage` | Change value maps, sign the master review off, and be the operator of a migration run | admin |

**Screen (Admin › Migration › Master review).** The approved prototype has no migration screen
(checked: no Migration, Master review or sign-off view in `Renew-Prototype.html`), so the screen is
composed from the prototype's existing patterns and the shared components (Open architecture
decisions 4). Route `/admin/migration/review`, menu Setup › Migration (`migration.view`). Cards, top
to bottom: **Last run** (kind, outcome, started and finished, operator, then a `DataTable` of
counts per source table: read, added, updated, unchanged, inactive, archived, issues); **Masters**
(per master: loaded, active, inactive, needs attention, added fields to fill, each linking to
Admin › Masters `?m=<key>` where the clinic fills them); **Loaded inactive** (master, record,
reason, legacy key; filter by master); **Value maps** (`Tabs` per kind: old value, rows in the old
system, mapped to (`Select` of active values), proposed or reviewed; saving sends `version`);
**Seeded lists** (each starting list with its values); **Sign-off** (state, who and when, the run
it covers, Sign off with a confirmation `Dialog`, and the note when a later run cleared it).
Loading, empty ("No migration run yet") and error states; every control labelled and reachable by
keyboard. Files: `MasterReviewPage.tsx`, `ValueMapTable.tsx`, `migrationApi.ts`,
`migration.test.tsx`; no new shared component is expected (the F-02 and F-03 shared parts cover
it); any that proves necessary goes into `components/ui` and `/dev/ui` first (inv#13).

## Reuse

- F-01: `CoreColumns`, `OrgScoped`, `LegacyTrace`/`legacy_index` (every target table already has
  the legacy trace, REQ-DM-005), `Money`/`Rate`/`Quantity`; `hash_password` (Argon2id) and
  `__audit_masked__`; `scoped`/`ensure_visible`; `require`; `check_version` and `run_once` for the
  sign-off; the audit session hook and `record_event` (`migration.run` events); `Actor` (its
  docstring already foresees a system actor for migration); `cli.py`'s command pattern;
  `test_permissions_declared.py`, `test_model_rules.py`, `gen_data_dictionary.py`.
- F-02: organisation, branch, department, role, user, user role and user branch models and their
  services' rules; the default roles (`access/defaults.py`) as role templates;
  `test_isolation_acc.py` (every new `/api/v1/admin` route needs a case); the admin screens as the
  model (`features/admin`), `DataTable`, `Select`, `Dialog`, `FilterBar`, `States`.
- F-03: `get_setting`; `set_setting`'s checks (reused by `load_setting_value`); the number series
  engine (`ensure_series`, counters); `security.require_change_after_migration`; `Tabs`.
- F-04: every master table, the `MasterDef` catalogue and `validate_row` (the rules a loaded row
  must meet), `system_code` locked values (mapped to, never duplicated), `rate_on` semantics for the
  loaded rate, Admin › Masters as the place where added fields are filled.
- Standard library `sqlite3` for the invented source in tests (no new test dependency);
  PostgreSQL savepoints and advisory locks.
- Rejected: a second validation layer for migrated rows (it would drift from F-04's rules); loading
  through the HTTP API (slower, and it would need an API session per run); writing staging tables
  first and copying after (a second copy of the source in the database, against REQ-MIG-110's
  "copies stay in staging" and with no gain over one savepoint); a separate migration database
  login (comes with F-23's limited application login).

**Build / Reuse / Buy — the SQL Server connection.** A nontrivial capability: reading Microsoft SQL
Server from Python. Nothing installed in the backend reads it (`requirements.txt`: psycopg,
SQLAlchemy and others; no SQL Server driver). An internal build of the TDS protocol is out of the
question. Checked on 2026-12-16 with `py -3 -m pip index versions <name>` and, for the ODBC driver,
`Get-OdbcDriver` on the development machine (which lists "ODBC Driver 17 for SQL Server").

| Option | Fit | Integration | Cost / licence | Maintenance and security | Lock-in |
|---|---|---|---|---|---|
| **pyodbc 5.5.0** with Microsoft ODBC Driver 17 or 18 for SQL Server | DB-API over ODBC, as the Product Owner's definition decision states; returns `Decimal` and `datetime`; connection keywords `ApplicationIntent=ReadOnly`, `Encrypt` | One pinned line in a separate `requirements-migration.txt`, imported lazily inside `OdbcReader`, so CI, the API image and every test never import it; the driver is already installed here | Free; pyodbc MIT; the Microsoft ODBC driver is a free redistributable | Mature and widely used; driver patches from Microsoft | Low: plain SQL through DB-API |
| pymssql 2.4.8 | DB-API over FreeTDS, no ODBC | Same lazy import | Free; LGPL-2.1 | Smaller community; FreeTDS type mapping differs from Microsoft's | Low |
| mssql-python 1.19.0 (Microsoft) | DB-API with the driver bundled in the wheel, no separate ODBC install | Same lazy import | Free; MIT | Newer project; fast release cadence | Low |

The SQLAlchemy `mssql+pyodbc` dialect was considered and not taken: the reader needs only catalogue
queries and plain `SELECT`s, and a second SQLAlchemy engine adds nothing but the risk of the ORM
being pointed at the source. Sources: PyPI project pages https://pypi.org/project/pyodbc/,
https://pypi.org/project/pymssql/, https://pypi.org/project/mssql-python/ (versions read with
`pip index versions` on 2026-12-16; licences as stated on those pages, cited from their
classifiers and to be re-checked when the dependency is pinned in T1).

**Recommendation: pyodbc 5.5.0 with ODBC Driver 17 (or 18).** It matches the approved "through
ODBC" decision, the driver is already on the machine that will run the trial, and it adds nothing
to CI or the containers. mssql-python is a viable later swap behind the same `SourceReader`
protocol and is not materially different for this Feature, so no decision is asked. mypy is told to
ignore the missing `pyodbc` stubs for that one module. CI never connects to SQL Server; Linux CI
never installs unixODBC or the driver.

## Contracts / schema / data changes

One Alembic migration `f_05_migration` (inv#4, inv#14), revising **F-04's last planned migration**
(`f_04_doctors_treatments`; its revision id is known when F-04 is built — assumption: F-04 keeps
its three-migration plan on F-03's `471d29e1a728`; if F-04 changes its chain, F-05 revises its
head). Every new table has the shared columns, `organisation_id`, and is organisation-owned.

| Table | Columns | Notes |
|---|---|---|
| `migration_run` | `kind` CHECK in (`trial`,`dry`,`final`); `status` CHECK in (`running`,`succeeded`,`stopped`,`failed`,`rolled_back`); `operator_id` FK `app_user`; `source_label` varchar(150) null (operator's text, never the connection); `started_at`, `finished_at` timestamptz; `stop_reason` varchar(300) null (table/column names only); `inventory` JSONB (table → rows, class); `counts` JSONB (per source table and per value-map kind); `issues` JSONB (list of `{table, legacy_id, target_table, target_id, rule, field}`); `masters_changed` bool | Audited by the hook; the dry run's row survives its rollback |
| `migration_map` | `legacy_source` varchar(30), `legacy_table` varchar(60), `legacy_id` varchar(64), `target_table` varchar(60), `target_id` bigint, `first_run_id`, `last_run_id` FK `migration_run` | unique (`organisation_id`, `legacy_source`, `legacy_table`, `legacy_id`, `target_table`); index (`organisation_id`, `target_table`, `target_id`); `__audited__ = False` (a mechanical index written with each audited target row; the run is audited by event) |
| `migration_value_map` | `kind` varchar(30) CHECK in the kinds above; `source` varchar(120) (table.column); `old_value` text; `old_value_key` text (normalised); `row_count` int; `target_table` varchar(60); `target_id` bigint null; `not_a_value` bool (for example `NIL`); `proposed_by` CHECK in (`rule`,`created`,`none`); `reviewed_by` FK `app_user` null, `reviewed_at` null; `version` | unique (`organisation_id`, `kind`, `old_value_key`); edited only through the review API with `version` (inv#11) |
| `legacy_record` | legacy trace (`legacy_source`, `legacy_table`, `legacy_id`, unique together); `run_id` FK; `patient_id` bigint null (`STUB(F-06)`: the patient table does not exist yet; F-22 fills it); `data` JSONB (the source row without `secret` columns; decimals and dates as text) | No route writes it; only the engine's `archive_row` inserts or updates it; `__audited__ = False` (the run event records counts) |
| `master_review_signoff` | `run_id` FK; `signed_by` FK `app_user`; `signed_at`; `cleared_at` null, `cleared_by_run_id` null, `cleared_by_user_id` null | current sign-off = the active row; created with `Idempotency-Key` |
| `department` (F-02) | + `is_payment_head` bool not null default false, `info={"source": "Tbl_Department.paymentheadstatus"}` | REQ-DM-004 |

All foreign keys `ON DELETE RESTRICT`. `Docs/DATA_DICTIONARY.md` regenerated. No data migration;
no seed of real values (inv#8).

**F-03 catalogue changes.** `security.require_change_after_migration` moves to stage `built`
(read by the users loader). New `masters.valid_gst_rates` (organisation scope, the GST percentages
a GST rate may have, permission `admin.settings.billing`, built; default in Open architecture
decisions 6; fitted to F-03's `list` type in T3).

**API** (under `/api/v1`, JSON, the existing error shape):

| Method and path | Rule | Purpose |
|---|---|---|
| `GET /admin/migration/runs` | `require("migration.view")` | runs, newest first: kind, status, operator, times, totals |
| `GET /admin/migration/runs/{id}` | `require("migration.view")` | counts per table and kind, issues (ids and codes), stop reason |
| `GET /admin/migration/review` | `require("migration.view")` | per master: counts, inactive with reasons (record id and the master's name for it), added fields to fill, seeded lists; sign-off state |
| `GET /admin/migration/value-maps?kind=` | `require("migration.view")` | value maps of a kind with the selectable targets |
| `PATCH /admin/migration/value-maps/{id}` | `require("migration.manage")` | `{target_id \| not_a_value, version}`; target must be an active row of the kind's master in the organisation (422 otherwise); sets `reviewed_*`; clears the sign-off |
| `POST /admin/migration/review/sign-off` | `require("migration.manage")` | `{run_id}`, `Idempotency-Key`; 409 `review_incomplete` with the open counts |

Python contract for F-22: `SourceReader`, `RunContext`, `upsert_by_legacy`, `ensure_legacy_master`,
`archive_row`, `resolve(ctx, legacy_table, legacy_id, target_table)`, the value-map resolution, and
the inventory and column registries it extends.

## Security implications

- **Source stays untouched (PRD req. 1).** Only `SELECT`s exist in the reader; identifiers come
  from the source catalogue and are bracket-quoted, values never enter SQL text; the run refuses a
  source the login can write to unless the database is read-only. The operator's instructions
  (README section added in T1): restore the copy as a separate database, set it `READ_ONLY`, use a
  login with `db_datareader` only.
- **Connection string.** Only in the environment of the command (`MIGRATION_SOURCE_ODBC`); not in
  `Settings`, `.env.example` holds the variable name with an empty value; never logged, never
  stored on `migration_run`, never echoed in an error (connection errors are reported as "could
  not connect" with the driver's error class only).
- **Secrets (inv#7, D-34).** Passwords read only by the final run, hashed with Argon2id as they are
  read; `secret` columns never selected by trial or dry runs; never in `legacy_record`, counts,
  issues, logs or audit values (`password_hash` masked). API keys: decision 3.
- **Counts-only output (REQ-MIG-110).** Run output, stored reports and logs hold structure, ids,
  rule codes and counts; database error text is scrubbed (constraint names only).
- **Authorization (inv#3).** Every route declares one rule; value-map changes and sign-off need
  `migration.manage`; the command refuses an operator without it. The run is not reachable from the
  API.
- **Tenancy (inv#2).** Every review query is `scoped`; a value-map id or run id of another
  organisation answers 404; a value-map target of another organisation is refused as unknown; the
  run's `organisation_id` is fixed by the command and every loader writes with it. Each new route
  gets a case in `tests/test_isolation_acc.py`.
- **Concurrency.** One run per organisation at a time (advisory lock); value maps carry `version`;
  sign-off takes an `Idempotency-Key` (inv#11).
- **Real data (inv#8).** Tests and CI use an invented copy of the old structure only; real runs go
  into a separate local database by a separate Product Owner–approved step (PRD decision); nothing
  from a real run enters the repository, screenshots or documents.

## Rollback

Code: revert the merge commit on `develop`, then `alembic downgrade` one revision (backup first,
README order): it drops `master_review_signoff`, `legacy_record`, `migration_value_map`,
`migration_map`, `migration_run` and `department.is_payment_head`. Permission codes stay in
`permission`, harmless, and `sync-permissions` marks them inactive. The F-03 catalogue entries
revert with the code. Data: masters a run loaded stay in the F-02/F-04 tables with their legacy
trace; before go-live only invented data exists in `renew_dev` and `renew_test` (inv#8). A real
trial runs into its own local database, which is dropped to undo it. A trial or final run on a
database worth keeping is preceded by the existing `backup` command (README runbook step); the
cutover runbook itself is F-22.

## Testing

Focused per task (pytest on `renew_test`; Vitest; Playwright at desktop width). The invented
source is a `sqlite3` database built by `tests/migration/fake_source.py` with the A.4 table names
and the A.1 column names and invented rows (names like "Invented Peel 1", sentinel values such as
`SENTINEL-PW-7731` for passwords and `SENTINEL-KEY-2290` for the API key); it records every
`SELECT` column list it serves.

- **T1** `tests/test_migration_engine.py` (and the value-map mechanism on one invented kind): a table with rows missing from the registry stops the
  run naming it, before anything is loaded; an `empty` table that has rows stops; an `aspnet_`
  table with rows does not; a column without a disposition stops naming table and column; a
  registry column absent from the source is accepted; the registry equals A.4 of
  `Docs/MASTER-PRD.md` (130 tables); a dry run leaves no row in any table except its
  `migration_run`; a stopped run leaves only its run record; a second concurrent run is refused;
  the command refuses without `MIGRATION_SOURCE_ODBC`, without `migration.manage`, and against a
  writable source (fake reader reporting writable); the reader refuses anything but a `SELECT` it
  built; a unique-violation inside a run is reported by constraint name with no value; `migration_map`
  and `legacy_record` upsert by legacy key; the run is audited by event.
- **T2** `tests/test_migration_organisation_access.py`: organisation and branch matched and
  updated; settings loaded (including a Later-stage one) and a secret setting refused by
  `load_setting_value`; roles with template permissions, unmatched template listed; users with roles, branches,
  doctor link, last sign-in in UTC; **trial**: no `password` column selected (recorded SELECTs), no
  usable password, an existing hash untouched; **final**: `SENTINEL-PW-7731` becomes an Argon2id
  hash that signs in through `/api/v1/auth/login` and then answers `password_change_required`; the
  setting off → no forced change; empty source password → null hash and listed; the sentinel
  appears in no `legacy_record`, `migration_run` JSON, audit row, captured log or command output;
  a final run without the column stops.
- **T3** `tests/test_migration_masters.py`: every master of 9.13.4–9.13.11 loaded with exact
  decimals; a second run updates and adds nothing (counts: 0 added) and does not overwrite an added
  field filled between runs; an inactive source value loaded inactive; a GST percentage outside
  `masters.valid_gst_rates` loaded inactive with an issue; a required name empty → `(missing name)`,
  inactive, listed; a missing brand code → inactive legacy brand; the four deleted-treatment
  pattern → inactive treatments from distinct lines only; 1 Jan 1900 → empty; an unparseable text
  date listed; `tbl_Category` merged and mapped; `tbl_Material` inactive consumables;
  `Tbl_ItemRate` difference listed; last numbers loaded, including the bill series through the
  `bill_series` map, never lowered, legacy branches 2 and 3 listed and not loaded.
  `tests/test_migration_value_maps.py`: distinct values and counts
  only (recorded SELECTs are `DISTINCT` on the one column); proposals to existing and locked values
  (`cash`); new values created from old text; `NIL` not a mode; a reviewed map not re-proposed;
  treatment categories proposed by keyword; starting values seeded once and listed; the API key
  column never selected; archive-only sections in `legacy_record` without secret columns.
- **T4** `tests/test_migration_review.py`: review counts, inactive reasons, added fields to fill,
  value-map change with `version` (stale → 409) and target of another organisation refused;
  sign-off refused while incomplete, recorded when complete, repeated with the same key once,
  cleared by a later run that changes a master and by a value-map change, kept by a dry run and by
  a run that changes nothing; permissions (manager reads, cannot change or sign); isolation cases
  for the six routes. Vitest `migration.test.tsx` (each card, tabs, select and save, sign-off
  dialog, cleared note, loading, empty and error states, permission-hidden actions);
  `look.test.ts` green. Playwright `e2e/migration.spec.ts` at desktop width with `E2E_SCREENSHOTS`;
  the screenshots are shown beside the prototype's Masters & pricing and Settings screens whose
  patterns the screen uses (decision 4).

Adversarial (High-Risk): unmapped table; column without disposition; repeat run; dry run; stop in
the middle of a section (nothing kept); secrets via every output path; driver error text; writable
source; direct API calls without `migration.manage`; ids of another organisation; stale version;
two concurrent runs. Full backend suite and screen tests run once at the Feature boundary; CI runs
both on the PR. No SQL Server and no real data in any test or in CI.

## Material scope

`backend/app/modules/migration/` (new), `backend/app/cli.py` (`migrate`),
`backend/app/core/permissions.py` (two codes, module title), `backend/app/modules/settings/`
(`catalogue.py` entries, `service.py` `load_setting_value`, `numbering.py` `load_last_number`),
`backend/app/modules/masters/framework.py` (`allow_inactive_refs`), `backend/app/modules/org/models.py`
(`department.is_payment_head`), `backend/app/models/registry.py`, `backend/app/main.py`,
`backend/alembic/versions/` (one migration), `backend/requirements-migration.txt` (new),
`backend/pyproject.toml` (mypy override for `pyodbc`), `.env.example` (variable name only),
`backend/tests/` (new tests, `tests/migration/fake_source.py`, `conftest.py` fixtures,
`test_isolation_acc.py` cases), `Docs/DATA_DICTIONARY.md`, `README.md` (migration run section);
`frontend/src/features/migration/`, `frontend/src/components/layout/menu.ts`,
`frontend/src/app/App.tsx`, `frontend/src/lib/` (types), `frontend/src/test/fakeApi.ts`,
`frontend/e2e/migration.spec.ts`; at Verify the canonical documents and the Master PRD.

## Estimate

### Effort

Calibrated on measured actuals: F-02 tasks 12–44 min agent compute; F-03 tasks 18–42 min compute
and 26–59 min elapsed. Earlier per-task rates overestimated by 3–5 times and are not used. F-05's
loaders are many but repetitive once the engine and `upsert_by_legacy` exist.

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 5.5 h | 10 h |
| Agent compute | 3.75 h | 7 h |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| T1 (F-05-T01, T02, T03, part T05, part T08) Source reader and invented source, inventory and column registries with run-start checks, migration tables and migration, run engine (kinds, savepoint, run record, map, archive, error scrubbing), the value-map mechanism (distinct values, proposal, resolution), `migrate` command, permissions, README run section | 1 / 2 | 1.25 / 2.5 |
| T2 (F-05-T04 9.13.1, 9.13.3–9.13.5, T06) Organisation, branch, settings, roles (`role_template` map), users, departments, doctors and timings; secrets (final-run hashing, forced change); F-03 `load_setting_value` | 0.75 / 1.5 | 1 / 2 |
| T3 (F-05-T04 9.13.2, 9.13.6–9.13.12, rest of T05) Treatments, tax, referral, clinical, pharmacy, suppliers and places, archive-only sections; rule checks through `validate_row`, legacy masters, the value-map kinds and starting values, treatment category proposals; number series last numbers (they need the bill categories) with F-03 `load_last_number` | 1 / 1.75 | 1.25 / 2.25 |
| T4 (F-05-T07) Master review API, sign-off, screen, browser test and sign-off screenshots, isolation cases | 1 / 1.75 | 1.25 / 2.25 |

Feature Verify and Release add about 0.75 / 1 h elapsed to the critical path above.

### Proof and validation cardinality

One configuration: Python 3.12 + PostgreSQL 15 (CI service) and the local Windows machine
(PostgreSQL 15); Node 22; the invented source in `sqlite3` (standard library) on both. No SQL
Server in any test or in CI; `OdbcReader` is covered by a unit test of its SQL text and its
read-only check against a stub connection, and is first exercised for real in the separate,
Product Owner–approved trial (PRD decision). Focused local tests per task as in *Testing*. Largest
expensive node: the CI `Backend` job (about 3–4 min with the added tests). No intermediate
`dia-ci-full` run is needed. Feature-close integration: full backend suite, screen tests, Playwright
at desktop width with screenshots shown to the Product Owner before merge. Mandatory selected CI at
PR readiness: `CI` / `Backend` and `CI` / `Frontend` green at the exact head.

### Confidence and unknowns

MEDIUM. Unknowns: the exact column names of the A.1 tables (A.1 names some columns generically,
for example "code, name, done by, time"; decision 6 / `EXT-36-3`); F-04's final shapes
(`MasterDef`, `validate_row`, table and column names) since F-04 is not built; F-03's `list`
setting type for `masters.valid_gst_rates`; the type column of `Tbl_AppointmentEntry` (not named in
A.2); how the source stores weekdays and Yes/No flags (converters accept the common forms and list
the rest).

### Cheaper safe alternative

Export the A.1 tables to Excel by hand and load them through F-04's Excel import: about P50 1.5 h /
P90 3 h compute for templates and a checklist. It leaves REQ-MIG-101, REQ-MIG-102, REQ-MIG-105
(repeatable by legacy key), REQ-MIG-106, REQ-MD-005, REQ-MD-006 (passwords would pass through a
spreadsheet in clear) and the master review unmet, so it is not chosen. Buying a migration tool
is not cheaper: the rules are this application's own.

### Actuals and forecast

Not applicable yet: no task is past Ready.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-36-1` | F-03 (#19) merged into `develop`, and `develop` merged into `feature/F-05-migration-masters`: T1–T4 use the settings registry, `set_setting`'s checks, the number series engine and `Tabs` | Product Owner (merge), coordinator (branch update) | met: F-03 squash-merged into develop as b8086fd (PR #27, 2026-12-16); develop merged into feature/F-05-migration-masters as 754a21f | implementation |
| `EXT-36-2` | F-04 (#25) merged into `develop`, and `develop` merged into `feature/F-05-migration-masters`: F-05's migration revises F-04's last one, and the loaders fill F-04's tables through its `MasterDef` and `validate_row` | Product Owner (merge), coordinator (branch update) | met: F-04 squash-merged into develop as 6036bd1 (PR #42, 2026-12-17); develop merged into feature/F-05-migration-masters as 754a21f; Alembic head on develop is F-04's fd9f6ab5856b (after F-21's c7e5a1f0b921) | implementation |
| `EXT-36-3` | Structure-only list of the source's tables and columns (names and types, no rows), exported by the Product Owner from the restored copy, if decision 6 is approved; without it the column registry is drafted from A.1 and corrected at the first real trial | Product Owner | open | none |
| `EXT-36-4` | Microsoft ODBC Driver for SQL Server and `pyodbc` on the machine that runs a real trial | Product Owner | met: "ODBC Driver 17 for SQL Server" listed by `Get-OdbcDriver` on the development machine, 2026-12-16; `pyodbc` is installed from `requirements-migration.txt` when the trial is run | none |

## Execution recommendation

Four tasks, run **one at a time** (one lane): T1 → T2 → T3 → T4. The Master PRD's eight tasks are
regrouped because the Product Owner asked for fewer, larger tasks (each runs CI): T01–T03 form the
engine and are not testable apart, and the value-map mechanism of T05 belongs to the engine;
T06 (secrets) lives in the users loader of T2; T05's value-map kinds feed the masters of T3, and the
number series of 9.13.2 move to T3 because the bill series need the bill categories; T08 (invented
source and the cross-cutting tests) is built in T1 and extended by every task. The load order is
one list in `engine.py`; each task adds its sections to it. Dependencies: T2, T3 and T4 need T1;
T3 follows T2 (both extend `engine.py`, `loaders/` and the invented source); T4 needs the review
data of T3. No pair meets
the A8 safe class. Implementation starts only after `EXT-36-1` and `EXT-36-2` are met; planning
(task plan, review and decision) can proceed now.

## Open architecture decisions

| Question | Recommendation | Decision |
|---|---|---|
| 1. REQ-MIG-102 asks for a disposition for every column of every table with data, including the 29 history tables of A.2 that F-22 loads. Which columns does F-05's check cover? | F-05's check covers **every column of the tables it reads**: all A.1 tables in full, plus the single columns it reads from history tables for value maps and deleted treatments. A history table with rows passes the inventory check as "owned by F-22" and is not read further; F-22 adds its column dispositions and the check then covers all 65 tables. A full A.2 column registry now would be written without knowing those tables' columns and redone by F-22. | |
| 2. A.1 masters whose home is not built in F-02 to F-04: checklist questions (`Tbl_Questionnaire`, F-07), expense heads (`tbl_ExpenseHead`, F-11), message templates and integration settings (`tbl_CommunicationSettings` templates, `Tbl_ApiSettings`, F-24), logo and photo files (copied at cutover); and the free-text **statuses** of REQ-MD-005, whose homes are the status lists of F-06 onwards | Keep those rows in `legacy_record` now (secret columns excluded), show them on the review as "waiting for F-07 / F-11 / F-24", and load them with F-22's cutover reload (A.1: "N11 reloads them at cutover"), when every home exists. Status value maps are built by F-22 with the transaction loaders. The PRD's req. 5 already limits F-05 to F-02, F-03 and F-04 homes; this records the consequence for the "done when" line. | |
| 3. `Tbl_ApiSettings.apikey` must be stored encrypted (REQ-MD-006, inv#7), but no encryption key handling or integration setting exists before F-24 | Disposition `secret`; **never read by any F-05 run**; F-24 builds the encryption (AES-256-GCM, key outside the database, REQ-DM-010) and its loader. Alternative: build the encryption helper now with `cryptography` and a key setting — extra key management with no consumer until F-24, and the final run that reads it happens in phase 2 anyway. | |
| 4. Admin › Migration › Master review has no screen in the approved prototype | Build it from the prototype's existing patterns (page head, cards, `DataTable`, status badges, tabs and selects of the Masters & pricing and Settings screens) as described under *Screen*; the Product Owner approves this layout in the planning decision, and the desktop screenshots are shown before merge. | |
| 5. REQ-MIG-110 (counts only) and the review, which must show values to be reviewed | Run reports, stored run JSON, command output and logs: ids, codes and counts only. The review screen (behind `migration.view`) shows the clinic's master values and the value maps' old values, as Admin › Masters shows masters, because reviewing them is its purpose; it never shows patient names, phone numbers or clinical text. The `referral_source` old values (`Tbl_Patient.reference` free text) may contain a referrer's name; they are shown only on this screen for mapping. | |
| 6. Two inputs from the Product Owner: (a) a structure-only export of the source's table and column names (`EXT-36-3`) so the column registry is exact before T1; (b) the default of `masters.valid_gst_rates` | (a) Export `INFORMATION_SCHEMA.COLUMNS` names and types only (no rows) — permitted as structure by the project rules — before T1; otherwise draft from A.1 and correct at the first trial. (b) Default 0, 0.1, 0.25, 1.5, 3, 5, 12, 18, 28, 40 (current and earlier GST slabs, so historical item rates are not flagged); the clinic narrows it in Settings. | |

Design choices that follow from the PRD and need no Product Owner decision: one transaction and
one savepoint per run; SQLite for the invented source; a repeat run updates only source fields;
every row read is archived whole without secrets; settings and last numbers loaded through two new
F-03 functions; sign-off refused while incomplete and cleared by a changing run; one run per
organisation at a time; `migrate` as a command-line command only.

## Design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Approved PRD `Docs/features/36/PRD.md` req. 1–12 (Master PRD F-05-T01–T08; REQ-MD-001–007, REQ-MIG-101, 102, 105, 106, 108, 110, REQ-MIG-002; REQ-DM-002, 004, 005, 010; D-30, D-34, D-38; DM-Q-04; Appendix A.1, A.3, A.4). Hard boundaries: inv#2 (one organisation), inv#3 (declared rules), inv#4 and inv#14 (Alembic, shared columns, legacy trace, UTC), inv#5 (nothing deleted; rule-breaking rows loaded inactive), inv#6 (audit), inv#7 (secrets), inv#8 (no real data in the repository), inv#9 (valid GST rates and value maps as data), inv#10 (exact decimals), inv#11 (versions, idempotency), inv#13 (look), inv#15 (the source connection is a separate run-time value, never a replacement for `SQLALCHEMY_DATABASE_URI`). The advisory lock, SQLite test source, error scrubbing and the read-only check are implementation choices serving those boundaries. |
| **2. Current runtime owner(s)** | Migration: none live; no module, table, route or command. Built-but-unwired: the legacy trace columns on every F-01/F-02 table; `app_user.password_hash` null meaning "no usable password"; `Actor`'s foreseen system actor for migration. On the F-03 branch (not merged): `security.require_change_after_migration` (Later F-05), the numbering module's note that F-05 loads last numbers. F-04: planned only (tables, `MasterDef`, `validate_row`, `system_code`), unknown until built (`EXT-36-2`). |
| **3. Relevant historical evidence** | A.3: the staged copy has no password column; passwords are stored in plain text; deleted treatments and items are still named on old lines; `tbl_Category` duplicates a category. A.4: 130 tables, 65 with data. The earlier app (`skin-clinic-app`) was not consulted. |
| **4. Prior failure / superseded approach** | None found in this repository. Known failure modes this Feature exists to prevent (A.3, REQ-MIG-1xx): one-off scripts that insert without a legacy key, so a rerun duplicates; tables or columns silently skipped; secrets copied in clear; reports carrying names. |
| **5. Why this design does not repeat it** | Every write goes through `upsert_by_legacy` with the unique legacy index behind it; the inventory and column checks stop before loading; secret columns are never selected outside the final run and are hashed on read; reports are built from ids and counts and error text is scrubbed; every row read is archived, so nothing is lost. |
| **6. Responsibility-boundary test** | No probabilistic component; treatment-category proposals are a deterministic keyword rule confirmed by the clinic. One semantic authority per meaning: A.4 → the inventory registry (checked against the appendix by a test); what a master allows → F-04's `MasterDef`/`validate_row` (the migration adds no second rule set; GST validity is a setting); which new record a source row became → `migration_map`, written by the same `upsert_by_legacy` call that sets the target's legacy trace (the database guard against duplicates, not a second lookup); old free-text value → new value → `migration_value_map`; settings → F-03 registry; numbers → F-03 counters. |

**Responsibility classification**

| Responsibility | Class |
|---|---|
| Never writing to the source; refusing a writable source | HARD ENFORCEMENT |
| Stopping on an unmapped table or a column without a disposition | HARD ENFORCEMENT |
| Never selecting, storing, reporting or logging a secret; hashing passwords on read | HARD ENFORCEMENT |
| Never adding a source row twice | HARD ENFORCEMENT |
| Limiting runs and the review to one organisation; permission on every action | HARD ENFORCEMENT |
| Loading a rule-breaking value inactive instead of dropping it | HARD ENFORCEMENT |
| Converting times, dates, flags and decimals | RECONSTRUCTION / MECHANICS |
| Proposing value maps and treatment categories | RECONSTRUCTION / MECHANICS |
| Counting, reporting and building the review | RECONSTRUCTION / MECHANICS |
| Choosing a value map's target and signing off | the clinic's decision on the screen (not a system component) |

**Displaced owners**

| Owner | Disposition |
|---|---|
| Masters typed in by hand through Admin › Masters (F-04) or its Excel import | KEEP — still available for corrections; the migration is the source of the initial load (REQ-MD-001) |
| `security.require_change_after_migration` Later-stage entry (F-03) | REUSE / MODIFY — stage `built`, read by the users loader |
| `app_user.password_hash` null for users without a password (F-01) | KEEP — the trial's "no usable password" |
| Legacy trace columns (F-01) | REUSE — set by `upsert_by_legacy` |

**Historical mechanisms**

| Mechanism | Principle it protected | Protected now by | Disposition |
|---|---|---|---|
| Plain-text passwords in `tbl_Login` | Users keep their password | Final-run Argon2id hash and forced change (PRD req. 8, D-34) | REPLACE |
| `Tbl_Codes` counters | Numbers continue without repeats | F-03 counters loaded, never lowered (9.13.2) | REPLACE |
| Free-text lists inside transactions | Staff could type any value | Masters built from distinct values with reviewed maps (REQ-MD-005) | REPLACE |
| Deleting master rows | Short lists | Inactive legacy masters; nothing deleted (inv#5) | RETIRE |

---

*Frozen revision: <commit SHA, filled in once the planning package that binds this spec is
approved by the one planning `dia-decision`>.*
