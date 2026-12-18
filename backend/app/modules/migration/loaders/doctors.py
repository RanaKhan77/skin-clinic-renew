"""Doctors, the branches they work at and their weekly timings (A.1 9.13.5; F-05-T04; PRD #36 req. 5;
tech spec #36 §Architecture, masters table).

- ``Tbl_Doctor``: checked by F-04's ``validate_row`` for the doctors master (a rule-breaking value is
  left empty and the doctor loaded inactive and listed); its department through the department
  map; its ``branchid`` becomes a ``doctor_branch`` link; ``addedon`` is its creation time (UTC;
  ``addedby`` stays in ``legacy_record``: the users are loaded after the doctors).
- ``Tbl_AppointmentSettings``: one weekly timing per row, the weekday by name and the time part of
  the start and end only (the stored date is a placeholder). A timing whose weekday or times cannot
  be read, or whose start is not before its end, cannot be stored: it is listed and stays in
  ``legacy_record``. A timing that overlaps an earlier one of the same doctor, branch and day is
  loaded inactive and listed. A timing at a branch the doctor is not linked to adds the link.
"""

from datetime import time
from typing import Any

from sqlalchemy import select

from app.modules.masters.doctors import MAX_SLOT_MINUTES
from app.modules.masters.models.doctors import Doctor, DoctorBranch, DoctorSchedule
from app.modules.migration import convert
from app.modules.migration.engine import RunContext, Section, resolve, upsert_by_legacy
from app.modules.migration.loaders.common import (
    active_values,
    branch_of,
    converted,
    created_at,
    main_branch,
    read_rows,
    time_zone,
    validated,
)

DOCTOR = "Tbl_Doctor"
TIMING = "Tbl_AppointmentSettings"

# Tbl_Doctor column -> doctor field and its conversion.
DOCTOR_FIELDS: tuple[tuple[str, str, Any], ...] = (
    ("docname", "name", convert.text),
    ("designation", "designation", convert.text),
    ("consultationcharge", "consultation_fee", convert.decimal),
    ("freeconsdays", "free_consultation_days", convert.whole),
    ("regfees", "registration_fee", convert.decimal),
    ("regduration", "registration_validity_days", convert.whole),
    ("conscomsn", "consultation_commission_pct", convert.decimal),
    ("procecomsn", "procedure_commission_pct", convert.decimal),
)


def load_doctors(ctx: RunContext) -> None:
    zone = time_zone(ctx)
    for key, row in read_rows(ctx, DOCTOR):
        data = {
            field: converted(ctx, DOCTOR, key, field, fn, row.get(col)) for col, field, fn in DOCTOR_FIELDS
        }
        legacy_department = convert.text(row.get("department"))
        department_id = None
        if legacy_department is not None and legacy_department != "0":
            department_id = resolve(ctx, "Tbl_Department", legacy_department, "department")
            if department_id is None:
                ctx.issue(DOCTOR, key, "unknown_reference", field="department_id", target_table="doctor")
        data["department_id"] = department_id
        current_id = resolve(ctx, DOCTOR, key, "doctor")
        current = ctx.db.get(Doctor, current_id) if current_id is not None else None
        values, ok = validated(ctx, "doctors", data, current=current, table=DOCTOR, key=key)
        stamped = created_at(ctx, DOCTOR, key, row.get("addedon"), zone)
        doctor, _ = upsert_by_legacy(
            ctx, Doctor, DOCTOR, key, {**values, **stamped, **active_values(current, ok)}
        )
        branch_id = branch_of(ctx, row.get("branchid"))
        if branch_id is None:
            ctx.issue(DOCTOR, key, "unknown_reference", field="branch_id", target_table="doctor_branch")
            continue
        upsert_by_legacy(ctx, DoctorBranch, DOCTOR, key, {"doctor_id": doctor.id, "branch_id": branch_id})


def _ensure_link(ctx: RunContext, doctor_id: int, branch_id: int) -> None:
    found = ctx.db.scalar(
        select(DoctorBranch).where(DoctorBranch.doctor_id == doctor_id, DoctorBranch.branch_id == branch_id)
    )
    if found is None:
        ctx.db.add(
            DoctorBranch(organisation_id=ctx.organisation_id, branch_id=branch_id, doctor_id=doctor_id)
        )
        ctx.db.flush()
        ctx.count(TIMING, "branches_linked")
        ctx.masters_changed = True


def load_timings(ctx: RunContext) -> None:
    fallback = main_branch(ctx)
    loaded: dict[tuple[int, int, int], list[tuple[time, time]]] = {}
    for key, row in read_rows(ctx, TIMING):
        legacy_doctor = convert.text(row.get("docid"))
        doctor_id = resolve(ctx, DOCTOR, legacy_doctor, "doctor") if legacy_doctor is not None else None
        if doctor_id is None:
            ctx.issue(TIMING, key, "unknown_reference", field="doctor_id", target_table="doctor_schedule")
            continue
        branch_id = branch_of(ctx, row.get("branchid"))
        if branch_id is None and convert.text(row.get("branchid")) is None and fallback is not None:
            branch_id = fallback.id
        if branch_id is None:
            ctx.issue(TIMING, key, "unknown_reference", field="branch_id", target_table="doctor_schedule")
            continue
        weekday = converted(ctx, TIMING, key, "weekday", convert.weekday, row.get("day"))
        start = converted(ctx, TIMING, key, "start_time", convert.time_part, row.get("starttime"))
        end = converted(ctx, TIMING, key, "end_time", convert.time_part, row.get("endtime"))
        if weekday is None or start is None or end is None:
            if weekday is not None and (start is None or end is None):
                ctx.issue(TIMING, key, "required", field="start_time" if start is None else "end_time")
            continue
        if start >= end:
            ctx.issue(TIMING, key, "invalid_times", field="end_time", target_table="doctor_schedule")
            continue
        slot = converted(ctx, TIMING, key, "slot_minutes", convert.whole, row.get("duration"))
        if slot is not None and not 1 <= slot <= MAX_SLOT_MINUTES:
            ctx.issue(TIMING, key, "out_of_range", field="slot_minutes", target_table="doctor_schedule")
            slot = None
        same_day = loaded.setdefault((doctor_id, branch_id, weekday), [])
        ok = not any(start < e and s < end for s, e in same_day)
        if ok:
            same_day.append((start, end))
        else:
            ctx.issue(TIMING, key, "schedule_overlap", target_table="doctor_schedule")
        _ensure_link(ctx, doctor_id, branch_id)
        current_id = resolve(ctx, TIMING, key, "doctor_schedule")
        current = ctx.db.get(DoctorSchedule, current_id) if current_id is not None else None
        upsert_by_legacy(
            ctx,
            DoctorSchedule,
            TIMING,
            key,
            {
                "doctor_id": doctor_id,
                "branch_id": branch_id,
                "weekday": weekday,
                "start_time": start,
                "end_time": end,
                "slot_minutes": slot,
                **active_values(current, ok),
            },
        )


SECTIONS = (Section("doctors", load_doctors), Section("doctor timings", load_timings))
