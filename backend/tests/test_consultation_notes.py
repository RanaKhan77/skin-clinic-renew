"""Consultation notes fields with versions and the reviewed mark, typed until the voice pilot (F-09-T3;
task #81; Master PRD F-09-T04; PRD #78 req. 11; REQ-VOI-001 to REQ-VOI-004; BR-VOI-019 to BR-VOI-022;
AC-VOI-01, AC-VOI-02; tech spec #78 §Architecture typed notes, §Contracts notes routes, §Testing T3;
decision 11).

AC1 (AC-VOI-01) a save happens only on the explicit request, a stale draft is refused, the saved value stays
after reads; AC2 two saves of one field (two sessions) give one version and one ``stale_record``, two
fields saved side by side both succeed; AC3 the reviewed mark on the current version only, refused when
submitted or not the author, versions readable, text masked in the audit row, no audio setting read.
Every name, number and text is invented (inv#8).
"""

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.modules.access.models import AppUser
from app.modules.audit.models import AuditLog
from app.modules.audit.service import MASK
from app.modules.consultations import notes
from app.modules.consultations.models import Consultation, VoiceNote, VoiceNoteText
from app.modules.masters.models.doctors import Doctor, DoctorBranch
from app.modules.org.models import Branch, Organisation
from app.modules.patients.models import Patient, Visit
from app.modules.settings.catalogue import CATALOGUE
from app.modules.settings.registry import scan_setting_keys
from tests.appointments_support import error, ok
from tests.conftest import sign_in
from tests.consultations_support import BRANCH_HEADER, CONSULTATIONS, Scene, build, key
from tests.journeys_support import own_session, race

APP = Path(__file__).resolve().parents[1] / "app"
SECRET_NOTE = "Invented complaint Talvoryn rash 6142"  # clinical text: never in a log, error or audit row
FIELDS = ("complaints", "findings", "treatment_advised")


@pytest.fixture
def c(client, db, world) -> Scene:
    return build(client, db, world)


def _path(consultation_id: int, field: str) -> str:
    return f"{CONSULTATIONS}/{consultation_id}/notes/{field}"


def _save(
    c: Scene,
    consultation_id: int,
    field: str,
    text: Any,
    based_on: Any,
    headers: dict[str, str] | None = None,
    idem: dict[str, str] | None = None,
    **over: Any,
):
    return c.client.post(
        _path(consultation_id, field),
        json={"text": text, "based_on": based_on, **over},
        headers={**(headers or c.users["doctor"]), **(idem or key())},
    )


def _review(c: Scene, consultation_id: int, field: str, number: Any, headers: dict[str, str] | None = None):
    return c.client.post(
        f"{_path(consultation_id, field)}/review",
        json={"number": number},
        headers={**(headers or c.users["doctor"]), **key()},
    )


def _versions(c: Scene, consultation_id: int, field: str, headers: dict[str, str] | None = None):
    return c.client.get(f"{_path(consultation_id, field)}/versions", headers=headers or c.users["doctor"])


def _stored_texts(c: Scene, consultation_id: int, field: str) -> list[tuple[int, str]]:
    c.db.expire_all()
    return list(
        c.db.execute(
            select(VoiceNoteText.number, VoiceNoteText.text)
            .join(VoiceNote, VoiceNote.id == VoiceNoteText.voice_note_id)
            .where(VoiceNote.consultation_id == consultation_id, VoiceNote.field == field)
            .order_by(VoiceNoteText.number)
        ).all()
    )


def _set_status(c: Scene, consultation_id: int, status: str) -> None:
    admin_id = c.world.users["admin"].id  # read before the change: reading it may flush (autoflush)
    row = c.stored(consultation_id)
    row.status = status
    row.submitted_version = max(row.submitted_version, 1) if status != "draft" else row.submitted_version
    if status == "reopened":
        row.reopen_reason = "Invented reason"
        row.reopened_by = admin_id
        row.reopened_at = datetime.now(UTC)
    c.db.flush()


# --- Versions -----------------------------------------------------------------------------------------


def test_each_save_adds_the_next_version_and_the_versions_read_newest_first(c):
    made = c.started(c.visit(c.p1))
    for field in FIELDS:
        assert ok(_save(c, made["id"], field, f"Invented {field} one", 0), 201) == {
            "field": field,
            "number": 1,
        }
    assert ok(_save(c, made["id"], "complaints", "Invented complaints two", 1), 201)["number"] == 2
    assert ok(_save(c, made["id"], "complaints", "Invented complaints\nthree", 2), 201)["number"] == 3
    assert _stored_texts(c, made["id"], "complaints") == [
        (1, "Invented complaints one"),
        (2, "Invented complaints two"),
        (3, "Invented complaints\nthree"),
    ]
    read = ok(_versions(c, made["id"], "complaints"))
    assert read["field"] == "complaints"
    assert [v["number"] for v in read["versions"]] == [3, 2, 1]
    assert read["versions"][0]["text"] == "Invented complaints\nthree"
    assert {v["source"] for v in read["versions"]} == {"typed"}
    assert all(v["saved_at"] and v["saved_by"] for v in read["versions"])
    assert [v["number"] for v in ok(_versions(c, made["id"], "findings"))["versions"]] == [1]


def test_a_field_with_no_version_reads_empty(c):
    made = c.started(c.visit(c.p1))
    assert ok(_versions(c, made["id"], "treatment_advised")) == {"field": "treatment_advised", "versions": []}


def test_a_note_save_does_not_move_the_consultation_version(c):
    made = c.started(c.visit(c.p1))
    before = c.version(made["id"])
    ok(_save(c, made["id"], "findings", "Invented findings", 0), 201)
    assert c.version(made["id"]) == before


# --- AC1 (AC-VOI-01): only an explicit save writes; a stale draft is refused -------------------------


def test_a_stale_draft_is_refused_and_the_saved_value_stays(c):
    made = c.started(c.visit(c.p1))
    ok(_save(c, made["id"], "complaints", SECRET_NOTE, 0), 201)
    ok(_save(c, made["id"], "complaints", "Invented second text", 1), 201)
    stale = _save(c, made["id"], "complaints", "Invented draft from an old copy", 1)
    body = error(stale, 409, "stale_record")
    assert "old copy" not in stale.text
    assert body["field"] == "based_on"
    error(_save(c, made["id"], "complaints", "Invented draft ahead", 7), 409, "stale_record")
    error(_save(c, made["id"], "complaints", "Invented first again", 0), 409, "stale_record")
    assert _stored_texts(c, made["id"], "complaints")[-1] == (2, "Invented second text")


def test_reads_never_write_a_version(c):
    made = c.started(c.visit(c.p1))
    ok(_save(c, made["id"], "findings", "Invented saved value", 0), 201)
    for _ in range(3):
        ok(_versions(c, made["id"], "findings"))
        ok(c.get(made["id"]))
    assert _stored_texts(c, made["id"], "findings") == [(1, "Invented saved value")]
    assert _stored_texts(c, made["id"], "complaints") == []


def test_an_unchanged_text_is_refused(c):
    made = c.started(c.visit(c.p1))
    ok(_save(c, made["id"], "findings", "Invented same text", 0), 201)
    body = error(_save(c, made["id"], "findings", "Invented same text", 1), 422, "unchanged")
    assert body["field"] == "text"
    assert len(_stored_texts(c, made["id"], "findings")) == 1


def test_a_repeated_request_with_one_key_saves_once(c):
    made = c.started(c.visit(c.p1))
    idem = key()
    first = ok(_save(c, made["id"], "complaints", "Invented once", 0, idem=idem), 201)
    again = ok(_save(c, made["id"], "complaints", "Invented once", 0, idem=idem), 201)
    assert first == again
    assert len(_stored_texts(c, made["id"], "complaints")) == 1


@pytest.mark.parametrize(
    ("body", "status", "code", "field"),
    [
        ({"text": None, "based_on": 0}, 422, "required", "text"),
        ({"text": "   \n ", "based_on": 0}, 422, "required", "text"),
        ({"text": "Invented", "based_on": None}, 422, "required", "based_on"),
    ],
)
def test_a_text_and_the_version_it_is_based_on_are_required(c, body, status, code, field):
    made = c.started(c.visit(c.p1))
    r = c.client.post(_path(made["id"], "complaints"), json=body, headers={**c.users["doctor"], **key()})
    assert error(r, status, code)["field"] == field


def test_too_long_or_control_characters_are_refused_without_the_value(c):
    made = c.started(c.visit(c.p1))
    long = _save(c, made["id"], "complaints", "x" * 4001, 0)
    assert long.status_code == 422 and "xxxx" not in long.text
    bad = _save(c, made["id"], "complaints", f"{SECRET_NOTE}\x07", 0)
    assert bad.status_code == 422 and SECRET_NOTE not in bad.text
    assert ok(_save(c, made["id"], "complaints", "x" * 4000, 0), 201)["number"] == 1


def test_an_unknown_field_is_refused(c):
    made = c.started(c.visit(c.p1))
    assert error(_save(c, made["id"], "billing", "Invented", 0), 422, "invalid_value")["field"] == "field"
    error(_review(c, made["id"], "billing", 1), 422, "invalid_value")
    error(_versions(c, made["id"], "billing"), 422, "invalid_value")


# --- AC3: the reviewed mark ---------------------------------------------------------------------------


def test_a_save_may_carry_the_reviewed_mark(c):
    made = c.started(c.visit(c.p1))
    ok(_save(c, made["id"], "findings", "Invented reviewed text", 0, reviewed=True), 201)
    ok(_save(c, made["id"], "findings", "Invented unreviewed text", 1), 201)
    versions = ok(_versions(c, made["id"], "findings"))["versions"]
    assert [(v["number"], v["reviewed"]) for v in versions] == [(2, False), (1, True)]
    assert versions[1]["reviewed_by"] and versions[1]["reviewed_at"]
    assert versions[0]["reviewed_by"] is None and versions[0]["reviewed_at"] is None


def test_the_reviewed_mark_goes_on_the_current_version_only_and_never_changes_the_text(c):
    made = c.started(c.visit(c.p1))
    ok(_save(c, made["id"], "complaints", "Invented first", 0), 201)
    ok(_save(c, made["id"], "complaints", "Invented second", 1), 201)
    error(_review(c, made["id"], "complaints", 1), 409, "stale_record")
    error(_review(c, made["id"], "complaints", 3), 409, "stale_record")
    assert ok(_review(c, made["id"], "complaints", 2)) == {
        "field": "complaints",
        "number": 2,
        "reviewed": True,
    }
    versions = ok(_versions(c, made["id"], "complaints"))["versions"]
    assert [(v["number"], v["reviewed"]) for v in versions] == [(2, True), (1, False)]
    assert _stored_texts(c, made["id"], "complaints") == [(1, "Invented first"), (2, "Invented second")]
    ok(_review(c, made["id"], "complaints", 2))  # marked again: still one mark, no new version
    assert len(_stored_texts(c, made["id"], "complaints")) == 2


def test_a_field_with_no_version_cannot_be_marked(c):
    made = c.started(c.visit(c.p1))
    error(_review(c, made["id"], "findings", 1), 409, "stale_record")
    assert error(_review(c, made["id"], "findings", None), 422, "required")["field"] == "number"


# --- AC3: who may write ------------------------------------------------------------------------------


def test_a_submitted_consultation_refuses_saves_and_marks(c):
    made = c.started(c.visit(c.p1))
    ok(_save(c, made["id"], "complaints", "Invented before submit", 0), 201)
    _set_status(c, made["id"], "submitted")
    error(_save(c, made["id"], "complaints", "Invented after submit", 1), 409, "consultation_locked")
    error(_review(c, made["id"], "complaints", 1), 409, "consultation_locked")
    assert _stored_texts(c, made["id"], "complaints") == [(1, "Invented before submit")]


def test_a_reopened_consultation_takes_notes_from_its_author_and_amend_all(c):
    made = c.started(c.visit(c.p1))
    _set_status(c, made["id"], "reopened")
    ok(_save(c, made["id"], "findings", "Invented amended by the author", 0), 201)
    ok(_save(c, made["id"], "findings", "Invented amended by the administrator", 1, c.admin), 201)
    error(
        _save(c, made["id"], "findings", "Invented by another doctor", 2, c.users["doctor2"]),
        403,
        "not_your_patient",
    )


def test_only_the_author_saves_or_marks(c):
    made = c.started(c.visit(c.p1))
    ok(_save(c, made["id"], "complaints", "Invented by the author", 0), 201)
    _set_status(c, made["id"], "submitted")
    _set_status(c, made["id"], "reopened")  # readable by others; still only the author or amend_all edits
    other = c.users["doctor2"]
    error(_save(c, made["id"], "complaints", "Invented by doctor two", 1, other), 403, "not_your_patient")
    error(_review(c, made["id"], "complaints", 1, other), 403, "not_your_patient")
    for role in ("manager", "procedure_staff", "unlinked_doctor"):
        r = _save(c, made["id"], "complaints", "Invented by another", 1, c.users[role])
        assert r.status_code == 403, (role, r.text)
    for role in ("reception", "pharmacist"):
        error(_save(c, made["id"], "complaints", "Invented", 1, c.users[role]), 403, "forbidden")
        error(_versions(c, made["id"], "complaints", c.users[role]), 403, "forbidden")
    assert len(_stored_texts(c, made["id"], "complaints")) == 1


def test_versions_are_readable_by_other_readers_once_submitted(c):
    made = c.started(c.visit(c.p1))
    ok(_save(c, made["id"], "complaints", "Invented visible later", 0), 201)
    error(_versions(c, made["id"], "complaints", c.users["doctor2"]), 404, "not_found")
    # A real submit (F-09-T5, review #81 F1): other readers see the versions its snapshot names.
    from tests.test_consultation_content import _save as _save_content
    from tests.test_consultation_lifecycle import _submit

    ok(c.link(made["id"], c.journey(c.p1).id), 201)
    ok(_save_content(c, made["id"], {"follow_up": {"kind": "not_required"}}))
    ok(_submit(c, made["id"]), 201)
    for who in ("doctor2", "manager", "procedure_staff"):
        read = ok(_versions(c, made["id"], "complaints", c.users[who]))
        assert [v["text"] for v in read["versions"]] == ["Invented visible later"]


def test_another_organisations_or_branchs_consultation_is_not_found(c, other_world):
    made = c.started(c.visit(c.p1, branch=c.a2), {**c.users["doctor"], BRANCH_HEADER: str(c.a2.id)})
    ok(_save(c, made["id"], "complaints", "Invented at the second branch", 0), 201)
    _set_status(c, made["id"], "submitted")
    outsider = c.users["doctor2"]  # holds A1 only
    stranger = sign_in(c.client, other_world.users["admin"].username)
    for who in (outsider, stranger):
        error(_save(c, made["id"], "complaints", "Invented", 1, who), 404, "not_found")
        error(_review(c, made["id"], "complaints", 1, who), 404, "not_found")
        error(_versions(c, made["id"], "complaints", who), 404, "not_found")


# --- AC3: privacy and no audio -----------------------------------------------------------------------


def test_the_text_is_masked_in_the_audit_row_and_never_in_the_answer_or_the_log(c, caplog):
    made = c.started(c.visit(c.p1))
    with caplog.at_level(logging.DEBUG):
        r = _save(c, made["id"], "complaints", SECRET_NOTE, 0)
        answer = ok(r, 201)
        error(_save(c, made["id"], "complaints", SECRET_NOTE, 1), 422, "unchanged")
        error(_save(c, made["id"], "complaints", SECRET_NOTE, 0), 409, "stale_record")
    assert set(answer) == {"field", "number"}
    assert SECRET_NOTE not in r.text
    assert SECRET_NOTE not in caplog.text
    stored = c.db.scalar(
        select(VoiceNoteText)
        .join(VoiceNote, VoiceNote.id == VoiceNoteText.voice_note_id)
        .where(VoiceNote.consultation_id == made["id"])
    )
    assert stored is not None
    row = c.db.scalar(
        select(AuditLog).where(
            AuditLog.table_name == "voice_note_text",
            AuditLog.record_id == str(stored.id),
            AuditLog.action == "insert",
        )
    )
    assert row is not None and row.after["text"] == MASK
    assert SECRET_NOTE not in str(row.after)


def test_notes_are_typed_and_no_audio_setting_is_read():
    used = set(scan_setting_keys(APP))
    for name in ("consultation.speech_service", "consultation.keep_recordings"):
        assert name not in used, name
        assert CATALOGUE[name].stage == "later" and CATALOGUE[name].feature == "F-25"
    source = (APP / "modules" / "consultations" / "notes.py").read_text(encoding="utf-8")
    assert "speech_service" not in source and "keep_recordings" not in source
    assert "def save" in source and "rules.TYPED" in source


# --- AC2: two sessions ------------------------------------------------------------------------------


@dataclass
class Committed:
    actor: Actor
    consultation_id: int


@contextmanager
def _committed(engine) -> Iterator[Committed]:
    """An invented organisation, clinic branch, doctor, a user linked to the doctor, a patient, today's
    visit and its draft consultation, committed (audit off); everything removed afterwards."""
    with own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "NT" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Notes Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(
                organisation_id=org.id, code=code + "1", name="Invented Notes Branch", kind="clinic"
            )
            race_doctor = Doctor(organisation_id=org.id, name="Dr Invented Notewell")
            setup.add_all([branch, race_doctor])
            setup.flush()
            setup.add(DoctorBranch(organisation_id=org.id, branch_id=branch.id, doctor_id=race_doctor.id))
            user = AppUser(
                organisation_id=org.id,
                username=f"{code.lower()}.doc",
                full_name="Invented Notes User",
                doctor_id=race_doctor.id,
            )
            person = Patient(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_number=f"{code}P",
                full_name="Invented Notewell Person",
                mobile="+919000081811",
            )
            setup.add_all([user, person])
            setup.flush()
            visit = Visit(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_id=person.id,
                visit_number=f"{code}-OP1",
                visited_at=datetime.now(UTC),
                doctor_id=race_doctor.id,
            )
            setup.add(visit)
            setup.flush()
            row = Consultation(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_id=person.id,
                visit_id=visit.id,
                doctor_id=race_doctor.id,
                consulted_on=datetime.now(UTC).date(),
                status="draft",
                origin="clinic",
            )
            setup.add(row)
            setup.flush()
            actor = Actor(
                user_id=user.id,
                organisation_id=org.id,
                branch_ids=frozenset({branch.id}),
                all_branches=False,
                active_branch_id=branch.id,
                permissions=frozenset(PERMISSIONS),
            )
            setup.commit()
            yield Committed(actor, row.id)
        finally:
            setup.rollback()
            if org_id is not None:
                models = (
                    VoiceNoteText, VoiceNote, Consultation, Visit, Patient, AppUser, DoctorBranch, Doctor,
                    Branch,
                )  # fmt: skip
                for model in models:
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def _numbers(engine, consultation_id: int) -> dict[str, list[int]]:
    with own_session(engine) as check:
        rows = check.execute(
            select(VoiceNote.field, VoiceNoteText.number)
            .join(VoiceNote, VoiceNote.id == VoiceNoteText.voice_note_id)
            .where(VoiceNote.consultation_id == consultation_id)
            .order_by(VoiceNote.field, VoiceNoteText.number)
        ).all()
    found: dict[str, list[int]] = {}
    for field, number in rows:
        found.setdefault(field, []).append(number)
    return found


def test_two_saves_of_one_field_give_one_version_and_one_stale_record(engine):
    with _committed(engine) as cm:

        def save(text: str):
            def run(s: Session) -> Any:
                return notes.save(
                    s, cm.actor, cm.consultation_id, "complaints", notes.NoteIn(text=text, based_on=0)
                )

            return run

        first, second, waited, _ = race(engine, cm, save("Invented first copy"), save("Invented second copy"))
        assert (first, second) == ("ok", "stale_record")
        assert waited, "the second save did not wait for the first"
        assert _numbers(engine, cm.consultation_id) == {"complaints": [1]}


def test_two_fields_saved_side_by_side_both_succeed(engine):
    with _committed(engine) as cm:

        def save(field: str):
            def run(s: Session) -> Any:
                return notes.save(
                    s, cm.actor, cm.consultation_id, field, notes.NoteIn(text="Invented", based_on=0)
                )

            return run

        first, second, _, answer = race(engine, cm, save("complaints"), save("findings"))
        assert (first, second) == ("ok", "ok")
        assert answer == {"field": "findings", "number": 1}
        assert _numbers(engine, cm.consultation_id) == {"complaints": [1], "findings": [1]}


def test_each_notes_route_declares_its_one_rule():
    from tests.test_consultations import _routes, _rule

    found = {(method, path): route for method, path, route in _routes()}
    expected = {
        ("POST", "/consultations/{consultation_id}/notes/{field}"): "consultations.write",
        ("POST", "/consultations/{consultation_id}/notes/{field}/review"): "consultations.write",
        ("GET", "/consultations/{consultation_id}/notes/{field}/versions"): "consultations.view",
    }
    for (method, path), code in expected.items():
        assert (method, path) in found, (method, path)
        assert _rule(found[(method, path)]) == ("permission", code), (method, path)
