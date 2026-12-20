"""The consultation's whole-draft save, its options and the medicine search (F-09-T2; task #80; Master PRD
F-09-T02; PRD #78 req. 4 to 9; REQ-CON-003, 005, 006, 007, 009, 010; VR-023 to VR-031; BR-CON-016; tech spec
#78 §Architecture (whole-draft save, acted-on rule), §Contracts, §Testing T2; Open architecture decisions
5, 7, 8, 14).

AC1 every part saves and reads back as stored; the follow-up interval converts on the branch's date;
tagging holds. AC2 (adversarial, decision 14) an acted-on item is never removed and its identity fields
never change; its free-text fields may; new items can be added. AC3 (adversarial) a stale ``version``,
a submitted consultation, another doctor and inactive master values are refused. AC4 every free-text
column is masked in the audit row and no typed value reaches an error body or the log. Every name,
number and text is invented (inv#8).
"""

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select

from app.modules.audit.models import AuditLog
from app.modules.audit.service import MASK
from app.modules.consultations import rules
from app.modules.consultations.models import (
    ConsultationDiagnosis,
    ConsultationProcedure,
    ConsultationVital,
    FollowUp,
    InvestigationOrder,
    Prescription,
    PrescriptionLine,
)
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters.models.clinical import ClinicalField, DiagnosisKeyword, Investigation
from app.modules.masters.models.pharmacy import Medicine, Unit
from app.modules.masters.models.treatments import ProcedureMaster
from tests.appointments_support import close_patient, error, ok
from tests.consultations_support import CONSULTATIONS, Scene, build, key

SECRET = "Invented clinical text Quorvane 7713"  # never in a log, an error body or an audit row


@pytest.fixture
def c(client, db, world) -> Scene:
    return build(client, db, world)


@dataclass
class Masters:
    weight: ClinicalField  # number
    skin: ClinicalField  # text
    keyword: DiagnosisKeyword
    keyword2: DiagnosisKeyword
    investigation: Investigation
    investigation2: Investigation
    unit: Unit
    unit2: Unit
    medicine: Medicine  # sale unit, default dosage and days
    medicine2: Medicine
    procedure: ProcedureMaster  # default sessions 6
    procedure2: ProcedureMaster


def _masters(c: Scene, org: int | None = None, tag: str = "") -> Masters:
    org = org or c.org
    db = c.db
    weight = ClinicalField(organisation_id=org, label=f"Invented weight{tag}", unit="kg", field_type="number")
    skin = ClinicalField(organisation_id=org, label=f"Invented skin type{tag}", field_type="text")
    keyword = DiagnosisKeyword(organisation_id=org, name=f"Invented dermatitis{tag}")
    keyword2 = DiagnosisKeyword(organisation_id=org, name=f"Invented alopecia{tag}")
    investigation = Investigation(organisation_id=org, name=f"Invented skin swab{tag}")
    investigation2 = Investigation(organisation_id=org, name=f"Invented thyroid panel{tag}")
    unit = Unit(organisation_id=org, name=f"Invented tube{tag}")
    unit2 = Unit(organisation_id=org, name=f"Invented strip{tag}")
    db.add_all([weight, skin, keyword, keyword2, investigation, investigation2, unit, unit2])
    db.flush()
    medicine = Medicine(
        organisation_id=org,
        item_code=f"INV-M1{tag}",
        name=f"Invented Calmora cream{tag}",
        sale_unit_id=unit.id,
        default_dosage="Apply twice a day",
        default_days=14,
    )
    medicine2 = Medicine(organisation_id=org, item_code=f"INV-M2{tag}", name=f"Invented Zentrel tablet{tag}")
    procedure = ProcedureMaster(
        organisation_id=org, name=f"Invented Laser Clear{tag}", clinical_type="cosmetic", default_sessions=6
    )
    procedure2 = ProcedureMaster(
        organisation_id=org, name=f"Invented Hydra Facial{tag}", clinical_type="cosmetic"
    )
    db.add_all([medicine, medicine2, procedure, procedure2])
    db.flush()
    return Masters(
        weight, skin, keyword, keyword2, investigation, investigation2, unit, unit2, medicine, medicine2,
        procedure, procedure2,
    )  # fmt: skip


def _save(c: Scene, cid: int, body: dict[str, Any], headers: dict[str, str] | None = None, **over: Any):
    payload = {"version": c.version(cid), **body, **over}
    return c.client.put(
        f"{CONSULTATIONS}/{cid}", json=payload, headers={**(headers or c.users["doctor"]), **key()}
    )


def _active(c: Scene, model: Any, cid: int) -> list[Any]:
    c.db.expire_all()
    if model is PrescriptionLine:
        query = select(PrescriptionLine).join(Prescription).where(Prescription.consultation_id == cid)
    else:
        query = select(model).where(model.consultation_id == cid)
    return list(c.db.scalars(query.where(model.is_active.is_(True)).order_by(model.id)))


def _all(c: Scene, model: Any, cid: int) -> list[Any]:
    c.db.expire_all()
    if model is PrescriptionLine:
        query = select(PrescriptionLine).join(Prescription).where(Prescription.consultation_id == cid)
    else:
        query = select(model).where(model.consultation_id == cid)
    return list(c.db.scalars(query.order_by(model.id)))


def _ready(c: Scene, *, journeys: int = 1) -> tuple[int, list[TreatmentJourney]]:
    """A started consultation of today's visit with ``journeys`` Active journeys linked."""
    made = c.started(c.visit(c.p1))
    linked = []
    for _ in range(journeys):
        journey = c.journey(c.p1)
        ok(c.link(made["id"], journey.id), 201)
        linked.append(journey)
    return made["id"], linked


def _full(m: Masters, j: int, consulted_on: date) -> dict[str, Any]:
    return {
        "vitals": [
            {"clinical_field_id": m.weight.id, "value_number": "72.5"},
            {"clinical_field_id": m.skin.id, "value_text": "Invented oily"},
        ],
        "diagnoses": [
            {"diagnosis_keyword_id": m.keyword.id, "text": "Invented mild", "journey_id": j},
            {"text": "Invented free-text diagnosis", "journey_id": j},
        ],
        "procedures": [
            {
                "procedure_master_id": m.procedure.id,
                "journey_id": j,
                "instructions": "Invented: avoid sun for a week",
                "planned_sessions": 4,
                "planned_on": (consulted_on + timedelta(days=7)).isoformat(),
                "planned_time": "10:30:00",
            }
        ],
        "prescription": {
            "text": "Invented prescription text",
            "lines": [
                {
                    "medicine_id": m.medicine.id,
                    "journey_id": j,
                    "unit_id": m.unit2.id,
                    "dosage": "Invented once at night",
                    "days": 10,
                    "remarks": "Invented after food",
                }
            ],
        },
        "investigations": [
            {"investigation_id": m.investigation.id, "journey_id": j, "remarks": "Invented fasting"}
        ],
        "follow_up": {
            "kind": "date",
            "due_on": (consulted_on + timedelta(days=30)).isoformat(),
            "journey_id": j,
        },
        "billing_comment": "Invented: collect the laser deposit",
        "allergies": "Invented: none known",
    }


# --- AC1: every part saves and reads back as stored --------------------------------------------------


def test_every_part_saves_and_reads_back_as_stored(c):
    m = _masters(c)
    cid, (j,) = _ready(c)
    consulted_on = c.stored(cid).consulted_on
    before = c.version(cid)
    answer = ok(_save(c, cid, _full(m, j.id, consulted_on)))
    assert set(answer) == {"id", "version"}
    assert answer["id"] == cid and answer["version"] == c.version(cid) > before

    vitals = {v.clinical_field_id: v for v in _active(c, ConsultationVital, cid)}
    assert vitals[m.weight.id].value_number == Decimal("72.5") and vitals[m.weight.id].value_text is None
    assert vitals[m.skin.id].value_text == "Invented oily" and vitals[m.skin.id].value_number is None
    diagnoses = _active(c, ConsultationDiagnosis, cid)
    assert [(d.diagnosis_keyword_id, d.text, d.journey_id) for d in diagnoses] == [
        (m.keyword.id, "Invented mild", j.id),
        (None, "Invented free-text diagnosis", j.id),
    ]
    (procedure,) = _active(c, ConsultationProcedure, cid)
    assert (
        procedure.procedure_master_id,
        procedure.journey_id,
        procedure.instructions,
        procedure.planned_sessions,
        procedure.planned_on,
        procedure.planned_time,
    ) == (
        m.procedure.id,
        j.id,
        "Invented: avoid sun for a week",
        4,
        consulted_on + timedelta(days=7),
        time(10, 30),
    )
    (prescription,) = _active(c, Prescription, cid)
    assert prescription.text == "Invented prescription text" and prescription.patient_id == c.p1.id
    (line,) = _active(c, PrescriptionLine, cid)
    assert (line.medicine_id, line.journey_id, line.unit_id, line.dosage, line.days, line.remarks) == (
        m.medicine.id, j.id, m.unit2.id, "Invented once at night", 10, "Invented after food"
    )  # fmt: skip
    (investigation,) = _active(c, InvestigationOrder, cid)
    assert (investigation.investigation_id, investigation.journey_id, investigation.remarks) == (
        m.investigation.id, j.id, "Invented fasting"
    )  # fmt: skip
    (follow_up,) = _active(c, FollowUp, cid)
    assert (follow_up.kind, follow_up.due_on, follow_up.journey_id, follow_up.patient_id) == (
        "date", consulted_on + timedelta(days=30), j.id, c.p1.id
    )  # fmt: skip
    row = c.stored(cid)
    assert row.billing_comment == "Invented: collect the laser deposit"
    assert row.allergies == "Invented: none known"
    for model in (
        ConsultationVital,
        ConsultationDiagnosis,
        ConsultationProcedure,
        InvestigationOrder,
        FollowUp,
    ):
        assert all(
            item.branch_id == c.a1.id and item.organisation_id == c.org for item in _active(c, model, cid)
        )


def test_a_repeated_save_with_one_key_changes_once(c):
    m = _masters(c)
    cid, (j,) = _ready(c)
    body = {"version": c.version(cid), **_full(m, j.id, c.stored(cid).consulted_on)}
    headers = {**c.users["doctor"], **key()}
    first = ok(c.client.put(f"{CONSULTATIONS}/{cid}", json=body, headers=headers))
    again = ok(c.client.put(f"{CONSULTATIONS}/{cid}", json=body, headers=headers))
    assert first == again
    assert len(_all(c, ConsultationDiagnosis, cid)) == 2


def test_new_lines_and_procedures_take_the_master_defaults(c):
    m = _masters(c)
    cid, (j,) = _ready(c)
    body = {
        "procedures": [{"procedure_master_id": m.procedure.id, "journey_id": j.id}],
        "prescription": {"lines": [{"medicine_id": m.medicine.id, "journey_id": j.id}]},
    }
    ok(_save(c, cid, body))
    (procedure,) = _active(c, ConsultationProcedure, cid)
    assert procedure.planned_sessions == 6
    (line,) = _active(c, PrescriptionLine, cid)
    assert (line.unit_id, line.dosage, line.days) == (m.unit.id, "Apply twice a day", 14)
    (prescription,) = _active(c, Prescription, cid)
    assert prescription.text is None


def test_a_procedure_default_past_the_planned_sessions_maximum_is_not_copied(c):
    """A master default over the planned-sessions cap leaves the field empty instead of failing the save."""
    m = _masters(c)
    m.procedure.default_sessions = rules.PLANNED_MAX + 1
    c.db.flush()
    cid, (j,) = _ready(c)
    ok(_save(c, cid, {"procedures": [{"procedure_master_id": m.procedure.id, "journey_id": j.id}]}))
    (procedure,) = _active(c, ConsultationProcedure, cid)
    assert procedure.planned_sessions is None


@pytest.mark.parametrize(("count", "unit"), [(10, "days"), (3, "weeks"), (2, "months")])
def test_the_follow_up_interval_converts_on_the_branch_date(c, count, unit):
    cid, (j,) = _ready(c)
    consulted_on = c.stored(cid).consulted_on
    follow = {"kind": "interval", "interval_count": count, "interval_unit": unit, "journey_id": j.id}
    ok(_save(c, cid, {"follow_up": follow}))
    (row,) = _active(c, FollowUp, cid)
    assert (row.kind, row.interval_count, row.interval_unit, row.journey_id) == (
        "interval",
        count,
        unit,
        j.id,
    )
    assert row.due_on == rules.follow_up_due(consulted_on, count, unit)


def test_follow_up_not_required_carries_nothing_and_one_row_is_kept(c):
    cid, (j,) = _ready(c)
    consulted_on = c.stored(cid).consulted_on
    ok(_save(c, cid, {"follow_up": {"kind": "date", "due_on": consulted_on.isoformat(), "journey_id": j.id}}))
    (first,) = _active(c, FollowUp, cid)
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}}))
    (row,) = _active(c, FollowUp, cid)
    assert row.id == first.id
    assert (row.kind, row.due_on, row.journey_id, row.interval_count, row.interval_unit) == (
        "not_required", None, None, None, None
    )  # fmt: skip
    ok(_save(c, cid, {"follow_up": None}))  # no decision yet: the row is deactivated, not deleted
    assert _active(c, FollowUp, cid) == [] and len(_all(c, FollowUp, cid)) == 1


def test_follow_up_refusals(c):
    cid, (j,) = _ready(c)
    consulted_on = c.stored(cid).consulted_on
    early = {"kind": "date", "due_on": (consulted_on - timedelta(days=1)).isoformat(), "journey_id": j.id}
    assert error(_save(c, cid, {"follow_up": early}), 422, "invalid_value")["field"] == "follow_up.due_on"
    error(_save(c, cid, {"follow_up": {"kind": "date", "journey_id": j.id}}), 422, "required")
    error(
        _save(c, cid, {"follow_up": {"kind": "interval", "interval_count": 2, "journey_id": j.id}}),
        422,
        "required",
    )
    body = error(
        _save(c, cid, {"follow_up": {"kind": "not_required", "journey_id": j.id}}), 422, "invalid_value"
    )
    assert body["field"] == "follow_up.journey_id"
    error(_save(c, cid, {"follow_up": {"due_on": consulted_on.isoformat()}}), 422, "required")
    assert _all(c, FollowUp, cid) == []


# --- AC1: tagging ----------------------------------------------------------------------------------


def test_an_untagged_item_with_journeys_on_is_refused(c):
    m = _masters(c)
    cid, _ = _ready(c)
    for body in (
        {"diagnoses": [{"text": "Invented untagged"}]},
        {"procedures": [{"procedure_master_id": m.procedure.id}]},
        {"prescription": {"lines": [{"medicine_id": m.medicine.id}]}},
        {"investigations": [{"investigation_id": m.investigation.id}]},
        {"follow_up": {"kind": "interval", "interval_count": 1, "interval_unit": "weeks"}},
    ):
        found = error(_save(c, cid, body), 422, "journey_required")
        assert found["field"].endswith("journey_id"), found
    assert _all(c, ConsultationDiagnosis, cid) == []


def test_a_tag_outside_the_consultations_links_is_refused(c):
    m = _masters(c)
    cid, _ = _ready(c)
    unlinked = c.journey(c.p1)
    for body in (
        {"diagnoses": [{"diagnosis_keyword_id": m.keyword.id, "journey_id": unlinked.id}]},
        {"procedures": [{"procedure_master_id": m.procedure.id, "journey_id": unlinked.id}]},
        {"prescription": {"lines": [{"medicine_id": m.medicine.id, "journey_id": unlinked.id}]}},
        {"investigations": [{"investigation_id": m.investigation.id, "journey_id": unlinked.id}]},
    ):
        found = error(_save(c, cid, body), 422, "invalid_value")
        assert found["field"].endswith("journey_id"), found
    assert _all(c, ConsultationProcedure, cid) == []


def test_items_are_tagged_to_their_own_journeys(c):
    m = _masters(c)
    cid, (acne, hair) = _ready(c, journeys=2)
    body = {
        "diagnoses": [
            {"diagnosis_keyword_id": m.keyword.id, "journey_id": acne.id},
            {"diagnosis_keyword_id": m.keyword2.id, "journey_id": hair.id},
        ],
        "investigations": [{"investigation_id": m.investigation2.id, "journey_id": hair.id}],
    }
    ok(_save(c, cid, body))
    assert {(d.diagnosis_keyword_id, d.journey_id) for d in _active(c, ConsultationDiagnosis, cid)} == {
        (m.keyword.id, acne.id),
        (m.keyword2.id, hair.id),
    }


def test_with_journeys_switched_off_items_carry_no_journey(c, set_setting):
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
    for model in (
        ConsultationDiagnosis,
        ConsultationProcedure,
        PrescriptionLine,
        InvestigationOrder,
        FollowUp,
    ):
        (item,) = _active(c, model, cid)
        assert item.journey_id is None


# --- AC1: changes in place, deactivation ------------------------------------------------------------


def test_an_item_is_changed_in_place_and_one_left_out_is_deactivated_not_deleted(c):
    m = _masters(c)
    cid, (j,) = _ready(c)
    ok(_save(c, cid, _full(m, j.id, c.stored(cid).consulted_on)))
    first, second = _active(c, ConsultationDiagnosis, cid)
    (line,) = _active(c, PrescriptionLine, cid)
    body = {
        "vitals": [{"clinical_field_id": m.weight.id, "value_number": "70"}],
        "diagnoses": [
            {"id": second.id, "diagnosis_keyword_id": None, "text": "Invented revised", "journey_id": j.id}
        ],
        "prescription": {
            "text": None,
            "lines": [
                {
                    "id": line.id,
                    "medicine_id": m.medicine.id,
                    "journey_id": j.id,
                    "unit_id": m.unit2.id,
                    "dosage": "Invented twice",
                    "days": 10,
                    "remarks": None,
                }
            ],
        },  # fmt: skip
    }
    ok(_save(c, cid, body))
    (kept,) = _active(c, ConsultationDiagnosis, cid)
    assert (kept.id, kept.text) == (second.id, "Invented revised")
    assert {(d.id, d.is_active) for d in _all(c, ConsultationDiagnosis, cid)} == {
        (first.id, False),
        (second.id, True),
    }
    (vital,) = _active(c, ConsultationVital, cid)
    assert (vital.clinical_field_id, vital.value_number) == (m.weight.id, Decimal("70"))
    assert len(_all(c, ConsultationVital, cid)) == 2
    (changed,) = _active(c, PrescriptionLine, cid)
    assert (changed.id, changed.dosage, changed.remarks) == (line.id, "Invented twice", None)
    assert _active(c, Prescription, cid)[0].text is None
    assert _active(c, ConsultationProcedure, cid) == [] and len(_all(c, ConsultationProcedure, cid)) == 1
    assert _active(c, InvestigationOrder, cid) == [] and _active(c, FollowUp, cid) == []
    row = c.stored(cid)
    assert row.billing_comment is None and row.allergies is None


def test_an_unknown_or_repeated_item_id_is_refused(c):
    m = _masters(c)
    cid, (j,) = _ready(c)
    other = c.started(c.visit(c.p2))["id"]
    ok(c.link(other, (oj := c.journey(c.p2)).id), 201)
    ok(_save(c, other, {"diagnoses": [{"text": "Invented elsewhere", "journey_id": oj.id}]}))
    (foreign,) = _active(c, ConsultationDiagnosis, other)
    found = error(
        _save(c, cid, {"diagnoses": [{"id": foreign.id, "text": "Invented", "journey_id": j.id}]}),
        422,
        "invalid_value",
    )
    assert found["field"] == "diagnoses.0.id"
    ok(_save(c, cid, {"diagnoses": [{"diagnosis_keyword_id": m.keyword.id, "journey_id": j.id}]}))
    (mine,) = _active(c, ConsultationDiagnosis, cid)
    twice = [{"id": mine.id, "diagnosis_keyword_id": m.keyword.id, "journey_id": j.id}] * 2
    error(_save(c, cid, {"diagnoses": twice}), 422, "invalid_value")


def test_content_refusals_name_the_field(c):
    m = _masters(c)
    cid, (j,) = _ready(c)
    cases = [
        ({"diagnoses": [{"journey_id": j.id}]}, "required", "diagnoses.0"),
        (
            {"vitals": [{"clinical_field_id": m.weight.id, "value_text": "Invented"}]},
            "invalid_value",
            "vitals.0",
        ),
        ({"vitals": [{"clinical_field_id": m.skin.id, "value_number": "3"}]}, "invalid_value", "vitals.0"),
        (
            {"vitals": [{"clinical_field_id": m.weight.id, "value_number": "1", "value_text": "x"}]},
            "invalid_value",
            "vitals.0",
        ),
        (
            {"vitals": [{"clinical_field_id": m.weight.id, "value_number": "1"}] * 2},
            "invalid_value",
            "vitals.1",
        ),
        ({"procedures": [{"journey_id": j.id}]}, "required", "procedures.0.procedure_master_id"),
        ({"prescription": {"lines": [{"journey_id": j.id}]}}, "required", "prescription.lines.0.medicine_id"),
        ({"investigations": [{"journey_id": j.id}]}, "required", "investigations.0.investigation_id"),
        (
            {
                "procedures": [
                    {
                        "procedure_master_id": m.procedure.id,
                        "journey_id": j.id,
                        "planned_on": (c.stored(cid).consulted_on - timedelta(days=1)).isoformat(),
                    }
                ]
            },
            "invalid_value",
            "procedures.0.planned_on",
        ),
        (
            {
                "investigations": [{"investigation_id": m.investigation.id, "journey_id": j.id}]
                * (rules.ITEMS_MAX + 1)
            },
            "too_many",
            "investigations",
        ),
    ]
    for body, code, field in cases:
        found = error(_save(c, cid, body), 422, code)
        assert (found["field"] or "").startswith(field), (body, found)


def test_values_past_their_caps_are_refused(c):
    m = _masters(c)
    cid, (j,) = _ready(c)
    for body in (
        {"billing_comment": "x" * (rules.TEXT_MAX + 1)},
        {"allergies": "x" * (rules.TEXT_MAX + 1)},
        {"prescription": {"text": "x" * (rules.PRESCRIPTION_TEXT_MAX + 1)}},
        {
            "prescription": {
                "lines": [{"medicine_id": m.medicine.id, "journey_id": j.id, "days": rules.DAYS_MAX + 1}]
            }
        },
        {
            "prescription": {
                "lines": [{"medicine_id": m.medicine.id, "journey_id": j.id, "dosage": "x" * 101}]
            }
        },
        {"procedures": [{"procedure_master_id": m.procedure.id, "journey_id": j.id, "planned_sessions": 0}]},
        {"vitals": [{"clinical_field_id": m.skin.id, "value_text": "x" * (rules.VITAL_TEXT_MAX + 1)}]},
        {"diagnoses": [{"text": "bad\x07text", "journey_id": j.id}]},
        {"unknown": 1},
    ):
        r = _save(c, cid, body)
        assert r.status_code == 422, (body, r.text)


# --- AC3: inactive and foreign master values ---------------------------------------------------------


def test_inactive_master_values_are_refused_for_new_items_and_kept_on_existing_ones(c):
    m = _masters(c)
    cid, (j,) = _ready(c)
    ok(_save(c, cid, _full(m, j.id, c.stored(cid).consulted_on)))
    for row in (m.weight, m.keyword, m.procedure, m.medicine, m.unit2, m.investigation):
        row.is_active = False
    c.db.flush()
    current = _resend(c, cid)
    ok(_save(c, cid, current))  # the inactive values already on the items stay
    assert len(_active(c, ConsultationDiagnosis, cid)) == 2 and len(_active(c, ConsultationVital, cid)) == 2

    cases = [
        ({"vitals": [{"clinical_field_id": m.weight.id, "value_number": "1"}]}, "vitals.0"),
        ({"diagnoses": [{"diagnosis_keyword_id": m.keyword.id, "journey_id": j.id}]}, "diagnoses.0"),
        ({"procedures": [{"procedure_master_id": m.procedure.id, "journey_id": j.id}]}, "procedures.0"),
        (
            {"prescription": {"lines": [{"medicine_id": m.medicine.id, "journey_id": j.id}]}},
            "prescription.lines.0",
        ),
        (
            {
                "prescription": {
                    "lines": [{"medicine_id": m.medicine2.id, "journey_id": j.id, "unit_id": m.unit2.id}]
                }
            },
            "prescription.lines.0.unit_id",
        ),
        (
            {"investigations": [{"investigation_id": m.investigation.id, "journey_id": j.id}]},
            "investigations.0",
        ),
    ]
    for body, field in cases:
        found = error(_save(c, cid, body), 422, "invalid_value")
        assert (found["field"] or "").startswith(field), (body, found)

    # Changing an existing item to an inactive value is refused like a new one.
    (procedure,) = _active(c, ConsultationProcedure, cid)
    m.procedure.is_active = True
    c.db.flush()
    current = _resend(c, cid)
    current["procedures"][0]["procedure_master_id"] = m.procedure2.id
    m.procedure2.is_active = False
    c.db.flush()
    found = error(_save(c, cid, current), 422, "invalid_value")
    assert found["field"] == "procedures.0.procedure_master_id"
    assert _active(c, ConsultationProcedure, cid)[0].procedure_master_id == procedure.procedure_master_id


def test_another_organisations_master_values_are_refused(c, other_world):
    theirs = _masters(c, other_world.organisation.id, tag=" B")
    cid, (j,) = _ready(c)
    for body in (
        {"vitals": [{"clinical_field_id": theirs.weight.id, "value_number": "1"}]},
        {"diagnoses": [{"diagnosis_keyword_id": theirs.keyword.id, "journey_id": j.id}]},
        {"procedures": [{"procedure_master_id": theirs.procedure.id, "journey_id": j.id}]},
        {"prescription": {"lines": [{"medicine_id": theirs.medicine.id, "journey_id": j.id}]}},
        {"investigations": [{"investigation_id": theirs.investigation.id, "journey_id": j.id}]},
    ):
        error(_save(c, cid, body), 422, "invalid_value")


def _resend(c: Scene, cid: int) -> dict[str, Any]:
    """The consultation's current content as the screen would send it back (ids and every field)."""
    row = c.stored(cid)
    follow = _active(c, FollowUp, cid)
    prescription = _active(c, Prescription, cid)
    return {
        "vitals": [
            {
                "clinical_field_id": v.clinical_field_id,
                "value_number": str(v.value_number) if v.value_number is not None else None,
                "value_text": v.value_text,
            }
            for v in _active(c, ConsultationVital, cid)
        ],
        "diagnoses": [
            {
                "id": d.id,
                "diagnosis_keyword_id": d.diagnosis_keyword_id,
                "text": d.text,
                "journey_id": d.journey_id,
            }
            for d in _active(c, ConsultationDiagnosis, cid)
        ],
        "procedures": [
            {
                "id": p.id,
                "procedure_master_id": p.procedure_master_id,
                "journey_id": p.journey_id,
                "instructions": p.instructions,
                "planned_sessions": p.planned_sessions,
                "planned_on": p.planned_on.isoformat() if p.planned_on else None,
                "planned_time": p.planned_time.isoformat() if p.planned_time else None,
            }
            for p in _active(c, ConsultationProcedure, cid)
        ],
        "prescription": {
            "text": prescription[0].text if prescription else None,
            "lines": [
                {
                    "id": line.id,
                    "medicine_id": line.medicine_id,
                    "journey_id": line.journey_id,
                    "unit_id": line.unit_id,
                    "dosage": line.dosage,
                    "days": line.days,
                    "remarks": line.remarks,
                }
                for line in _active(c, PrescriptionLine, cid)
            ],
        },
        "investigations": [
            {
                "id": i.id,
                "investigation_id": i.investigation_id,
                "journey_id": i.journey_id,
                "remarks": i.remarks,
            }
            for i in _active(c, InvestigationOrder, cid)
        ],
        "follow_up": _follow_out(follow[0]) if follow else None,
        "billing_comment": row.billing_comment,
        "allergies": row.allergies,
    }


def _follow_out(row: FollowUp) -> dict[str, Any]:
    if row.kind == "date":
        return {
            "kind": "date",
            "due_on": row.due_on.isoformat() if row.due_on else None,
            "journey_id": row.journey_id,
        }
    if row.kind == "interval":
        return {
            "kind": "interval",
            "interval_count": row.interval_count,
            "interval_unit": row.interval_unit,
            "journey_id": row.journey_id,
        }
    return {"kind": row.kind}


# --- AC2: the acted-on rule (decision 14) ------------------------------------------------------------


def _acted(c: Scene, *rows: Any) -> None:
    for row in rows:
        row.acted_on_at = datetime.now(UTC)
        row.acted_on_kind = "confirmed"
    c.db.flush()


def _with_acted_items(c: Scene) -> tuple[int, Masters, TreatmentJourney, TreatmentJourney]:
    m = _masters(c)
    cid, (j, j2) = _ready(c, journeys=2)
    ok(_save(c, cid, _full(m, j.id, c.stored(cid).consulted_on)))
    (procedure,) = _active(c, ConsultationProcedure, cid)
    (line,) = _active(c, PrescriptionLine, cid)
    _acted(c, procedure, line)
    return cid, m, j, j2


def test_removing_an_acted_on_item_is_refused(c):
    cid, m, _, _ = _with_acted_items(c)
    (procedure,) = _active(c, ConsultationProcedure, cid)
    (line,) = _active(c, PrescriptionLine, cid)
    for drop in ("procedures", "lines"):
        body = _resend(c, cid)
        if drop == "procedures":
            body["procedures"] = []
        else:
            body["prescription"]["lines"] = []
        found = error(_save(c, cid, body), 409, "item_acted_on")
        assert found["details"]["item"] == (procedure.id if drop == "procedures" else line.id), found
    body = _resend(c, cid)
    body["prescription"] = None
    error(_save(c, cid, body), 409, "item_acted_on")
    assert _active(c, ConsultationProcedure, cid)[0].is_active and _active(c, PrescriptionLine, cid)


@pytest.mark.parametrize(
    ("part", "name", "value"),
    [
        ("procedures", "procedure_master_id", "procedure2"),
        ("procedures", "journey_id", "j2"),
        ("procedures", "planned_sessions", 9),
        ("procedures", "planned_on", "later"),
        ("procedures", "planned_time", "16:45:00"),
        ("lines", "medicine_id", "medicine2"),
        ("lines", "journey_id", "j2"),
        ("lines", "unit_id", "unit"),
        ("lines", "days", 21),
    ],
)
def test_changing_an_identity_field_of_an_acted_on_item_is_refused_naming_the_field(c, part, name, value):
    cid, m, _, j2 = _with_acted_items(c)
    consulted_on = c.stored(cid).consulted_on
    named = {
        "procedure2": m.procedure2.id,
        "j2": j2.id,
        "medicine2": m.medicine2.id,
        "unit": m.unit.id,
        "later": (consulted_on + timedelta(days=20)).isoformat(),
    }
    resolved = named.get(value, value) if isinstance(value, str) else value
    body = _resend(c, cid)
    item = body["procedures"][0] if part == "procedures" else body["prescription"]["lines"][0]
    item[name] = resolved
    found = error(_save(c, cid, body), 409, "item_acted_on")
    assert found["field"] == name, found
    assert found["details"]["item"] == item["id"]


def test_the_free_text_of_an_acted_on_item_may_be_edited_and_new_items_added(c):
    cid, m, j, _ = _with_acted_items(c)
    body = _resend(c, cid)
    body["procedures"][0]["instructions"] = "Invented revised instructions"
    body["prescription"]["lines"][0]["dosage"] = "Invented revised dosage"
    body["prescription"]["lines"][0]["remarks"] = "Invented revised remarks"
    body["procedures"].append({"procedure_master_id": m.procedure2.id, "journey_id": j.id})
    body["prescription"]["lines"].append({"medicine_id": m.medicine2.id, "journey_id": j.id})
    ok(_save(c, cid, body))
    procedures = _active(c, ConsultationProcedure, cid)
    assert [p.instructions for p in procedures][0] == "Invented revised instructions" and len(procedures) == 2
    lines = _active(c, PrescriptionLine, cid)
    assert (lines[0].dosage, lines[0].remarks) == ("Invented revised dosage", "Invented revised remarks")
    assert lines[0].acted_on_kind == "confirmed" and len(lines) == 2


# --- AC3: versions, locks and rights -----------------------------------------------------------------


def test_a_stale_or_missing_version_is_refused(c):
    cid, (j,) = _ready(c)
    body = {"diagnoses": [{"text": "Invented", "journey_id": j.id}]}
    error(_save(c, cid, body, version=c.version(cid) - 1), 409, "stale_record")
    error(_save(c, cid, body, version=None), 422, "version_required")
    assert _all(c, ConsultationDiagnosis, cid) == []


def test_a_submitted_consultation_refuses_a_save(c):
    cid, (j,) = _ready(c)
    row = c.stored(cid)
    row.status, row.submitted_version = "submitted", 1
    c.db.flush()
    error(
        _save(c, cid, {"diagnoses": [{"text": "Invented", "journey_id": j.id}]}), 409, "consultation_locked"
    )


def test_another_doctor_and_roles_without_the_write_code_are_refused(c):
    cid, (j,) = _ready(c)
    body = {"diagnoses": [{"text": "Invented", "journey_id": j.id}]}
    admin_id = c.world.users["admin"].id  # read before the row changes (no autoflush in between)
    row = c.stored(cid)
    row.submitted_version = 1  # readable by other doctors; reopened, so its author still edits it
    row.status = "reopened"
    row.reopen_reason, row.reopened_at, row.reopened_by = "Invented reason", datetime.now(UTC), admin_id
    c.db.flush()
    error(_save(c, cid, body, c.users["doctor2"]), 403, "not_your_patient")
    for role in ("reception", "pharmacist", "manager", "procedure_staff"):
        error(_save(c, cid, body, c.users[role]), 403, "forbidden")
    ok(_save(c, cid, body, c.admin))  # amend_all edits a reopened consultation
    assert len(_active(c, ConsultationDiagnosis, cid)) == 1


def test_another_branchs_or_organisations_consultation_is_not_found(c, other_world):
    from tests.conftest import sign_in

    cid, (j,) = _ready(c)
    body = {"diagnoses": [{"text": "Invented", "journey_id": j.id}]}
    stranger = sign_in(c.client, other_world.users["admin"].username)
    error(_save(c, cid, body, stranger), 404, "not_found")
    a2_only = c.user(role="doctor", doctor_id=c.new_doctor("Dr Invented Farbrook", c.a2).id, branches=[c.a2])
    error(_save(c, cid, body, a2_only), 404, "not_found")


def test_a_closed_patients_consultation_refuses_a_save(c):
    cid, (j,) = _ready(c)
    close_patient(c.db, c.p1, c.p2, c.world.users["admin"].id)
    error(_save(c, cid, {"diagnoses": [{"text": "Invented", "journey_id": j.id}]}), 409, "patient_closed")


# --- Options and the medicine search -----------------------------------------------------------------


def test_the_options_offer_active_masters_and_the_branch_facts(c, other_world):
    m = _masters(c)
    _masters(c, other_world.organisation.id, tag=" B")
    m.keyword2.is_active = False
    m.investigation2.is_active = False
    m.procedure2.is_active = False
    m.skin.required = True
    c.db.flush()
    answer = ok(c.client.get(f"{CONSULTATIONS}/options", headers=c.users["doctor"]))
    fields = {f["id"]: f for f in answer["clinical_fields"]}
    assert fields[m.skin.id]["field_type"] == "text" and fields[m.skin.id]["required"] is True
    assert fields[m.weight.id]["unit"] == "kg"
    keywords = {k["id"] for k in answer["diagnosis_keywords"]}
    assert m.keyword.id in keywords and m.keyword2.id not in keywords
    assert {i["id"] for i in answer["investigations"]} >= {m.investigation.id}
    assert m.investigation2.id not in {i["id"] for i in answer["investigations"]}
    procedures = {p["id"]: p for p in answer["procedures"]}
    assert procedures[m.procedure.id]["default_sessions"] == 6 and m.procedure2.id not in procedures
    assert {u["id"] for u in answer["units"]} >= {m.unit.id, m.unit2.id}
    every = [e["name"] if "name" in e else e["label"] for part in ("clinical_fields", "diagnosis_keywords",
             "investigations", "procedures", "units") for e in answer[part]]  # fmt: skip
    assert not any(name.endswith(" B") for name in every)
    assert answer["journeys_enabled"] is True
    assert answer["today"] == c.stored(c.started(c.visit(c.p1))["id"]).consulted_on.isoformat()
    assert answer["follow_up_units"] == list(rules.INTERVAL_UNITS)
    assert answer["can"]["write"] is True
    manager = ok(c.client.get(f"{CONSULTATIONS}/options", headers=c.users["manager"]))
    assert manager["can"]["write"] is False
    error(c.client.get(f"{CONSULTATIONS}/options", headers=c.users["reception"]), 403, "forbidden")


def _search(c: Scene, q: str, headers: dict[str, str] | None = None):
    return c.client.post(
        f"{CONSULTATIONS}/medicines/search", json={"q": q}, headers=headers or c.users["doctor"]
    )


def test_the_medicine_search_finds_active_medicines_of_the_organisation(c, other_world):
    m = _masters(c)
    _masters(c, other_world.organisation.id, tag=" B")
    m.medicine2.is_active = False
    for n in range(25):
        c.db.add(Medicine(organisation_id=c.org, item_code=f"INV-S{n}", name=f"Invented Searchol {n:02d}"))
    c.db.flush()
    found = ok(_search(c, "calmora"))["medicines"]
    assert [x["id"] for x in found] == [m.medicine.id]
    assert found[0] == {
        "id": m.medicine.id,
        "name": m.medicine.name,
        "item_code": "INV-M1",
        "unit_id": m.unit.id,
        "unit": m.unit.name,
        "dosage": "Apply twice a day",
        "days": 14,
    }
    assert ok(_search(c, "zentrel"))["medicines"] == []
    assert len(ok(_search(c, "searchol"))["medicines"]) == 20
    assert ok(_search(c, "100%"))["medicines"] == []
    error(_search(c, "calmora", c.users["manager"]), 403, "forbidden")
    error(_search(c, "calmora", c.users["reception"]), 403, "forbidden")


# --- AC4: masking, no value in errors or logs --------------------------------------------------------


def test_every_free_text_column_is_masked_in_the_audit_row(c):
    m = _masters(c)
    cid, (j,) = _ready(c)
    body = _full(m, j.id, c.stored(cid).consulted_on)
    body["vitals"][1]["value_text"] = SECRET[:40]
    body["diagnoses"][0]["text"] = SECRET
    body["procedures"][0]["instructions"] = SECRET
    body["prescription"]["text"] = SECRET
    body["prescription"]["lines"][0]["dosage"] = SECRET[:60]
    body["prescription"]["lines"][0]["remarks"] = SECRET
    body["investigations"][0]["remarks"] = SECRET
    body["billing_comment"] = SECRET
    body["allergies"] = SECRET
    ok(_save(c, cid, body))
    masked = {
        "consultation_vital": ["value_text"],
        "consultation_diagnosis": ["text"],
        "consultation_procedure": ["instructions"],
        "prescription": ["text"],
        "prescription_line": ["dosage", "remarks"],
        "investigation_order": ["remarks"],
        "consultation": ["billing_comment", "allergies"],
    }
    for table, columns in masked.items():
        rows = c.db.scalars(select(AuditLog).where(AuditLog.table_name == table)).all()
        assert rows, table
        for audit in rows:
            assert SECRET[:40] not in str(audit.after) and SECRET[:40] not in str(audit.before), table
        written = [a for a in rows if a.after and any(a.after.get(col) == MASK for col in columns)]
        assert written, table


def test_no_typed_value_reaches_an_error_body_or_the_log(c, caplog):
    caplog.set_level(logging.DEBUG)
    m = _masters(c)
    cid, (j,) = _ready(c)
    texts = []
    for body in (
        {"diagnoses": [{"text": SECRET}]},  # untagged
        {"diagnoses": [{"text": SECRET, "journey_id": j.id}], "billing_comment": SECRET + "x" * 500},
        {
            "procedures": [
                {
                    "procedure_master_id": m.procedure.id,
                    "journey_id": j.id,
                    "instructions": SECRET,
                    "planned_sessions": 0,
                }
            ]
        },
        {
            "prescription": {
                "text": SECRET,
                "lines": [{"medicine_id": 0, "journey_id": j.id, "remarks": SECRET}],
            }
        },
        {"vitals": [{"clinical_field_id": m.weight.id, "value_text": SECRET[:30]}]},
        {"diagnoses": [{"text": SECRET + "\x07", "journey_id": j.id}]},
    ):
        r = _save(c, cid, body)
        assert r.status_code in (409, 422), r.text
        texts.append(r.text)
    r = _save(c, cid, {"allergies": SECRET}, version=0)
    texts.append(r.text)
    ok(_save(c, cid, {"allergies": SECRET, "diagnoses": [{"text": SECRET, "journey_id": j.id}]}))
    texts.append(caplog.text)
    for text in texts:
        assert SECRET[:30] not in text
