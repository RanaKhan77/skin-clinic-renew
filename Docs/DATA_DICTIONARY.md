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
| doctor_id | BIGINT | yes | doctor.id |  | tbl_Login.docid |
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

## appointment

A patient booked with a doctor at a clinic branch for one slot.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| patient_id | BIGINT | no | patient.id |  | Tbl_AppointmentEntry (patient; field named by F-22) |
| doctor_id | BIGINT | no | doctor.id |  | Tbl_AppointmentEntry (doctor; field named by F-22) |
| appointment_type_id | BIGINT | no | appointment_type.id |  | Tbl_AppointmentEntry (appointment type; field named by F-22) |
| local_date | DATE | no |  | The branch's calendar date of starts_at | Tbl_AppointmentEntry (date; field named by F-22) |
| starts_at | TIMESTAMP WITH TIME ZONE | no |  | UTC | Tbl_AppointmentEntry (date and start time; field named by F-22) |
| ends_at | TIMESTAMP WITH TIME ZONE | no |  | UTC; starts_at + the slot length | Tbl_AppointmentEntry (date and end time; field named by F-22) |
| status | VARCHAR(20) | no |  |  | Tbl_AppointmentEntry (status; field named by F-22) |
| source | VARCHAR(20) | no |  |  | (added) |
| note | VARCHAR(500) | yes |  |  | Tbl_AppointmentEntry (remarks; field named by F-22) |
| overbooked | BOOLEAN | no |  | An extra patient in a taken slot | (added) |
| arrived_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| visit_id | BIGINT | yes | visit.id | The visit opened on arrival | (added) |
| missed_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| rebooked_from_id | BIGINT | yes | appointment.id | The missed appointment this one rebooks | (added) |
| journey_id | BIGINT | yes | treatment_journey.id | The treatment journey (F-10); required for a type that needs a journey | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_AppointmentEntry (branch; field named by F-22) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## appointment_status_event

One booking, move, cancellation, arrival or missed-marking of an appointment (append-only).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| appointment_id | BIGINT | no | appointment.id |  | Tbl_AppointmentRescheduledHistory (appointment; field named by F-22) |
| kind | VARCHAR(20) | no |  |  | (added) |
| at | TIMESTAMP WITH TIME ZONE | no |  |  | Tbl_AppointmentRescheduledHistory (when; field named by F-22) |
| user_id | BIGINT | yes | app_user.id | Empty for the missed job (a system action) | Tbl_AppointmentRescheduledHistory (who; field named by F-22) |
| from_starts_at | TIMESTAMP WITH TIME ZONE | yes |  |  | Tbl_AppointmentRescheduledHistory (old date and time; field named by F-22) |
| to_starts_at | TIMESTAMP WITH TIME ZONE | yes |  |  | Tbl_AppointmentRescheduledHistory (new date and time; field named by F-22) |
| from_doctor_id | BIGINT | yes | doctor.id |  | (added) |
| to_doctor_id | BIGINT | yes | doctor.id |  | (added) |
| overbooked | BOOLEAN | no |  |  | (added) |
| visit_id | BIGINT | yes | visit.id |  | (added) |
| cutoff_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| reason | VARCHAR(200) | yes |  |  | Tbl_AppointmentRescheduledHistory (reason; field named by F-22) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_AppointmentRescheduledHistory (the appointment's branch; field named by F-22) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## appointment_type

A kind of appointment. Locked value: consultation. Two flags (F-10; PRD #62 req. 8), never

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| needs_journey | BOOLEAN | no |  | Appointments of this type must be linked to an Active treatment journey | (added) |
| counts_as_session | BOOLEAN | no |  | An arrival of an appointment of this type, linked to a journey, creates an attended session on that journey | (added) |
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  |  |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## area_of_concern

An area of the body a patient is concerned about (F-07-T1), chosen on an initial assessment.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code | (added) |
| name | VARCHAR(150) | no |  |  | (added) |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last | (added) |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked | (added) |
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

## assessment

An initial assessment of a patient on one visit, against one template version (fixed).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| patient_id | BIGINT | no | patient.id |  | Tbl_QuestionnaireAnswers (A.2 9.14.12; loaded by F-22) |
| visit_id | BIGINT | yes | visit.id | Empty only for an assessment loaded by the migration | Tbl_QuestionnaireAnswers (A.2 9.14.12; loaded by F-22) where the source allows |
| template_version_id | BIGINT | no | checklist_template_version.id | Fixed for life | (added) |
| origin | VARCHAR(20) | no |  | new, update, carry_forward or migration | (added) |
| carried_from_id | BIGINT | yes | assessment.id | The assessment an Update or a No change came from | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## assessment_answer

The answer of a version to one question of its template version (free text, yes/no, or the

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| assessment_version_id | BIGINT | no | assessment_version.id |  | (added) |
| question_id | BIGINT | no | checklist_question.id |  | Tbl_QuestionnaireAnswers (A.2 9.14.12; loaded by F-22) question key |
| text_value | TEXT | yes |  | A free-text answer (clinical text) | Tbl_QuestionnaireAnswers (A.2 9.14.12; loaded by F-22) answer value |
| yes_no | BOOLEAN | yes |  | A yes/no answer | Tbl_QuestionnaireAnswers (A.2 9.14.12; loaded by F-22) answer value |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## assessment_answer_option

An option chosen in a choice answer.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| answer_id | BIGINT | no | assessment_answer.id |  | (added) |
| option_id | BIGINT | no | checklist_option.id |  | Tbl_QuestionnaireAnswers (A.2 9.14.12; loaded by F-22) answer value |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## assessment_selection

One multiple choice of a version: a secondary concern, a treatment interest or an area.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| assessment_version_id | BIGINT | no | assessment_version.id |  | (added) |
| kind | VARCHAR(20) | no |  | secondary_concern, treatment_interest or area | (added) |
| concern_id | BIGINT | yes | concern.id |  | (added) |
| treatment_category_id | BIGINT | yes | treatment_category.id |  | (added) |
| area_id | BIGINT | yes | area_of_concern.id |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## assessment_version

One version of an assessment: a full snapshot of its fixed fields, selections and answers, with

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| assessment_id | BIGINT | no | assessment.id |  | (added) |
| number | INTEGER | no |  | 1, 2, 3 ... within the assessment | (added) |
| kind | VARCHAR(20) | no |  | filled, carried_forward, updated or migrated | (added) |
| primary_concern_id | BIGINT | yes | concern.id | The primary reason; empty only on a migrated version | (added) |
| observations | TEXT | yes |  | Reception observations (clinical text) | (added) |
| filled_by | BIGINT | yes | app_user.id |  | Tbl_QuestionnaireAnswers (A.2 9.14.12; loaded by F-22) |
| filled_at | TIMESTAMP WITH TIME ZONE | no |  |  | Tbl_QuestionnaireAnswers (A.2 9.14.12; loaded by F-22) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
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

## bill

A bill of one visit of a patient at the visit's branch, with its number from the category's series,

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| patient_id | BIGINT | no | patient.id |  | Tbl_PatientBills.pid |
| visit_id | BIGINT | yes | visit.id | Empty only for a bill loaded by the migration | Tbl_PatientBills.opno |
| bill_category_id | BIGINT | no | bill_category.id |  | Tbl_PatientBills.billtype |
| kind | VARCHAR(20) | no |  | The category's locked code copied at save | Tbl_PatientBills.billtype |
| bill_number | VARCHAR(100) | no |  |  | Tbl_PatientBills.billid |
| bill_date | DATE | no |  | The branch's date at save | Tbl_PatientBills.billdate |
| billed_at | TIMESTAMP WITH TIME ZONE | no |  |  | (added) |
| doctor_id | BIGINT | yes | doctor.id |  | Tbl_PatientBills.docid |
| department_id | BIGINT | yes | department.id |  | (added) |
| payment_head_id | BIGINT | yes | department.id | A department marked as a payment head | (added) |
| gross | NUMERIC(12, 2) | no |  |  | Tbl_PatientBills.totamt |
| discount | NUMERIC(12, 2) | no |  |  | Tbl_PatientBills.discamt |
| taxable | NUMERIC(12, 2) | no |  |  | Tbl_PatientBills.taxablamt |
| cgst | NUMERIC(12, 2) | no |  |  | Tbl_PatientBills.cgstamt |
| sgst | NUMERIC(12, 2) | no |  |  | Tbl_PatientBills.sgstamt |
| igst | NUMERIC(12, 2) | no |  |  | (added) |
| cess | NUMERIC(12, 2) | no |  |  | Tbl_PatientBills.cessamt |
| net | NUMERIC(12, 2) | no |  | The sum of the line amounts | Tbl_PatientBills.finalamt |
| round_off | NUMERIC(12, 2) | no |  | total - net | (added) |
| total | NUMERIC(12, 2) | no |  | To the rupee by billing.rounding | (added) |
| allocated_amount | NUMERIC(12, 2) | no |  |  | (added) |
| refunded_amount | NUMERIC(12, 2) | no |  |  | (added) |
| status | VARCHAR(20) | no |  |  | Tbl_PatientBills.pmode (by the payments received) |
| settled_by | BIGINT | yes | app_user.id |  | Tbl_PatientBills.settledby |
| settled_at | TIMESTAMP WITH TIME ZONE | yes |  |  | Tbl_PatientBills.settledon |
| edited_by | BIGINT | yes | app_user.id |  | (added) |
| edited_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| edit_count | INTEGER | no |  |  | (added) |
| cancel_reason | VARCHAR(500) | yes |  |  | (added) |
| cancelled_by | BIGINT | yes | app_user.id |  | (added) |
| cancelled_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| origin | VARCHAR(20) | no |  | clinic or migration | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_PatientBills.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## bill_category

A bill category; each has the number series ``bill.<code>`` on every active branch.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | no |  | Bill series key bill.<code>; cannot change |  |
| name | VARCHAR(150) | no |  |  |  |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## bill_line

A line of a bill with the item's name, HSN/SAC, tax percentages and rate copied at save, so a later

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| bill_id | BIGINT | no | bill.id |  | Tbl_OPTreatment.billid |
| line_no | INTEGER | no |  | 1, 2, 3 ... within the bill | (added) |
| item_kind | VARCHAR(20) | no |  |  | (added) |
| procedure_master_id | BIGINT | yes | procedure_master.id |  | Tbl_OPTreatment.tid |
| doctor_id | BIGINT | yes | doctor.id | Fee lines: the doctor | Tbl_OPTreatment.docid |
| item_name | VARCHAR(150) | no |  | Name at save | Tbl_OPTreatment.tname |
| hsn_sac | VARCHAR(20) | yes |  | HSN/SAC at save | Tbl_OPTreatment.hsncode |
| clinical_type | VARCHAR(20) | yes |  | Medical or Cosmetic | Tbl_OPTreatment.type |
| tax_rate_id | BIGINT | yes | tax_rate.id |  | (added) |
| cgst_pct | NUMERIC(7, 3) | no |  |  | Tbl_OPTreatment.cgstper |
| sgst_pct | NUMERIC(7, 3) | no |  |  | Tbl_OPTreatment.sgstper |
| igst_pct | NUMERIC(7, 3) | no |  |  | (added) |
| cess_pct | NUMERIC(7, 3) | no |  |  | Tbl_PatientBills.cessper |
| entry_mode | VARCHAR(10) | no |  |  | (added) |
| rate | NUMERIC(12, 2) | yes |  |  | Tbl_OPTreatment.rate |
| quantity | NUMERIC(12, 3) | no |  |  | (added) |
| gross | NUMERIC(12, 2) | no |  |  | Tbl_OPTreatment.rate |
| discount | NUMERIC(12, 2) | no |  |  | Tbl_OPTreatment.discamt |
| discount_pct | NUMERIC(7, 3) | yes |  | A manual or corporate percent | Tbl_OPTreatment.corpdisper |
| corporate_discount_id | BIGINT | yes | corporate_discount.id |  | Tbl_OPTreatment.corpdisname |
| corporate_discount_name | VARCHAR(150) | yes |  | Name at save | Tbl_OPTreatment.corpdisname |
| taxable | NUMERIC(12, 2) | no |  |  | Tbl_OPTreatment.aftrdiscount |
| cgst | NUMERIC(12, 2) | no |  |  | Tbl_OPTreatment.cgstamt |
| sgst | NUMERIC(12, 2) | no |  |  | Tbl_OPTreatment.sgstamt |
| igst | NUMERIC(12, 2) | no |  |  | (added) |
| cess | NUMERIC(12, 2) | no |  |  | Tbl_PatientBills.cessamt |
| amount | NUMERIC(12, 2) | no |  |  | Tbl_OPTreatment.total |
| comment | VARCHAR(500) | yes |  |  | (added) |
| journey_id | BIGINT | yes | treatment_journey.id |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_OPTreatment.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## bill_version

The bill and its lines before an edit, with the reason (append-only; REQ-BIL-005, REQ-PRT-005).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| bill_id | BIGINT | no | bill.id |  | (added) |
| number | INTEGER | no |  | 1, 2, 3 ... within the bill | (added) |
| snapshot | JSONB | no |  | The bill and its lines before the edit; amounts as decimal strings | (added) |
| reason | VARCHAR(500) | no |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## branch

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | no |  | Prefix of patient numbers (for example TVM) | tbl_Hospital.branchcode |
| name | VARCHAR(150) | no |  |  | tbl_Hospital.projectname |
| kind | VARCHAR(20) | no |  | clinic or outside_location (D-32) |  |
| address | TEXT | yes |  |  | tbl_Hospital.address |
| gstin | VARCHAR(15) | yes |  |  |  |
| state_id | BIGINT | yes | state.id |  |  |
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

## call_outcome

The outcome reception logs for a follow-up call (F-16; decision 7910169204 on #106, decision 4): a

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  |  |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## checklist_option

An option of a choice question, in order.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| question_id | BIGINT | no | checklist_question.id |  | (added) |
| option_key | BIGINT | no |  | The same in every version of the template; a new option gets a new key | (added) |
| label | VARCHAR(200) | no |  |  | Tbl_QuestionnaireAnswers answer value (distinct values per question) |
| sort_order | INTEGER | no |  |  | (added) |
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

## checklist_question

A question of a template version: its text, kind, whether it is required and its order.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| template_version_id | BIGINT | no | checklist_template_version.id |  | (added) |
| question_key | BIGINT | no |  | The same in every version of the template; a new question gets a new key | (added) |
| text | VARCHAR(500) | no |  |  | Tbl_Questionnaire.question |
| kind | VARCHAR(20) | no |  | single_choice, multiple_choice, free_text or yes_no | Tbl_Questionnaire.type (Selective -> single choice; descriptive -> free text) |
| required | BOOLEAN | no |  |  | (added) |
| sort_order | INTEGER | no |  |  | Tbl_Questionnaire.qid (order of the keys) |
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

## checklist_template

A checklist template: a name and a use (reception intake; consultation from F-09).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| name | VARCHAR(120) | no |  |  | (added) |
| use | VARCHAR(30) | no |  | reception_intake (F-07) or consultation (F-09) | (added) |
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

## checklist_template_version

A numbered version of a template; the highest number is the current one. A version used by an

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| template_id | BIGINT | no | checklist_template.id |  | (added) |
| number | INTEGER | no |  | 1, 2, 3 ...; the highest is current | (added) |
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

## city

A city (the current application's lookup city).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code | Tbl_City.code |
| name | VARCHAR(150) | no |  |  | Tbl_City.name |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## clinical_field

A clinical field recorded on the consultation (a vital such as weight or pulse).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| label | VARCHAR(150) | no |  |  | Tbl_VitalMaster.vital |
| unit | VARCHAR(30) | yes |  |  | Tbl_VitalMaster.uom |
| field_type | VARCHAR(10) | no |  | number or text (added) |  |
| normal_range | VARCHAR(60) | yes |  | Shown beside the value (added) |  |
| sort_order | INTEGER | yes |  | Order on the form (added) |  |
| required | BOOLEAN | no |  | Must be filled in (added) |  |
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

## concern

A concern a patient comes with (F-07-T1): the primary reason and the secondary concerns of an

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code | (added) |
| name | VARCHAR(150) | no |  |  | (added) |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last | (added) |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked | (added) |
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

## consultation

A doctor's consultation (case sheet) of one visit of a patient, at the visit's branch: a draft until

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| patient_id | BIGINT | no | patient.id |  | Tbl_TreatmentHistory.pid |
| visit_id | BIGINT | yes | visit.id | Empty only for a case sheet loaded by the migration | Tbl_TreatmentHistory.treatmentdate (the patient's visit of that date, where one exists) |
| doctor_id | BIGINT | yes | doctor.id | The visit's doctor; empty only for an unmatched migrated name | Tbl_TreatmentHistory.doctor (matched by name) |
| consulted_on | DATE | no |  | The branch's calendar date | Tbl_TreatmentHistory.treatmentdate |
| status | VARCHAR(20) | no |  |  | (added) |
| origin | VARCHAR(20) | no |  | clinic or migration | (added) |
| submitted_version | INTEGER | no |  | The number of the last submitted version | (added) |
| billing_comment | VARCHAR(500) | yes |  | Note for the desk | (added) |
| allergies | VARCHAR(500) | yes |  |  | (added) |
| reopen_reason | VARCHAR(500) | yes |  | Set while reopened | (added) |
| reopened_by | BIGINT | yes | app_user.id |  | (added) |
| reopened_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_TreatmentHistory.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## consultation_diagnosis

A diagnosis: a keyword of the master with an optional qualifier, or free text alone (VR-025, D-09),

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| consultation_id | BIGINT | no | consultation.id |  | Tbl_TreatmentHistory.id |
| diagnosis_keyword_id | BIGINT | yes | diagnosis_keyword.id |  | Tbl_TreatmentHistory.diagnosis (linked where the text matches the master) |
| text | VARCHAR(500) | yes |  | Free text or a qualifier | Tbl_TreatmentHistory.diagnosis |
| journey_id | BIGINT | yes | treatment_journey.id | Empty only where journeys are switched off | (added) |
| sort_order | INTEGER | yes |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_TreatmentHistory.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## consultation_journey

A treatment journey the consultation covers (REQ-CON-004, D-33).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| consultation_id | BIGINT | no | consultation.id |  | (added) |
| journey_id | BIGINT | no | treatment_journey.id |  | (added) |
| started_here | BOOLEAN | no |  | The journey was started from this consultation | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## consultation_procedure

A procedure recommendation (REQ-CON-005, VR-027), tagged to a journey; F-12 confirms it and sets the

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| consultation_id | BIGINT | no | consultation.id |  | (added) |
| procedure_master_id | BIGINT | no | procedure_master.id |  | (added) |
| journey_id | BIGINT | yes | treatment_journey.id | Empty only where journeys are switched off | (added) |
| instructions | VARCHAR(500) | yes |  |  | (added) |
| planned_sessions | INTEGER | yes |  |  | (added) |
| planned_on | DATE | yes |  | The branch's calendar date | (added) |
| planned_time | TIME WITHOUT TIME ZONE | yes |  |  | (added) |
| acted_on_at | TIMESTAMP WITH TIME ZONE | yes |  | Set by F-12 when confirmed | (added) |
| acted_on_kind | VARCHAR(20) | yes |  |  | (added) |
| sort_order | INTEGER | yes |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## consultation_version

One submitted version of a consultation: the full content as a snapshot, with who submitted it and

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| consultation_id | BIGINT | no | consultation.id |  | (added) |
| number | INTEGER | no |  | 1, 2, 3 ... within the consultation | (added) |
| submitted_by | BIGINT | yes | app_user.id |  | (added) |
| submitted_at | TIMESTAMP WITH TIME ZONE | no |  |  | Tbl_TreatmentHistory.addedon |
| reopen_reason | VARCHAR(500) | yes |  | Empty for number 1 | (added) |
| reopened_by | BIGINT | yes | app_user.id |  | (added) |
| reopened_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| snapshot | JSONB | no |  | The full content at that submit (schema version 1) | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## consultation_vital

One clinical field (vital) recorded on the consultation: a number or a short text (VR-024).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| consultation_id | BIGINT | no | consultation.id |  | (added) |
| clinical_field_id | BIGINT | no | clinical_field.id |  | (added) |
| value_number | NUMERIC(12, 3) | yes |  | For a number field | (added) |
| value_text | VARCHAR(60) | yes |  | For a text field | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## corporate_discount

A corporate discount scheme chosen on procedure lines.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| name | VARCHAR(150) | no |  |  | tbl_CorporateDiscount.corporatename |
| percent | NUMERIC(7, 3) | no |  |  | tbl_CorporateDiscount.discountpercent |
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

## country

A country.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code | Tbl_Country.code |
| name | VARCHAR(150) | no |  |  | Tbl_Country.name |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## day_close

The close of a branch's day with every figure stored for the print; a reopen keeps the row as

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| business_date | DATE | no |  | The branch's date closed | (added) |
| status | VARCHAR(20) | no |  |  | (added) |
| opening_cash | NUMERIC(12, 2) | no |  |  | (added) |
| opening_source | VARCHAR(10) | no |  | entered or carried | (added) |
| collected | NUMERIC(12, 2) | no |  |  | (added) |
| refunded | NUMERIC(12, 2) | no |  |  | (added) |
| expenses | NUMERIC(12, 2) | no |  |  | (added) |
| expected_cash | NUMERIC(12, 2) | no |  |  | (added) |
| counted_cash | NUMERIC(12, 2) | no |  |  | (added) |
| difference | NUMERIC(12, 2) | no |  | counted - expected | (added) |
| by_mode | JSONB | no |  | Collections, refunds and expenses by mode, as decimal strings | (added) |
| difference_reason | VARCHAR(500) | yes |  |  | (added) |
| reopen_reason | VARCHAR(500) | yes |  |  | (added) |
| reopened_by | BIGINT | yes | app_user.id |  | (added) |
| reopened_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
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
| is_payment_head | BOOLEAN | no |  |  | Tbl_Department.paymentheadstatus |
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

## diagnosis_keyword

A diagnosis keyword offered on the consultation.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  | Tbl_Diagnosis.dname |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## doctor

A doctor's profile: fees, free revisit days, commissions, registration, photo and signature.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| name | VARCHAR(150) | no |  |  | Tbl_Doctor.docname |
| designation | VARCHAR(150) | yes |  |  | Tbl_Doctor.designation |
| department_id | BIGINT | yes | department.id |  | Tbl_Doctor.department |
| consultation_fee | NUMERIC(12, 2) | yes |  |  | Tbl_Doctor.consultationcharge |
| free_consultation_days | INTEGER | yes |  | Free revisit period | Tbl_Doctor.freeconsdays |
| registration_fee | NUMERIC(12, 2) | yes |  |  | Tbl_Doctor.regfees |
| registration_validity_days | INTEGER | yes |  |  | Tbl_Doctor.regduration |
| consultation_commission_pct | NUMERIC(7, 3) | yes |  |  | Tbl_Doctor.conscomsn |
| procedure_commission_pct | NUMERIC(7, 3) | yes |  |  | Tbl_Doctor.procecomsn |
| registration_number | VARCHAR(60) | yes |  | Printed on prescriptions (added) |  |
| qualification | VARCHAR(150) | yes |  | Printed on prescriptions (added) |  |
| photo_file_id | BIGINT | yes | stored_file.id |  | Tbl_Doctor.photopath |
| signature_file_id | BIGINT | yes | stored_file.id | Printed on prescriptions (added) |  |
| slot_minutes | INTEGER | yes |  | Empty: the setting appointments.slot_minutes (added) |  |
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

## doctor_branch

A branch the doctor works at. A removed link is deactivated, never deleted.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| doctor_id | BIGINT | no | doctor.id |  | Tbl_Doctor.id |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_Doctor.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## doctor_leave

A doctor's leave at a branch: whole days, or part of one day (from and to times).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| doctor_id | BIGINT | no | doctor.id |  | (added) |
| date_from | DATE | no |  |  | (added) |
| date_to | DATE | no |  |  | (added) |
| from_time | TIME WITHOUT TIME ZONE | yes |  | Part-day leave: both times set | (added) |
| to_time | TIME WITHOUT TIME ZONE | yes |  |  | (added) |
| reason | VARCHAR(200) | yes |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## doctor_schedule

A weekly timing of a doctor at a branch (an outside location is a branch of that kind).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| doctor_id | BIGINT | no | doctor.id |  | Tbl_AppointmentSettings.docid |
| weekday | SMALLINT | no |  | 0 Monday to 6 Sunday | Tbl_AppointmentSettings.day |
| start_time | TIME WITHOUT TIME ZONE | no |  |  | Tbl_AppointmentSettings.starttime (time part) |
| end_time | TIME WITHOUT TIME ZONE | no |  |  | Tbl_AppointmentSettings.endtime (time part) |
| slot_minutes | INTEGER | yes |  | Empty: the doctor's slot length | Tbl_AppointmentSettings.duration |
| break_start | TIME WITHOUT TIME ZONE | yes |  | (added) |  |
| break_end | TIME WITHOUT TIME ZONE | yes |  | (added) |  |
| valid_from | DATE | yes |  | (added) |  |
| valid_to | DATE | yes |  | (added) |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_AppointmentSettings.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## document_print

One copy of a print: who, what (kind and record id), when and why; copy 1 is the original, every

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| document_kind | VARCHAR(30) | no |  |  | (added) |
| document_id | BIGINT | no |  |  | (added) |
| copy_number | INTEGER | no |  |  | (added) |
| purpose | VARCHAR(10) | no |  | print or download | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## document_type

A kind of document attached to a record.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| applies_to | VARCHAR(60) | yes |  | What the document belongs to | Tbl_DocumentType.typefor |
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  | Tbl_DocumentType.doctype |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## enquiry_source

How a patient heard of the clinic.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  | tbl_Enqsource.enqsourcename |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## expense

A petty expense of the day, paid by a payment mode; removed by deactivation with a reason while the

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| expense_head_id | BIGINT | no | expense_head.id |  | (added) |
| spent_on | DATE | no |  | The branch's date | (added) |
| amount | NUMERIC(12, 2) | no |  |  | (added) |
| payment_mode_id | BIGINT | no | payment_mode.id |  | (added) |
| note | VARCHAR(500) | yes |  |  | (added) |
| deactivate_reason | VARCHAR(500) | yes |  | Set when removed | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## expense_head

A head of the day's petty expenses (F-11; tech spec #95 Expense heads); organisation-wide.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| type | VARCHAR(60) | yes |  | Kind of expense | tbl_ExpenseHead.type |
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  | tbl_ExpenseHead.head |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## follow_up

The follow-up decision of a consultation (VR-030): a date, an interval (converted to a date) or not

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| consultation_id | BIGINT | yes | consultation.id | Empty for a follow-up added by hand or from a session | Tbl_TreatmentHistory.id |
| patient_id | BIGINT | no | patient.id |  | Tbl_TreatmentHistory.pid |
| journey_id | BIGINT | yes | treatment_journey.id |  | (added) |
| kind | VARCHAR(20) | no |  |  | Tbl_TreatmentHistory.nextfollowupdate (1 Jan 1900: none) |
| due_on | DATE | yes |  | The branch's calendar date | Tbl_TreatmentHistory.nextfollowupdate |
| interval_count | INTEGER | yes |  |  | (added) |
| interval_unit | VARCHAR(10) | yes |  |  | (added) |
| source | VARCHAR(20) | no |  | consultation, manual or session | (added) |
| purpose | VARCHAR(200) | yes |  | What it is for; required when added by hand | (added) |
| note | VARCHAR(500) | yes |  |  | (added) |
| state | VARCHAR(20) | yes |  | open, booked, done or closed; empty until put on the list | (added) |
| list_due_on | DATE | yes |  | The due date the lists use (the last submitted one); empty: not on the lists | (added) |
| list_journey_id | BIGINT | yes | treatment_journey.id | The treatment the lists use (the last submitted one) | (added) |
| appointment_id | BIGINT | yes | appointment.id | The appointment booked from it | (added) |
| booked_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| booked_by | BIGINT | yes | app_user.id |  | (added) |
| done_at | TIMESTAMP WITH TIME ZONE | yes |  | When the patient arrived for the booking | (added) |
| closed_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| closed_by | BIGINT | yes | app_user.id |  | (added) |
| close_reason | VARCHAR(200) | yes |  |  | (added) |
| reopened_at | TIMESTAMP WITH TIME ZONE | yes |  | The last reopen after a close | (added) |
| reopened_by | BIGINT | yes | app_user.id |  | (added) |
| reopen_reason | VARCHAR(200) | yes |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_TreatmentHistory.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## follow_up_call

One call reception made about a follow-up, a missed appointment or a journey's sessions.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| follow_up_id | BIGINT | yes | follow_up.id |  | (added) |
| appointment_id | BIGINT | yes | appointment.id | A missed appointment | (added) |
| journey_id | BIGINT | yes | treatment_journey.id | A journey with sessions not booked | (added) |
| outcome_id | BIGINT | no | call_outcome.id |  | (added) |
| next_call_on | DATE | yes |  | The branch's calendar date | (added) |
| note | VARCHAR(500) | yes |  |  | (added) |
| called_at | TIMESTAMP WITH TIME ZONE | no |  |  | (added) |
| called_by | BIGINT | yes | app_user.id |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## gender

A gender offered at registration.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  |  |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## generic_name

A generic (drug) name.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  | Tbl_Drug.dname |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## gst_rate

A GST rate offered on items; ``name`` is its display text (for example 18%).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| percent | NUMERIC(7, 3) | no |  |  | Tbl_GSTper.gstpercent |
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  |  |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## holiday

A clinic holiday of one branch on one date: no new bookings for any doctor there that day.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| holiday_date | DATE | no |  |  | (added) |
| name | VARCHAR(150) | no |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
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

## investigation

An investigation (laboratory test) with its cost, billing rate and reference range.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| name | VARCHAR(150) | no |  |  | tbl_Labtest.testname |
| description | TEXT | yes |  |  | tbl_Labtest.description |
| investigation_category_id | BIGINT | yes | investigation_category.id |  | tbl_Labtest.category |
| cost | NUMERIC(12, 2) | yes |  | What the clinic pays the laboratory | tbl_Labtest.labamount |
| rate | NUMERIC(12, 2) | yes |  | What the patient is billed | tbl_Labtest.billingamount |
| reference_range | TEXT | yes |  |  | tbl_Labtest.normalvalue |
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

## investigation_category

A group of investigations (laboratory tests).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  | tbl_LabCategory.category |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## investigation_order

An investigation advised on the consultation (VR-029), tagged to a journey.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| consultation_id | BIGINT | no | consultation.id |  | (added) |
| investigation_id | BIGINT | no | investigation.id |  | (added) |
| journey_id | BIGINT | yes | treatment_journey.id | Empty only where journeys are switched off | (added) |
| remarks | VARCHAR(500) | yes |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## item_brand

A brand (manufacturer) of pharmacy items.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code | Tbl_Brand.code |
| name | VARCHAR(150) | no |  |  | Tbl_Brand.name |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## item_category

A category of pharmacy items.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code | Tbl_TradingCategory.code |
| name | VARCHAR(150) | no |  |  | Tbl_TradingCategory.name |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## journey_event

One change of a journey, its notes or its sessions (append-only): the timeline's own items.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| journey_id | BIGINT | no | treatment_journey.id |  | (added) |
| kind | VARCHAR(20) | no |  |  | (added) |
| at | TIMESTAMP WITH TIME ZONE | no |  |  | (added) |
| user_id | BIGINT | yes | app_user.id |  | (added) |
| from_status | VARCHAR(20) | yes |  |  | (added) |
| to_status | VARCHAR(20) | yes |  |  | (added) |
| note_id | BIGINT | yes | journey_note.id |  | (added) |
| session_id | BIGINT | yes | journey_session.id |  | (added) |
| fields | VARCHAR(200) | yes |  | The names of the fields an edit changed, never their values | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## journey_note

A note on a journey: a plain note, an outcome, a reopen reason or a session-undo reason

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| journey_id | BIGINT | no | treatment_journey.id |  | (added) |
| kind | VARCHAR(20) | no |  |  | (added) |
| text | TEXT | no |  |  | (added) |
| author_id | BIGINT | yes | app_user.id |  | (added) |
| written_at | TIMESTAMP WITH TIME ZONE | no |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## journey_session

One session of a journey: attended (from an arrival), completed, or undone (never deleted).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| journey_id | BIGINT | no | treatment_journey.id |  | (added) |
| appointment_id | BIGINT | yes | appointment.id | Empty for a session recorded without an appointment | (added) |
| session_date | DATE | no |  | The branch's calendar date | (added) |
| status | VARCHAR(20) | no |  |  | (added) |
| source | VARCHAR(20) | no |  |  | (added) |
| attended_at | TIMESTAMP WITH TIME ZONE | yes |  | Set when created by an arrival | (added) |
| completed_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| completed_by | BIGINT | yes | app_user.id |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## legacy_record

A source row kept whole, without its secret columns (REQ-MIG-112). Written only by the engine.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| run_id | BIGINT | no | migration_run.id |  |  |
| patient_id | BIGINT | yes |  | STUB(F-06): the linked patient, filled by F-22 |  |
| data | JSONB | no |  | The source row without secret columns; decimals and dates as text |  |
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

## master_review_signoff

The clinic's sign-off of the master review; the active row is the current one.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| run_id | BIGINT | no | migration_run.id |  |  |
| signed_by | BIGINT | no | app_user.id |  |  |
| signed_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| cleared_at | TIMESTAMP WITH TIME ZONE | yes |  |  |  |
| cleared_by_run_id | BIGINT | yes | migration_run.id |  |  |
| cleared_by_user_id | BIGINT | yes | app_user.id |  |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |

## medicine

A medicine or other pharmacy item with its units, rates, tax and prescription defaults.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| item_code | VARCHAR(30) | no |  | Empty on create: the next item_code number | Tbl_Item.Ruby_ItemCode |
| name | VARCHAR(150) | no |  |  | Tbl_Item.Ruby_ItemName |
| kind | VARCHAR(20) | no |  | medicine, consumable or retail (added) |  |
| item_category_id | BIGINT | yes | item_category.id |  | Tbl_Item.Ruby_CategoryCode |
| item_brand_id | BIGINT | yes | item_brand.id |  | Tbl_Item.Ruby_BrandCode |
| sale_unit_id | BIGINT | yes | unit.id |  | Tbl_Item.Ruby_UomCode |
| purchase_unit_id | BIGINT | yes | unit.id |  | Tbl_Item.purchaseuom |
| units_per_pack | NUMERIC(12, 3) | yes |  | For example 10 tablets a strip | Tbl_Item.noinstrips |
| reorder_level | NUMERIC(12, 3) | yes |  | Low-stock alert | Tbl_Item.Ruby_ReorderQuantity |
| sales_margin_pct | NUMERIC(7, 3) | yes |  | Default selling price from cost | Tbl_Item.Ruby_SalesMargin |
| last_purchase_rate | NUMERIC(12, 2) | yes |  |  | Tbl_Item.Ruby_PurchaseRate (checked against Tbl_ItemRate.Ruby_Rate) |
| hsn_code | VARCHAR(20) | yes |  |  | Tbl_Item.Ruby_Hsncode |
| gst_rate_id | BIGINT | yes | gst_rate.id |  | Tbl_Item.Ruby_Gstper |
| barcode | VARCHAR(60) | yes |  |  | Tbl_Item.Ruby_BarCode |
| generic_name_id | BIGINT | yes | generic_name.id |  | Tbl_Item.drugname (matched to the generic name master) |
| generic_name_text | VARCHAR(150) | yes |  | Generic name text not matched to the master | Tbl_Item.drugname (when not matched) |
| default_dosage | VARCHAR(100) | yes |  | Prescription default | Tbl_Item.pattern |
| default_days | INTEGER | yes |  | Prescription default | Tbl_Item.noofdays |
| notes | TEXT | yes |  |  | Tbl_Item.notes |
| shelf_id | BIGINT | yes | shelf.id |  | Tbl_Item.shelfno |
| schedule | VARCHAR(4) | no |  | none, H, H1 or X (added) |  |
| prescription_required | BOOLEAN | no |  | Sold on prescription only (added) |  |
| min_stock | NUMERIC(12, 3) | yes |  | (added) |  |
| max_discount_pct | NUMERIC(7, 3) | yes |  | (added) |  |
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

## medicine_batch

A batch of one item at one branch: batch number, expiry, rates and the quantity on hand.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| medicine_id | BIGINT | no | medicine.id |  | Tbl_Godown.Ruby_ItemCode |
| batch_number | VARCHAR(40) | no |  | Unique per branch, item and expiry, any case | Tbl_Godown.Ruby_BatchNo |
| expiry | DATE | no |  |  | Tbl_Godown.Ruby_ExpiryDate |
| purchase_rate | NUMERIC(12, 2) | no |  | Of the latest invoice line that raised it; each line keeps its own | Tbl_Godown.Ruby_Rate |
| mrp | NUMERIC(12, 2) | no |  | Of the latest invoice line | Tbl_Godown.Ruby_Mrp |
| quantity | NUMERIC(12, 3) | no |  | On hand, in the sale unit; always the sum of the non-historical movements | Tbl_Godown.Ruby_RemainingQuantity (opening = the physical count at cutover, D-37) |
| first_received_on | DATE | yes |  | The branch date of the first inward movement (dead-stock age) | Tbl_Godown.Ruby_DoneOn |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_Godown.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## migration_map

Which new record a source row became; written with the target row by ``upsert_by_legacy``.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| legacy_source | VARCHAR(30) | no |  |  |  |
| legacy_table | VARCHAR(60) | no |  |  |  |
| legacy_key | VARCHAR(64) | no |  |  |  |
| target_table | VARCHAR(60) | no |  |  |  |
| target_id | BIGINT | no |  |  |  |
| first_run_id | BIGINT | no | migration_run.id |  |  |
| last_run_id | BIGINT | no | migration_run.id |  |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |

## migration_run

One migration run: kind, outcome and counts (no names or clinical text).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| kind | VARCHAR(10) | no |  | trial, dry or final |  |
| status | VARCHAR(20) | no |  |  |  |
| operator_id | BIGINT | no | app_user.id |  |  |
| source_label | VARCHAR(150) | yes |  | The operator's label for the source copy; never the connection |  |
| started_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| finished_at | TIMESTAMP WITH TIME ZONE | yes |  |  |  |
| stop_reason | VARCHAR(300) | yes |  | Table and column names only |  |
| inventory | JSONB | yes |  | Source table -> rows, class |  |
| counts | JSONB | yes |  | Per source table and value-map kind |  |
| issues | JSONB | yes |  | table, legacy_id, target_table, target_id, rule, field |  |
| masters_changed | BOOLEAN | no |  |  |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |

## migration_value_map

An old free-text value of the source and the master value it maps to (REQ-MD-005).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| kind | VARCHAR(30) | no |  |  |  |
| source | VARCHAR(120) | no |  | table.column of the source |  |
| old_value | TEXT | no |  |  |  |
| old_value_key | TEXT | no |  | Trimmed and case-folded |  |
| row_count | INTEGER | no |  | Source rows carrying it |  |
| target_table | VARCHAR(60) | no |  |  |  |
| target_id | BIGINT | yes |  |  |  |
| not_a_value | BOOLEAN | no |  |  |  |
| proposed_by | VARCHAR(10) | no |  |  |  |
| reviewed_by | BIGINT | yes | app_user.id |  |  |
| reviewed_at | TIMESTAMP WITH TIME ZONE | yes |  |  |  |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| organisation_id | BIGINT | no | organisation.id |  |  |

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

## patient

A patient of a clinic branch (the registering branch). Closed duplicates keep their row.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| patient_number | VARCHAR(30) | no |  | Unique per organisation; migrated numbers kept (D-04) | Tbl_Patient.pid |
| title | VARCHAR(20) | yes |  | Mr, Mrs, Ms, Dr, ... | Tbl_Patient.pname (leading title) |
| full_name | VARCHAR(150) | no |  |  | Tbl_Patient.pname |
| mobile | VARCHAR(20) | yes |  | Normalised (+91 and 10 digits); required for new patients | Tbl_Patient.mobile |
| alternate_phone | VARCHAR(20) | yes |  | Alternate or emergency | Tbl_Patient.phone |
| date_of_birth | DATE | yes |  |  | Tbl_Patient.dob |
| dob_is_estimated | BOOLEAN | no |  | Worked out from an age | Tbl_Patient.dobvalidstatus |
| gender_id | BIGINT | yes | gender.id |  | Tbl_Patient.gender |
| email | VARCHAR(150) | yes |  |  | Tbl_Patient.email |
| address | TEXT | yes |  |  | Tbl_Patient.address |
| country_id | BIGINT | yes | country.id |  | Tbl_Patient.country |
| notes | TEXT | yes |  | Comments | Tbl_Patient.comments |
| enquiry_source_id | BIGINT | yes | enquiry_source.id |  | Tbl_Patient.reference (reviewed mapping, A.1 9.13.8) |
| referral_agent_id | BIGINT | yes | referral_agent.id |  | Tbl_Patient.reference (reviewed mapping, A.1 9.13.8) |
| referred_by | VARCHAR(150) | yes |  | Referring person as text | Tbl_Patient.reference (not mapped to a source or an agent) |
| first_visit_date | DATE | yes |  |  | Tbl_Patient.initialvisit |
| registered_at | TIMESTAMP WITH TIME ZONE | no |  |  | Tbl_Patient.addedon |
| closed_into_id | BIGINT | yes | patient.id | Closed as a duplicate of this patient (REQ-REG-009) | (added) |
| closed_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| closed_by | BIGINT | yes | app_user.id |  | (added) |
| closed_reason | VARCHAR(200) | yes |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_Patient.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## patient_document

A document of a patient; the file itself is a private ``stored_file`` (inv#12).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| patient_id | BIGINT | no | patient.id |  | Tbl_PatientDocument (document fields, mapped by F-22) |
| stored_file_id | BIGINT | no | stored_file.id |  | Tbl_PatientDocument (the file part: stored_file) |
| document_type_id | BIGINT | yes | document_type.id |  | Tbl_PatientDocument (document fields, mapped by F-22) |
| title | VARCHAR(150) | yes |  |  | Tbl_PatientDocument (document fields, mapped by F-22) |
| document_date | DATE | yes |  |  | Tbl_PatientDocument (document fields, mapped by F-22) |
| notes | TEXT | yes |  |  | Tbl_PatientDocument (document fields, mapped by F-22) |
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

## patient_ledger

The patient's ledger: the opening balance the migration loads (D-36, F-06) and, from F-11, a posting

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| patient_id | BIGINT | no | patient.id |  | Tbl_Patient.id |
| entry_date | DATE | no |  |  | (added) |
| entry_kind | VARCHAR(20) | no |  |  | (added) |
| amount | NUMERIC(12, 2) | no |  | Positive: the patient owes | Tbl_Patient.outstandingamt |
| note | TEXT | yes |  |  | (added) |
| bill_id | BIGINT | yes | bill.id | F-11 bill kinds | (added) |
| payment_id | BIGINT | yes | payment.id | F-11 payment entries | (added) |
| refund_id | BIGINT | yes | refund.id | F-11 refunds | (added) |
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

## payment

Money received from a patient, with its receipt number; what is not applied to bills stays on

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| patient_id | BIGINT | no | patient.id |  | Tbl_PaymentDetails.patsupid |
| receipt_number | VARCHAR(100) | no |  |  | Tbl_PaymentDetails.transid |
| paid_at | TIMESTAMP WITH TIME ZONE | no |  |  | Tbl_PaymentDetails.paymentdate |
| paid_on | DATE | no |  | The branch's date | Tbl_PaymentDetails.paymentdate |
| amount | NUMERIC(12, 2) | no |  |  | Tbl_PaymentDetails.credit |
| allocated_amount | NUMERIC(12, 2) | no |  | Applied to bills; the rest is on account | (added) |
| note | VARCHAR(500) | yes |  |  | Tbl_PaymentDetails.description |
| origin | VARCHAR(20) | no |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_PaymentDetails.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## payment_allocation

Money of a payment applied to a bill, dated when it is applied.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| payment_id | BIGINT | no | payment.id |  | (added) |
| bill_id | BIGINT | no | bill.id |  | Tbl_PaymentDetails.billno |
| amount | NUMERIC(12, 2) | no |  |  | Tbl_PaymentDetails.credit |
| allocated_on | DATE | no |  | The branch's date | Tbl_PaymentDetails.paymentdate |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_PaymentDetails.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## payment_mode

A way of paying (cash, card, UPI, ...). Locked value: cash. F-11 (tech spec #95): whether a payment

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| needs_reference | BOOLEAN | no |  | A payment by this mode needs a reference (F-11) | (added) |
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  | Tbl_PaymentDetails.mode (distinct values) |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## payment_mode_line

One mode of a payment (cash, card, UPI ...) with its amount and reference; the lines add up to the

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| payment_id | BIGINT | no | payment.id |  | (added) |
| payment_mode_id | BIGINT | no | payment_mode.id |  | Tbl_PaymentDetails.mode |
| amount | NUMERIC(12, 2) | no |  |  | Tbl_PaymentDetails.credit |
| reference | VARCHAR(60) | yes |  | Card: last four digits | Tbl_PaymentDetails.cardno |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_PaymentDetails.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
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

## place

A place (town or locality) of an address.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code | Tbl_Place.code |
| name | VARCHAR(150) | no |  |  | Tbl_Place.name |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## prescription

The prescription of a consultation: its optional free text and its lines (REQ-CON-006).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| consultation_id | BIGINT | no | consultation.id |  | Tbl_TreatmentHistory.id |
| patient_id | BIGINT | no | patient.id |  | Tbl_TreatmentHistory.pid |
| text | VARCHAR(2000) | yes |  | Prescription text | Tbl_TreatmentHistory.prescription |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_TreatmentHistory.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## prescription_line

A medicine line of a prescription (VR-028), tagged to a journey; F-15 dispenses it and sets the

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| prescription_id | BIGINT | no | prescription.id |  | Tbl_TreatmentPrescription.trhistoryid |
| medicine_id | BIGINT | no | medicine.id |  | Tbl_TreatmentPrescription.itemcode |
| journey_id | BIGINT | yes | treatment_journey.id | Empty only where journeys are switched off | (added) |
| unit_id | BIGINT | yes | unit.id |  | Tbl_TreatmentPrescription.unit |
| dosage | VARCHAR(100) | yes |  |  | Tbl_TreatmentPrescription.dosage |
| days | INTEGER | yes |  |  | Tbl_TreatmentPrescription.days |
| remarks | VARCHAR(500) | yes |  |  | Tbl_TreatmentPrescription.remarks |
| acted_on_at | TIMESTAMP WITH TIME ZONE | yes |  | Set by F-15 when dispensed | (added) |
| acted_on_kind | VARCHAR(20) | yes |  |  | (added) |
| sort_order | INTEGER | yes |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## procedure_master

A treatment (procedure) with its type, tax, duration, consent and procedure-flow options.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  |  | tbl_Treatment.tid |
| name | VARCHAR(150) | no |  |  | tbl_Treatment.tname |
| description | TEXT | yes |  |  | tbl_Treatment.tdescription |
| treatment_category_id | BIGINT | yes | treatment_category.id | (added; DM-Q-04) |  |
| clinical_type | VARCHAR(10) | no |  | medical or cosmetic; not the treatment category | tbl_Treatment.type |
| tax_rate_id | BIGINT | yes | tax_rate.id |  | tbl_Treatment.type (the tax rate of that type) |
| is_clinical | BOOLEAN | no |  | Off for entries that record money, not treatment: no journeys (added) |  |
| hsn_sac | VARCHAR(20) | yes |  |  | tbl_Treatment.hsncode |
| duration_minutes | INTEGER | yes |  |  | tbl_Treatment.duration |
| default_sessions | INTEGER | yes |  | (added) |  |
| consent_required | BOOLEAN | no |  | (added) |  |
| consent_form_id | BIGINT | yes |  | Reserved for the consent form (F-13) |  |
| photos_required | BOOLEAN | no |  | (added) |  |
| payment_before_queue | BOOLEAN | yes |  | Empty: the setting (REQ-PRC-007) (added) |  |
| package_validity_months | INTEGER | yes |  | REQ-PRC-008 (added) |  |
| room | VARCHAR(60) | yes |  | (added) |  |
| machine | VARCHAR(60) | yes |  | (added) |  |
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

## procedure_rate

A treatment's rate from a date. Added, never edited; one not yet in force may be withdrawn.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| procedure_master_id | BIGINT | no | procedure_master.id |  |  |
| amount | NUMERIC(12, 2) | no |  |  | tbl_Treatment.tcost |
| effective_from | DATE | no |  |  |  |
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

## procedure_requirement

A detail recorded when the treatment is done (area, energy, an after photo).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| procedure_master_id | BIGINT | no | procedure_master.id |  |  |
| label | VARCHAR(150) | no |  |  |  |
| detail_type | VARCHAR(10) | no |  | text, number, choice or photo |  |
| required | BOOLEAN | no |  |  |  |
| sort_order | INTEGER | yes |  |  |  |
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

## purchase_return

A quantity of a batch returned to the supplier it was bought from (a debit note).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| return_number | VARCHAR(30) | no |  | From the purchase_return number series | (added) |
| supplier_id | BIGINT | no | supplier.id |  | (added) |
| supplier_invoice_id | BIGINT | no | supplier_invoice.id |  | (added) |
| supplier_invoice_line_id | BIGINT | no | supplier_invoice_line.id |  | (added) |
| medicine_batch_id | BIGINT | no | medicine_batch.id |  | (added) |
| quantity | NUMERIC(12, 3) | no |  |  | (added) |
| rate | NUMERIC(12, 2) | no |  | Average net rate per unit, bought and free (after discount) | (added) |
| taxable | NUMERIC(12, 2) | no |  |  | (added) |
| cgst | NUMERIC(12, 2) | no |  |  | (added) |
| sgst | NUMERIC(12, 2) | no |  |  | (added) |
| igst | NUMERIC(12, 2) | no |  |  | (added) |
| round_off | NUMERIC(12, 2) | no |  |  | (added) |
| total | NUMERIC(12, 2) | no |  | The credit to the supplier | (added) |
| applied_amount | NUMERIC(12, 2) | no |  | Credit applied to its own invoice; the rest on account | (added) |
| reason | VARCHAR(200) | no |  |  | (added) |
| returned_on | DATE | no |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## purchase_type

A kind of pharmacy purchase.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  |  |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## referral_agent

A referral agent and their commission (a percentage or a fixed amount).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| name | VARCHAR(150) | no |  |  | tbl_Agent.name |
| agent_type | VARCHAR(60) | yes |  |  | tbl_Agent.agenttype |
| address | TEXT | yes |  |  | tbl_Agent.address |
| phone | VARCHAR(30) | yes |  |  | tbl_Agent.contactno |
| contact_person | VARCHAR(150) | yes |  |  | tbl_Agent.contactperson |
| email | VARCHAR(150) | yes |  |  | tbl_Agent.email |
| website | VARCHAR(150) | yes |  |  | tbl_Agent.website |
| commission_type | VARCHAR(10) | yes |  | percent or amount; empty: no commission | tbl_Agent.amtper |
| commission_pct | NUMERIC(7, 3) | yes |  |  | tbl_Agent.compercent (when a percentage) |
| commission_amount | NUMERIC(12, 2) | yes |  |  | tbl_Agent.compercent (when an amount) |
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

## refund

Money returned against a bill by a holder of the approve-refunds right, with its number from the

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| bill_id | BIGINT | no | bill.id |  | (added) |
| patient_id | BIGINT | no | patient.id |  | (added) |
| refund_number | VARCHAR(100) | no |  |  | (added) |
| refunded_at | TIMESTAMP WITH TIME ZONE | no |  |  | (added) |
| refunded_on | DATE | no |  | The branch's date | (added) |
| amount | NUMERIC(12, 2) | no |  |  | (added) |
| payment_mode_id | BIGINT | no | payment_mode.id |  | (added) |
| reference | VARCHAR(60) | yes |  |  | (added) |
| reason | VARCHAR(500) | no |  |  | (added) |
| approved_by | BIGINT | no | app_user.id |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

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

## shelf

A shelf where items are kept.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  | Tbl_Shelf.shelfno |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## state

A state with its GST state code; it decides CGST + SGST or IGST on purchases.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| gst_state_code | VARCHAR(2) | yes |  | Two digits, for GST (added) |  |
| country_id | BIGINT | yes | country.id |  |  |
| code | VARCHAR(30) | yes |  | Optional short code | Tbl_State.code |
| name | VARCHAR(150) | no |  |  | Tbl_State.name |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## stock_adjustment

A stock adjustment of a batch with a reason (signed quantity) and an optional note.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| medicine_batch_id | BIGINT | no | medicine_batch.id |  | (added) |
| reason_id | BIGINT | no | stock_adjustment_reason.id |  | (added) |
| quantity | NUMERIC(12, 3) | no |  | Signed: in > 0, out < 0 | (added) |
| note | VARCHAR(500) | yes |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## stock_adjustment_reason

A reason for a stock adjustment (damaged, count correction, used in clinic ...), with the

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| direction | VARCHAR(4) | no |  | in, out or both: the direction of an adjustment this reason allows | (added) |
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  |  |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## stock_movement

One change of a batch's stock (append-only): kind, signed quantity, the quantity after, when,

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| medicine_batch_id | BIGINT | no | medicine_batch.id |  | Tbl_EditStockHistory (all columns, historical rows; A.2 9.14.10) |
| kind | VARCHAR(20) | no |  | purchase, purchase_cancel, purchase_return, adjustment, sale, sale_return or opening | (added) |
| quantity | NUMERIC(12, 3) | no |  | Signed: inward > 0 | Tbl_EditStockHistory (all columns, historical rows; A.2 9.14.10) |
| quantity_after | NUMERIC(12, 3) | no |  | The batch's quantity after | Tbl_EditStockHistory (all columns, historical rows; A.2 9.14.10) |
| moved_at | TIMESTAMP WITH TIME ZONE | no |  |  | Tbl_EditStockHistory (all columns, historical rows; A.2 9.14.10) |
| supplier_invoice_line_id | BIGINT | yes | supplier_invoice_line.id |  | (added) |
| purchase_return_id | BIGINT | yes | purchase_return.id |  | (added) |
| stock_adjustment_id | BIGINT | yes | stock_adjustment.id |  | (added) |
| historical | BOOLEAN | no |  | F-22's migrated edit history: never changes today's quantity, excluded from the sum | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## stock_snapshot

The closing stock of a batch on a day (written by the ``stock-snapshot`` job; append-only).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| snapshot_date | DATE | no |  | A branch date | Tbl_StockHistory (all columns; A.2 9.14.10) |
| medicine_id | BIGINT | no | medicine.id |  | Tbl_StockHistory (all columns; A.2 9.14.10) |
| medicine_batch_id | BIGINT | yes | medicine_batch.id | Empty only on a migrated item-level row | (added) |
| quantity | NUMERIC(12, 3) | no |  |  | Tbl_StockHistory (all columns; A.2 9.14.10) |
| value | NUMERIC(12, 2) | no |  | Quantity x the batch's purchase rate | Tbl_StockHistory (all columns; A.2 9.14.10) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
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

## supplier

A supplier of pharmacy items with tax, contact, credit and bank details.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  |  | Tbl_TradingSupplier.Ruby_TradingSupplierCode |
| name | VARCHAR(150) | no |  |  | Tbl_TradingSupplier.Ruby_SupplierName |
| supplier_type | VARCHAR(60) | yes |  |  | Tbl_TradingSupplier.Ruby_Type |
| ledger_name | VARCHAR(150) | yes |  | Used in the accounts export | Tbl_TradingSupplier.Ruby_LedgerName |
| address | TEXT | yes |  |  | Tbl_TradingSupplier.Ruby_Address |
| place_id | BIGINT | yes | place.id |  | Tbl_TradingSupplier.Ruby_PlaceCode |
| state_id | BIGINT | yes | state.id | Decides CGST + SGST or IGST on purchases | Tbl_TradingSupplier.Ruby_StateCode |
| country_id | BIGINT | yes | country.id |  | Tbl_TradingSupplier.Ruby_CountryCode |
| phone | VARCHAR(30) | yes |  |  | Tbl_TradingSupplier.Ruby_Phone |
| email | VARCHAR(150) | yes |  |  | Tbl_TradingSupplier.Ruby_EmailId |
| contact_person | VARCHAR(150) | yes |  |  | Tbl_TradingSupplier.Ruby_ContactPerson |
| contact_mobile | VARCHAR(30) | yes |  |  | Tbl_TradingSupplier.Ruby_ContactPersonMobNo |
| credit_days | INTEGER | yes |  |  | Tbl_TradingSupplier.Ruby_CreditPeriod |
| gstin | VARCHAR(15) | yes |  |  | Tbl_TradingSupplier.Ruby_Gstinno |
| pan | VARCHAR(10) | yes |  |  | Tbl_TradingSupplier.Ruby_Panno |
| old_tax_numbers | TEXT | yes |  | Pre-GST numbers, kept for reference | Tbl_TradingSupplier.Ruby_Cstno, Ruby_Tinno |
| is_also_customer | BOOLEAN | no |  |  | Tbl_TradingSupplier.Ruby_CustomerStatus |
| customer_code | VARCHAR(30) | yes |  |  | Tbl_TradingSupplier.Ruby_CustomerCode |
| drug_licence_number | VARCHAR(100) | yes |  | (added) |  |
| bank_details | TEXT | yes |  | (added) |  |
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

## supplier_invoice

A supplier invoice (purchase entry) with its totals; corrected only by cancel and re-entry.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| entry_number | VARCHAR(30) | no |  | From the purchase number series | Tbl_Purchase.Ruby_PurchaseCode (the counter continues, inv#17) |
| supplier_id | BIGINT | no | supplier.id |  | Tbl_Purchase.Ruby_SupplierCode |
| invoice_number | VARCHAR(40) | no |  | The supplier's bill number | Tbl_Purchase.Ruby_BillNo |
| invoice_date | DATE | no |  |  | Tbl_Purchase.Ruby_DateOfPurchase |
| delivery_number | VARCHAR(40) | yes |  |  | Tbl_Purchase.Ruby_DeliveryNo |
| delivery_date | DATE | yes |  |  | Tbl_Purchase.Ruby_DeliveryDate |
| purchase_type_id | BIGINT | yes | purchase_type.id |  | Tbl_Purchase.purchasetype |
| gst_mode | VARCHAR(5) | yes |  | intra (CGST + SGST) or inter (IGST): supplier's state against the branch's | (added) |
| gross_total | NUMERIC(12, 2) | no |  |  | Tbl_Purchase.Ruby_Total |
| discount_total | NUMERIC(12, 2) | no |  |  | Tbl_Purchase.Ruby_Discount |
| taxable_total | NUMERIC(12, 2) | no |  |  | (added) |
| cgst_total | NUMERIC(12, 2) | no |  |  | Tbl_Purchase.Ruby_Totgst (split by state) |
| sgst_total | NUMERIC(12, 2) | no |  |  | Tbl_Purchase.Ruby_Totgst (split by state) |
| igst_total | NUMERIC(12, 2) | no |  |  | Tbl_Purchase.Ruby_Totgst (split by state) |
| freight | NUMERIC(12, 2) | no |  | F-14 entry offers none; F-22 loads it | Tbl_Purchase.Ruby_Charge |
| round_off | NUMERIC(12, 2) | no |  |  | (added) |
| grand_total | NUMERIC(12, 2) | no |  |  | Tbl_Purchase.Ruby_GrandTotal |
| due_date | DATE | yes |  | Invoice date + the supplier's credit days; empty without a credit period | (added) |
| status | VARCHAR(10) | no |  | saved or cancelled | Tbl_Purchase.Ruby_Status |
| cancelled_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| cancelled_by | BIGINT | yes | app_user.id |  | (added) |
| cancelled_reason | VARCHAR(500) | yes |  |  | (added) |
| notes | VARCHAR(500) | yes |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_Purchase.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## supplier_invoice_line

A line of a supplier invoice: item, batch, quantities, rates, discount and GST (snapshots).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| supplier_invoice_id | BIGINT | no | supplier_invoice.id |  | Tbl_PurchaseDetails.Ruby_PurchaseCode |
| line_no | INTEGER | no |  |  | (added) |
| medicine_id | BIGINT | no | medicine.id |  | Tbl_PurchaseDetails.Ruby_ItemCode |
| medicine_batch_id | BIGINT | no | medicine_batch.id |  | Tbl_PurchaseDetails.Ruby_BatchNo (with the item and expiry) |
| item_name | VARCHAR(150) | no |  | The item's name at entry (snapshot) | Tbl_PurchaseDetails.Ruby_ItemCode (the item's name) |
| hsn_code | VARCHAR(20) | yes |  | At entry (snapshot) | (added) |
| quantity | NUMERIC(12, 3) | no |  | In the sale unit | Tbl_PurchaseDetails.Ruby_Quantity |
| free_quantity | NUMERIC(12, 3) | no |  |  | (added) |
| rate | NUMERIC(12, 2) | no |  | Purchase rate (PTR) per sale unit | Tbl_PurchaseDetails.Ruby_Rate |
| mrp | NUMERIC(12, 2) | no |  |  | Tbl_PurchaseDetails.Ruby_Mrp |
| discount_pct | NUMERIC(7, 3) | no |  |  | Tbl_PurchaseDetails.Ruby_Disper |
| discount_amount | NUMERIC(12, 2) | no |  |  | (added) |
| taxable | NUMERIC(12, 2) | no |  |  | Tbl_PurchaseDetails.Rateafterdis (x quantity) |
| gst_pct | NUMERIC(7, 3) | no |  | The item's GST rate at entry | Tbl_PurchaseDetails.Ruby_Gstper |
| cgst | NUMERIC(12, 2) | no |  |  | Tbl_PurchaseDetails.Ruby_Gstamt (split by state) |
| sgst | NUMERIC(12, 2) | no |  |  | Tbl_PurchaseDetails.Ruby_Gstamt (split by state) |
| igst | NUMERIC(12, 2) | no |  |  | Tbl_PurchaseDetails.Ruby_Gstamt (split by state) |
| amount | NUMERIC(12, 2) | no |  | Taxable + tax | Tbl_PurchaseDetails.Ruby_Amount |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_PurchaseDetails.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## supplier_ledger

An entry of the supplier ledger (append-only): an invoice is a debit; a payment or a return a

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| entry_date | DATE | no |  |  | Tbl_SupplierCreditDetails.Ruby_Date |
| supplier_id | BIGINT | no | supplier.id |  | Tbl_SupplierCreditDetails.Ruby_SupplierCode |
| entry_type | VARCHAR(20) | no |  | invoice, invoice_cancel, payment, payment_cancel, return or opening | Tbl_SupplierCreditDetails.Ruby_CreditType |
| debit | NUMERIC(12, 2) | no |  |  | Tbl_SupplierCreditDetails.Ruby_Debit |
| credit | NUMERIC(12, 2) | no |  |  | Tbl_SupplierCreditDetails.Ruby_Credit |
| supplier_invoice_id | BIGINT | yes | supplier_invoice.id |  | Tbl_SupplierCreditDetails.Ruby_PurchaseCode |
| supplier_payment_id | BIGINT | yes | supplier_payment.id |  | (added) |
| purchase_return_id | BIGINT | yes | purchase_return.id |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_SupplierCreditDetails.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## supplier_payment

A payment to a supplier, applied to one or more invoices; any rest stays on account.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| payment_number | VARCHAR(30) | no |  | From the supplier_payment number series | Tbl_PaymentDetails.transid |
| supplier_id | BIGINT | no | supplier.id |  | Tbl_PaymentDetails.patsupid |
| paid_on | DATE | no |  |  | Tbl_PaymentDetails.paymentdate |
| payment_mode_id | BIGINT | no | payment_mode.id |  | Tbl_PaymentDetails.mode |
| reference | VARCHAR(60) | yes |  |  | Tbl_PaymentDetails.cardno |
| amount | NUMERIC(12, 2) | no |  |  | Tbl_PaymentDetails.credit, debit |
| status | VARCHAR(10) | no |  | saved or cancelled | Tbl_PaymentDetails.status |
| cancelled_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| cancelled_by | BIGINT | yes | app_user.id |  | (added) |
| cancelled_reason | VARCHAR(500) | yes |  |  | (added) |
| notes | VARCHAR(500) | yes |  |  | Tbl_PaymentDetails.description |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_PaymentDetails.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## supplier_payment_allocation

The part of a supplier payment applied to one invoice (inactive once the payment is cancelled).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| supplier_payment_id | BIGINT | no | supplier_payment.id |  | Tbl_PaymentDetails.id |
| supplier_invoice_id | BIGINT | no | supplier_invoice.id |  | Tbl_PaymentDetails.invoicenos |
| amount | NUMERIC(12, 2) | no |  |  | Tbl_PaymentDetails.invoicenos (the amount applied) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_PaymentDetails.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## tax_rate

A tax type (Medical, Cosmetic, cess) with its GST split and validity.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| name | VARCHAR(150) | no |  |  | Tbl_Tax.taxtype |
| cgst_pct | NUMERIC(7, 3) | no |  |  | Tbl_Tax.cgstper |
| sgst_pct | NUMERIC(7, 3) | no |  |  | Tbl_Tax.sgstper |
| igst_pct | NUMERIC(7, 3) | no |  | Purchases from other states (added) |  |
| is_cess | BOOLEAN | no |  | Cess type: kept on old records, offered only while billing.cess_on_new_bills is on |  |
| valid_from | DATE | yes |  | Empty: from the start (added) |  |
| valid_to | DATE | yes |  | Empty: no end (added) |  |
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

## treatment_category

A group of treatments chosen, consented, reported and followed up in the same way.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| default_sessions | INTEGER | yes |  | Copied to new treatments (added) |  |
| consent_required | BOOLEAN | no |  | Copied to new treatments (added) |  |
| photos_required | BOOLEAN | no |  | Copied to new treatments (added) |  |
| consent_form_id | BIGINT | yes |  | Reserved for the consent form (F-13) |  |
| code | VARCHAR(30) | yes |  | Optional short code |  |
| name | VARCHAR(150) | no |  |  |  |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## treatment_journey

A patient's course of treatment for one concern, at one branch, with a treating doctor.

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| patient_id | BIGINT | no | patient.id |  | (added) |
| treatment_category_id | BIGINT | no | treatment_category.id |  | (added) |
| treatment_id | BIGINT | yes | procedure_master.id | Empty only while journeys.require_treatment is off | (added) |
| doctor_id | BIGINT | no | doctor.id | The treating doctor | (added) |
| start_date | DATE | no |  | The branch's calendar date | (added) |
| planned_sessions | INTEGER | yes |  | Empty: no session plan | (added) |
| status | VARCHAR(20) | no |  |  | (added) |
| origin | VARCHAR(20) | no |  | patient or consultation | (added) |
| closed_at | TIMESTAMP WITH TIME ZONE | yes |  | Set when Completed or Discontinued | (added) |
| closed_by | BIGINT | yes | app_user.id |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | (added) |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## unit

A unit items are sold or bought in (tube, strip, bottle).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| code | VARCHAR(30) | yes |  | Optional short code | Tbl_Uom.code |
| name | VARCHAR(150) | no |  |  | Tbl_Uom.name |
| sort_order | INTEGER | yes |  | Order in pickers; empty sorts last |  |
| system_code | VARCHAR(30) | yes |  | Set on a value the system needs: locked |  |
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

## visit

A visit (OP) of a patient with a doctor, with the charges due at opening (billed by F-11).

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| patient_id | BIGINT | no | patient.id |  | Tbl_Consultation.pid |
| visit_number | VARCHAR(30) | no |  | OP number | Tbl_Consultation.opno |
| visited_at | TIMESTAMP WITH TIME ZONE | no |  |  | Tbl_Consultation.consaddedon |
| doctor_id | BIGINT | no | doctor.id |  | Tbl_Consultation.docid |
| department_id | BIGINT | yes | department.id |  | Tbl_Consultation.department |
| appointment_type_id | BIGINT | yes | appointment_type.id | Visit type; empty on migrated visits | (added) |
| kind | VARCHAR(20) | yes |  | Medical or Cosmetic (migrated visits) | Tbl_Consultation.constype |
| reason | TEXT | yes |  |  | Tbl_Consultation.reason |
| consultation_fee_due | NUMERIC(12, 2) | no |  |  | Tbl_Consultation.consultationcharge (the amount on the consultation bill) |
| registration_fee_due | NUMERIC(12, 2) | no |  |  | Tbl_Consultation.regfees (the amount on the consultation bill) |
| consultation_fee_note | VARCHAR(30) | yes |  | free_revisit | (added) |
| registration_fee_note | VARCHAR(30) | yes |  | registration_valid | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_Consultation.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## voice_note

A clinical notes field of a consultation (complaints, findings, treatment advised); its texts are

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| consultation_id | BIGINT | no | consultation.id |  | Tbl_TreatmentHistory.id |
| field | VARCHAR(30) | no |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_TreatmentHistory.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |

## voice_note_text

One version of a notes field: its text, its source (typed until the voice pilot), who saved it and

| Column | Type | Null | Links to | Meaning | Source |
|---|---|---|---|---|---|
| voice_note_id | BIGINT | no | voice_note.id |  | (added) |
| number | INTEGER | no |  | 1, 2, 3 ... within the field | (added) |
| text | TEXT | no |  |  | Tbl_TreatmentHistory.findings, Tbl_TreatmentHistory.treatment |
| source | VARCHAR(20) | no |  |  | (added) |
| saved_by | BIGINT | yes | app_user.id |  | Tbl_TreatmentHistory.addedby |
| saved_at | TIMESTAMP WITH TIME ZONE | no |  |  | Tbl_TreatmentHistory.addedon |
| reviewed | BOOLEAN | no |  |  | (added) |
| reviewed_by | BIGINT | yes | app_user.id |  | (added) |
| reviewed_at | TIMESTAMP WITH TIME ZONE | yes |  |  | (added) |
| id | BIGINT | no |  |  |  |
| created_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| updated_at | TIMESTAMP WITH TIME ZONE | no |  |  |  |
| is_active | BOOLEAN | no |  |  |  |
| version | INTEGER | no |  |  |  |
| created_by | BIGINT | yes | app_user.id |  |  |
| updated_by | BIGINT | yes | app_user.id |  |  |
| branch_id | BIGINT | no | branch.id |  | Tbl_TreatmentHistory.branchid |
| organisation_id | BIGINT | no | organisation.id |  |  |
| legacy_source | VARCHAR(30) | yes |  |  |  |
| legacy_table | VARCHAR(60) | yes |  |  |  |
| legacy_id | VARCHAR(64) | yes |  |  |  |
