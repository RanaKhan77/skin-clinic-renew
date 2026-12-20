"""The consultation's notes fields with versions and the reviewed mark, typed until the voice pilot
(F-09-T3; Master PRD F-09-T04; PRD #78 req. 11; REQ-VOI-001 to REQ-VOI-004, BR-VOI-019 to BR-VOI-022,
AC-VOI-01, AC-VOI-02; tech spec #78 §Architecture typed notes with versions, §Contracts notes routes;
Open architecture decision 11).

- Three fields per consultation: ``complaints``, ``findings`` (clinical observations) and
  ``treatment_advised``. Each is one ``voice_note`` with append-only ``voice_note_text`` versions 1, 2, ...;
  the current value is the highest number (one authority).
- *Save*: the lock order is the patient row, the consultation row ``FOR SHARE`` (two fields save side by
  side; a submit, which needs the row exclusively, waits) and then the ``voice_note`` row ``FOR UPDATE``.
  ``based_on`` must be the current number (409 ``stale_record``), the text must differ from it (422
  ``unchanged``), and the next version is inserted with the source ``typed``. A save never moves the
  consultation's ``version``: a note's own version number is its concurrency check (inv#11).
- *AC-VOI-01*: only this explicit request writes; a draft typed from an older version is refused, so it
  never replaces the saved value. *AC-VOI-02*: no audio is recorded or kept; the two voice settings
  of the consultation area (the speech service and keeping recordings, Later stage, F-25) are not read
  here (inv#16). The microphone and the speech adapter come with the voice pilot.
- *Reviewed mark*: set on the current version only (409 ``stale_record`` otherwise); the text never
  changes.
- Notes change only while the consultation is editable (``access.ensure_editable``: 403
  ``not_your_patient``, 409 ``consultation_locked``). The text is masked in the audit row
  (``VoiceNoteText.__audit_masked__``), never logged and never in an error or a write answer, which carries
  the field and the number only (the idempotency store keeps it; inv#21). Nothing is deleted (inv#5).
"""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.core.db import get_db
from app.core.errors import AppError, Conflict, NotFound
from app.core.idempotency import HEADER, run_once
from app.core.ids import MAX_ID
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.access.models import AppUser
from app.modules.consultations import access, rules
from app.modules.consultations.models import Consultation, VoiceNote, VoiceNoteText
from app.modules.patients.schemas import LinesText

notes_router = APIRouter(tags=["consultations"])
STALE = "This note was changed since you opened it. Reload it and try again."


class NoteIn(BaseModel):
    """A new version of a notes field, typed from the version ``based_on`` (0 for the first)."""

    model_config = ConfigDict(extra="forbid")

    text: LinesText | None = Field(default=None, max_length=rules.NOTE_MAX)
    based_on: int | None = Field(default=None, ge=0, le=MAX_ID)
    reviewed: bool = False


class ReviewIn(BaseModel):
    """The reviewed mark on the field's current version ``number``."""

    model_config = ConfigDict(extra="forbid")

    number: int | None = Field(default=None, ge=1, le=MAX_ID)


def _required(field: str, label: str) -> AppError:
    return AppError(f"{label} is required.", code="required", status_code=422, field=field)


def _check_field(field: str) -> None:
    if field not in rules.NOTE_FIELDS:
        raise AppError(
            "Choose a notes field of the consultation.", code="invalid_value", status_code=422, field="field"
        )


def _now() -> datetime:
    return datetime.now(UTC)


def _note(db: Session, consultation_id: int, field: str) -> VoiceNote | None:
    return db.scalar(
        select(VoiceNote)
        .where(VoiceNote.consultation_id == consultation_id, VoiceNote.field == field)
        .with_for_update(of=VoiceNote)
        .execution_options(populate_existing=True)
    )


def _locked_note(db: Session, row: Consultation, field: str) -> VoiceNote:
    """The field's ``voice_note`` row locked ``FOR UPDATE``, made on the first save (the unique index on the
    consultation and field is the backstop of one row per field)."""
    found = _note(db, row.id, field)
    if found is not None:
        return found
    made = VoiceNote(
        organisation_id=row.organisation_id, branch_id=row.branch_id, consultation_id=row.id, field=field
    )
    try:
        with db.begin_nested():
            db.add(made)
            db.flush()
    except IntegrityError:
        found = _note(db, row.id, field)
        if found is None:
            raise
        return found
    return made


def _current(db: Session, note_id: int) -> VoiceNoteText | None:
    return db.scalar(
        select(VoiceNoteText)
        .where(VoiceNoteText.voice_note_id == note_id)
        .order_by(VoiceNoteText.number.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )


def _editable(db: Session, actor: Actor, consultation_id: int) -> Consultation:
    row = access.locked_for_write(db, actor, consultation_id, shared=True)
    access.ensure_editable(db, actor, row)
    return row


def save(db: Session, actor: Actor, consultation_id: int, field: str, body: NoteIn) -> dict[str, Any]:
    """Save the next version of a notes field; 201 ``{field, number}``."""
    _check_field(field)
    if body.text is None or not body.text.strip():
        raise _required("text", "The note")
    if body.based_on is None:
        raise _required("based_on", "The version the note is based on")
    row = _editable(db, actor, consultation_id)
    note = _locked_note(db, row, field)
    current = _current(db, note.id)
    number = current.number if current is not None else 0
    if body.based_on != number:
        raise Conflict(STALE, code="stale_record", field="based_on")
    if current is not None and current.text == body.text:
        raise AppError("The note is unchanged.", code="unchanged", status_code=422, field="text")
    now = _now()
    db.add(
        VoiceNoteText(
            organisation_id=row.organisation_id,
            branch_id=row.branch_id,
            voice_note_id=note.id,
            number=number + 1,
            text=body.text,
            source=rules.TYPED,
            saved_by=actor.user_id,
            saved_at=now,
            reviewed=body.reviewed,
            reviewed_by=actor.user_id if body.reviewed else None,
            reviewed_at=now if body.reviewed else None,
        )
    )
    db.flush()
    return {"field": field, "number": number + 1}


def review(db: Session, actor: Actor, consultation_id: int, field: str, body: ReviewIn) -> dict[str, Any]:
    """Set the reviewed mark on the field's current version; ``{field, number, reviewed}``."""
    _check_field(field)
    if body.number is None:
        raise _required("number", "The version")
    row = _editable(db, actor, consultation_id)
    note = _note(db, row.id, field)
    current = _current(db, note.id) if note is not None else None
    if current is None or current.number != body.number:
        raise Conflict(STALE, code="stale_record", field="number")
    if not current.reviewed:
        current.reviewed = True
        current.reviewed_by = actor.user_id
        current.reviewed_at = _now()
        db.flush()
    return {"field": field, "number": current.number, "reviewed": True}


def versions(db: Session, actor: Actor, consultation_id: int, field: str) -> dict[str, Any]:
    """Every version of a notes field of a consultation the actor may read, newest first, with who, when,
    the source and the reviewed mark. An editor sees every version; any other reader only the versions up to
    the one the latest submitted snapshot names, so the versions saved while a consultation is reopened stay
    hidden from them until it is submitted again (F-09-T5; review #81 F1)."""
    _check_field(field)
    row = db.scalar(access.visible(db, actor).where(Consultation.id == consultation_id))
    if row is None:
        raise NotFound("Record not found.")
    saver = aliased(AppUser)
    reviewer = aliased(AppUser)
    query = (
        select(VoiceNoteText, saver.full_name, reviewer.full_name)
        .join(VoiceNote, VoiceNote.id == VoiceNoteText.voice_note_id)
        .outerjoin(saver, saver.id == VoiceNoteText.saved_by)
        .outerjoin(reviewer, reviewer.id == VoiceNoteText.reviewed_by)
        .where(VoiceNote.consultation_id == row.id, VoiceNote.field == field)
        .order_by(VoiceNoteText.number.desc())
    )
    if not access.may_edit(actor, row, access.own_doctor_id(db, actor)):
        query = query.where(VoiceNoteText.number <= submitted_number(db, row, field))
    found = db.execute(query).all()
    return {
        "field": field,
        "versions": [
            {
                "number": text.number,
                "text": text.text,
                "source": text.source,
                "saved_by": text.saved_by,
                "saved_by_name": saved_by_name,
                "saved_at": text.saved_at,
                "reviewed": text.reviewed,
                "reviewed_by": text.reviewed_by,
                "reviewed_by_name": reviewed_by_name,
                "reviewed_at": text.reviewed_at,
            }
            for text, saved_by_name, reviewed_by_name in found
        ],
    }


def submitted_number(db: Session, row: Consultation, field: str) -> int:
    """The version number of ``field`` the latest submitted snapshot names (0: none, or never submitted)."""
    version = access.last_submitted(db, row)
    if version is None:
        return 0
    return int(version.snapshot.get("notes", {}).get(field, 0))


def current_numbers(db: Session, consultation_id: int) -> dict[str, int]:
    """Each notes field's current version number (the highest), for the version snapshot of a submit."""
    rows = db.execute(
        select(VoiceNote.field, func.max(VoiceNoteText.number))
        .join(VoiceNoteText, VoiceNoteText.voice_note_id == VoiceNote.id)
        .where(VoiceNote.consultation_id == consultation_id)
        .group_by(VoiceNote.field)
    ).all()
    return {field: int(number) for field, number in rows}


# --- Routes (each declares one rule, inv#3; writes take an Idempotency-Key, inv#11) ------------------


@notes_router.post("/consultations/{consultation_id}/notes/{field}", status_code=201)
def save_note(
    consultation_id: int,
    field: str,
    body: NoteIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(access.WRITE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /consultations/{consultation_id}/notes/{field}",
        body.model_dump(mode="json"), lambda: save(db, actor, consultation_id, field, body),
    )  # fmt: skip


@notes_router.post("/consultations/{consultation_id}/notes/{field}/review")
def review_note(
    consultation_id: int,
    field: str,
    body: ReviewIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(access.WRITE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /consultations/{consultation_id}/notes/{field}/review",
        body.model_dump(mode="json"), lambda: review(db, actor, consultation_id, field, body),
        status_code=200,
    )  # fmt: skip


@notes_router.get("/consultations/{consultation_id}/notes/{field}/versions")
def note_versions(
    consultation_id: int, field: str, actor: Actor = require(access.VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return versions(db, actor, consultation_id, field)
