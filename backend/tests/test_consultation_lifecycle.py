"""Submit, lock, versions and reopen of a consultation (F-09-T4; task #82; Master PRD F-09-T03; PRD #78
req. 5, 10, 14; BR-CON-018; AC-CON-02; tech spec #78 §Architecture (submit, lock, reopen and versions;
Integrity, the lock order), §Contracts (submit and reopen routes), §Testing T4;
Open architecture decisions 1, 5, 7, 14).

AC1 (AC-CON-02) no submit without a journey while journeys are on; with journeys switched off a submit passes
with untagged items. AC2 (adversarial, rights) the author holding ``consultations.amend`` reopens their own
consultation with a reason and resubmits it as version 2; a reopen without a reason is 422; a user without
the amend right 403; another doctor holding ``consultations.amend`` 403; the administrator with
``amend_all`` allowed. AC3 reopen, edit and submit make version 2 while version 1 stays as it was, with who,
when and why; a submit locks (saves, notes and links refused). AC4 (adversarial, concurrency, two real
sessions) two submits and two reopens each give one result and one ``stale_record``; a note save racing a
submit either lands before the snapshot or is refused. AC5 an acted-on item's free-text edit across a reopen
lands in version n+1 only; its removal or identity change is still refused. Every name, number and text is
invented (inv#8).
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.modules.access.models import AppUser
from app.modules.audit.models import AuditLog
from app.modules.audit.service import MASK
from app.modules.consultations import lifecycle, notes
from app.modules.consultations.models import (
    Consultation,
    ConsultationJourney,
    ConsultationProcedure,
    ConsultationVersion,
    FollowUp,
    PrescriptionLine,
    VoiceNote,
    VoiceNoteText,
)
from app.modules.consultations.schemas import ReopenIn, VersionIn
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters.models.clinical import ClinicalField
from app.modules.masters.models.doctors import Doctor, DoctorBranch
from app.modules.masters.models.treatments import TreatmentCategory
from app.modules.org.models import Branch, Organisation
from app.modules.patients.models import Patient, Visit
from tests.appointments_support import close_patient, error, ok
from tests.consultations_support import BRANCH_HEADER, CONSULTATIONS, Scene, build, key
from tests.journeys_support import own_session, race
from tests.test_consultation_content import _active, _full, _masters, _resend, _save

REASON = "Invented: the dosage was written for the wrong week"
SECRET_REASON = "Invented reopen reason Brellanox 4471"  # clinical text: never in an audit row


@pytest.fixture
def c(client, db, world) -> Scene:
    return build(client, db, world)


# --- Helpers ------------------------------------------------------------------------------------------


def _submit(
    c: Scene, cid: int, headers: dict[str, str] | None = None, idem: dict[str, str] | None = None, **over: Any
):
    body = {"version": c.version(cid), **over}
    return c.client.post(
        f"{CONSULTATIONS}/{cid}/submit",
        json=body,
        headers={**(headers or c.users["doctor"]), **(idem or key())},
    )


def _reopen(c: Scene, cid: int, reason: Any = REASON, headers: dict[str, str] | None = None, **over: Any):
    body = {"version": c.version(cid), "reason": reason, **over}
    return c.client.post(
        f"{CONSULTATIONS}/{cid}/reopen", json=body, headers={**(headers or c.users["doctor"]), **key()}
    )


def _note(c: Scene, cid: int, field: str, text: str, based_on: int, headers: dict[str, str] | None = None):
    return c.client.post(
        f"{CONSULTATIONS}/{cid}/notes/{field}",
        json={"text": text, "based_on": based_on},
        headers={**(headers or c.users["doctor"]), **key()},
    )


def _versions(c: Scene, cid: int) -> list[ConsultationVersion]:
    c.db.expire_all()
    return list(
        c.db.scalars(
            select(ConsultationVersion)
            .where(ConsultationVersion.consultation_id == cid)
            .order_by(ConsultationVersion.number)
        )
    )


def _user_id(c: Scene, doctor: Doctor) -> int:
    found = c.db.scalar(select(AppUser.id).where(AppUser.doctor_id == doctor.id))
    assert found is not None
    return found


def _ready(c: Scene) -> tuple[int, TreatmentJourney]:
    """A started consultation with one Active journey linked and the follow-up decided (not required)."""
    cid = c.started(c.visit(c.p1))["id"]
    journey = c.journey(c.p1)
    ok(c.link(cid, journey.id), 201)
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}}))
    return cid, journey


def _submitted(c: Scene) -> tuple[int, TreatmentJourney]:
    cid, journey = _ready(c)
    ok(_submit(c, cid), 201)
    return cid, journey


# --- AC1: what a submit needs (AC-CON-02, decisions 5 and 7) -----------------------------------------


def test_a_submit_without_a_journey_is_refused(c):
    cid = c.started(c.visit(c.p1))["id"]
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}}))
    found = error(_submit(c, cid), 422, "journey_required")
    assert found["field"] == "journeys"
    row = c.stored(cid)
    assert (row.status, row.submitted_version) == ("draft", 0)
    assert _versions(c, cid) == []


def test_with_journeys_switched_off_a_submit_passes_with_untagged_items(c, set_setting):
    m = _masters(c)
    cid = c.started(c.visit(c.p1))["id"]
    set_setting("journeys.enabled", False, organisation_id=c.org, branch_id=c.a1.id)
    body = {
        "diagnoses": [{"diagnosis_keyword_id": m.keyword.id}],
        "procedures": [{"procedure_master_id": m.procedure.id}],
        "prescription": {"lines": [{"medicine_id": m.medicine.id}]},
        "investigations": [{"investigation_id": m.investigation.id}],
        "follow_up": {"kind": "interval", "interval_count": 2, "interval_unit": "weeks"},
    }
    ok(_save(c, cid, body))
    answer = ok(_submit(c, cid), 201)
    assert answer["number"] == 1
    (version,) = _versions(c, cid)
    snap = version.snapshot
    assert snap["journeys"] == []
    for part in ("diagnoses", "procedures", "investigations"):
        assert [item["journey_id"] for item in snap[part]] == [None], part
    assert [line["journey_id"] for line in snap["prescription"]["lines"]] == [None]
    assert snap["follow_up"]["journey_id"] is None and snap["follow_up"]["kind"] == "interval"


def test_a_submit_needs_the_follow_up_decision_and_the_required_vitals(c):
    required = ClinicalField(
        organisation_id=c.org, label="Invented blood pressure", field_type="text", required=True
    )
    c.db.add(required)
    c.db.flush()
    cid = c.started(c.visit(c.p1))["id"]
    ok(c.link(cid, c.journey(c.p1).id), 201)
    found = error(_submit(c, cid), 422, "follow_up_required")
    assert found["field"] == "follow_up"
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}}))
    found = error(_submit(c, cid), 422, "required")
    assert found["field"] == f"vitals.{required.id}"
    ok(
        _save(
            c,
            cid,
            {
                "follow_up": {"kind": "not_required"},
                "vitals": [{"clinical_field_id": required.id, "value_text": "Invented 120/80"}],
            },
        )
    )
    assert ok(_submit(c, cid), 201)["number"] == 1


# --- AC3: the submit locks and records a version ------------------------------------------------------


def test_a_submit_locks_and_records_version_1_with_every_item_label_and_note_number(c):
    m = _masters(c)
    cid = c.started(c.visit(c.p1))["id"]
    journey = c.journey(c.p1)
    ok(c.link(cid, journey.id), 201)
    consulted_on = c.stored(cid).consulted_on
    ok(_save(c, cid, _full(m, journey.id, consulted_on)))
    ok(_note(c, cid, "complaints", "Invented itch", 0), 201)
    ok(_note(c, cid, "complaints", "Invented itch, worse at night", 1), 201)
    ok(_note(c, cid, "findings", "Invented papules on the cheek", 0), 201)
    before = c.version(cid)

    answer = ok(_submit(c, cid), 201)
    assert answer["id"] == cid and answer["number"] == 1
    assert set(answer) <= {"id", "number", "status", "version"}  # no clinical text in the stored answer
    row = c.stored(cid)
    assert (row.status, row.submitted_version) == ("submitted", 1)
    assert row.version > before
    (version,) = _versions(c, cid)
    assert version.number == 1
    assert version.submitted_by == _user_id(c, c.d1) and version.submitted_at is not None
    assert (version.reopen_reason, version.reopened_by, version.reopened_at) == (None, None, None)
    assert version.branch_id == c.a1.id

    snap = version.snapshot
    assert snap["schema"] == 1
    assert snap["consultation"]["id"] == cid and snap["consultation"]["doctor"] == c.d1.name
    assert snap["consultation"]["consulted_on"] == consulted_on.isoformat()
    assert snap["consultation"]["billing_comment"] == "Invented: collect the laser deposit"
    assert snap["consultation"]["allergies"] == "Invented: none known"
    assert snap["journeys"] == [
        {"journey_id": journey.id, "label": c.treatment.name, "doctor": c.d1.name, "started_here": False}
    ]
    vitals = {v["clinical_field_id"]: v for v in snap["vitals"]}
    assert vitals[m.weight.id]["label"] == m.weight.label and vitals[m.weight.id]["unit"] == "kg"
    assert vitals[m.weight.id]["value_number"] == "72.500"
    assert vitals[m.skin.id]["value_text"] == "Invented oily"
    assert [(d["keyword"], d["text"], d["journey_id"]) for d in snap["diagnoses"]] == [
        (m.keyword.name, "Invented mild", journey.id),
        (None, "Invented free-text diagnosis", journey.id),
    ]
    (procedure,) = snap["procedures"]
    (live_procedure,) = _active(c, ConsultationProcedure, cid)
    assert procedure["id"] == live_procedure.id
    assert procedure["procedure"] == m.procedure.name and procedure["planned_sessions"] == 4
    assert procedure["instructions"] == "Invented: avoid sun for a week"
    assert procedure["planned_on"] == (consulted_on + timedelta(days=7)).isoformat()
    assert procedure["planned_time"] == "10:30:00"
    assert snap["prescription"]["text"] == "Invented prescription text"
    (line,) = snap["prescription"]["lines"]
    assert (line["medicine"], line["unit"], line["dosage"], line["days"], line["remarks"]) == (
        m.medicine.name, m.unit2.name, "Invented once at night", 10, "Invented after food",
    )  # fmt: skip
    (investigation,) = snap["investigations"]
    assert (
        investigation["investigation"] == m.investigation.name and investigation["journey_id"] == journey.id
    )
    assert snap["follow_up"]["kind"] == "date" and snap["follow_up"]["journey_id"] == journey.id
    # Note texts are referenced by number; a field with no version is left out (review finding F2).
    assert snap["notes"] == {"complaints": 2, "findings": 1}
    assert "Invented itch" not in str(snap)

    # Locked: a save, a note, a link, a second submit are refused.
    error(_save(c, cid, _resend(c, cid)), 409, "consultation_locked")
    error(_note(c, cid, "complaints", "Invented later text", 2), 409, "consultation_locked")
    error(c.link(cid, c.journey(c.p1).id), 409, "consultation_locked")
    error(_submit(c, cid), 409, "consultation_locked")
    assert len(_versions(c, cid)) == 1


def test_a_repeated_submit_with_one_key_submits_once(c):
    cid, _ = _ready(c)
    idem, version = key(), c.version(cid)
    first = ok(_submit(c, cid, idem=idem, version=version), 201)
    again = _submit(c, cid, idem=idem, version=version)
    assert again.status_code == 201 and again.json() == first
    assert again.headers.get("Idempotent-Replay") == "true"
    assert len(_versions(c, cid)) == 1


def test_a_stale_or_missing_version_is_refused_on_submit_and_reopen(c):
    cid, _ = _ready(c)
    error(_submit(c, cid, version=c.version(cid) - 1), 409, "stale_record")
    error(_submit(c, cid, version=None), 422, "version_required")
    assert _versions(c, cid) == []
    ok(_submit(c, cid), 201)
    error(_reopen(c, cid, version=c.version(cid) - 1), 409, "stale_record")
    error(_reopen(c, cid, version=None), 422, "version_required")
    assert c.stored(cid).status == "submitted"


def test_only_the_author_submits(c):
    cid, _ = _ready(c)
    error(_submit(c, cid, c.users["doctor2"]), 404, "not_found")  # another doctor's draft is not visible
    error(_submit(c, cid, c.users["unlinked_doctor"]), 404, "not_found")
    for role in ("reception", "pharmacist", "manager", "procedure_staff"):
        error(_submit(c, cid, c.users[role]), 403, "forbidden")
    assert c.stored(cid).status == "draft"


def test_a_closed_patients_consultation_refuses_a_submit(c):
    cid, _ = _ready(c)
    close_patient(c.db, c.p1, c.p2, c.world.users["admin"].id)
    error(_submit(c, cid), 409, "patient_closed")
    assert _versions(c, cid) == []


# --- AC2: reopen rights (decision 1) -------------------------------------------------------------------


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_a_reopen_without_a_reason_is_refused(c, reason):
    cid, _ = _submitted(c)
    found = error(_reopen(c, cid, reason), 422, "required")
    assert found["field"] == "reason"
    assert c.stored(cid).status == "submitted"


def test_a_too_long_reason_is_refused_without_repeating_it(c):
    cid, _ = _submitted(c)
    r = _reopen(c, cid, SECRET_REASON + "x" * 500)
    assert r.status_code == 422, r.text
    assert SECRET_REASON not in r.text
    assert c.stored(cid).status == "submitted"


def test_the_author_with_amend_reopens_with_a_reason_and_resubmits_as_version_2(c):
    cid, journey = _submitted(c)
    (v1,) = _versions(c, cid)
    v1_snapshot, v1_at = dict(v1.snapshot), v1.submitted_at

    answer = ok(_reopen(c, cid))
    assert answer["id"] == cid and answer["status"] == "reopened"
    row = c.stored(cid)
    author = _user_id(c, c.d1)
    assert (row.status, row.reopen_reason, row.reopened_by) == ("reopened", REASON, author)
    assert row.reopened_at is not None
    assert ok(c.get(cid))["consultation"]["can"]["edit"] is True

    ok(
        _save(
            c,
            cid,
            {
                "follow_up": {"kind": "not_required"},
                "diagnoses": [{"text": "Invented second look", "journey_id": journey.id}],
            },
        )
    )
    assert ok(_submit(c, cid), 201)["number"] == 2

    row = c.stored(cid)
    assert (row.status, row.submitted_version) == ("submitted", 2)
    assert (row.reopen_reason, row.reopened_by, row.reopened_at) == (None, None, None)
    v1_again, v2 = _versions(c, cid)
    assert v1_again.id == v1.id and v1_again.snapshot == v1_snapshot and v1_again.submitted_at == v1_at
    assert (v1_again.reopen_reason, v1_again.reopened_by) == (None, None)
    assert v2.number == 2 and v2.submitted_by == author
    assert (v2.reopen_reason, v2.reopened_by) == (REASON, author) and v2.reopened_at is not None
    assert v1_snapshot["diagnoses"] == []
    assert [d["text"] for d in v2.snapshot["diagnoses"]] == ["Invented second look"]


def test_a_reopen_by_a_user_without_the_amend_right_is_refused(c):
    cid, _ = _submitted(c)
    for role in ("manager", "procedure_staff", "reception", "pharmacist"):
        error(_reopen(c, cid, headers=c.users[role]), 403, "forbidden")
    # Another doctor and a doctor user with no linked doctor hold consultations.amend, but are not the author.
    for who in ("doctor2", "unlinked_doctor"):
        error(_reopen(c, cid, headers=c.users[who]), 403, "amend_not_allowed")
    row = c.stored(cid)
    assert (row.status, row.reopen_reason) == ("submitted", None)


def test_the_administrator_with_amend_all_reopens_edits_and_resubmits(c):
    cid, journey = _submitted(c)
    ok(_reopen(c, cid, "Invented: corrected by the administrator", headers=c.admin))
    admin = c.world.users["admin"].id
    assert c.stored(cid).reopened_by == admin
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}, "allergies": "Invented: none"}, headers=c.admin))
    assert ok(_submit(c, cid, c.admin), 201)["number"] == 2
    _, v2 = _versions(c, cid)
    assert (v2.submitted_by, v2.reopened_by) == (admin, admin)
    assert v2.reopen_reason == "Invented: corrected by the administrator"


def test_only_a_submitted_consultation_is_reopened(c):
    cid, _ = _ready(c)
    error(_reopen(c, cid), 409, "consultation_not_submitted")
    ok(_submit(c, cid), 201)
    ok(_reopen(c, cid))
    error(_reopen(c, cid), 409, "consultation_not_submitted")
    assert c.stored(cid).reopen_reason == REASON


def test_another_branchs_consultation_is_not_found_for_submit_and_reopen(c):
    a2 = {**c.users["doctor"], BRANCH_HEADER: str(c.a2.id)}
    cid = c.started(c.visit(c.p1, branch=c.a2), a2)["id"]
    ok(c.link(cid, c.journey(c.p1, branch=c.a2).id, a2), 201)
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}}, a2))
    outsider = c.users["doctor2"]  # holds A1 only
    error(_submit(c, cid, outsider), 404, "not_found")
    ok(_submit(c, cid, a2), 201)
    error(_reopen(c, cid, headers=outsider), 404, "not_found")


def test_the_reason_and_the_snapshot_are_masked_in_the_audit_rows(c):
    cid, journey = _ready(c)
    ok(
        _save(
            c,
            cid,
            {
                "follow_up": {"kind": "not_required"},
                "diagnoses": [{"text": SECRET_REASON, "journey_id": journey.id}],
            },
        )
    )
    ok(_submit(c, cid), 201)
    ok(_reopen(c, cid, SECRET_REASON))
    ok(_submit(c, cid), 201)
    for table, column in (
        ("consultation_version", "snapshot"),
        ("consultation_version", "reopen_reason"),
        ("consultation", "reopen_reason"),
    ):
        rows = c.db.scalars(select(AuditLog).where(AuditLog.table_name == table)).all()
        assert rows, table
        for audit in rows:
            assert SECRET_REASON not in str(audit.after) and SECRET_REASON not in str(audit.before), table
        assert any(a.after and a.after.get(column) == MASK for a in rows), (table, column)


def test_submit_and_reopen_declare_their_one_rule():
    from tests.test_consultations import _routes, _rule

    found = {(method, path): route for method, path, route in _routes()}
    submit = found[("POST", "/consultations/{consultation_id}/submit")]
    reopen = found[("POST", "/consultations/{consultation_id}/reopen")]
    assert _rule(submit) == ("permission", "consultations.write")
    assert _rule(reopen) == ("any_permission", ("consultations.amend", "consultations.amend_all"))
    assert not any(method == "DELETE" for method, _ in found)


# --- AC5: the acted-on rule across a reopen (decision 14) ----------------------------------------------


def test_an_acted_on_items_text_edit_across_a_reopen_lands_in_the_next_version_only(c):
    m = _masters(c)
    cid = c.started(c.visit(c.p1))["id"]
    journey, other = c.journey(c.p1), c.journey(c.p1)
    ok(c.link(cid, journey.id), 201)
    ok(c.link(cid, other.id), 201)
    ok(_save(c, cid, _full(m, journey.id, c.stored(cid).consulted_on)))
    ok(_submit(c, cid), 201)
    (procedure,) = _active(c, ConsultationProcedure, cid)
    (line,) = _active(c, PrescriptionLine, cid)
    for row in (procedure, line):  # F-12 confirms, F-15 dispenses: marked by the test
        row.acted_on_at, row.acted_on_kind = datetime.now(UTC), "confirmed"
    c.db.flush()
    ok(_reopen(c, cid))

    body = _resend(c, cid)
    body["procedures"] = []
    error(_save(c, cid, body), 409, "item_acted_on")
    body = _resend(c, cid)
    body["prescription"]["lines"][0]["medicine_id"] = m.medicine2.id
    assert error(_save(c, cid, body), 409, "item_acted_on")["field"] == "medicine_id"
    body = _resend(c, cid)
    body["procedures"][0]["journey_id"] = other.id
    assert error(_save(c, cid, body), 409, "item_acted_on")["field"] == "journey_id"

    body = _resend(c, cid)
    body["procedures"][0]["instructions"] = "Invented revised instructions"
    body["prescription"]["lines"][0]["remarks"] = "Invented revised remarks"
    ok(_save(c, cid, body))
    assert ok(_submit(c, cid), 201)["number"] == 2

    v1, v2 = _versions(c, cid)
    assert v1.snapshot["procedures"][0]["instructions"] == "Invented: avoid sun for a week"
    assert v1.snapshot["prescription"]["lines"][0]["remarks"] == "Invented after food"
    assert v1.snapshot["procedures"][0]["acted_on_at"] is None
    assert v2.snapshot["procedures"][0]["instructions"] == "Invented revised instructions"
    assert v2.snapshot["prescription"]["lines"][0]["remarks"] == "Invented revised remarks"
    assert v2.snapshot["procedures"][0]["id"] == v1.snapshot["procedures"][0]["id"] == procedure.id
    assert v2.snapshot["procedures"][0]["acted_on_kind"] == "confirmed"
    assert v2.snapshot["prescription"]["lines"][0]["medicine_id"] == m.medicine.id


# --- AC4: two real sessions ----------------------------------------------------------------------------


@dataclass
class Committed:
    actor: Actor
    consultation_id: int


@contextmanager
def _committed(engine, *, status: str = "draft") -> Iterator[Committed]:
    """An invented organisation, clinic branch, doctor, a user linked to the doctor, a patient, today's visit,
    an Active journey and a consultation linked to it with the follow-up decided, committed (audit off);
    everything removed afterwards."""
    with own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "LC" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Lifecycle Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(
                organisation_id=org.id, code=code + "1", name="Invented Lifecycle Branch", kind="clinic"
            )
            race_doctor = Doctor(organisation_id=org.id, name="Dr Invented Racewell")
            category = TreatmentCategory(organisation_id=org.id, name="Invented Race Care")
            setup.add_all([branch, race_doctor, category])
            setup.flush()
            setup.add(DoctorBranch(organisation_id=org.id, branch_id=branch.id, doctor_id=race_doctor.id))
            user = AppUser(
                organisation_id=org.id,
                username=f"{code.lower()}.doc",
                full_name="Invented Lifecycle User",
                doctor_id=race_doctor.id,
            )
            person = Patient(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_number=f"{code}P",
                full_name="Invented Racewell Person",
                mobile="+919000081911",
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
            journey = TreatmentJourney(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_id=person.id,
                treatment_category_id=category.id,
                doctor_id=race_doctor.id,
                start_date=datetime.now(UTC).date(),
                status="active",
                origin="patient",
            )
            setup.add_all([visit, journey])
            setup.flush()
            row = Consultation(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_id=person.id,
                visit_id=visit.id,
                doctor_id=race_doctor.id,
                consulted_on=datetime.now(UTC).date(),
                status=status,
                submitted_version=1 if status == "submitted" else 0,
                origin="clinic",
            )
            setup.add(row)
            setup.flush()
            setup.add_all(
                [
                    ConsultationJourney(
                        organisation_id=org.id,
                        branch_id=branch.id,
                        consultation_id=row.id,
                        journey_id=journey.id,
                    ),
                    FollowUp(
                        organisation_id=org.id,
                        branch_id=branch.id,
                        consultation_id=row.id,
                        patient_id=person.id,
                        kind="not_required",
                    ),
                ]
            )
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
                    VoiceNoteText, VoiceNote, ConsultationVersion, FollowUp, ConsultationJourney,
                    Consultation, TreatmentJourney, Visit, Patient, AppUser, DoctorBranch, Doctor,
                    TreatmentCategory, Branch,
                )  # fmt: skip
                for model in models:
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def _state(engine, consultation_id: int) -> tuple[str, int, list[int], dict[str, Any] | None]:
    """The consultation's status, its ``version``, its version numbers and the last snapshot."""
    with own_session(engine) as check:
        row = check.get(Consultation, consultation_id)
        assert row is not None
        versions = list(
            check.scalars(
                select(ConsultationVersion)
                .where(ConsultationVersion.consultation_id == consultation_id)
                .order_by(ConsultationVersion.number)
            )
        )
        return (
            row.status,
            row.version,
            [v.number for v in versions],
            versions[-1].snapshot if versions else None,
        )


def test_two_simultaneous_submits_give_one_version_and_one_stale_record(engine):
    with _committed(engine) as cm:
        _, version, _, _ = _state(engine, cm.consultation_id)

        def submit(s: Session) -> Any:
            return lifecycle.submit(s, cm.actor, cm.consultation_id, VersionIn(version=version))

        first, second, waited, _ = race(engine, cm, submit, submit)
        assert (first, second) == ("ok", "stale_record")
        assert waited, "the second submit did not wait for the first"
        status, _, numbers, _ = _state(engine, cm.consultation_id)
        assert (status, numbers) == ("submitted", [1])


def test_two_simultaneous_reopens_give_one_reopen_and_one_stale_record(engine):
    with _committed(engine, status="submitted") as cm:
        _, version, _, _ = _state(engine, cm.consultation_id)

        def reopen(reason: str):
            def run(s: Session) -> Any:
                return lifecycle.reopen(
                    s, cm.actor, cm.consultation_id, ReopenIn(version=version, reason=reason)
                )

            return run

        first, second, waited, _ = race(
            engine, cm, reopen("Invented first reason"), reopen("Invented second reason")
        )
        assert (first, second) == ("ok", "stale_record")
        assert waited, "the second reopen did not wait for the first"
        with own_session(engine) as check:
            row = check.get(Consultation, cm.consultation_id)
            assert row is not None and (row.status, row.reopen_reason) == (
                "reopened",
                "Invented first reason",
            )


def test_a_note_saved_before_a_racing_submit_lands_in_its_snapshot(engine):
    with _committed(engine) as cm:
        _, version, _, _ = _state(engine, cm.consultation_id)

        def save(s: Session) -> Any:
            return notes.save(
                s, cm.actor, cm.consultation_id, "complaints", notes.NoteIn(text="Invented", based_on=0)
            )

        def submit(s: Session) -> Any:
            return lifecycle.submit(s, cm.actor, cm.consultation_id, VersionIn(version=version))

        first, second, waited, _ = race(engine, cm, save, submit)
        assert (first, second) == ("ok", "ok")
        assert waited, "the submit did not wait for the note save"
        status, _, numbers, snapshot = _state(engine, cm.consultation_id)
        assert (status, numbers) == ("submitted", [1])
        assert snapshot is not None and snapshot["notes"] == {"complaints": 1}


def test_a_note_save_racing_a_submit_that_came_first_is_refused(engine):
    with _committed(engine) as cm:
        _, version, _, _ = _state(engine, cm.consultation_id)

        def submit(s: Session) -> Any:
            return lifecycle.submit(s, cm.actor, cm.consultation_id, VersionIn(version=version))

        def save(s: Session) -> Any:
            return notes.save(
                s, cm.actor, cm.consultation_id, "complaints", notes.NoteIn(text="Invented", based_on=0)
            )

        first, second, waited, _ = race(engine, cm, submit, save)
        assert (first, second) == ("ok", "consultation_locked")
        assert waited, "the note save did not wait for the submit"
        status, _, numbers, snapshot = _state(engine, cm.consultation_id)
        assert (status, numbers) == ("submitted", [1])
        assert snapshot is not None and snapshot["notes"] == {}
        with own_session(engine) as check:
            assert (
                check.scalars(
                    select(VoiceNoteText.id)
                    .join(VoiceNote)
                    .where(VoiceNote.consultation_id == cm.consultation_id)
                ).all()
                == []
            )
