# Technical Specification — F-04 Master data (#25)

*Based on the PRD: `Docs/features/25/PRD.md` @ `2bd653ed4cd6e178f6e12cb1dfcd9eeeba277119`.*

Lane: High-Risk. Canonical documents read on `feature/F-04-master-data` (develop `db51217`, F-02
merged): `Docs/Architecture.summary.md` (sections *Components*, *Request path*, *Data and
integrations*, *Runtime owners*), `Docs/invariants.md`, `Docs/glossary.md`,
`Docs/codebase-state.md`. F-03's code and tech spec were read on
`origin/feature/F-03-settings-registry` @ `836e433` (not merged yet; see `EXT-25-1`). Applicable
invariants: inv#1, inv#2, inv#3, inv#4, inv#5, inv#6, inv#8, inv#9, inv#10, inv#11, inv#12,
inv#13, inv#14.

## Architecture

F-04 adds one backend module, `backend/app/modules/masters/`, and one screen area,
`frontend/src/features/masters/`. It does not change the request path (*Request path*: screen →
`lib/api.ts` → the route's declared rule → service → `scoped` query → PostgreSQL, writes audited
in the same transaction by the session hook of `modules/audit`).

**One master framework, one table per master (recommended; see Open architecture decisions 1).**
Every master is declared once, in `masters/catalogue.py`, as a `MasterDef`:

- `key` (URL name, for example `payment-modes`), `title`, `group` (the left-hand list on the
  screen), `model` (its SQLAlchemy class), `kind` = `simple` (inline add and rename on the list)
  or `rich` (edit form);
- `fields`: a tuple of `FieldDef` (name, label, type = `text`, `long_text`, `code`, `int`,
  `money`, `rate`, `quantity`, `bool`, `date`, `time`, `choice`, `ref`, `file`; required,
  max length, minimum and maximum, choices, the referenced master for `ref`, `unique`,
  `in_list` (shown as a list column), `importable`, `immutable` (cannot change after create));
- `match_key`: the field an import row is matched on (`code`, else `name`; a composite for doctor
  timings);
- `search`: the fields the list search looks in;
- `view` and `manage`: the permission codes (below);
- `system_values`: the locked values the system needs, as `(system_code, default name)` pairs.

The `MasterDef` is the **single authority** for what a master holds and allows. From it the
generic service validates every create, edit and import row (required, ranges, choices, lengths,
references to active rows, uniqueness), the list endpoint returns its columns, the Excel template
is generated, and the screen renders its generic list and form. Each master still has its **own
table** with real foreign keys (REQ-DM-001, REQ-DM-004), declared in model files per area.

Module layout:

| File | Responsibility |
|---|---|
| `framework.py` | `FieldDef`, `MasterDef`, value validation (`validate_row`) shared by the API and the import |
| `catalogue.py` | every master declared once; a check (`check_catalogue`) used by a test: every field is a column of its model, every `ref` names a declared master, every `view`/`manage` code is in `PERMISSIONS`, every master table has the shared columns and legacy trace |
| `models/lists.py` | the `SimpleList` mixin and the simple-list tables |
| `models/billing.py` | `TaxRate`, `GstRate`, `PaymentMode`, `BillCategory`, `ReferralAgent`, `CorporateDiscount` |
| `models/clinical.py` | `ClinicalField`, `DiagnosisKeyword`, `DocumentType`, `InvestigationCategory`, `Investigation` |
| `models/pharmacy.py` | `Medicine`, `ItemCategory`, `ItemBrand`, `Unit`, `Shelf`, `GenericName`, `Supplier`, `Place`, `State`, `Country`, `City` |
| `models/doctors.py` | `Doctor`, `DoctorBranch`, `DoctorSchedule` |
| `models/treatments.py` | `TreatmentCategory`, `ProcedureMaster`, `ProcedureRate`, `ProcedureRequirement` |
| `service.py` | generic list (search, status filter, paging, "Used in" counts), get, create, edit, deactivate, reactivate; reference checks; locked-value rule |
| `usage.py` | "Used in": the foreign keys that point at a master table, read from `Base.metadata` |
| `system_values.py` | `ensure_system_values(db, organisation_id)`: creates each declared locked value once per organisation |
| `doctors.py` | doctor branches, weekly timings (overlap check), the user link |
| `treatments.py` | effective-dated rates (`rate_on(db, procedure_id, on_date)`), required details, category defaults |
| `billing.py` | bill category create and reactivate call F-03's `ensure_series` for `bill.<code>` on every active branch; `ensure_bill_series_for_branch` for a new branch |
| `excel.py` | template, preview and save of an import |
| `routes.py`, `schemas.py` | the Admin › Masters API |

**How each requirement is met.**

| PRD req. | Design |
|---|---|
| 1 Shared rules (T08) | No `DELETE` route and no delete in the service (inv#5); `deactivate`/`reactivate` set `is_active` with `version` (inv#11). References: a `ref` field accepts only an **active** row of the same organisation, except that an edit may keep the value the record already holds even if it is now inactive — so a deactivated value stays on the records that use it and is not offered for new ones. Locked: a row with `system_code` set cannot be deactivated or renamed (409 `locked_value`); the screen shows "(locked: the system needs it)" as in the prototype. "Used in": `usage.py` finds every foreign-key column that references the master's table (`Base.metadata`), and the list returns, per row on the page, the count of referencing rows per table (one grouped query per referencing column). Masters referenced by later features' tables are counted automatically when those tables appear. Audit by the session hook (inv#6); creates take `Idempotency-Key` (`run_once`), edits and status changes send `version`. Uniqueness: per organisation, case-insensitive on `name` (and on `code` where present), as unique indexes on `lower(...)`. |
| 2 Doctors (T01) | `doctor` (organisation-owned), `doctor_branch` and `doctor_schedule` (branch-owned, inv#2). The doctor form saves the profile; `PUT /admin/masters/doctors/{id}/branches` replaces the doctor's branch links **within the actor's branches** (links to branches the actor cannot see are kept untouched); `PUT /admin/masters/doctors/{id}/schedule?branch_id=` replaces that branch's weekly rows. Rows on the same doctor, branch and weekday may not overlap in time while their validity periods overlap (422 `schedule_overlap`); `start < end`, the break inside it. Photo and signature are `stored_file` ids uploaded through `POST /files` with new categories `doctor_photo` and `doctor_signature` (images; private, viewed through signed links, inv#12). The user link: `app_user.doctor_id` (F-01's column, source `tbl_Login.docid`) becomes a foreign key to `doctor` with a partial unique index; the doctor form's "Linked user" choice sets it (one user per doctor; a user of another organisation is refused). Slot length per doctor is nullable: empty means the setting `appointments.slot_minutes` (F-03, read by F-08). |
| 3 Treatments (T02) | `treatment_category` with the defaults that A.1 9.13.6 copies to new treatments (default sessions, consent required, photos required); a new treatment created without those fields takes them from its category. `procedure_master` holds every A.1 field. `procedure_rate` holds `amount` and `effective_from`: a rate is added, never edited; `rate_on(db, procedure_id, on_date)` returns the active row with the latest `effective_from <= on_date`. A rate dated today or later may be deactivated before it applies (a typing mistake); a rate whose date has passed cannot (409 `rate_in_use`). Bills (F-11) store the amount they used (inv#10), so no saved bill changes. Required details: see Open architecture decisions 4. |
| 4 Tax, payment modes, bill categories (T03) | `tax_rate` with CGST, SGST, IGST percentages, `is_cess`, `valid_from`, `valid_to`; a treatment may choose only a tax rate that is active and valid today, and a cess rate only while F-03's setting `billing.cess_on_new_bills` is on (default off), so the cess type stays on old records and is not offered for new ones. `gst_rate` is the list offered on items. `payment_mode` (locked value `cash`). `bill_category` has a required `code` matching F-03's `bill_series` pattern (`^[A-Za-z0-9_-]{1,20}$`), immutable after create because the series key `bill.<code>` depends on it; create and reactivate call `ensure_series(db, organisation_id, branch_id, key="bill.<code>")` for every active branch in the same transaction. A branch created later gets the series too (Open architecture decisions 5). |
| 5 Referral, corporate, enquiry (T04) | `referral_agent` with commission type `percent` or `amount` and one of `commission_pct` (rate) or `commission_amount` (money), checked by a constraint; `corporate_discount` with `percent` 0–100; `enquiry_source` (simple list). |
| 6 Clinical (T05) | `clinical_field` (label, unit, field type `number`/`text`, normal range, order, required), `diagnosis_keyword`, `document_type` (name, applies to), `investigation_category`, `investigation` (cost, rate, reference range). |
| 7 Pharmacy (T06) | `medicine` with every Tbl_Item field and the added ones; an empty item code on create takes F-03's `item_code` series (`next_number`, organisation-wide). `item_category`, `item_brand`, `unit`, `shelf`, `generic_name`; `supplier` with every Tbl_TradingSupplier field; `place`, `state` (GST state code, country), `country`, `city`. F-02's `branch.state_id` becomes a foreign key to `state`; F-02's branch service refuses a state of another organisation. |
| 8 Simple lists | `appointment_type` (locked value `consultation`), `gender`, `purchase_type`: simple lists like payment modes. |
| 9 Excel import | `excel.py`, behind `masters.excel_import` (below). `GET …/import/template` returns an `.xlsx` built from the `MasterDef`: sheet "Data" with one column per importable field (label as header), and sheet "Allowed values" with each choice list and the active names (or codes) of each referenced master. `POST …/import/preview` (multipart) parses the file and returns, per row, `action` (`add`, `update`, `unchanged`) and its errors, saving nothing. `POST …/import/save` takes the **same file again** with an `Idempotency-Key`, re-parses and re-validates it (no server-side state between preview and save), saves every valid row in one transaction and returns the same per-row report with the saved and skipped counts; the screen asks "Save N rows, skip M with errors". Matching on `match_key`: a row whose code (or name) matches an existing row of the organisation updates it (including an inactive row, which stays inactive), otherwise adds. Each row goes through `validate_row`, the same rules as the screen: required fields, ranges, choices, references by name or code to active rows, uniqueness inside the file and against the table, locked values (cannot be renamed), and the master's `manage` permission. Treatment rows may carry "Rate" and "Rate from" (default today): a rate different from the one on that date adds a `procedure_rate` row. Doctor timings are their own importable entry (`doctor-timings`, matched on doctor, branch code, weekday and start time). Every saved row is audited by the hook, and the import itself by `record_event("masters.import", …)` with master, file name, SHA-256 and counts. |
| 10 Screen (T07) | Admin › Masters, below. |
| 11 Isolation | Every master table is organisation-owned and read through `scoped`; `doctor_branch` and `doctor_schedule` are branch-owned and limited to the actor's branches (inv#2). A path id of another organisation answers 404 (`ensure_visible`); a body reference to another organisation's row is refused exactly like a missing one (422 `unknown_reference` on the field). |

**Permissions (Master PRD §3.2 "Masters": Admin F, Manager V, Pharmacist medicines and
suppliers).** New module `masters`, title "Masters":

| Code | Description | Default roles |
|---|---|---|
| `masters.view` | View every master | admin, manager |
| `masters.manage` | Add, edit, deactivate and import every master | admin |
| `masters.pharmacy.manage` | View and maintain the pharmacy masters: medicines, item categories, brands, units, shelves, generic names, suppliers, purchase types; view the GST rates and places, states, countries and cities they use | admin, pharmacist |

Every masters route declares `require_any("masters.view", "masters.pharmacy.manage")` (inv#3);
the service then checks the master's own rule — read: `masters.view`, or `masters.pharmacy.manage`
for a pharmacy master or a list it uses; write: `masters.manage`, or `masters.pharmacy.manage` for
a pharmacy master — and answers 403 otherwise, as F-03 does for a setting's own permission.

**Setting.** F-03's catalogue gains `masters.excel_import` (bool, organisation scope, default
**on**, permission `admin.settings.manage`, area `reports` "Reports and data", the §11 area for
data handling; §11 has no Masters area, so no new tab is added). While it is off, the three import
routes answer 409 `import_disabled` and the screen hides Import.

**Locked values.** `system_code` (nullable) on the simple-list tables; a row with one is locked.
The set is declared in the catalogue — in F-04 only `payment_mode.cash` and
`appointment_type.consultation`, the two the prototype locks — and later features add the codes
they need. `ensure_system_values` creates a missing one (with its default name) per organisation;
`bootstrap`, `seed-synthetic` and `sync-permissions` call it (the same command that already syncs
code-declared defaults into every organisation). F-05 maps legacy values onto them by
`system_code` (see Open architecture decisions 3).

**Screens (prototype "Masters & pricing", `PAGES.masters`).** Route `/admin/masters?m=<key>`,
menu Setup › Masters & pricing (shown with `masters.view` or `masters.pharmacy.manage`;
`MenuItem.permission` accepts a list meaning "any of"). Built from the prototype:

- the page head "Masters and pricing", the master picker (`select`) at narrow widths and the
  left-hand master list with counts at desktop width;
- **simple list** (prototype kind `list`): search, status chips All / Active / Inactive, table
  Value · Used in · Status, Rename and Deactivate/Activate per row, "(locked: the system needs
  it)" and no actions on locked rows, inline "New value" + Add in the footer, Import;
- **Procedure and pricing** (prototype kind `proc`): table Procedure (category) · Rate (GST) ·
  Duration (sessions) · Room · Payment (package validity) · Status (used) · Edit, and the treatment
  form with rate history, "Add a rate from date", required details;
- **Doctor** (prototype kind `doc`): table Doctor · Department · Registration · Fee · Slot ·
  Consults at · Status, and the doctor form with branches, weekly timings per branch, photo,
  signature and linked user;
- **Corporate discount** (prototype kind `corp`), and the same generic form for referral agents,
  medicines and suppliers (the prototype sends medicines and suppliers to Pharmacy screens; F-04
  keeps them in Admin › Masters as the PRD states, and F-14 may link to them).

Differences from the prototype, all decided in definition: no Delete button (inv#5, PRD req. 1);
notification templates, concerns, assessment items, follow-up intervals and expense heads are not
built here (F-07, F-11, F-16, F-24); departments stay on Branches & locations (F-02); the
prototype's "Procedure room" list is not a master in the PRD, so room and machine are text fields
on the treatment. Files: `frontend/src/features/masters/` (`MastersPage`, `MasterList`,
`SimpleListTable`, `MasterForm` (generic, driven by the field list from the API), `DoctorForm`,
`TreatmentForm`, `ImportDialog`, `mastersApi.ts`). The generic form uses the shared
`TextField`, `Select`, `Checkbox`, `ChoiceGroup`, `DataTable`, `FilterBar`, `Dialog`; any new
shared part (for example a file picker) goes into `components/ui` and the `/dev/ui` gallery first
(inv#13).

## Reuse

- F-01: `CoreColumns`, `OrgScoped`, `BranchScoped`, `LegacyTrace`/`legacy_index`, `Money`,
  `Rate`, `Quantity`, `NAME_LEN`, `CODE_LEN` (`models/base.py`); `scoped`/`ensure_visible`
  (inv#2); `require_any` (inv#3); `check_version` and `run_once` (inv#11); the audit session hook
  and `record_event` (inv#6); `files.save_upload`, signed links and the viewing copy (inv#12);
  `gen_data_dictionary.py` and `test_model_rules.py`; `test_permissions_declared.py`.
- F-02: `department` (the doctor's department), `app_user.doctor_id` and `branch.state_id`
  (built-but-unwired, wired now), the default-roles mechanism (`DEFAULT_ROLES`,
  `sync-permissions`), `test_isolation_acc.py` (every `/api/v1/admin` route needs a case), the
  shared `DataTable`, `FilterBar`, `Select`, `Dialog`, `Checkbox`, `ChoiceGroup` and the admin
  screens as the model (`features/admin`).
- F-03: the settings registry (`masters.excel_import`; `billing.cess_on_new_bills`;
  `files.max_upload_mb`), `ensure_series` for `bill.<code>`, `next_number` for `item_code`.
- PostgreSQL: unique indexes on `lower(name)`, partial unique indexes, CHECK constraints.
- Rejected: one `lookup` table for every simple list (Open architecture decisions 2); a
  hand-written router, schema and screen per master (about 30 copies of the same code, Open
  architecture decisions 1); a database trigger refusing `DELETE` (no route or service deletes;
  a route-table test proves it, which is cheaper and sufficient).

**Build / Reuse / Buy — Excel import and template.** A nontrivial new capability (reading and
writing `.xlsx`). Nothing installed reads or writes Excel (backend `requirements.txt`: FastAPI,
SQLAlchemy, Pillow, python-multipart …; frontend `package.json`: no spreadsheet library). An
internal build (parsing the OOXML zip by hand) is rejected: the format is large and the risk of
parser bugs is high.

| Option | Fit | Integration | Cost / licence | Maintenance and security | Lock-in |
|---|---|---|---|---|---|
| **openpyxl 3.1.5 + defusedxml 0.7.1** (backend) | Reads and writes `.xlsx`, data validation lists, read-only streaming mode | Two pinned lines in `requirements.txt`; parsing and validation stay in one place on the server | Free; MIT (openpyxl), PSF (defusedxml) | Mature, used as the pandas Excel engine; release cadence is slow (3.1.5 is still the latest on PyPI); its documentation tells users to install defusedxml against XML entity attacks, which this design does | None: standard file format |
| python-calamine 0.10.0 (backend) | Fast **read only**; no writer, so the template would need a second library | Wheel with a Rust core | Free; MIT | Active | None |
| SheetJS Community Edition (browser) | Reads and writes in the browser; the server would still validate JSON rows | New front-end dependency (large bundle); must be installed from the vendor's own CDN because the npm-registry copy (0.18.5) is outdated and carries published advisories (prototype pollution CVE-2023-30533, ReDoS CVE-2024-22363) | Free; Apache-2.0 | Fixed releases only through the vendor's distribution | Vendor distribution channel |

Sources: PyPI release lists checked on 2026-12-16 with `pip index versions` (openpyxl 3.1.5,
defusedxml 0.7.1, python-calamine 0.10.0); openpyxl documentation, section "Security"
(https://openpyxl.readthedocs.io/en/stable/); SheetJS installation notes
(https://docs.sheetjs.com/docs/getting-started/installation/nodejs/) and the published
advisories CVE-2023-30533 and CVE-2024-22363 (the two pages and advisories are cited from memory of
their publication, not fetched in this session, and are re-checked when the dependency is added in T4).

**Recommendation: openpyxl + defusedxml on the server.** One library covers template and parse,
validation stays in the server's single authority (`validate_row`), and no front-end dependency is
added. No materially different viable option remains: calamine would still need a writer, and
SheetJS moves parsing to the client without removing server validation.

## Contracts / schema / data changes

Three Alembic migrations (inv#4, inv#14), chained on F-03's head `471d29e1a728`
(`f_03_settings_numbering`): `f_04_masters_core` (T1), `f_04_clinical_pharmacy` (T2),
`f_04_doctors_treatments` (T3). No data migration and no seed of names other than the two locked
values (inv#8); the current application's masters arrive with F-05. `Docs/DATA_DICTIONARY.md`
regenerated in each task.

Every table below has the shared columns (`id`, `created_at`, `created_by`, `updated_at`,
`updated_by`, `is_active`, `version`), `organisation_id`, and the legacy trace (`legacy_source`,
`legacy_table`, `legacy_id`, unique together) — REQ-DM-002, REQ-DM-005. Source fields
`addedby/doneby/Ruby_DoneBy`, `addedon/doneon/Ruby_TimeStamp` and `status/Ruby_HiddenStatus` go to
`created_by`, `created_at` and `is_active`, as A.1 states; the model's table comment names them
(the shared columns cannot carry a per-table `info`). Every other column names its source in
`info={"source": …}` (REQ-DM-008). Lengths per REQ-DM-006: names 150, codes 30, notes and
addresses `text`. Money `numeric(12,2)`, rates and percentages `numeric(7,3)`, quantities
`numeric(12,3)` (inv#10). All foreign keys `ON DELETE RESTRICT`.

**`SimpleList` mixin** (columns of every simple list): `code` varchar(30) null; `name`
varchar(150) not null; `sort_order` int null; `system_code` varchar(30) null (locked when set).
Unique indexes: (`organisation_id`, `lower(name)`); (`organisation_id`, `lower(code)`) where code
is not null; (`organisation_id`, `system_code`) where not null.

| # | Table | Task | Columns beyond the mixin, with A.1 source |
|---|---|---|---|
| 1 | `payment_mode` | T1 | — (§9.13.13: distinct `Tbl_PaymentDetails.mode`); locked `cash` |
| 2 | `bill_category` | T1 | `code` required, CHECK `^[A-Za-z0-9_-]{1,20}$`, immutable (§9.13.13 bill types; `Tbl_Codes` BillNo* → series) |
| 3 | `appointment_type` | T1 | — (§9.13.13); locked `consultation` |
| 4 | `gender` | T1 | — (§9.13.13) |
| 5 | `purchase_type` | T1 | — (§9.13.13) |
| 6 | `enquiry_source` | T1 | `name` ← `tbl_Enqsource.enqsourcename`; legacy_id ← `enqsourceid` |
| 7 | `gst_rate` | T1 | `percent` rate not null ← `Tbl_GSTper.gstpercent`, unique (`organisation_id`, `percent`); `name` is the display text (for example "18%") |
| 8 | `tax_rate` | T1 | not a simple list: `name` ← `Tbl_Tax.taxtype`; `cgst_pct`, `sgst_pct` ← `cgstper`, `sgstper`; `igst_pct`, `is_cess`, `valid_from` date, `valid_to` date (added); CHECK `valid_to >= valid_from`; unique (`organisation_id`, `lower(name)`) |
| 9 | `referral_agent` | T1 | `name`, `agent_type` varchar(60) ← `tbl_Agent.name, agenttype`; `address` text, `phone`, `contact_person`, `email`, `website` ← `address, contactno, contactperson, email, website`; `commission_type` CHECK in (`percent`,`amount`) ← `amtper`; `commission_pct` rate, `commission_amount` money ← `compercent` (CHECK: the one matching the type is set) |
| 10 | `corporate_discount` | T1 | `name` ← `corporatename`, `percent` rate CHECK 0–100 ← `discountpercent`; legacy_id ← `corporateid` |
| 11 | `diagnosis_keyword` | T2 | `name` ← `Tbl_Diagnosis.dname`; legacy_id ← `did` |
| 12 | `document_type` | T2 | `name` ← `Tbl_DocumentType.doctype`; `applies_to` varchar(60) ← `typefor` |
| 13 | `investigation_category` | T2 | `name` ← `tbl_LabCategory.category` |
| 14 | `investigation` | T2 | not a simple list: `name`, `description` text ← `tbl_Labtest.testname, description`; `cost`, `rate` money ← `labamount, billingamount`; `reference_range` text ← `normalvalue`; `investigation_category_id` FK ← `category` |
| 15 | `clinical_field` | T2 | not a simple list: `label` ← `Tbl_VitalMaster.vital`, `unit` varchar(30) ← `uom`; `field_type` CHECK in (`number`,`text`), `normal_range` varchar(60), `sort_order`, `required` bool (added) |
| 16 | `item_category` | T2 | `code`, `name` ← `Tbl_TradingCategory` (and `tbl_Category`, merged) |
| 17 | `item_brand` | T2 | `code`, `name` ← `Tbl_Brand` |
| 18 | `unit` | T2 | `code`, `name` ← `Tbl_Uom` |
| 19 | `shelf` | T2 | `name` ← `Tbl_Shelf.shelfno` |
| 20 | `generic_name` | T2 | `name` ← `Tbl_Drug.dname` |
| 21 | `country` | T2 | `code`, `name` ← `Tbl_Country` |
| 22 | `state` | T2 | `code`, `name` ← `Tbl_State`; `gst_state_code` varchar(2) (added), unique per organisation where set; `country_id` FK null |
| 23 | `place` | T2 | `code`, `name` ← `Tbl_Place` |
| 24 | `city` | T2 | `code`, `name` ← `Tbl_City` (A.1 "lookup city"; kept so the source has a home, REQ-DM-004) |
| 25 | `medicine` | T2 | `item_code` varchar(30) not null, unique per organisation ← `Ruby_ItemCode`; `name` ← `Ruby_ItemName`; `kind` CHECK in (`medicine`,`consumable`,`retail`) (added); `item_category_id`, `item_brand_id` ← `Ruby_CategoryCode, Ruby_BrandCode`; `sale_unit_id`, `purchase_unit_id` FK `unit` ← `Ruby_UomCode, purchaseuom`; `units_per_pack` quantity ← `noinstrips`; `reorder_level` quantity ← `Ruby_ReorderQuantity`; `sales_margin_pct` rate ← `Ruby_SalesMargin`; `last_purchase_rate` money ← `Ruby_PurchaseRate`; `hsn_code` varchar(20) ← `Ruby_Hsncode`; `gst_rate_id` ← `Ruby_Gstper`; `barcode` varchar(60) ← `Ruby_BarCode`; `generic_name_id` FK, `generic_name_text` varchar(150) (unmatched text kept) ← `drugname`; `default_dosage` varchar(100), `default_days` int, `notes` text ← `pattern, noofdays, notes`; `shelf_id` ← `shelfno`; `schedule` CHECK in (`none`,`H`,`H1`,`X`), `prescription_required` bool, `min_stock` quantity, `max_discount_pct` rate (added). `tbl_Material` rows load here as kind `consumable`, inactive (F-05). |
| 26 | `supplier` | T2 | `code` unique per organisation ← `Ruby_TradingSupplierCode`; `name`, `supplier_type` varchar(60), `ledger_name` varchar(150) ← `Ruby_SupplierName, Ruby_Type, Ruby_LedgerName`; `address` text, `place_id`, `state_id`, `country_id` ← `Ruby_Address, Ruby_PlaceCode, Ruby_StateCode, Ruby_CountryCode`; `phone`, `email` ← `Ruby_Phone, Ruby_EmailId`; `contact_person`, `contact_mobile` ← `Ruby_ContactPerson, Ruby_ContactPersonMobNo`; `credit_days` int ← `Ruby_CreditPeriod`; `gstin` varchar(15), `pan` varchar(10) ← `Ruby_Gstinno, Ruby_Panno`; `old_tax_numbers` text ← `Ruby_Cstno, Ruby_Tinno`; `is_also_customer` bool, `customer_code` varchar(30) ← `Ruby_CustomerStatus, Ruby_CustomerCode`; `drug_licence_number` varchar(100), `bank_details` text (added). `outstandingamt` is checked against the supplier ledger (F-14/F-22), not stored. |
| 27 | `doctor` | T3 | `display_name`, `designation` ← `Tbl_Doctor.docname, designation`; `department_id` FK `department` ← `department`; `consultation_fee` money ← `consultationcharge`; `free_consultation_days` int ← `freeconsdays`; `registration_fee` money, `registration_validity_days` int ← `regfees, regduration`; `consultation_commission_pct`, `procedure_commission_pct` rate ← `conscomsn, procecomsn`; `photo_file_id` FK `stored_file` ← `photopath`; `registration_number` varchar(60), `qualification` varchar(150), `signature_file_id` FK `stored_file`, `slot_minutes` int null (added) |
| 28 | `doctor_branch` | T3 | branch-owned: `doctor_id` FK, `branch_id` FK ← `Tbl_Doctor.branchid`; unique (`doctor_id`, `branch_id`) |
| 29 | `doctor_schedule` | T3 | branch-owned: `doctor_id`, `branch_id` ← `Tbl_AppointmentSettings.docid, branchid` (an outside location is a branch of kind `outside_location`, so A.1's `location_id` is this `branch_id`); `weekday` smallint CHECK 0–6 ← `day`; `start_time`, `end_time` time ← `starttime, endtime` (time part); `slot_minutes` int ← `duration`; `break_start`, `break_end` time, `valid_from`, `valid_to` date (added); CHECKs `start_time < end_time`, break inside, `valid_to >= valid_from` |
| 30 | `treatment_category` | T3 | simple list plus `default_sessions` int, `consent_required` bool, `photos_required` bool, `consent_form_id` bigint null (A.1 9.13.6, added) |
| 31 | `procedure_master` | T3 | `code` unique per organisation ← `tbl_Treatment.tid`; `name`, `description` text ← `tname, tdescription`; `treatment_category_id` FK (added); `clinical_type` CHECK in (`medical`,`cosmetic`), `tax_rate_id` FK ← `type`; `is_clinical` bool default true (added); `hsn_sac` varchar(20) ← `hsncode`; `duration_minutes` int ← `duration`; `default_sessions` int, `consent_required` bool, `consent_form_id` bigint null, `photos_required` bool (added); `payment_before_queue` bool null (null = the setting, REQ-PRC-007), `package_validity_months` int null (REQ-PRC-008), `room` varchar(60), `machine` varchar(60) (added) |
| 32 | `procedure_rate` | T3 | A.1 `rate`: `procedure_master_id` FK, `amount` money ≥ 0 ← `tbl_Treatment.tcost`, `effective_from` date; unique (`procedure_master_id`, `effective_from`) |
| 33 | `procedure_requirement` | T3 | `procedure_master_id` FK, `label` varchar(150), `detail_type` CHECK in (`text`,`number`,`choice`,`photo`), `required` bool, `sort_order` int (added; Open architecture decisions 4) |

Changes to existing tables (T1–T3 migrations): `app_user.doctor_id` gets FK → `doctor`
(RESTRICT) and a partial unique index; `branch.state_id` gets FK → `state` (RESTRICT); both
columns hold only nulls today (no screen or API sets the doctor link; the state id has no list to
choose from), and the migration fails loudly if a non-null value has no target.
`stored_file.category` gains the values `doctor_photo`, `doctor_signature` (code list in
`files/models.py`, images only; no schema change). `consent_form_id` stays a plain bigint with a
`STUB(F-13)` comment until the consent form exists (Open architecture decisions 4).

**API** (all under `/api/v1`, JSON, the existing error shape; rule on every route:
`require_any("masters.view", "masters.pharmacy.manage")`, plus the per-master check in the
service):

| Method and path | Purpose |
|---|---|
| `GET /admin/masters` | the catalogue the actor may see: key, title, group, kind, fields, counts (active, inactive), may-manage, import enabled |
| `GET /admin/masters/{master}?q=&status=all\|active\|inactive&limit=&offset=` | list page with "Used in" counts and `locked` |
| `GET /admin/masters/{master}/{id}` | one row with its references resolved (names shown even when inactive) |
| `POST /admin/masters/{master}` | create (`Idempotency-Key`) |
| `PATCH /admin/masters/{master}/{id}` | edit (`version`) |
| `POST /admin/masters/{master}/{id}/deactivate`, `…/reactivate` | status (`version`); locked refused |
| `GET /admin/masters/{master}/import/template` | `.xlsx` template |
| `POST /admin/masters/{master}/import/preview` | multipart file → per-row report, nothing saved |
| `POST /admin/masters/{master}/import/save` | multipart file (`Idempotency-Key`) → saves valid rows, report |
| `PUT /admin/masters/doctors/{id}/branches` | doctor branch links within the actor's branches (`version` of the doctor) |
| `GET`, `PUT /admin/masters/doctors/{id}/schedule?branch_id=` | weekly timings of one branch |
| `GET /admin/masters/treatments/{id}/rates`, `POST …/rates` | rate history; add a rate (`Idempotency-Key`) |
| `POST /admin/masters/treatments/{id}/rates/{rate_id}/deactivate` | withdraw a rate not yet in force |
| `PUT /admin/masters/treatments/{id}/requirements` | required details (`version` of the treatment) |

The dedicated paths are registered before the generic `{master}/{id}` ones. Python contract for
later features: `rate_on(db, procedure_id, on_date)`, `active_options(db, actor, master_key)`
(active rows for a picker; the cess and validity rules applied), `ensure_system_values`,
`ensure_bill_series_for_branch`.

## Security implications

- **Authorization (inv#3):** every new route declares one rule; the per-master read and write
  permission is checked in the service before any read or write, so a pharmacist cannot change a
  tax rate or treatment by calling the API directly. The menu entry is hidden without either code,
  never as the only check.
- **Tenancy (inv#2):** every query `scoped`; branch-owned doctor rows limited to the actor's
  branches, and a branch-limited administrator's replacement of a doctor's branches never removes
  links to branches they cannot see; path ids of another organisation answer 404; body references
  of another organisation are refused as unknown. Every new `/api/v1/admin/masters…` route gets a
  case in `tests/test_isolation_acc.py` (the guard test there fails a route without one), each
  case run against a simple list, a rich master, a pharmacy master and the doctor branch routes.
- **No deletion (inv#5):** no `DELETE` route or service function; a test reads the route table and
  fails on any `DELETE` under `/api/v1/admin/masters`.
- **File upload (import):** `.xlsx` only — the file must be a zip whose `[Content_Types].xml`
  declares a workbook; `.xlsm`/`.xls`/macro parts (`vbaProject.bin`) are refused; size limited by
  `files.max_upload_mb` (F-03 setting); the total uncompressed size and the number of rows are
  capped by fixed technical guards in `excel.py` (protection against zip bombs, not business
  values); openpyxl in read-only, values-only mode with defusedxml installed (no entity
  expansion); a cell holding a formula is refused as a row error ("Paste values, not formulas").
  The file is never stored: it is parsed in memory and only its name, SHA-256 and counts reach the
  audit event (no file content in logs).
- **Formula injection on export:** every text cell the template writes (allowed values, names)
  that starts with `=`, `+`, `-`, `@`, tab or carriage return is prefixed with `'`.
- **Doctor photo and signature (inv#12):** stored through `files.save_upload` (type sniffed,
  images only, viewing copy without location data), opened only through signed expiring links.
- **Data:** development and test masters are invented (inv#8); no real masters are seeded.

## Rollback

Revert the merge commit on `develop`, then `alembic downgrade` three revisions (backup first,
README order). The downgrades drop the F-04 tables in reverse order and the foreign keys added to
`app_user.doctor_id` and `branch.state_id` (the columns stay, as F-01/F-02 had them). Bill series
rows that `ensure_series` created stay in `number_series` (harmless; F-03 lists them; they are
needed again when F-04 is re-applied). The new permission codes stay in `permission`, are
harmless, and `sync-permissions` marks codes no longer in code inactive; `masters.excel_import`
disappears from the catalogue with the code and its stored value, if any, is ignored. No real data
exists before F-05 (inv#8), so nothing is lost but invented development rows.

## Testing

Focused per task (pytest on `renew_test`; Vitest; Playwright at desktop width):

- **T1** `tests/test_masters_framework.py`: catalogue check (fields are columns, refs declared,
  permissions known) with a deliberately broken in-memory entry proving it fails; create, edit,
  version conflict (409), repeated create with the same key gives one row; case-insensitive
  uniqueness; deactivate and reactivate; locked `cash` cannot be deactivated or renamed;
  `ensure_system_values` idempotent; "Used in" counts a referencing row; a deactivated value stays
  on the record that uses it (edit without changing it succeeds) and is refused for a new one;
  no `DELETE` route under `/api/v1/admin/masters`; per-master permission (manager reads, cannot
  write; pharmacist cannot write a tax rate); audit rows with before and after values.
  `tests/test_masters_billing.py`: bill category creates `bill.<code>` on every active branch and
  on a branch created later; code immutable; invalid code refused; tax rate validity and the cess
  rule with `billing.cess_on_new_bills` off and on; referral commission type/value constraint;
  corporate percent 0–100. Isolation cases for every new admin route.
- **T2** `tests/test_masters_clinical_pharmacy.py`: each master's create with every field and
  the money/rate types exact; medicine item code from the `item_code` series when blank; unique
  item and supplier codes; schedule choices; state GST code; `branch.state_id` of another
  organisation refused; pharmacist may maintain medicines and suppliers and only read geography.
- **T3** `tests/test_masters_doctors_treatments.py`: doctor with every field; photo and
  signature through files with the new categories; user link set, unique, another organisation's
  user refused; branches replaced within the actor's branches only; schedule overlap refused,
  break outside refused; a branch-limited administrator cannot read or write another branch's
  timings (404); treatment takes its category's defaults; `rate_on` returns the earlier rate for
  earlier dates and the new one from its date; a past rate cannot be withdrawn; required details
  replaced with `version`.
- **T4** `tests/test_masters_import.py` (files built in the test with openpyxl, invented values):
  template headers equal the importable fields; preview reports a bad GST rate on one row and saves
  nothing (AC-MST-01); save stores the valid rows and skips the bad one; a second identical import
  updates and adds nothing; matching by code, and by name where there is no code; a locked value
  cannot be renamed by import; a reference to an inactive value refused for a new row; a formula
  cell, an `.xlsm`, an oversized file and a non-zip file refused; the setting off answers 409;
  a user without the master's manage permission refused; the audit event recorded; treatment rate
  columns add a dated rate; doctor timings import.
- **T5** Vitest for `MastersPage` (picker and list, status filter, search, inline add, rename,
  deactivate, locked row without actions, used-in text, loading, empty and error states), the
  generic `MasterForm` rendering each field type from metadata, `DoctorForm`, `TreatmentForm`
  (rate history, add rate), `ImportDialog` (preview errors, save counts, hidden when the setting
  is off); menu entry by either permission; `look.test.ts` stays green (no own colours or sizes).
  Playwright `e2e/masters.spec.ts` at desktop width with `E2E_SCREENSHOTS` beside the prototype's
  "Masters & pricing" screens (simple list, procedure and pricing, doctor, corporate discount);
  tablet in the later pass; mobile web paused (Product Owner decision 7744215012).

Adversarial (High-Risk): direct API writes without the master's permission; references and path
ids of another organisation; a stale `version`; a repeated `Idempotency-Key` with a different
body; a crafted workbook (formula, macro part, oversized, entity expansion); deactivating a locked
value by API and by import; withdrawing a rate already in force.

Full backend suite and screen tests run once at the Feature boundary; CI runs both on the PR.

## Material scope

`backend/app/modules/masters/` (new), `backend/app/core/permissions.py` (three codes, module
title), `backend/app/modules/settings/catalogue.py` (`masters.excel_import`),
`backend/app/modules/files/models.py` and `service.py` (two categories),
`backend/app/modules/access/models.py` (`doctor_id` FK), `backend/app/modules/org/models.py` and
`service.py` (`state_id` FK and check; bill series for a new branch), `backend/app/cli.py`
(`ensure_system_values` in `bootstrap`, `seed-synthetic`, `sync-permissions`),
`backend/app/devdata/synthetic.py` (invented masters for tests and development),
`backend/app/models/registry.py`, `backend/app/main.py`, `backend/alembic/versions/` (three
migrations), `backend/requirements.txt` (openpyxl, defusedxml), `backend/tests/` (new tests,
`conftest.py` fixtures, `test_isolation_acc.py` cases, `test_model_rules.py` source assertions),
`Docs/DATA_DICTIONARY.md`; `frontend/src/features/masters/`, `frontend/src/components/`
(any new shared part and the gallery), `frontend/src/components/layout/menu.ts`,
`frontend/src/app/App.tsx`, `frontend/src/lib/`, `frontend/src/test/fakeApi.ts`,
`frontend/e2e/masters.spec.ts`; at Verify the canonical documents and the Master PRD.

## Estimate

### Effort

Calibrated on measured actuals: F-02 tasks 12–44 min agent compute and 18–51 min elapsed each;
F-03 tasks 18–36 min compute (ledger #19). F-04's tasks are larger in table count but repetitive
once the framework exists.

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 5.5 h | 10.5 h |
| Agent compute | 3.75 h | 7.25 h |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| T1 (F-04-T08, T03, T04) Framework, permissions, locked values, "Used in", simple lists, tax and GST rates, payment modes, bill categories with series, referral agents, corporate discounts, enquiry sources; migration 1; isolation cases | 0.9 / 1.75 | 1.25 / 2.25 |
| T2 (F-04-T05, T06) Clinical masters, pharmacy masters, suppliers and geography; `branch.state_id` FK; migration 2 | 0.5 / 1 | 0.75 / 1.5 |
| T3 (F-04-T01, T02) Doctors, branches and weekly timings, user link, photo and signature; treatment categories, treatments, effective-dated rates, required details; migration 3 | 0.75 / 1.5 | 1 / 2 |
| T4 (REQ-MST-007, D-26) Excel template, preview and save; setting `masters.excel_import` | 0.6 / 1.25 | 0.75 / 1.5 |
| T5 (F-04-T07) Admin › Masters screens, browser tests and sign-off screenshots | 1 / 1.75 | 1.25 / 2.25 |

Feature Verify and Release add about 0.5 / 1 h elapsed to the critical path above.

### Proof and validation cardinality

One configuration: Python 3.12 + PostgreSQL 15 (CI service) and the local Windows machine
(PostgreSQL 15); Node 22. Focused local tests per task as in *Testing*. Largest expensive node:
the CI `Backend` job (about 3 min with the added tests). No intermediate `dia-ci-full` run is
needed. Feature-close integration: full backend suite, screen tests, Playwright at desktop width
with screenshots beside the prototype's "Masters & pricing" screens, shown to the Product Owner
before merge. Mandatory selected CI at PR readiness: `CI` / `Backend` and `CI` / `Frontend` green
at the exact head.

### Confidence and unknowns

MEDIUM. Unknowns: F-03's final shape after its T4 (screen) and merge (registry and `ensure_series`
signatures are taken from its branch at `836e433`); the size of the isolation case table with
about 15 new route templates; how much of the generic form covers the medicine and supplier forms
without special handling; the answers to Open architecture decisions 3–5.

### Cheaper safe alternative

Masters without Excel import and with list screens only for simple lists (T1–T3 plus a reduced
T5): P50 2.75 h / P90 5.5 h compute. It leaves REQ-MST-007 / D-26 (import) and the rich-master
edit forms of PRD req. 10 unmet, so it is not chosen. Reusing a front-end spreadsheet library
instead of openpyxl is not cheaper (validation stays on the server either way).

### Actuals and forecast

Not applicable yet: no task is past Ready.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-25-1` | F-03 (#19) merged into `develop`, and `develop` merged into `feature/F-04-master-data`: F-04's first migration revises F-03's `471d29e1a728`, and T1, T2 and T4 use F-03's settings registry, `ensure_series` and `next_number` | Product Owner (merge), coordinator (branch update) | met: F-03 squash-merged into develop as b8086fd (PR #27, 2026-12-16); develop merged into feature/F-04-master-data as 99771ef; Alembic head on develop is F-03's 471d29e1a728 | implementation |

## Execution recommendation

Five tasks, run **one at a time** (one lane): T1 → T2 → T3 → T4 → T5. The Master PRD's eight
tasks are regrouped because the Product Owner asked for fewer, larger tasks (2026-12-15):
F-04-T08 (shared rules) is carried by T1, which builds the framework those rules live in;
T03 and T04 are small lists on that framework; T05 and T06 share one migration; T01 and T02 are
the two rich masters with child rows; Excel import (decided in definition, in no Master PRD task)
is T4. Dependencies: every task needs T1; T2 and T3 chain migrations, so they do not meet the A8
safe class; T4 runs after T3 so it is proved on the rich masters too; T5 needs the whole API.

Implementation starts only after `EXT-25-1` is met; planning (task plan, review and decision) can
proceed now.

## Open architecture decisions

| Question | Recommendation | Decision |
|---|---|---|
| 1. How to build about 30 masters: a hand-written route, schema, service and screen per master, or one framework? | One `MasterDef` per master (fields, match key, permissions, locked values) driving one generic service, the import and a generic screen, with dedicated code only for doctor (branches, timings, user link) and treatment (rates, required details). About 30 copies of the same code are avoided, and the screen, import and API cannot drift apart because they read one declaration. | |
| 2. Simple lists: one generic `lookup` table (§12.1 lists `lookup`) or a table per list? | A table per list with a shared mixin: real foreign keys (REQ-DM-001), "Used in" from the foreign keys, per-list uniqueness, and the A.1 table names F-05 loads into. A `lookup` table cannot stop a gender id being stored as a payment mode. | |
| 3. Locked values: how does the system mark the values it needs? | A `system_code` column; locked = set. F-04 declares only `payment_mode.cash` and `appointment_type.consultation` (the prototype's locked values), created once per organisation by `ensure_system_values` (bootstrap, `seed-synthetic`, `sync-permissions`); later features declare the codes they need; F-05 maps legacy values onto them. Locked rows cannot be deactivated or renamed (as the prototype shows no actions on them). | |
| 4. Treatment "consent form" and "required details" (PRD req. 3) depend on F-13 (consent form texts are open item Q-04; `procedure_requirement` is listed under procedure execution in §12.1) | Build `procedure_requirement` now as the treatment's child rows (label, type, required, order), edited on the treatment form; F-13 records values against it. Keep `consent_form_id` as a reserved column (`STUB(F-13)`) with "Consent required" on the form now, and the form picker added when F-13 builds the consent form. | |
| 5. Bill series for a branch added after its bill categories | F-02's branch create calls `ensure_bill_series_for_branch` (one call in `org/service.py`), so every active branch always has every active category's `bill.<code>` series; F-03's engine keeps refusing an uncreated bill series. Alternative: let F-11 create series lazily — that would loosen F-03's deliberate refusal. | |

Design choices that follow from the PRD and need no Product Owner decision: rates are
append-only with an effective date; a deactivated reference stays on records that hold it;
`app_user.doctor_id` stays the one place the doctor–user link is kept (A.1 9.13.3), edited from
the doctor form; slot length per doctor empty means the setting; preview and save are stateless
(the file is sent twice); `masters.excel_import` sits in the "Reports and data" area; room and
machine are text fields.

## Design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Approved PRD `Docs/features/25/PRD.md` req. 1–11 (Master PRD F-04-T01–T08; REQ-MST-001–007, BR-MST-054–056, AC-MST-01, AC-MST-02; REQ-DM-001–006; Appendix A.1 9.13.5–9.13.13; §3.2 Masters row; D-26). Hard boundaries: inv#2 (scoping), inv#3 (server-side rules), inv#4 and inv#14 (Alembic, shared columns, legacy trace), inv#5 (no delete), inv#6 (audit), inv#8 (no real data), inv#9 (values as data), inv#10 (exact decimals), inv#11 (versions, idempotency), inv#12 (private files), inv#13 (look in the theme). The framework, the stateless import, the table-per-list choice and the technical import guards are implementation choices, not blockers. |
| **2. Current runtime owner(s)** | Masters: none live; no table, route or screen exists. Departments: F-02 `department`, live — KEEP. `app_user.doctor_id` and `branch.state_id`: built-but-unwired (plain bigint, `STUB(F-04)`) — wired by F-04. Bill series: F-03's `ensure_series` family `bill.<code>`, built on the F-03 branch, unwired until bill categories exist. Item code series: F-03 `item_code`, built, unwired. Setting reads: F-03 registry on its branch (`settings_stub` on `develop` until F-03 merges). |
| **3. Relevant historical evidence** | A.1 9.13.6: four treatments deleted in the current application are still named on 43 old procedure lines; A.1 9.13.10: `tbl_Category` duplicates a value of `Tbl_TradingCategory`; the current application links by text codes and repeats names (§12.1 principles). The earlier app (skin-clinic-app) was not consulted (read-only reference, nothing copied). |
| **4. Prior failure / superseded approach** | The current application deletes master rows and links by text, so history loses its treatment and duplicates appear (evidence above). The prototype's "Delete if never used" is superseded by the Product Owner's decision (deactivate only). |
| **5. Why this design does not repeat it** | No delete route or service exists and a test proves it; every link is a foreign key with `RESTRICT`; uniqueness is enforced by the database per organisation, case-insensitively; old records keep inactive values by the edit rule; rates are dated rows, never overwritten. |
| **6. Responsibility-boundary test** | No probabilistic component. One semantic authority per meaning: the `MasterDef` decides what a master holds and allows (API, import, template and screen all read it); the foreign-key graph decides "Used in"; `system_code` decides locked; `procedure_rate` alone decides the rate on a date; `app_user.doctor_id` alone holds the doctor–user link; F-03's number series engine alone issues bill series and item codes. |

**Responsibility classification**

| Responsibility | Class |
|---|---|
| Refusing a write without the master's permission | HARD ENFORCEMENT |
| Limiting masters to the organisation and doctor rows to visible branches | HARD ENFORCEMENT |
| Refusing delete, deactivation of a locked value, a stale version, a duplicate code or name | HARD ENFORCEMENT |
| Refusing an inactive or foreign reference for a new value | HARD ENFORCEMENT |
| Refusing an unsafe import file (type, macro, size, formula) | HARD ENFORCEMENT |
| Validating a row against its field list (screen and import) | HARD ENFORCEMENT |
| Choosing the rate in force on a date | RECONSTRUCTION / MECHANICS |
| Counting "Used in" from the foreign keys | RECONSTRUCTION / MECHANICS |
| Generating the template and the preview report | RECONSTRUCTION / MECHANICS |
| Rendering the generic list and form from metadata | RECONSTRUCTION / MECHANICS |

**Displaced owners**

| Owner | Disposition |
|---|---|
| `app_user.doctor_id` plain bigint (`STUB(F-04)`) | REUSE / MODIFY — foreign key to `doctor`, set from the doctor form |
| `branch.state_id` plain bigint (`STUB(F-04)`) | REUSE / MODIFY — foreign key to `state`; the branch screen's State field stays waived (F-02 Product Owner waiver) |
| F-02 `department` | KEEP — the doctor's department; maintained on Branches & locations |
| Prototype's Delete action on unused values | RETIRE — decided in definition (inv#5) |

**Historical mechanisms**

| Mechanism | Principle it protected | Protected now by | Disposition |
|---|---|---|---|
| Current application's text-code links between masters and records | A record shows the value it was saved with | Foreign keys with `RESTRICT`, no delete, deactivate rule (PRD req. 1) | REPLACE |
| Current application's single current treatment cost (`tcost`) | One price per treatment | Effective-dated `procedure_rate`; bills keep their amount (PRD req. 3, inv#10) | REPLACE |
| `Tbl_Codes` counters for master codes (BrandCode, UomCode, …) | Unique master codes | Database ids and per-organisation unique codes; counters archived (A.1 9.13.2) | RETIRE |

---

*Frozen revision: <commit SHA, filled in once the planning package that binds this spec is
approved by the one planning `dia-decision`>.*
