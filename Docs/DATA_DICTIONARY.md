# Data dictionary

Generated from the models by `backend/scripts/gen_data_dictionary.py`. Do not edit by hand;
a test fails when it is out of date (REQ-DM-008). **Source** names the field of the current
application that fills the column during migration.

## app_user

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| username | VARCHAR(60) | no |  |  | tbl_Login.username |
| full_name | VARCHAR(150) | no |  |  | tbl_Login.name |
| mobile | VARCHAR(20) | yes |  |  |  |
| email | VARCHAR(150) | yes |  |  |  |
| password_hash | VARCHAR(255) | yes |  |  | tbl_Login.password (hashed in the final run only) |
| must_change_password | BOOLEAN | no |  |  |  |
| is_blocked | BOOLEAN | no |  |  |  |
| all_branches | BOOLEAN | no |  | Managers: every branch (REQ-ACC-004) |  |
| failed_sign_ins | INTEGER | no |  |  |  |
| locked_until | TIMESTAMP WITH TIME ZONE | yes |  |  |  |
| last_sign_in_at | TIMESTAMP WITH TIME ZONE | yes |  |  | tbl_Login.lastlog |
| is_employee | BOOLEAN | no |  |  | tbl_Login.employeestatus |
| employee_code | VARCHAR(30) | yes |  |  | tbl_Login.empid |
| doctor_id | BIGINT | yes |  |  | tbl_Login.docid |
| photo_file_id | BIGINT | yes | stored_file.id |  | tbl_Login.photopath |
| is_system | BOOLEAN | no |  | System account (for example the migration user); cannot sign in |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## audit_log

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| id | BIGINT | no |  |  |  |
| organisation_id | BIGINT | yes | organisation.id |  |  |
| branch_id | BIGINT | yes | branch.id |  | Tbl_History.branchid |
| user_id | BIGINT | yes | app_user.id |  | Tbl_History.doneby (matched by username) |
| actor_name | VARCHAR(150) | yes |  | Name as written in the source when no user matches |  |
| occurred_at | TIMESTAMP WITH TIME ZONE | no |  |  | Tbl_History.doneon |
| action | VARCHAR(40) | no |  |  | Tbl_History.type |
| table_name | VARCHAR(60) | yes |  |  |  |
| record_id | VARCHAR(64) | yes |  |  |  |
| before | JSONB | yes |  |  |  |
| after | JSONB | yes |  |  |  |
| description | TEXT | yes |  |  | Tbl_History.description |
| reason | TEXT | yes |  |  | Tbl_History.reason |
| subject_name | VARCHAR(150) | yes |  | Subject as written in the source | Tbl_History.username |
| origin | VARCHAR(10) | no |  |  |  |
| request_id | VARCHAR(40) | yes |  |  |  |
| ip_address | VARCHAR(45) | yes |  |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## auth_session

One row per signed-in device. Revoking it (sign-out, block) ends access at once.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| id | BIGINT | no |  |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |
| user_id | BIGINT | no | app_user.id |  |  |
| refresh_token_hash | VARCHAR(64) | no |  |  |  |
| issued_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| last_used_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| expires_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| revoked_at | TIMESTAMP WITH TIME ZONE | yes |  |  |  |
| revoked_reason | VARCHAR(40) | yes |  |  |  |
| ip_address | VARCHAR(45) | yes |  |  |  |
| user_agent | VARCHAR(300) | yes |  |  |  |

## branch

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | no |  | Prefix of patient numbers (for example TVM) | tbl_Hospital.branchcode |
| name | VARCHAR(150) | no |  |  | tbl_Hospital.projectname |
| kind | VARCHAR(20) | no |  | clinic or outside_location (D-32) |  |
| address | TEXT | yes |  |  | tbl_Hospital.address |
| gstin | VARCHAR(15) | yes |  |  |  |
| state_id | BIGINT | yes |  |  |  |
| phone | VARCHAR(30) | yes |  |  |  |
| email | VARCHAR(150) | yes |  |  |  |
| drug_licence_numbers | TEXT | yes |  | Printed on pharmacy bills |  |
| time_zone | VARCHAR(50) | no |  |  |  |
| display_name | VARCHAR(150) | yes |  | Overrides the organisation's |  |
| logo_file_id | BIGINT | yes | stored_file.id | Overrides the organisation's |  |
| accent_colour | VARCHAR(7) | yes |  | #RRGGBB; overrides |  |
| bill_header_lines | TEXT | yes |  | Overrides the organisation's |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## department

A department or section of a branch (REQ-ACC-001). Source: Tbl_Department (9.13.4).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | no |  | Unique in the branch |  |
| name | VARCHAR(150) | no |  |  | Tbl_Department.department |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## idempotency_request

First result of a create or payment request, replayed for a repeat (REQ-NFR-006, TR-BE-12).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| id | BIGINT | no |  |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |
| user_id | BIGINT | no | app_user.id |  |  |
| request_key | VARCHAR(80) | no |  |  |  |
| endpoint | VARCHAR(200) | no |  |  |  |
| request_hash | VARCHAR(64) | no |  |  |  |
| response_status | INTEGER | no |  |  |  |
| response_body | JSONB | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| expires_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |

## notification

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| recipient_user_id | BIGINT | no | app_user.id |  |  |
| kind | VARCHAR(40) | no |  | A code of app.modules.notifications.kinds.KINDS |  |
| title | VARCHAR(300) | no |  |  |  |
| record_table | VARCHAR(60) | yes |  | Table of the record it is about |  |
| record_id | VARCHAR(64) | yes |  |  |  |
| link | VARCHAR(300) | yes |  | Screen path inside the application that opens the record |  |
| read_at | TIMESTAMP WITH TIME ZONE | yes |  | When the recipient marked it read |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |

## number_series

A number series (patient, bill per category, receipt, purchase, item and employee code).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| branch_id | BIGINT | yes | branch.id | Empty for an organisation-wide series |  |
| key | VARCHAR(60) | no |  | e.g. patient, receipt, bill.<category> |  |
| pattern | VARCHAR(60) | no |  | Tokens {branch}, {fy} and {number} | Tbl_Codes |
| padding | SMALLINT | no |  | Digits of the running number |  |
| reset_rule | VARCHAR(20) | no |  | never or financial_year |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## number_series_counter

The last number issued in a series for one period (one financial year, or for ever).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| series_id | BIGINT | no | number_series.id |  |  |
| period | VARCHAR(10) | no |  | Financial year such as 2026-27; empty for never |  |
| last_number | BIGINT | no |  |  | Tbl_Codes |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |

## organisation

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | no |  |  |  |
| name | VARCHAR(150) | no |  |  | tbl_Hospital.projectname |
| gstin | VARCHAR(15) | yes |  |  |  |
| logo_file_id | BIGINT | yes | stored_file.id |  | tbl_Hospital.photopath |
| display_name | VARCHAR(150) | yes |  | Name shown in the shell |  |
| accent_colour | VARCHAR(7) | yes |  | #RRGGBB |  |
| bill_header_lines | TEXT | yes |  | Printed at the top of bills |  |
| licence_holder | VARCHAR(150) | yes |  |  |  |
| licence_users_allowed | INTEGER | yes |  |  |  |
| licence_branches_allowed | INTEGER | yes |  |  |  |
| support_ends_on | DATE | yes |  |  |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## permission

The list of actions comes from code (app.core.permissions); synced into this table.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| id | BIGINT | no |  |  |  |
| code | VARCHAR(80) | no |  |  |  |
| module | VARCHAR(40) | no |  |  |  |
| description | VARCHAR(300) | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |

## role

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | no |  |  |  |
| name | VARCHAR(150) | no |  |  | tbl_Usertype.utype |
| description | VARCHAR(500) | yes |  |  |  |
| discount_limit_percent | NUMERIC(7, 3) | yes |  | D-28 |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## role_permission

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| role_id | BIGINT | no | role.id |  |  |
| permission_id | BIGINT | no | permission.id |  |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |

## setting_value

A setting value set by the clinic (the default comes from the settings registry).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| key | VARCHAR(100) | no |  | Registry key, e.g. security.lockout_attempts |  |
| scope | VARCHAR(12) | no |  | organisation, branch, role or user |  |
| branch_id | BIGINT | yes | branch.id |  |  |
| role_id | BIGINT | yes | role.id |  |  |
| user_id | BIGINT | yes | app_user.id |  |  |
| value | JSONB | no |  | The value as JSON |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## stored_file

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| branch_id | BIGINT | yes | branch.id |  |  |
| category | VARCHAR(30) | no |  |  |  |
| is_clinical | BOOLEAN | no |  | Viewing it is audited (TR-SEC-06) |  |
| storage_key | VARCHAR(200) | no |  |  |  |
| preview_key | VARCHAR(200) | yes |  | Viewing copy of an image, without location or camera data |  |
| original_name | VARCHAR(255) | yes |  |  |  |
| content_type | VARCHAR(100) | no |  |  | Tbl_PatientDocument.filetype |
| size_bytes | BIGINT | no |  |  |  |
| sha256 | VARCHAR(64) | no |  |  |  |
| linked_table | VARCHAR(60) | yes |  |  |  |
| linked_id | BIGINT | yes |  |  |  |
| original_path | TEXT | yes |  | Path in the current application, kept for tracing migrated files | Tbl_PatientDocument.filepath / imagepath |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## user_branch

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| user_id | BIGINT | no | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | tbl_Login.branchid |
| is_default | BOOLEAN | no |  |  |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |

## user_department

A department a user works in; it belongs to one of the user's branches (REQ-ACC-002).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| user_id | BIGINT | no | app_user.id |  |  |
| department_id | BIGINT | no | department.id |  |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |

## user_role

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| user_id | BIGINT | no | app_user.id |  |  |
| role_id | BIGINT | no | role.id |  | tbl_Login.usertype |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |
