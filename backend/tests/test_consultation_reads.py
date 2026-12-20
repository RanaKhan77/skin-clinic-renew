"""Consultation reads (F-09-T5; task #83; Master PRD F-09-T02 reads, F-09-T05 print data; PRD #78 req. 1, 2,
5, 12, 13; REQ-CON-001, REQ-CON-002, REQ-CON-010; AC-CON-03; tech spec #78 §Architecture (the doctor queue,
the patient profile, journey history, case sheet print, readers see the last submitted version),
§Contracts (read routes), §Testing T5; Open architecture decisions 2, 4).

AC1 the queue lists only the doctor's own visits of today at the active branch in arrival order, with the
statuses waiting, in consultation and done, the waiting minutes, and Later today (Scheduled appointments not
past their cut-off, read-only); no linked doctor gives an empty queue. AC2 (AC-CON-03) a consultation
covering two journeys appears under both, each with only its own items. AC3 (adversarial, visibility) an
editor reads the live content, any other reader the last submitted version (a reopened consultation shows
its last submitted state; its unsubmitted note versions stay hidden, review #81 F1); another doctor reads a
submitted consultation but not a never-submitted draft; reception and the pharmacist are refused every read;
earlier consultations are newest first with a journey filter. AC5 the case sheet print data holds the
§10.1.6 blocks, the header and the paper size, and refuses a draft. Every name, number and text is
invented (inv#8).
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts

from app.core.permissions import ACCESS_ATTR
from app.devdata.synthetic import Synthetic
from app.main import create_app
from app.modules.appointments.models import Appointment
from app.modules.assessments.models import Assessment
from app.modules.checklists import rules as checklist_rules
from app.modules.checklists.service import current_version
from app.modules.consultations.models import Consultation
from app.modules.patients.models import Patient, Visit
from tests.appointments_support import consultation_id as consultation_type_id
from tests.appointments_support import error, ok, patient, today
from tests.consultations_support import API, BRANCH_HEADER, CONSULTATIONS, Scene, build
from tests.test_consultation_content import Masters, _masters, _save
from tests.test_consultation_lifecycle import _note, _reopen, _submit

SECRET_FINDING = "Invented finding Quarvelline 7731"  # clinical text: shown to readers, never in a queue
QUEUE = f"{CONSULTATIONS}/queue"


@pytest.fixture
def c(client, db, world) -> Scene:
    return build(client, db, world)


# --- Helpers ------------------------------------------------------------------------------------------


def _visit_at(c: Scene, who: Patient, at: datetime, *, doctor: Any = None, branch: Any = None) -> Visit:
    visit = c.visit(who, with_doctor=doctor, branch=branch)
    visit.visited_at = at
    c.db.flush()
    return visit


def _today_start() -> datetime:
    """The start of today on the branch clock, in UTC (visits made 'minutes ago' stay today)."""
    from tests.appointments_support import branch_now

    local = branch_now()
    return local.replace(hour=0, minute=0, second=1, microsecond=0).astimezone(UTC)


def _minutes_ago(minutes: int) -> datetime:
    return max(datetime.now(UTC) - timedelta(minutes=minutes), _today_start())


def _submitted(
    c: Scene, visit: Visit, journeys: list[int], body: dict[str, Any] | None = None, headers: Any = None
) -> int:
    """A consultation of ``visit`` with ``journeys`` linked, ``body`` saved and submitted (version 1)."""
    cid = c.started(visit, headers)["id"]
    for journey_id in journeys:
        ok(c.link(cid, journey_id, headers), 201)
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}, **(body or {})}, headers))
    ok(_submit(c, cid, headers), 201)
    return cid


def _get(c: Scene, path: str, headers: dict[str, str] | None = None, **params: Any):
    return c.client.get(f"{API}{path}", params=params, headers=headers or c.users["doctor"])


def _two_journey_body(m: Masters, j1: int, j2: int) -> dict[str, Any]:
    return {
        "diagnoses": [
            {"diagnosis_keyword_id": m.keyword.id, "journey_id": j1},
            {"diagnosis_keyword_id": m.keyword2.id, "text": "Invented patchy", "journey_id": j2},
        ],
        "procedures": [
            {"procedure_master_id": m.procedure.id, "journey_id": j1},
            {"procedure_master_id": m.procedure2.id, "journey_id": j2},
        ],
        "prescription": {
            "text": "Invented prescription text",
            "lines": [
                {"medicine_id": m.medicine.id, "journey_id": j1},
                {"medicine_id": m.medicine2.id, "unit_id": m.unit2.id, "days": 5, "journey_id": j2},
            ],
        },
        "investigations": [{"investigation_id": m.investigation2.id, "journey_id": j2}],
        "follow_up": {"kind": "interval", "interval_count": 2, "interval_unit": "weeks", "journey_id": j1},
    }


def _scheduled(c: Scene, who: Patient, *, starts_in: int, status: str = "scheduled", doctor=None, branch=None,
               day=None) -> Appointment:  # fmt: skip
    """An appointment of ``who`` dated today (or ``day``) starting ``starts_in`` minutes from now."""
    starts = datetime.now(UTC) + timedelta(minutes=starts_in)
    row = Appointment(
        organisation_id=c.org, branch_id=(branch or c.a1).id, patient_id=who.id,
        doctor_id=(doctor or c.d1).id, appointment_type_id=consultation_type_id(c.db, c.org),
        local_date=day or today(), starts_at=starts, ends_at=starts + timedelta(minutes=15), status=status,
        source="phone",
    )  # fmt: skip
    c.db.add(row)
    c.db.flush()
    return row


# --- AC1: the doctor queue -------------------------------------------------------------------------------


def test_the_queue_lists_only_the_doctors_own_visits_of_today_at_the_active_branch_in_arrival_order(c):
    p3 = patient(c.db, c.a1, "ZCN0003", "Invented Pellam Strouse", "+919000081003")
    first = _visit_at(c, c.p1, _minutes_ago(30))
    done = _visit_at(c, p3, _minutes_ago(20))
    last = _visit_at(c, c.p2, _minutes_ago(10))
    # Not in this doctor's queue: another doctor's visit, yesterday's visit, a visit at the other branch.
    _visit_at(c, c.p1, _minutes_ago(5), doctor=c.d2)
    c.visit(c.p2, days_ago=1)
    _visit_at(c, c.p1, _minutes_ago(25), branch=c.a2)
    started = c.started(first)["id"]
    finished = _submitted(c, done, [c.journey(p3).id])

    queue = ok(c.client.get(QUEUE, headers=c.users["doctor"]))
    assert queue["linked_doctor"] == {"id": c.d1.id, "name": c.d1.name}
    assert queue["branch_id"] == c.a1.id
    items = queue["items"]
    assert [i["visit_id"] for i in items] == [first.id, done.id, last.id]
    assert [i["status"] for i in items] == ["in_consultation", "done", "waiting"]
    assert [i["consultation_id"] for i in items] == [started, finished, None]
    assert items[2]["patient_id"] == c.p2.id and items[2]["patient_number"] == c.p2.patient_number
    assert items[2]["full_name"] == c.p2.full_name and items[2]["visit_number"] == last.visit_number
    waited = int((datetime.now(UTC) - last.visited_at).total_seconds() // 60)
    assert abs(items[2]["waiting_minutes"] - waited) <= 1
    assert items[0]["waiting_minutes"] is None and items[1]["waiting_minutes"] is None
    assert items[0]["arrival_time"] and items[0]["arrived_at"]
    counts = queue["counts"]
    assert (counts["waiting"], counts["in_consultation"], counts["done"], counts["later_today"]) == (
        1,
        1,
        1,
        0,
    )
    assert abs(counts["longest_wait"] - waited) <= 1
    # The other doctor sees only their own visit; the same doctor at A2 sees the A2 visit.
    assert [i["patient_id"] for i in ok(c.client.get(QUEUE, headers=c.users["doctor2"]))["items"]] == [
        c.p1.id
    ]
    at_a2 = ok(c.client.get(QUEUE, headers={**c.users["doctor"], BRANCH_HEADER: str(c.a2.id)}))
    assert [i["patient_id"] for i in at_a2["items"]] == [c.p1.id] and at_a2["branch_id"] == c.a2.id


def test_the_queue_carries_no_clinical_text_and_leaves_out_closed_patients(c):
    first = _visit_at(c, c.p1, _minutes_ago(10))
    cid = c.started(first)["id"]
    ok(_note(c, cid, "findings", SECRET_FINDING, 0), 201)
    closed = patient(c.db, c.a1, "ZCN0009", "Invented Closed Person", "+919000081009", is_active=False)
    _visit_at(c, closed, _minutes_ago(5))
    response = c.client.get(QUEUE, headers=c.users["doctor"])
    assert SECRET_FINDING not in response.text
    assert [i["patient_id"] for i in ok(response)["items"]] == [c.p1.id]


def test_the_queue_shows_the_patients_active_journeys_and_whether_the_assessment_is_done(c):
    active = c.journey(c.p1)
    c.journey(c.p1, status="on_hold")
    theirs = c.journey(c.p1, with_doctor=c.d2)  # another doctor's: not named to this doctor (F-10's rule)
    assessed = _visit_at(c, c.p1, _minutes_ago(20))
    _visit_at(c, c.p2, _minutes_ago(10))
    Synthetic(c.db, seed=83).checklists(c.world)
    version = current_version(c.db, c.org, checklist_rules.RECEPTION_INTAKE)
    assert version is not None
    c.db.add(Assessment(organisation_id=c.org, branch_id=c.a1.id, patient_id=c.p1.id, visit_id=assessed.id,
                        template_version_id=version.id, origin="new"))  # fmt: skip
    c.db.flush()
    items = ok(c.client.get(QUEUE, headers=c.users["doctor"]))["items"]
    assert items[0]["journeys"] == [{"id": active.id, "label": c.treatment.name}]
    assert theirs.id not in {j["id"] for j in items[0]["journeys"]}
    assert [i["assessment_done"] for i in items] == [True, False]
    assert items[1]["journeys"] == []


def test_later_today_lists_scheduled_appointments_not_past_their_cutoff_read_only(c, set_setting):
    set_setting("appointments.missed_cutoff", "minutes_after_slot", organisation_id=c.org)
    set_setting("appointments.missed_after_minutes", 0, organisation_id=c.org)
    later = _scheduled(c, c.p1, starts_in=60)
    _scheduled(c, c.p2, starts_in=-60)  # ended an hour ago: past the cut-off, Missed on read
    _scheduled(c, c.p2, starts_in=90, status="arrived")  # distinct start times: one doctor, one slot each
    _scheduled(c, c.p2, starts_in=90, doctor=c.d2)
    _scheduled(c, c.p2, starts_in=120, branch=c.a2)
    _scheduled(c, c.p2, starts_in=150, day=today() + timedelta(days=1))
    queue = ok(c.client.get(QUEUE, headers=c.users["doctor"]))
    rows = queue["later_today"]
    assert [r["appointment_id"] for r in rows] == [later.id]
    assert rows[0]["patient_id"] == c.p1.id and rows[0]["full_name"] == c.p1.full_name and rows[0]["time"]
    assert "consultation_id" not in rows[0] and "status" not in rows[0]
    assert queue["counts"]["later_today"] == 1 and queue["items"] == []


def test_a_user_with_no_linked_doctor_gets_an_empty_queue(c):
    _visit_at(c, c.p1, _minutes_ago(10))
    _scheduled(c, c.p2, starts_in=60)
    queue = ok(c.client.get(QUEUE, headers=c.users["unlinked_doctor"]))
    assert queue["linked_doctor"] is None
    assert (queue["items"], queue["later_today"]) == ([], [])
    assert queue["counts"]["waiting"] == 0


def test_the_queue_needs_the_write_code(c):
    for role in ("reception", "pharmacist", "manager", "procedure_staff"):
        error(c.client.get(QUEUE, headers=c.users[role]), 403, "forbidden")


# --- AC3: the consultation for an editor and for a reader ------------------------------------------------


def test_an_editor_reads_the_live_content_and_the_current_notes(c):
    m = _masters(c)
    j = c.journey(c.p1)
    cid = c.started(c.visit(c.p1))["id"]
    ok(c.link(cid, j.id), 201)
    ok(_save(c, cid, {"diagnoses": [{"diagnosis_keyword_id": m.keyword.id, "journey_id": j.id}],
                      "allergies": "Invented: dust"}))  # fmt: skip
    ok(_note(c, cid, "complaints", "Invented itch", 0), 201)
    ok(_note(c, cid, "complaints", "Invented itch at night", 1), 201)
    detail = ok(c.get(cid))
    assert detail["shown"] == {"source": "live", "number": None}
    content = detail["content"]
    assert [d["keyword"] for d in content["diagnoses"]] == [m.keyword.name]
    assert content["allergies"] == "Invented: dust"
    assert detail["notes"]["complaints"]["text"] == "Invented itch at night"
    assert detail["notes"]["complaints"]["number"] == 2
    assert "findings" not in detail["notes"]
    assert detail["versions"] == []
    assert detail["consultation"]["can"]["edit"] is True


def test_a_reader_reads_the_last_submitted_version_and_a_reopened_one_shows_it_until_resubmitted(c):
    j = c.journey(c.p1)
    cid = c.started(c.visit(c.p1))["id"]
    ok(c.link(cid, j.id), 201)
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}, "allergies": "Invented: pollen"}))
    ok(_note(c, cid, "findings", "Invented first finding", 0), 201)
    ok(_submit(c, cid), 201)
    for role in ("doctor2", "manager", "procedure_staff"):
        read = ok(c.get(cid, c.users[role]))
        assert read["shown"] == {"source": "version", "number": 1}, role
        assert read["content"]["allergies"] == "Invented: pollen"
        assert read["notes"]["findings"]["text"] == "Invented first finding"
        assert read["consultation"]["can"]["edit"] is False
    ok(_reopen(c, cid), 200)
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}, "allergies": "Invented: pollen and dust"}))
    ok(_note(c, cid, "findings", SECRET_FINDING, 1), 201)
    other = c.client.get(f"{CONSULTATIONS}/{cid}", headers=c.users["doctor2"])
    assert SECRET_FINDING not in other.text and "pollen and dust" not in other.text
    read = ok(other)
    assert read["shown"] == {"source": "version", "number": 1}
    assert read["content"]["allergies"] == "Invented: pollen"
    assert read["notes"]["findings"]["text"] == "Invented first finding"
    # The author, an editor while reopened, reads the live content.
    mine = ok(c.get(cid))
    assert mine["shown"]["source"] == "live" and mine["content"]["allergies"] == "Invented: pollen and dust"
    assert mine["notes"]["findings"]["text"] == SECRET_FINDING
    assert [v["number"] for v in mine["versions"]] == [1]
    ok(_submit(c, cid), 201)
    read = ok(c.get(cid, c.users["doctor2"]))
    assert read["shown"] == {"source": "version", "number": 2}
    assert read["notes"]["findings"]["text"] == SECRET_FINDING
    assert [v["number"] for v in read["versions"]] == [2, 1]


def test_a_doctor_reads_another_doctors_submitted_consultation_but_not_their_draft(c):
    draft = c.started(c.visit(c.p1))["id"]
    error(c.get(draft, c.users["doctor2"]), 404, "not_found")
    error(_get(c, f"/consultations/{draft}/versions/1", c.users["doctor2"]), 404, "not_found")
    error(_get(c, f"/consultations/{draft}/print", c.users["doctor2"]), 404, "not_found")
    submitted = _submitted(c, c.visit(c.p2), [c.journey(c.p2).id])
    read = ok(c.get(submitted, c.users["doctor2"]))
    assert read["consultation"]["id"] == submitted and read["shown"]["number"] == 1
    assert ok(_get(c, f"/consultations/{submitted}/versions/1", c.users["doctor2"]))["number"] == 1


def test_reception_and_the_pharmacist_are_refused_every_clinical_read(c):
    j = c.journey(c.p1)
    cid = _submitted(c, c.visit(c.p1), [j.id])
    paths = [
        f"/consultations/{cid}",
        f"/consultations/{cid}/versions/1",
        f"/consultations/{cid}/notes/findings/versions",
        f"/consultations/{cid}/print",
        f"/patients/{c.p1.id}/consultations",
        f"/journeys/{j.id}/consultations",
        "/consultations/queue",
        "/consultations/options",
    ]
    for role in ("reception", "pharmacist"):
        for path in paths:
            error(_get(c, path, c.users[role]), 403, "forbidden")


def test_one_version_reads_with_who_when_and_why(c):
    j = c.journey(c.p1)
    cid = _submitted(c, c.visit(c.p1), [j.id], {"allergies": "Invented: none"})
    ok(_reopen(c, cid, "Invented: the follow-up was wrong"), 200)
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}, "allergies": "Invented: latex"}))
    ok(_submit(c, cid), 201)
    first = ok(_get(c, f"/consultations/{cid}/versions/1", c.users["doctor2"]))
    second = ok(_get(c, f"/consultations/{cid}/versions/2", c.users["doctor2"]))
    assert (first["number"], second["number"]) == (1, 2)
    assert first["content"]["allergies"] == "Invented: none"
    assert second["content"]["allergies"] == "Invented: latex"
    assert first["reopen_reason"] is None and second["reopen_reason"] == "Invented: the follow-up was wrong"
    assert second["reopened_by_name"] and second["reopened_at"]
    assert first["submitted_by_name"] and first["submitted_at"]
    error(_get(c, f"/consultations/{cid}/versions/3", c.users["doctor2"]), 404, "not_found")
    error(_get(c, f"/consultations/{cid}/versions/0", c.users["doctor2"]), 404, "not_found")


def test_unsubmitted_note_versions_of_a_reopened_consultation_stay_hidden_from_other_readers(c):
    """Review #81 F1: a reader who is not an editor sees note versions up to the last submitted snapshot."""
    j = c.journey(c.p1)
    cid = c.started(c.visit(c.p1))["id"]
    ok(c.link(cid, j.id), 201)
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}}))
    ok(_note(c, cid, "complaints", "Invented first complaint", 0), 201)
    path = f"/consultations/{cid}/notes/complaints/versions"
    ok(_submit(c, cid), 201)
    ok(_reopen(c, cid), 200)
    ok(_note(c, cid, "complaints", SECRET_FINDING, 1), 201)
    ok(_note(c, cid, "findings", "Invented finding after the reopen", 0), 201)
    for role in ("doctor2", "manager"):
        other = _get(c, path, c.users[role])
        assert SECRET_FINDING not in other.text
        assert [v["number"] for v in ok(other)["versions"]] == [1], role
        assert ok(_get(c, f"/consultations/{cid}/notes/findings/versions", c.users[role]))["versions"] == []
    assert [v["number"] for v in ok(_get(c, path))["versions"]] == [2, 1]
    assert [v["number"] for v in ok(_get(c, path, c.admin))["versions"]] == [2, 1]  # amend_all: an editor
    ok(_submit(c, cid), 201)
    assert [v["number"] for v in ok(_get(c, path, c.users["doctor2"]))["versions"]] == [2, 1]


# --- AC3: earlier consultations of the patient (decision 4) ----------------------------------------------


def test_earlier_consultations_are_the_submitted_ones_at_the_users_branches_newest_first_by_journey(c):
    m = _masters(c)
    j1, j2 = c.journey(c.p1), c.journey(c.p1)
    diagnosis = {"diagnosis_keyword_id": m.keyword.id, "journey_id": j1.id}
    older = _submitted(c, c.visit(c.p1), [j1.id], {"diagnoses": [diagnosis]})
    row = c.db.get(Consultation, older)
    assert row is not None
    row.consulted_on = row.consulted_on - timedelta(days=10)
    c.db.flush()
    newer = _submitted(c, c.visit(c.p1), [j2.id])
    c.started(c.visit(c.p1))  # a draft: not an earlier consultation, even for its author
    a2 = {**c.users["doctor"], BRANCH_HEADER: str(c.a2.id)}
    at_a2 = _submitted(c, c.visit(c.p1, branch=c.a2), [c.journey(c.p1, branch=c.a2).id], headers=a2)
    _submitted(c, c.visit(c.p2), [c.journey(c.p2).id])  # another patient's

    listed = ok(_get(c, f"/patients/{c.p1.id}/consultations"))
    assert [i["id"] for i in listed["items"]] == [at_a2, newer, older]  # by date, then newest id
    assert listed["total"] == 3 and listed["page"] == 1
    first = next(i for i in listed["items"] if i["id"] == older)
    assert first["doctor"] == c.d1.name and first["number"] == 1
    assert first["journeys"] == [{"journey_id": j1.id, "label": c.treatment.name}]
    assert first["diagnoses"] == [m.keyword.name]
    assert first["consulted_on"] == row.consulted_on.isoformat()
    # The journey filter (decision 4).
    path = f"/patients/{c.p1.id}/consultations"
    assert [i["id"] for i in ok(_get(c, path, journey_id=j1.id))["items"]] == [older]
    assert [i["id"] for i in ok(_get(c, path, journey_id=j2.id))["items"]] == [newer]
    # A doctor holding A1 only does not see the A2 consultation; the list needs a visible patient.
    seen = ok(_get(c, f"/patients/{c.p1.id}/consultations", c.users["doctor2"]))
    assert [i["id"] for i in seen["items"]] == [newer, older]
    error(_get(c, "/patients/999999999/consultations"), 404, "not_found")


# --- AC2: a journey's consultations (AC-CON-03) -----------------------------------------------------------


def test_a_consultation_covering_two_journeys_appears_under_both_with_only_its_own_items(c):
    m = _masters(c)
    acne, hair = c.journey(c.p1), c.journey(c.p1)
    cid = _submitted(c, c.visit(c.p1), [acne.id, hair.id], _two_journey_body(m, acne.id, hair.id))
    under_acne = ok(_get(c, f"/journeys/{acne.id}/consultations"))["items"]
    under_hair = ok(_get(c, f"/journeys/{hair.id}/consultations"))["items"]
    assert [i["id"] for i in under_acne] == [cid] and [i["id"] for i in under_hair] == [cid]
    a, h = under_acne[0], under_hair[0]
    assert [d["keyword"] for d in a["diagnoses"]] == [m.keyword.name]
    assert [d["keyword"] for d in h["diagnoses"]] == [m.keyword2.name]
    assert [p["procedure"] for p in a["procedures"]] == [m.procedure.name]
    assert [p["procedure"] for p in h["procedures"]] == [m.procedure2.name]
    assert [line["medicine"] for line in a["prescription_lines"]] == [m.medicine.name]
    assert [line["medicine"] for line in h["prescription_lines"]] == [m.medicine2.name]
    assert a["investigations"] == [] and [i["investigation"] for i in h["investigations"]] == [
        m.investigation2.name
    ]
    assert a["follow_up"]["kind"] == "interval" and h["follow_up"] is None
    assert a["number"] == 1 and a["doctor"] == c.d1.name and a["consulted_on"]
    # A third journey of the patient, not linked, has no consultation.
    assert ok(_get(c, f"/journeys/{c.journey(c.p1).id}/consultations"))["items"] == []


def test_a_journeys_consultations_show_the_latest_submitted_version_and_follow_f10s_visibility(c):
    m = _masters(c)
    acne, hair = c.journey(c.p1), c.journey(c.p1)
    cid = _submitted(c, c.visit(c.p1), [acne.id, hair.id], _two_journey_body(m, acne.id, hair.id))
    ok(_reopen(c, cid), 200)
    body = _two_journey_body(m, acne.id, hair.id)
    body["diagnoses"] = [{"diagnosis_keyword_id": m.keyword2.id, "journey_id": acne.id}]
    ok(_save(c, cid, body))  # unsaved to a version: readers still see version 1
    items = ok(_get(c, f"/journeys/{acne.id}/consultations"))["items"]
    assert [d["keyword"] for d in items[0]["diagnoses"]] == [m.keyword.name] and items[0]["number"] == 1
    # The journey must be visible under F-10's own-journey rule: doctor2 (no view_all) gets 404.
    error(_get(c, f"/journeys/{acne.id}/consultations", c.users["doctor2"]), 404, "not_found")
    managed = ok(_get(c, f"/journeys/{acne.id}/consultations", c.users["manager"]))["items"]
    assert [i["id"] for i in managed] == [cid]


# --- AC5: the case sheet print data (§10.1.6) -------------------------------------------------------------


def test_the_case_sheet_print_data_holds_the_blocks_the_header_and_the_paper_size(c, set_setting):
    m = _masters(c)
    c.d1.registration_number = "INV-REG-4471"
    c.p1.address = "Invented 12 Lantern Road"
    c.db.flush()
    acne, hair = c.journey(c.p1), c.journey(c.p1)
    body = {**_two_journey_body(m, acne.id, hair.id), "allergies": "Invented: sulfa"}
    cid = c.started(c.visit(c.p1))["id"]
    for journey in (acne, hair):
        ok(c.link(cid, journey.id), 201)
    ok(_save(c, cid, body))
    ok(_note(c, cid, "findings", SECRET_FINDING, 0), 201)
    ok(_note(c, cid, "treatment_advised", "Invented: start the peel course", 0), 201)
    ok(_note(c, cid, "complaints", "Invented: dark spots", 0), 201)
    error(_get(c, f"/consultations/{cid}/print"), 409, "consultation_not_submitted")
    ok(_submit(c, cid), 201)
    set_setting("print.paper.case_sheet", "A5", organisation_id=c.org)
    sheet = ok(_get(c, f"/consultations/{cid}/print", c.users["doctor2"]))
    assert sheet["paper_size"] == "A5"
    assert sheet["header"]["branch_id"] == c.a1.id and sheet["header"]["name"]
    assert sheet["number"] == 1
    p = sheet["patient"]
    assert (p["full_name"], p["patient_number"], p["mobile"], p["address"]) == (
        c.p1.full_name, c.p1.patient_number, c.p1.mobile, "Invented 12 Lantern Road")  # fmt: skip
    assert {"age", "gender", "title"} <= set(p)
    assert sheet["consulted_on"] and sheet["doctor"] == {
        "name": c.d1.name,
        "registration_number": "INV-REG-4471",
    }
    clinical = sheet["clinical"]
    assert clinical["findings"] == SECRET_FINDING
    assert clinical["treatment_advised"] == "Invented: start the peel course"
    assert clinical["complaints"] == "Invented: dark spots"
    assert [p["procedure"] for p in clinical["procedures"]] == [m.procedure.name, m.procedure2.name]
    assert [i["investigation"] for i in clinical["investigations"]] == [m.investigation2.name]
    assert clinical["follow_up"]["kind"] == "interval" and clinical["follow_up"]["due_on"]
    assert len(clinical["diagnoses"]) == 2
    medicines = sheet["medicines"]
    assert [(r["medicine"], r["unit"], r["days"]) for r in medicines][1] == (
        m.medicine2.name,
        m.unit2.name,
        5,
    )
    assert {"medicine", "unit", "dosage", "days", "remarks"} <= set(medicines[0])
    assert sheet["prescription_text"] == "Invented prescription text"
    assert sheet["journeys"] == [c.treatment.name, c.treatment.name]
    assert sheet["allergies"] == "Invented: sulfa"
    assert sheet["footer"] == {"consultant": c.d1.name}


def test_the_print_reads_an_earlier_version_and_refuses_one_that_does_not_exist(c):
    j = c.journey(c.p1)
    cid = _submitted(c, c.visit(c.p1), [j.id], {"allergies": "Invented: none"})
    ok(_reopen(c, cid), 200)
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}, "allergies": "Invented: iodine"}))
    # While reopened, the sheet is the last submitted version.
    assert ok(_get(c, f"/consultations/{cid}/print"))["allergies"] == "Invented: none"
    ok(_submit(c, cid), 201)
    assert ok(_get(c, f"/consultations/{cid}/print"))["allergies"] == "Invented: iodine"
    earlier = ok(_get(c, f"/consultations/{cid}/print", version=1))
    assert (earlier["number"], earlier["allergies"]) == (1, "Invented: none")
    error(_get(c, f"/consultations/{cid}/print", version=3), 404, "not_found")


# --- Every read route declares its one rule (inv#3) -------------------------------------------------------

READ_ROUTES = {
    ("GET", "/consultations/queue"): "consultations.write",
    ("GET", "/consultations/{consultation_id}"): "consultations.view",
    ("GET", "/consultations/{consultation_id}/versions/{number}"): "consultations.view",
    ("GET", "/consultations/{consultation_id}/print"): "consultations.view",
    ("GET", "/patients/{patient_id}/consultations"): "consultations.view",
    ("GET", "/journeys/{journey_id}/consultations"): "consultations.view",
}


def test_every_read_route_declares_its_one_rule():
    found: dict[tuple[str, str], APIRoute] = {}
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute):
            for method in route.methods:
                found[(method, ctx.path.removeprefix(API))] = route
    for (method, path), code in READ_ROUTES.items():
        assert (method, path) in found, (method, path)
        assert _rules(found[(method, path)].dependant) == [("permission", code)], (method, path)


def _rules(dependant: Any) -> list[Any]:
    found = []
    for dep in dependant.dependencies:
        rule = getattr(dep.call, ACCESS_ATTR, None)
        if rule:
            found.append(rule)
        found.extend(_rules(dep))
    return found
