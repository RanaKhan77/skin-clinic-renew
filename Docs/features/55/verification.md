---
verifiedRevision: d7ba4017994fa7097dc5ff29e9dda418db8bc21a
---

# Verification — F-08 Appointments (#55)

*Traceability of the approved scope through to implementation and tests.
Regenerated from live state on each `Verify Feature #55` run.*

## Verified revision

The `verifiedRevision` front-matter line above is the Feature-branch head this report was
produced against (`feature/F-08-appointments`). `release` refuses to merge if anything other than this
file changed since. The code and tests at the verified head equal the merged repair head `950712c`
(the merge of `verify/F-08-repairs`): the commits after it change the ledger only (`c52be08`).

Approved scope: `Docs/features/55/PRD.md` and `Docs/features/55/tech-spec.md`, approved by the
planning decision 7838069704 (package `11e81f0c…`), the define decisions in the PRD decision log, and
the decisions listed below.

Task integration heads: T1 #56 `11eb99b` · T2 #57 `771e1dd` · T3 #58 `24a10c4` · T4 #59 `88240cc`.
After T4: the full backend suite ran at Feature head `6d6f178` (code as `88240cc`). Verify: repairs R1 to
R14 and R13b, with the canonical documents (Master PRD 0.1.9 `13ef537`, invariant 25, codebase state
`e244e47`), merged into the Feature branch at `950712c`. Later commits change the ledger only.

Migration: one, `e8a4d2c6f1b3` (`f_08_appointments`, created in T1 and revising F-05's `c7e1a9d4b2f6`).
It is the Alembic head. It creates `appointment`, `appointment_status_event`, `holiday` and
`doctor_leave`, and no later task changed the schema.

Product Owner decisions that set or narrowed requirements (cited, not waivers):

- **Definition decisions** (PRD decision log, 18 Dec 2026): the journey link is moved to F-10
  (AC-APT-03 moved); arrival opens the F-06 visit and a simple Arrived today list stands in for the F-09
  queue; a holiday or leave over booked days is allowed and lists the clashes; day view only, no week view;
  clinic branches only.
- **At the tech spec** (18 Dec 2026): `appointments.view_all` as a fifth permission (a doctor without it
  sees only their own column; open decision 3); the missed list offers **Close** with a reason and
  **Rebook**, never Cancel (open decision 11); the missed job is `python -m app.cli mark-missed` every 15
  minutes, on Task Scheduler on Windows and cron on Ubuntu (open decision 13).
- **Planning review S2:** the overbooking cap comes from Settings, `appointments.overbook_max_per_slot`
  (default 1, range 1 to 5); beyond it `overbook_limit`.
- **Planning decision 7838069704** (package `11e81f0c…`): approved the PRD, the tech spec, the task plan
  and the estimate.
- **Directed path A6** (#36 comment 7812004286 and #44 comment 7812004795): the full backend suite runs
  once per Feature, after the last integration, not per task.
- **In Verify, 18 Dec 2026:** the Windows task `EXT-55-2` is created after release. It blocks nothing.
- **Desktop-only browser tests** (comment 7744215012 on #11, folded into PRD req. 20): Playwright and
  sign-off screenshots at desktop width; tablet in a later pass; mobile web paused.

## Traceability matrix

Test names are given as `file::test` (backend) or by test title (Vitest). "T1" to "T4" are the tasks #56
to #59 (Master PRD F-08-T01 in T1; T02 and T04 in T2; T03 in T3; T05 in T4; T06 is carried by each task's
tests). Commits give the stub commit, then the failing-test commit, then the implementation; "R" rows are
Verify repairs (failing-test commit, then fix); "C" is the T2 correction (failing test, then fix). The
backend files are in `backend/tests/`; the Vitest file is
`frontend/src/features/appointments/appointments.test.tsx` and the browser test is
`frontend/e2e/appointments.spec.ts`.

| Requirement (PRD) | Tech-spec element | Task (#) | Commit(s) | Test(s) | Status |
|---|---|---|---|---|---|
| 1 Doctor timings become slots; slot length is the timing's, else the doctor's, else `appointments.slot_minutes`; a date outside every timing, a break or past the last slot has no slot; the rules sit in one place and are tested without a database (REQ-APT-001, 009, D-07; inv#9) | Architecture (Slots from weekly timings); open decision 5; Testing T1 | #56 (T1), R4 | `43bf3af`, `10f80e7`, `d5f6647`, `5cd4ba2`; R4 `5121b4d`, `df51a62` | `test_appointment_rules.py::test_slot_length_is_the_timing_then_the_doctor_then_the_setting`, `test_the_grid_uses_the_slot_length_chain`, `test_grid_without_a_break_stops_before_the_end`, `test_grid_with_a_break_restarts_after_it_and_never_crosses_it`, `test_two_timings_on_one_day_give_both_grids_in_order`, `test_weekday_follows_f04_zero_is_monday`, `test_validity_bounds_are_inclusive_and_open_when_empty`, `test_a_date_outside_every_timing_has_no_slot`, `test_timings_with_the_f04_column_names_are_accepted`, `test_a_slot_moment_is_the_local_time_in_utc`; `test_appointments_schedule.py::test_the_day_view_has_a_column_per_doctor_working_that_day_with_slot_states`, `test_the_slot_list_of_one_doctor`, `test_the_slot_length_falls_back_to_the_doctor_then_the_setting`; `test_appointments_booking.py::test_the_time_must_be_the_start_of_a_slot`, `test_a_slot_overlapped_by_an_appointment_that_started_earlier_is_taken` (T1 review F1, fixed in T2) | **satisfied** — the rules need no database (`test_appointment_rules.py` takes no `db`) |
| 2 Clinic holidays: per branch, date and name; blocks every doctor at that branch; edited, deactivated, reactivated, never deleted (inv#5) | Architecture (Holidays and leave); Contracts (`holiday`); Routes | #56 (T1) | `43bf3af`, `10f80e7`, `5cd4ba2` | `test_appointments_schedule.py::test_a_holiday_is_added_edited_deactivated_and_reactivated_never_deleted`, `test_a_holiday_name_is_required`, `test_no_appointments_route_deletes_anything`, `test_the_double_booking_backstop_refuses_a_second_holder_of_a_slot` (index set); `test_appointment_rules.py::test_a_holiday_blocks_every_slot_of_every_doctor_that_day`; `test_appointments_booking.py::test_a_holiday_and_leave_block_the_slot`, `test_a_holiday_saved_while_a_booking_is_in_progress_waits_and_lists_it`; Vitest "edits a holiday with its version, and deactivates and reactivates with the version" | **satisfied** |
| 3 Doctor leave: per doctor and branch, whole day or part of a day, with a reason; blocks only that period; edited, deactivated, reactivated, never deleted | Architecture (Holidays and leave); Contracts (`doctor_leave`) | #56 (T1), #57 (T2) C, R10 | `43bf3af`, `10f80e7`, `5cd4ba2`; C `c5820bf`, `7b705ad`; R10 `814c4ed` | `test_appointment_rules.py::test_whole_day_leave_blocks_that_doctor_on_every_day_of_the_range`, `test_part_day_leave_blocks_only_the_slots_that_overlap_it`, `test_a_holiday_is_named_before_a_leave_on_the_same_slot`; `test_appointments_schedule.py::test_whole_day_leave_blocks_that_doctor_only_and_lists_its_clashes`, `test_part_day_leave_blocks_only_its_period`, `test_overlapping_leave_is_refused_and_invalid_times_are_named`, `test_leave_is_edited_with_its_version_and_lists_new_clashes`, `test_part_day_leave_is_one_date_with_both_times`; `test_appointments_booking.py::test_a_long_leave_saves_with_a_small_constant_number_of_locks` (C), `test_a_leave_saved_while_a_booking_is_in_progress_waits_and_lists_it`, `test_two_overlapping_leaves_saved_at_once_give_one_save_and_one_leave_overlap` (R10); Vitest "adds part-day leave for a doctor", "edits and deactivates leave with its version" | **satisfied** |
| 4 Clashes are shown, not moved: a save over Scheduled appointments succeeds and lists them; they show on the day view and in Needs attention until rescheduled or cancelled; nothing is moved, cancelled or messaged | Architecture (clashes computed on read by `rules.blocked_by`); Routes (`/attention`) | #56 (T1), #59 (T4) | `5cd4ba2`; `3ff137c` | `test_appointments_schedule.py::test_a_holiday_over_booked_appointments_saves_lists_the_clashes_and_changes_none`, `test_deactivating_the_holiday_clears_its_clashes`, `test_attention_lists_only_today_and_later`; Vitest "adds a holiday over booked days and lists the clashes without changing them", "adds whole-day leave over booked days and lists the clashes", "names the clinic holiday and marks a clashing appointment as needing attention", "lists the clashing appointments with Reschedule and Cancel"; Playwright `appointments: book, refuse a taken slot, move, cancel, arrive, holiday clash and the lists` | **satisfied** |
| 5 Book an appointment: patient, branch, doctor, date, start time, type, optional note, source; clinic branch only; type from the F-04 master (an inactive one refused, inv#19); doctor works at the branch; a free slot outside any holiday or leave; a failed rule names the field and reason | Architecture (Booking); Routes (`POST /appointments`) | #57 (T2) | `e3dc94d`, `8037b79`, `117568b` | `test_appointments_booking.py::test_a_booking_holds_the_patient_doctor_slot_type_and_source_and_writes_the_booked_event`, `test_the_same_request_id_books_once`, `test_an_inactive_appointment_type_is_refused_naming_the_field`, `test_an_outside_location_is_refused`, `test_the_doctor_must_work_at_the_branch`, `test_the_time_must_be_the_start_of_a_slot`, `test_a_holiday_and_leave_block_the_slot`, `test_the_source_is_required_and_from_the_fixed_list`, `test_exactly_one_of_patient_and_new_patient`, `test_a_closed_or_inactive_patient_cannot_be_booked`; Vitest "needs a patient and shows the server's refusal under the field it names" | **satisfied** |
| 6 Statuses: Scheduled, Arrived, Cancelled, Missed; moves only from Scheduled; a finished appointment cannot be moved or cancelled again; a missed one is rebooked as a new appointment; Completed is set by F-09 only; reschedule is an event | Architecture (Statuses and moves); `rules.MOVES` | #56 (T1), #57 (T2), #58 (T3) | `d5f6647`, `117568b`, `95e576a` | `test_appointment_rules.py::test_the_moves_table_allows_only_scheduled_to_arrived_cancelled_or_missed`, `test_completed_is_not_reachable_from_f08`; `test_appointments_schedule.py::test_the_status_check_keeps_room_for_completed_and_refuses_others`; `test_appointments_booking.py::test_only_a_scheduled_appointment_is_rescheduled`; `test_appointments_arrival.py::test_only_a_scheduled_appointment_arrives`; `test_appointments_missed.py::test_a_missed_appointment_is_never_cancelled`, `test_rebook_books_a_new_appointment_linked_to_the_missed_one` | **satisfied** |
| 7 Status events: every booking, reschedule, cancellation, arrival and missed-marking writes an event with time, user, old and new time and reason, in addition to the audit history and shown on the appointment | Contracts (`appointment_status_event`); Architecture (events) | #57 (T2), #58 (T3) | `117568b`, `95e576a` | `test_appointments_booking.py::test_a_booking_holds_the_patient_doctor_slot_type_and_source_and_writes_the_booked_event`, `test_reschedule_keeps_the_earlier_times_as_events`, `test_cancel_frees_the_slot_and_the_appointment_stays_readable`; `test_appointments_arrival.py::test_arrival_opens_the_visit_with_its_op_number_and_charges`; `test_appointments_missed.py::test_running_the_job_twice_marks_each_appointment_once_with_one_event`, `test_close_keeps_the_status_missed_writes_the_event_and_leaves_the_list`; Vitest "shows the details and the history, newest first" | **satisfied** |
| 8 Reschedule: a Scheduled appointment moves to another free slot by the same rules; earlier times stay in the history with who and an optional reason; an outdated copy is refused (inv#11) | Architecture (Reschedule) | #57 (T2) | `117568b` | `test_appointments_booking.py::test_reschedule_keeps_the_earlier_times_as_events`, `test_reschedule_from_an_outdated_copy_answers_409`, `test_reschedule_to_a_past_taken_or_blocked_time_is_refused_and_changes_nothing`; Vitest "reschedules to another free slot with the version it loaded and an optional reason", "shows a refusal from an outdated copy and keeps the dialog open"; R12 "arrive / reschedule / cancel refused as stale_record loads the appointment and retries with its new version" | **satisfied** — R12 (`f586b57`, `81b4001`) makes the dialog reload after a stale refusal |
| 9 Cancel: a Scheduled appointment is cancelled with a free-text reason (1 to 200 characters); without a reason it is refused; the appointment stays, readable and listed Cancelled, and frees its slot (inv#5) | Architecture (Cancel) | #57 (T2) | `117568b` | `test_appointments_booking.py::test_cancel_needs_a_reason`, `test_cancel_frees_the_slot_and_the_appointment_stays_readable`; Vitest "cancels only with a reason", "lists the day's cancelled appointments under the grid" | **satisfied** |
| 10 Past times: a time already past on the branch's local clock cannot be booked or moved to; today is the branch's date; a walk-in is the same-day case | Architecture (open decision 7); Dates are the branch's | #56 (T1), #57 (T2) | `d5f6647`, `117568b` | `test_appointment_rules.py::test_past_slot_boundary_the_current_slot_can_still_be_booked`, `test_past_uses_the_branch_zone_not_utc`; `test_appointments_booking.py::test_a_past_slot_is_refused_and_the_current_one_is_not`, `test_reschedule_to_a_past_taken_or_blocked_time_is_refused_and_changes_nothing`; `test_appointments_schedule.py::test_the_day_view_marks_past_slots_on_the_branch_clock`; `test_appointments_arrival.py::test_book_and_arrive_for_a_walk_in` | **satisfied** |
| 11 Taken slot and overbooking (AC-APT-01): a Scheduled or Arrived holder makes the slot taken; with `appointments.overbooking` on and `appointments.overbook`, extra patients up to `appointments.overbook_max_per_slot` (default 1, range 1 to 5), each with a warning, the `overbooked` flag, an event note and an `appointment_overbooked` audit entry; beyond the cap `overbook_limit`; the cap is checked under the doctor-day lock; two bookings at once for the last slot give one booking and one `slot_taken` (inv#11) | Architecture (Double booking under concurrency); open decision 6 and planning review S2; Testing T2 | #57 (T2), R3, R4 | `e3dc94d`, `8037b79`, `117568b`; R3 `ceee0f8`, `b6743cb`; R4 `5121b4d`, `df51a62` | `test_appointments_booking.py::test_a_taken_slot_answers_slot_taken_unless_the_setting_is_on_and_the_user_holds_the_permission` (the four combinations), `test_an_overbooking_has_its_flag_event_and_dedicated_audit_event`, `test_the_overbooking_cap_holds`, `test_the_cap_counts_the_patients_in_the_slot_after_the_base_booking_is_cancelled` (R3), `test_the_overbooking_settings_are_built_and_declared`, `test_concurrent_overbooking_still_respects_the_cap`, `test_two_simultaneous_bookings_of_the_last_free_slot_give_one_booking_and_one_slot_taken`, `test_the_unique_index_backs_the_lock`, `test_a_slot_taken_by_the_doctor_at_another_branch_shows_taken_with_ids_only` (R4); `test_appointments_schedule.py::test_the_double_booking_backstop_refuses_a_second_holder_of_a_slot`; Vitest "warns before an overbooking and sends it only after the confirmation", "can go back from the overbooking warning, and shows the limit when it is reached", "answers a slot taken in the meantime with \"Slot taken\" and loads the slots again", "marks a slot taken by the doctor at another branch in the time list (Verify R4)" | **satisfied** — departures R3 (the cap counts the active appointments in the slot minus one, not only flagged rows) and R4 (slots carry `other_branch_ids`) are recorded under *Frozen planning documents and later decisions* |
| 12 Arrival opens the visit (AC-APT-02): on its own date, in one transaction, F-06's `open_visit` gives the OP number, department, visit type and `charges_due`; no second charges rule; the appointment is linked to the visit; a repeated click or the same `Idempotency-Key` opens one visit (inv#11, inv#17); F-06's refusals stop the arrival with F-06's message and change nothing; another date is refused; the doctor is told by `patient_arrived` | Architecture (Arrival); open decision 8 | #57 (T2), R2 | `117568b`; R2 `d7acad4`, `2c2f405` | `test_appointments_arrival.py::test_arrival_opens_the_visit_with_its_op_number_and_charges`, `test_the_linked_doctor_user_is_told_with_the_op_number_and_no_name`, `test_with_no_linked_doctor_user_nobody_is_told`, `test_a_repeated_arrival_gives_one_visit`, `test_arrival_on_another_date_changes_nothing`, `test_a_closed_or_inactive_patient_stops_the_arrival_and_changes_nothing`, `test_a_doctor_no_longer_at_the_branch_stops_the_arrival_and_changes_nothing`, `test_arrival_is_marked_at_the_appointments_own_branch`, `test_arrival_from_an_outdated_copy_answers_409`, `test_arrival_needs_appointments_manage`, `test_a_first_arrival_that_loses_the_race_answers_200_with_the_stored_visit` (R2), `test_an_arrival_needs_a_request_id_also_once_arrived` (R2), `test_a_request_id_reused_for_another_body_or_endpoint_is_refused_once_arrived` (R2), `test_an_arrival_holding_the_row_is_never_overwritten`; Vitest "marks arrival, opens the visit and shows the OP slip", "shows the reason the rules or F-06 gave when arrival is refused" | **satisfied** — departure R2: every arrival now needs an `Idempotency-Key` and a replay returns its stored status (201 first, 200 after); `run_once` accepts a callable `status_code` (`idempotency.py`, the other callers pass an int and are unchanged; reviewed with 346 caller and isolation tests). A two-session race test of the arrival is carried to #61 item 1 |
| 13 Walk-in and enquiry source: Book and arrive for a same-day walk-in; a future booking records its source (Walk-in, Phone, Website, WhatsApp, Other); no integration built | Open decision 9; Architecture (Booking) | #57 (T2), #59 (T4), R14 | `117568b`; `3ff137c`; R14 `16b8ea3`, `d7603f1` | `test_appointments_arrival.py::test_book_and_arrive_for_a_walk_in`, `test_book_and_arrive_is_for_today_only`, `test_book_and_arrive_a_new_walk_in_patient`; `test_appointments_booking.py::test_the_source_is_required_and_from_the_fixed_list`; Vitest "books and arrives a walk-in today and shows the OP slip", "offers Book and arrive for today only, and the source follows the date until it is chosen", R14 "keeps the arrive flag, so the extra walk-in is booked and marked arrived" | **satisfied** |
| 14 Arrived today: for each doctor a read-only list of the patients arrived today (time, patient, OP number, type); it appears at once after arrival | Architecture (Arrived today); Routes (`/arrived`) | #57 (T2), #59 (T4) | `117568b`; `3ff137c` | `test_appointments_arrival.py::test_the_patient_is_in_arrived_today_at_once`; Vitest "lists the patients who arrived, one table per doctor", "shows empty, loading and error states" (Arrived today) | **satisfied** — decision where the spec was silent: the list also holds Completed appointments of today, so F-09 can reuse it |
| 15 Missed at the cut-off (AC-APT-04): a scheduled job sets Scheduled to Missed after the cut-off (end of the clinic day, minutes after the slot, or next morning at a set time; the end of the day is the end of the doctor's last timing); once per cut-off, also under two copies at once; the branch's time zone; audited as a system action; the missed list with Close (reason; stays Missed; `missed_closed` event; leaves the list) and Rebook (a new linked booking); never Cancel; no external service; started by a command that a scheduler calls | Architecture (show on read, the missed job, scheduling the job); open decisions 2, 11 and 13 | #58 (T3), R5 to R9 | `e301737`, `ed2f98d`, `02eb7f7`, `95e576a`; R5 `79d25ed`, `e30bf61`; R6 `77a86dc`; R7 `bb73712`, `3135974`; R8 `a6f4383`, `0f53f39`; R9 `a330038`, `144f930`, `52e2f4f` | `test_appointments_missed.py::test_end_of_day_is_the_end_of_the_doctors_last_timing_that_day`, `test_end_of_day_is_the_appointments_own_end_when_later_or_without_a_timing`, `test_minutes_after_slot_counts_from_the_slots_end`, `test_next_morning_is_the_next_calendar_day_at_the_morning_time_on_the_branch_clock`, `test_the_job_marks_unarrived_appointments_past_the_cut_off_and_leaves_the_others`, `test_before_the_cut_off_the_job_marks_nothing`, `test_the_job_follows_each_mode`, `test_running_the_job_twice_marks_each_appointment_once_with_one_event`, `test_two_runs_in_parallel_mark_each_appointment_once` (R6), `test_a_run_while_another_holds_the_lock_reports_in_progress_and_changes_nothing` (R7), `test_a_late_run_catches_up_on_every_day_it_missed`, `test_the_job_acts_as_the_system_in_the_audit`, `test_a_dry_run_counts_and_stores_nothing`, `test_one_organisation_failing_leaves_the_others_marked`, `test_the_command_prints_counts_and_exits_0`, `test_the_command_reports_a_run_in_progress_and_exits_0`, `test_the_command_exits_1_when_an_organisation_failed`, `test_the_command_refuses_a_bad_or_unallowed_now`, `test_the_missed_list_shows_missed_appointments_with_their_pending_mark`, `test_the_missed_list_refuses_more_than_31_days`, `test_close_keeps_the_status_missed_writes_the_event_and_leaves_the_list`, `test_close_needs_a_reason_and_a_missed_appointment`, `test_a_missed_appointment_is_never_cancelled`, `test_rebook_books_a_new_appointment_linked_to_the_missed_one`, `test_rebook_needs_a_missed_appointment_of_the_same_patient`, `test_the_cron_sample_names_the_command_in_both_variants`, `test_the_readme_gives_the_windows_task_and_the_ubuntu_cron_steps` (R9), `test_the_effective_status_has_one_entry_point` (R8), `test_the_missed_today_helper_skips_until_its_appointment_is_missed` (R5); Vitest "lists missed appointments with Rebook and Close, and never Cancel", "closes a missed appointment with a reason", "rebooks for the same patient and links the new booking to the missed one" | **satisfied** — departure R8: `service.effective_status` of the frozen spec was removed unused and `Cutoffs.status` is the single entry point. The scheduler entries are external obligations `EXT-55-1` and `EXT-55-2` (see below); the README and `deploy/cron/renew-mark-missed` carry the steps. **Not found:** a manual run of the command twice on `renew_dev` (see *Gaps*) |
| 16 Clinic branches only: an outside-location branch is refused with a clear message; the dialog offers clinic branches only | Open decision (clinic branches); Routes (`outside_location`) | #57 (T2), #59 (T4) | `117568b`; `4d22e1d`, `3ff137c` | `test_appointments_booking.py::test_an_outside_location_is_refused`; `test_appointments_schedule.py::test_an_outside_location_has_no_diary`; `test_appointments_options.py::test_options_list_the_clinic_branches_with_their_doctors_types_and_sources`; Vitest "offers only the clinic branches and the doctors of the chosen branch" | **satisfied** |
| 17 New and existing patients: F-06's search; a new patient registered with F-06's required fields, duplicate check and message, saved with the booking or not at all | Open decision 1 (split of `register`); Changes to F-06 code | #57 (T2), #59 (T4) | `117568b`; `3ff137c` | `test_appointments_booking.py::test_a_new_patient_is_registered_and_booked_in_one_step_without_a_visit`, `test_a_new_patient_missing_a_required_field_saves_nothing_and_takes_no_number`, `test_possible_duplicates_are_listed_until_the_new_patient_is_confirmed`, `test_a_refused_booking_of_a_new_patient_takes_no_number_and_leaves_no_patient`, `test_a_new_patient_needs_patients_manage`; Vitest "registers a new patient through the same fields, the duplicate list and the confirmation", "names a refused new-patient field under that field", "offers New patient only to a user who may register patients"; F-06's `test_patients_register.py` (unchanged) | **satisfied** — a decision where the spec was silent: errors for a new patient are named `new_patient.<field>`. R1 (`d530e22`, `00eb1cc`) locks the patient row before the slot (inv#22): `test_a_booking_racing_a_close_as_duplicate_waits_and_is_refused` |
| 18 Treatment journey link: an optional, empty journey reference; no enforcement; AC-APT-03 moved to F-10 | Contracts (`appointment.journey_id`) | #56 (T1), #57 (T2) | `43bf3af`, `117568b` | `test_appointments_booking.py::test_a_follow_up_type_without_a_journey_is_accepted`; `test_appointments_schedule.py::test_the_migration_creates_the_four_tables_with_their_keys_and_indexes` | **satisfied** — AC-APT-03 is recorded as moved to F-10 in Master PRD 0.1.9 (`13ef537`) |
| 19 Settings: `slot_minutes`, `overbooking` and `missed_cutoff` built; the missed cut-off with three modes; one new setting `overbook_max_per_slot`; read only through `get_setting` (inv#16) | Settings (catalogue); open decision 2 | #57 (T2), #58 (T3) | `e3dc94d`, `117568b`; `e301737`, `ed2f98d`, `95e576a` | `test_appointments_missed.py::test_the_cut_off_settings_are_declared_and_built`, `test_no_value_was_ever_stored_for_the_redeclared_cut_off`, `test_the_cut_off_follows_the_mode_on_read`; `test_appointments_booking.py::test_the_overbooking_settings_are_built_and_declared`; `test_settings.py::test_ac2_every_section_11_setting_is_in_the_catalogue_with_its_starting_value` (the F-03 expectation changed for the built settings); `test_settings_registry.py` (green, 38 passed) | **satisfied** — the tech spec also added `appointments.missed_after_minutes` (default 30) and `appointments.missed_morning_time` (default 09:00); no new switch (open decision 12) |
| 20 Reception › Appointments: the approved prototype's day view, one column per doctor, previous and next day and a date picker, free slots open booking, bookings open the appointment dialog, holidays and leave blocked, Arrived today and Missed lists; no week view; loading, empty and error states; labelled keyboard controls; keyboard-usable calendar (inv#13); shared components and theme only; desktop browser tests and screenshots | Architecture (Screens); Design preflight; open decision 10 | #59 (T4), R11 to R14 | `6b3a3c3`, `a70d6d2`, `4d22e1d`, `3ff137c`, `f596f67`, `b6b746e`; R11 `c684411`, `5c2b905`; R12 `f586b57`, `81b4001`; R13 `2179cc3`, `7f2a423`; R13b `cf449aa`, `26d9a21`; R14 `16b8ea3`, `d7603f1` | Vitest (66 in `appointments.test.tsx`): "menu and permissions" (shows Appointments to a user with appointments.view, at Reception; leaves the entry and the screen out without appointments.view; a viewer sees the grid and an appointment but no booking or change action; shows the five views as tabs), "the day grid" (a column per doctor with free and booked slots named for a screen reader; past and leave slots as blocked; previous and next day, Today and the date picker; loading, empty and error states, and retries; opens the booking dialog from a free slot with Enter), "the booking dialog", "the appointment dialog", "Arrived today", "Missed", "Needs attention", "Holidays and leave" (empty, loading and error states for both lists); `components.test.tsx` "DayGrid (F-08-T4)"; `look.test.ts` (screens carry no look of their own); R11 "Close refused as appointment_not_missed says so and loads the missed list again", "Rebook refused as appointment_not_missed says so and loads the missed list again"; R13 "sends the version the missed list gave, so a stale copy is refused"; R13b "sends the version of the reloaded list with a new request id"; Playwright `e2e/appointments.spec.ts` "appointments: book, refuse a taken slot, move, cancel, arrive, holiday clash and the lists" (desktop) | **satisfied** at desktop, the Product Owner approved the screenshots and accepted the prototype differences (comment 7848089309 on #55). Tablet in one later pass and mobile web paused, per decision 7744215012. The differences from the prototype are listed under *Differences from the prototype* and are for the Product Owner's approval |
| 21 Permissions and isolation: five codes declared and synced (`appointments.view`, `.manage`, `.overbook`, `.schedule.manage`, `.view_all`) with default roles; every route declares one rule (inv#3); every query is scoped to the organisation and the user's branches; another organisation's or branch's record answers not found; a doctor without `view_all` sees only their own column; reading a patient follows `patients.view` | Permissions; open decision 3; Routes | #56 (T1), #57 (T2), #58 (T3), #59 (T4), R4 | `43bf3af`, `d43024b`; `02eb7f7`; `4d22e1d` | `test_appointments_schedule.py::test_the_permissions_and_their_default_roles`, `test_the_seeded_roles_get_the_defaults_when_synced`, `test_every_route_without_its_permission_answers_forbidden`, `test_another_organisations_records_answer_not_found`, `test_another_branchs_records_answer_not_found`, `test_a_doctor_without_view_all_sees_only_their_own_column`, `test_patient_fields_need_patients_view`; `test_isolation_appointments.py::test_every_appointments_route_has_an_isolation_case`, `test_route_discovery_follows_the_appointments_router_not_a_path_prefix`, `test_another_organisation_cannot_reach_this_organisation_through`, `test_another_branch_cannot_reach_this_branch_through`, `test_a_doctor_without_view_all_gets_404_for_another_doctors_appointment`, `test_every_route_answers_403_without_the_permission`; `test_appointments_options.py::test_a_doctor_without_view_all_is_offered_only_their_own_column`, `test_options_need_appointments_view`, `test_options_are_not_read_as_an_appointment_id`, `test_can_overbook_needs_the_setting_and_the_permission`; `test_roles_matrix.py::test_catalogue_declares_defaults_and_module_titles_for_every_code`; `test_permissions_declared.py::test_every_route_declares_exactly_one_access_rule`, `test_permission_codes_are_namespaced`; Vitest "a viewer sees the grid and an appointment but no booking or change action", "has no Rebook or Close for a user who cannot manage appointments", "shows the lists but no change action without appointments.schedule.manage" | **satisfied** — disclosure recorded with R4: a slot's `other_branch_ids` shows that an appointment id exists at a branch the user cannot see (ids only, no patient or branch name); fetching that id answers 404 |
| 22 Audit: the four tables are audited; booking, reschedule, cancel, arrival, missed-marking, overbooking, holiday and leave changes show in Admin › Activity history; events hold ids and times, never a patient's name, mobile or the free text of a reason (inv#6, inv#8, inv#18, inv#21) | Architecture (audit); Contracts | #56 (T1), #57 (T2), #58 (T3) | `5cd4ba2`; `117568b`; `95e576a` | `test_appointments_schedule.py::test_the_activity_history_names_the_four_tables`, `test_holiday_and_leave_changes_are_in_the_activity_history`, `test_no_patient_name_reaches_a_log`; `test_appointments_booking.py::test_an_overbooking_has_its_flag_event_and_dedicated_audit_event`, `test_no_patient_name_reaches_a_log`; `test_appointments_missed.py::test_the_job_acts_as_the_system_in_the_audit` | **satisfied** |
| 23 Idempotency and concurrency: booking, reschedule, cancel and arrival honour an `Idempotency-Key`; an outdated copy answers 409; two simultaneous bookings of one slot cannot both succeed except by permitted overbooking | Architecture (Double booking under concurrency); Routes | #57 (T2), R1, R2, R10 | `117568b`; R1 `d530e22`, `00eb1cc`; R2 `d7acad4`, `2c2f405` | `test_appointments_booking.py::test_the_same_request_id_books_once`, `test_two_simultaneous_bookings_of_the_last_free_slot_give_one_booking_and_one_slot_taken`, `test_the_unique_index_backs_the_lock`, `test_concurrent_overbooking_still_respects_the_cap`, `test_reschedule_from_an_outdated_copy_answers_409`; `test_appointments_arrival.py::test_a_repeated_arrival_gives_one_visit`, `test_arrival_from_an_outdated_copy_answers_409`, `test_an_arrival_needs_a_request_id_also_once_arrived`; Vitest (booking, reschedule, cancel and arrival send one request id per body; a changed version gives a new id) | **satisfied** — departure R2 (see row 12) |
| AC-APT-01 A taken slot shows "Slot taken" unless the setting is on and the user holds the permission; each of the four combinations | Testing T2 | #57 (T2) | `8037b79`, `117568b` | `test_appointments_booking.py::test_a_taken_slot_answers_slot_taken_unless_the_setting_is_on_and_the_user_holds_the_permission` | **satisfied** |
| AC-APT-02 An arrival opens the visit with an OP number and charges; the patient is in the doctor's Arrived today list at once | Testing T2 | #57 (T2) | `8037b79`, `117568b` | `test_appointments_arrival.py::test_arrival_opens_the_visit_with_its_op_number_and_charges`, `test_the_patient_is_in_arrived_today_at_once` | **satisfied** — delivered through the Arrived today list (Master PRD 0.1.9); the full queue is F-09 |
| AC-APT-03 A follow-up or session appointment needs a journey | — | — | — | not built here: moved to F-10 (PRD decision log; Master PRD 0.1.9). F-08 accepts such an appointment without a journey: `test_appointments_booking.py::test_a_follow_up_type_without_a_journey_is_accepted` | **satisfied** as scoped (moved, not delivered) |
| AC-APT-04 At the cut-off unarrived appointments become Missed and are in the missed list; an arrived one stays | Testing T3 | #58 (T3) | `02eb7f7`, `95e576a` | `test_appointments_missed.py::test_the_job_marks_unarrived_appointments_past_the_cut_off_and_leaves_the_others`, `test_the_missed_list_shows_missed_appointments_with_their_pending_mark`, `test_the_day_view_shows_a_scheduled_appointment_past_its_cut_off_as_missed` | **satisfied** |
| Must include: tests for requirements 1 to 23 (T06) — double booking refused including two simultaneous requests; the job runs once (twice, and in parallel); past times refused; cancel without a reason refused; reschedule keeps the earlier times; a holiday or leave blocks new bookings and a save over existing appointments lists the clashes without changing them; an outside-location branch refused; Completed cannot be set; a follow-up or session without a journey accepted; another organisation's or branch's records answer not found; a doctor sees only their own column; each route's permission | Testing T1 to T4 | #56 to #59 | as above | each named above: `test_two_simultaneous_bookings_of_the_last_free_slot_give_one_booking_and_one_slot_taken`; `test_running_the_job_twice_marks_each_appointment_once_with_one_event`, `test_two_runs_in_parallel_mark_each_appointment_once`; `test_a_past_slot_is_refused_and_the_current_one_is_not`; `test_cancel_needs_a_reason`; `test_reschedule_keeps_the_earlier_times_as_events`; `test_a_holiday_over_booked_appointments_saves_lists_the_clashes_and_changes_none`; `test_an_outside_location_is_refused`; `test_completed_is_not_reachable_from_f08`; `test_a_follow_up_type_without_a_journey_is_accepted`; `test_another_organisations_records_answer_not_found`, `test_another_branchs_records_answer_not_found`; `test_a_doctor_without_view_all_sees_only_their_own_column`; `test_every_route_answers_403_without_the_permission` | **satisfied** |
| Must include: unit tests of the slot rules, the cut-off rules and the status moves without a database | Testing T1, T3 | #56 (T1), #58 (T3) | `10f80e7`, `d5f6647`; `02eb7f7`, `95e576a` | `test_appointment_rules.py` (18 test functions, 23 cases; no `db` fixture): slot grid, slot length chain, past slot, blocking, moves; `test_appointments_missed.py::test_last_end_is_the_end_of_the_last_timing_that_applies_that_day`, `test_end_of_day_is_the_end_of_the_doctors_last_timing_that_day`, `test_minutes_after_slot_counts_from_the_slots_end`, `test_next_morning_is_the_next_calendar_day_at_the_morning_time_on_the_branch_clock`, `test_an_unknown_mode_is_refused` | **satisfied** |
| Must include: schema through Alembic only (inv#4, inv#14): `appointment`, `appointment_status_event`, `holiday`, `doctor_leave`; shared columns, `version` on editable tables, `branch_id`, legacy trace columns; times in UTC, "today" in the branch's zone | Contracts (migration `e8a4d2c6f1b3`) | #56 (T1) | `43bf3af` | `test_appointments_schedule.py::test_the_migration_creates_the_four_tables_with_their_keys_and_indexes`, `test_the_migration_round_trips`, `test_every_column_names_its_source_or_is_marked_added`, `test_the_status_check_keeps_room_for_completed_and_refuses_others`; `test_model_rules.py::test_no_floating_point_columns`, `test_every_business_table_has_the_core_columns`, `test_every_table_except_organisation_and_permission_is_organisation_scoped`; `test_data_dictionary.py::test_data_dictionary_is_current`; `alembic upgrade head`, `downgrade`, `upgrade head` with one head (T1 evidence) | **satisfied** — the migration was not changed after T1 |
| Must include: new permission codes declared and synced; every new route declares its access rule (inv#3); `test_permissions_declared.py` and the isolation tests extended | Permissions | #56 (T1), #58 (T3) | `43bf3af`, `d43024b`; `02eb7f7` | `test_roles_matrix.py::test_catalogue_declares_defaults_and_module_titles_for_every_code` (the five appointments rows); `test_permissions_declared.py::test_every_route_declares_exactly_one_access_rule`; `test_isolation_appointments.py` (see row 21) | **satisfied** |
| Must include: the three Later-stage settings built and declared; the settings registry test stays green (inv#16) | Settings | #57 (T2), #58 (T3) | as row 19 | `test_settings_registry.py` (38 passed after the repairs); `test_settings.py` (52 passed) | **satisfied** |
| Must include: loading, empty and error states on every data view; desktop browser test and sign-off screenshots beside the prototype screen | Testing T4; Design preflight | #59 (T4) | `3ff137c`, `b6b746e` | Vitest states tests of the day grid, Arrived today, Missed, Needs attention, Holidays and leave and the appointment dialog; Playwright `e2e/appointments.spec.ts`; screenshots `D:/clinic/skin_clinic/F-08-signoff-screenshots/desktop-appointments-1` to `-9` (day, booking dialog, appointment dialog, clash dialog, needs attention, holidays and leave, OP slip, arrived today, missed) | **satisfied** for the test and the screenshots; the **Product Owner's sign-off is still to come** |
| Must include: development data — invented appointments in `seed-synthetic` (inv#8) | Material scope | #56 (T1) | `5cd4ba2` | `test_appointments_schedule.py::test_seed_synthetic_adds_invented_appointments_holidays_and_leave` | **satisfied** |
| Must include: at Verify, the canonical documents updated, and a Master PRD version marking the F-08 task statuses, AC-APT-03 moved to F-10, REQ-APT-005 / AC-APT-02 through Arrived today, REQ-APT-001 clinic branches only, and Completed set by F-09 | Verify | Verify | `13ef537`, `e244e47` | — (documents) | **satisfied** — Master PRD 0.1.9 (F-08-T01 to T04 and T06 built; T05 built as the day view only), `codebase-state.md`, `Architecture.summary.md`, `glossary.md` (Slot, Cut-off, Clash, Overbooking), `invariants.md` (new invariant 25, a slot is never booked twice beyond the overbooking cap) |
| Must not change: F-01 to F-06 and F-21 behaviour and tests; F-06's `open_visit`, `charges_due`, registration and duplicate rules reused, not copied or altered | Changes to F-06 code | all | `5cd4ba2` (`branch_zone`), `117568b` (the `register` split) | the full backend suite passed at the Feature head `6d6f178` (1518 passed); `test_patients_register.py` (44 passed after the repairs) is unchanged against the base; `test_core.py` (10 passed) covers the `run_once` change | **satisfied** — the earlier tests edited, each recorded in a task review: `test_settings.py` (the expectations for the settings that are now built), `test_roles_matrix.py` (the appointments defaults). The `register` split keeps F-06's checks, order and messages |
| Must not change: ports 8030 and 5180; the earlier app and its servers; the current application and its databases | — | all | — | no port or server configuration in the diff against `develop`; browser tests ran on a lane database; no restored copy of the current application and no app at `localhost:8090` was opened by any task, reviewer or Verify agent | **satisfied** |
| Must not change: `develop` and `main`; no real data in code, tests, fixtures, screenshots, documents or commits (inv#8) | — | all | — | work on `feature/F-08-appointments` and task branches only; the data in the tests, the seeds and the screenshots is invented | **satisfied** |

## Differences from the prototype

For the Product Owner's approval with the sign-off. D1 to D14 are from the tech spec (*Architecture*,
Screens); items 15 to 22 were listed by the T4 implementer (T4 review evidence, "Differences beyond
D1 to D14").

| # | Prototype | F-08 |
|---|---|---|
| D1 | One fixed list of slot times for every doctor | Each column's slots come from the doctor's own timing; a cell where the doctor does not work is blank |
| D2 | A Treatment select; follow-ups and sessions refused without one | No Treatment field; the journey reference stays empty (AC-APT-03 moved to F-10) |
| D3 | Patient chosen from a drop-down of all patients | F-06's search box, and New patient with F-06's fields and duplicate list |
| D4 | WhatsApp confirmation line and toast | Not shown (F-24) |
| D5 | Location lists all locations | Clinic branches the user holds |
| D6 | No Source or Note; one Book button | Source and Note; Book, and Book and arrive for today |
| D7 | One shared Reason field that defaults to "not given"; Cancel works without a reason | Separate Reschedule (optional reason) and Cancel (reason required) forms, the event history, and Mark arrived with the OP slip |
| D8 | Profile button opens the patient profile page | Link to the patient summary on Register / search (the profile page is F-18) |
| D9 | No overbooking | A warning before an overbooking, when allowed |
| D10 | Missed appointments on Reception › Follow-ups with Rebook only | A Missed tab on Appointments with Rebook and Close; Follow-ups stays F-16's |
| D11 | No Arrived today, Needs attention, or Holidays and leave views; no blocked cells | Added as tabs; holiday and leave cells blocked |
| D12 | Previous day, Today and Next day only | Also a date picker |
| D13 | Legend: Scheduled, "Arrived / missed" in one colour, Completed | Scheduled, Arrived, Missed and Blocked as separate badges; no Completed badge (F-09) |
| D14 | One "counts as missed after" time | A missed cut-off mode, with the minutes and the morning time |
| 15 | — | Date controls in the header, and the date in the description |
| 16 | — | Booked cells show patient, type, status, Overbooked and a Needs attention mark |
| 17 | — | Past, blocked and taken-without-start cells are plain non-clickable cells |
| 18 | — | A viewer without `appointments.manage` sees free slots as plain cells |
| 19 | A warning dialog (D9 said "warning dialog") | The overbooking warning is a step inside the booking dialog, not a second dialog |
| 20 | — | A clinic holiday shows as a note above the grid |
| 21 | — | Cancelled appointments are listed under the grid |
| 22 | Required-field asterisks | No required-field asterisks in the new dialogs |

## Scope note

Files changed outside the new `backend/app/modules/appointments/` and `frontend/src/features/appointments/`
folders, each recorded in the task reviews or the spec's *Material scope*:

- `backend/alembic/versions/20261218_e8a4d2c6f1b3_f_08_appointments.py`, `backend/app/main.py`,
  `backend/app/models/registry.py`, `backend/app/core/permissions.py` (five codes, defaults, module title),
  `backend/app/core/idempotency.py` (`run_once` accepts a callable status code, R2),
  `backend/app/modules/settings/catalogue.py`, `backend/app/modules/audit/activity.py`,
  `backend/app/cli.py` (`mark-missed`, `seed-synthetic`), `backend/app/devdata/synthetic.py`,
  `backend/app/modules/patients/service.py` (the `register` split into `prepare_patient` and
  `insert_patient`, `check_open`, `branch_zone`; no behaviour change).
- Earlier tests edited: `backend/tests/test_settings.py` and `backend/tests/test_roles_matrix.py`. New
  shared test support: `backend/tests/appointments_support.py`.
- `deploy/cron/renew-mark-missed` (new), `README.md` (the missed job: Windows `schtasks`, Ubuntu cron in
  venv and compose variants, rollback note), `Docs/DATA_DICTIONARY.md` (regenerated).
- `frontend/src/components/ui/DayGrid.tsx`, `frontend/src/features/dev/GalleryPage.tsx`,
  `frontend/src/components/components.test.tsx`, `frontend/src/components/layout/menu.ts`,
  `frontend/src/app/App.tsx`, `frontend/e2e/appointments.spec.ts`. `theme.css` is unchanged: the grid's cell
  states live in the shared `DayGrid` (T4 review F4, noted; moving the four literal colours to theme
  variables is carried to #61 item 5).
- At Verify, the canonical documents and the Master PRD (`13ef537`, `e244e47`).

## Gaps

In-scope gaps found at Verify (findings triage, comment 7847308917 on #55): every non-trigger finding of
the task reviews has one disposition. Each repair had a failing test first and was reviewed by the
fresh-context reviewer `f08-verify-rev-1` (first verdict CHANGES_REQUIRED on blocking defect B1, introduced
by R13; after the R13b delta, PASS); merged in `950712c`. The one trigger finding of the task reviews
(#57 F1, an unbounded number of leave locks) was fixed in the T2 correction `7b705ad`.

| Gap | Classification | Action taken / required |
|---|---|---|
| R1 Booking did not lock the patient (#57 F4, inv#22) | in-scope | Repaired: `00eb1cc` (test `d530e22`) |
| R2 Arrival handled outside `run_once` (#57 F6) | in-scope | Repaired: `2c2f405` (tests `d7acad4`); a two-session race test is carried to #61 item 1 |
| R3 The overbooking cap counted only flagged rows (#57 F2) | in-scope | Repaired: `b6743cb` (test `ceee0f8`) |
| R4 The day view counted only the active branch (#57 F3) | in-scope | Repaired: `df51a62` (tests `5121b4d`) |
| R5 A time-of-day flake in a missed test (#58 F1) | in-scope | Repaired: `e30bf61` (test `79d25ed`) |
| R6 The parallel-run test could pass by running in sequence (#58 F2) | in-scope | Repaired: `77a86dc` (test) |
| R7 The transaction was left open when the job's lock was taken (#58 F3) | in-scope | Repaired: `3135974` (test `bb73712`) |
| R8 Unused `service.effective_status` (#58 F4) | in-scope | Repaired: `0f53f39` (test `a6f4383`) |
| R9 README cron steps (#58 F5) | in-scope | Repaired: `144f930`, `52e2f4f` (test `a330038`) |
| R10 No two-session test for the leave lock (#56 F3) | in-scope | Test added: `814c4ed` |
| R11 No handling of `appointment_missed` and `appointment_not_missed` (#59 F1) | in-scope | Repaired: `5c2b905` (tests `c684411`) |
| R12 No refetch after a stale refusal (#59 F2) | in-scope | Repaired: `81b4001` (tests `f586b57`); the dialog mode is carried to #61 item 3 |
| R13 Close missed sent no version (#59 F3) | in-scope | Repaired: `7f2a423` (tests `2179cc3`); the fresh-context review found B1 (Close could not retry after `stale_record`), repaired by R13b `26d9a21` (test `cf449aa`); the edge case is carried to #61 item 2 |
| R14 Book and arrive lost the arrive flag after the overbooking step (#59 F5) | in-scope | Repaired: `d7603f1` (test `16b8ea3`) |
| #56 F1 and F2 (a slot overlapped by an earlier-starting appointment showed free; leave saves did not serialise with bookings), #57 F5 (the options route) | in-scope | Fixed in T2 (`117568b`, `7b705ad`) and T4 (`4d22e1d`) |
| #57 F7 Silent-spec decisions to record | in-scope | Recorded under *Frozen planning documents and later decisions* |
| #59 F4 The grid's cell states live in `DayGrid`, not `theme.css` | out of scope (non-blocking; the UI standard allows the look in shared components) | Noted; carried to #61 item 5 |
| Manual run of `python -m app.cli mark-missed` twice with invented data, the second run at 0 (tech spec, *Proof and validation cardinality*) | proof step | **satisfied** at Verify (18 Dec 2026) on the lane database `renew_f08_dev` (invented data, Alembic head `e8a4d2c6f1b3`; `renew_dev` is still at F-04 until this Feature merges): with `--now 2026-12-22T12:00:00Z`, `--dry-run` reported checked 3, marked 3 and stored nothing; run 1 marked 3; run 2 checked 0, marked 0; every exit code 0 |
| Product Owner sign-off of the desktop screenshots and acceptance of the prototype differences | given | **satisfied**: the Product Owner approved the screenshots in `D:/clinic/skin_clinic/F-08-signoff-screenshots/` and accepted D1–D14 and the eight T4 differences (comment 7848089309 on #55, 18 Dec 2026) |

No finding waives an acceptance criterion, an approved behaviour, or a security or data-access property
(triage comment 7847308917).

## Tests run

Feature-close integration was required (High-Risk lane).

- **Full backend suite** at the Feature head `6d6f178` (code as `88240cc`; run alone on `renew_test`, 37.8 min,
  A6: once per Feature): **1518 passed**, pytest exit 0.
- **After the Verify repairs, focused runs only** (the local full suite was **not re-run**; the exact-head CI at
  readiness is the full-suite proof). The repairs agent's runs on `renew_test`, all passed:
  `test_appointment_rules` 23, `test_appointments_arrival` 18, `test_appointments_booking` 48,
  `test_appointments_missed` 43, `test_appointments_options` 5, `test_appointments_schedule` 32,
  `test_isolation_appointments` 48, `test_patients_register` 44, `test_settings` 52,
  `test_settings_registry` 38, `test_core` 10.
- **Fresh-context reviewer `f08-verify-rev-1`** re-ran: arrival, booking and missed files, 109 passed; the
  `run_once` callers and isolation files (`test_core`, `test_masters_import`, `test_patients_register`,
  `test_patients_close`, `test_appointments_schedule`, `test_isolation_appointments`,
  `test_isolation_patients`, `test_appointments_options`), 346 passed; Vitest `src/features/appointments`,
  66 passed at `26d9a21`. It did not re-run the failing-test commits and did not run Playwright.
- **Vitest: 352 passed** (the whole frontend suite). Two unrelated flakes, in `features/account/account.test.tsx`
  and `features/masters/masters.test.tsx`, passed on re-run. Lint, typecheck and build clean.
- **Alembic**: round trip clean with one head, `e8a4d2c6f1b3` (revising F-05's `c7e1a9d4b2f6`), checked in
  T1 and by `test_the_migration_round_trips`. CI also runs `alembic upgrade head` on an empty PostgreSQL 15 at PR
  readiness.
- **Desktop Playwright**: `e2e/appointments.spec.ts` ("appointments: book, refuse a taken slot, move, cancel, arrive,
  holiday clash and the lists") **passed** at desktop width on a lane database.
- **Screenshots (desktop)**: `D:/clinic/skin_clinic/F-08-signoff-screenshots/` (`desktop-appointments-1-day` to
  `desktop-appointments-9-missed`), beside the prototype's Appointments screen. The Product Owner approved them
  (comment 7848089309).
- Named risks behind added tests (High-Risk): a double booking under two simultaneous requests; an overbooking cap
  exceeded by concurrent requests and after the base booking is cancelled; a leave save holding unbounded locks; a
  booking racing a duplicate close; an arrival repeated, lost in a race, replayed with another body, or refused by F-06;
  the job run twice, in parallel, late, and against an arrival holding the row; one organisation failing the others;
  another organisation's or branch's ids on every route; a doctor reading another doctor's column; a patient name in a
  log or event.
- Left to the exact-head CI: `CI` / `Backend` (including `alembic upgrade head` on an empty PostgreSQL 15) and
  `CI` / `Frontend`, run by the required CI on the ready PR at its final head.

## Frozen planning documents and later decisions

`Docs/features/55/PRD.md` and `tech-spec.md` stay at their approved revisions. The build departs from the spec,
or settles points it left silent, in these documented ways; none changes a PRD requirement:

- **`service.effective_status` removed (R8).** The spec's *Design preflight* names `service.effective_status` as the
  owner of the effective status. It was never called; `Cutoffs.status` is the single entry point, and a test pins it
  (`test_the_effective_status_has_one_entry_point`). The frozen spec is not edited.
- **The overbooking cap counts the active appointments in the slot minus one (R3)**, not only the rows flagged
  `overbooked`. This equals the spec's count in the normal case and stays correct after the base booking is cancelled.
- **Arrival always needs an `Idempotency-Key`, and a replay returns its stored status (R2).** The spec had the
  repeat arrival answer 200 outside `run_once`. `run_once` now accepts a callable `status_code`; every other caller
  passes an int or the default and is unchanged.
- **Slots carry `other_branch_ids` (R4).** A slot taken by the doctor at another branch shows as taken, with ids only.
  It reveals that an appointment id exists at a branch the user cannot see; fetching that id answers 404.
- **Decision 3 (`view_all`) and the cap are built** as decided at the tech spec and the planning review; the spec's
  open decision 3 and the cap are no longer open.
- **Decisions made where the spec was silent** (#57 review F7; none contradicts the spec): a slot is taken by an
  appointment of the same doctor at any branch (T1 review F3, R4); Arrived today includes Completed appointments, for
  F-09; a missing appointment type defaults to the locked Consultation; errors for a new patient are named
  `new_patient.<field>`; the arrival version is optional (checked when sent), reschedule and cancel always require the
  version; Close missed sends the row's version (R13).
- **Decision 7744215012 on #11:** desktop-only browser tests (cited above).

## External obligations

From `Docs/features/55/tech-spec.md`.

| Id | Obligation | Owner | Required before | Evidence / status | Blocks |
|---|---|---|---|---|---|
| `EXT-55-1` | Install the `mark-missed` cron entry on the Ubuntu server, from `deploy/cron/renew-mark-missed` (venv or compose variant), with the paths, user and log location fixed by F-23 | F-23 (server setup), Product Owner | deployment | **open**: the sample file and the README steps are built and tested (`test_the_cron_sample_names_the_command_in_both_variants`, `test_the_readme_gives_the_windows_task_and_the_ubuntu_cron_steps`) | deployment only |
| `EXT-55-2` | Create the Windows Task Scheduler entry "Renew mark missed" (every 15 minutes) on the development machine, from the README line | Coordinator | after release (Product Owner decision in Verify, 18 Dec 2026; the spec said "at Verify") | **open**: approved by the Product Owner and to be created after release. The spec's "at Verify" timing is superseded by that decision | none |

## Estimate against actual

From the ledger only (`Docs/features/55/ledger.md`). Agent compute is compared with agent compute; elapsed with
elapsed. The two are never compared with each other. Approved figures are those of the tech spec's *Estimate*.

| Task | Agent compute: approved P50 / P90 | Agent compute: actual | Elapsed: approved P50 / P90 | Elapsed: lane start to integration |
|---|---|---|---|---|
| T1 #56 | 1.25 h / 2.25 h | about 41 min (implementation 37.3 min, review 4.2 min): below P50 | 1.75 h / 3 h | 43 min: below P50 |
| T2 #57 | 1.5 h / 2.75 h | about 41 min (implementation 30.8 min, one correction 4.3 min, reviews 4.7 and 1.2 min): below P50 | 2.25 h / 4 h | 43 min: below P50 |
| T3 #58 | 1 h / 1.75 h | about 43 min (implementation 38.4 min, review 5.0 min): below P50 | 1.5 h / 2.75 h | 45 min: below P50 |
| T4 #59 | 1 h / 1.75 h | about 28 min (implementation about 25 min, review 3.4 min): below P50 | 1.5 h / 2.75 h | 106 min, including a usage-limit wait of about 70 min (waiting): above P50, below P90 |
| Verify (not estimated per task) | — | about 82.5 min of agents: repairs agent 56.5 + 1.8 min, repairs review 17.5 + 1.3 min, documents 5.4 min (a ledger correction row fixes the earlier 108 min entry) | tech spec: Verify and Release add about 1.25 / 2 h elapsed | about 2.1 h wall clock (14:50 to 16:54 UTC) |
| **Feature** | **4.75 h / 8.5 h** | **about 2.6 h** (about 153 min, tasks only); with the Verify agents about 3.9 h: below P50 | critical path **7 h / 12.5 h** | **about 3.9 h** summed lanes (237 min, tasks only), including about 1.2 h of a usage-limit wait: below P50 |

- **No forecast stop.** After T4, the last task, the Feature stood at agent compute about 2.6 h against an approved P50
  of 4.75 h, and elapsed about 3.9 h against a P50 of 7 h: below both P50 values, so no stop report was due.
- **Waiting is not compute.** T4's elapsed (106 min) includes about 70 min waiting on a usage limit; its compute
  (about 28 min) is below P50. T2's implementation ran through an account switch.
- **Attempts.** T1, T3 and T4 needed no correction. T2 used one correction attempt (production-correctness, `7b705ad`),
  reviewed PASS on its delta (comment 7840105387). Verify found one blocking defect (B1, in R13) in the repairs and
  fixed it in R13b.

## Verdict

**Ready for final acceptance.** Every requirement 1 to 23, the acceptance criteria AC-APT-01, 02 and 04
(AC-APT-03 moved to F-10), and every "Must include" and "Must not change" item traces to implementation and tests.
The Product Owner approved the desktop screenshots and accepted the prototype differences (comment 7848089309). The
manual `mark-missed` runs are recorded above. The local full backend suite passed at `6d6f178` (1518) and was not
re-run after the Verify repairs, whose touched modules passed their focused files; the exact-head CI on the ready PR
is the full-suite proof. `EXT-55-1` (the server cron entry) stays open and blocks deployment only; `EXT-55-2` (the
Windows task) is approved to be created after release and blocks nothing.

The departures from the frozen spec (R2, R3, R4, R8) are cited; the follow-ups are in #61.
