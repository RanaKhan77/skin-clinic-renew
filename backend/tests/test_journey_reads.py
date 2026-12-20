"""Journey reads: options, patient cards, the booking picker, the Treatments list, the journey detail, the
sessions and the timeline, and the journey labels in F-08's answers (F-10-T4; task #66; PRD #62 req. 9,
13, 14, 15, 16, 23; REQ-TRT-004, REQ-TRT-005; D-33; tech spec #62 §Architecture lists and timeline,
§Contracts read routes, §Testing T4; inv#2, inv#3, inv#21).

AC1 (AC-TRT-01) two journeys of one patient give two cards, each with its own completed count and next
visit, in the order Active, On hold, Completed, Discontinued. AC2 (AC-TRT-03) a journey's timeline holds
its own events and its linked appointments' events only, never another journey's and never a note text;
the notes and sessions filters hold; the sessions route is refused for reception. The own-journey rule
narrows every read; every read answers while the switch is off. Every name, number and mobile is invented
(inv#8).
"""

from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import select

from app.core.permissions import PERMISSIONS
from app.modules.appointments.models import Appointment, AppointmentStatusEvent
from app.modules.journeys.models import JourneyEvent, JourneySession
from tests.appointments_support import appointment, error, ok, patient, today
from tests.test_journeys import API, BRANCH_HEADER, J, World, key
from tests.test_journeys import w as journeys_world  # noqa: F401

SECRET_NOTE = "Invented note Zorvellian 4471"  # must never reach a timeline
SECRET_REASON = "Invented undo reason Quorvatheline 5512"
VIEW = ["journeys.view", "journeys.view_all"]
DAY = timedelta(days=1)


@pytest.fixture
def w(request: pytest.FixtureRequest) -> World:
    """The invented world of the journeys tests (``tests/test_journeys.py``)."""
    return request.getfixturevalue("journeys_world")  # type: ignore[no-any-return]


def get(w: World, path: str, headers: dict[str, str] | None = None, **params: Any) -> Any:
    return w.client.get(API + path, params=params, headers=headers or w.admin)


def linked(
    w: World, j: dict[str, Any], days: int, at: time, *, status: str = "scheduled", who: Any = None
) -> Appointment:
    """An appointment of the journey's patient (or ``who``) linked to journey ``j``, ``days`` from today."""
    row = appointment(w.db, who or w.p1, w.d1, today() + days * DAY, at, status=status)
    row.journey_id = j["id"]
    w.db.flush()
    return row


def session(
    w: World, j: dict[str, Any], *, days: int = 0, status: str = "completed", appt: Appointment | None = None
) -> JourneySession:
    """A session of journey ``j`` written directly: completed (manual, or of ``appt``), or attended."""
    row = JourneySession(
        organisation_id=w.org, branch_id=j["branch_id"], journey_id=j["id"],
        appointment_id=appt.id if appt else None, session_date=today() + days * DAY, status=status,
        source="appointment" if appt else "manual",
        attended_at=datetime.now(UTC) if appt else None,
        completed_at=datetime.now(UTC) if status == "completed" else None,
    )  # fmt: skip
    w.db.add(row)
    w.db.flush()
    return row


def appointment_event(w: World, appt: Appointment, kind: str, minutes: int = 0) -> AppointmentStatusEvent:
    row = AppointmentStatusEvent(
        organisation_id=w.org, branch_id=appt.branch_id, appointment_id=appt.id, kind=kind,
        at=datetime.now(UTC) + timedelta(minutes=minutes),
    )  # fmt: skip
    w.db.add(row)
    w.db.flush()
    return row


def ids(items: list[dict[str, Any]]) -> list[int]:
    return [i["id"] for i in items]


# --- AC1: the patient's cards --------------------------------------------------------------------


def test_two_journeys_of_one_patient_give_two_cards_each_with_its_own_count_and_next_visit(w):
    acne = w.started()
    hair = w.started(treatment_category_id=w.cat2.id, treatment_id=w.t_other.id, planned_sessions=4)
    soon_acne = linked(w, acne, 3, time(10))
    linked(w, acne, 9, time(10))
    soon_hair = linked(w, hair, 5, time(11))
    arrived = linked(w, acne, -1, time(9), status="arrived")
    session(w, acne, days=-20)
    session(w, acne, days=-10)
    session(w, acne, days=-1, status="attended", appt=arrived)  # awaiting completion: not counted
    session(w, hair, days=-2)
    cards = ok(get(w, f"/patients/{w.p1.id}/journeys"))["items"]
    assert sorted(ids(cards)) == sorted([acne["id"], hair["id"]])
    one = {c["id"]: c for c in cards}
    a, h = one[acne["id"]], one[hair["id"]]
    assert (a["progress"]["done"], a["progress"]["attended"], a["progress"]["planned"]) == (2, 1, 6)
    assert a["progress"]["next_appointment_id"] == soon_acne.id
    assert a["progress"]["last_visit"] == (today() - DAY).isoformat()
    assert (h["progress"]["done"], h["progress"]["planned"]) == (1, 4)
    assert h["progress"]["next_appointment_id"] == soon_hair.id
    for card in (a, h):  # each card names its own category, treatment, doctor and status
        assert card["status"] == "active" and card["doctor"] == w.d1.name
        assert card["writable"] is True and card["version"] >= 1
    assert (a["treatment"], a["treatment_category"]) == (w.t1.name, w.cat.name)
    assert (h["treatment"], h["treatment_category"]) == (w.t_other.name, w.cat2.name)


def test_a_card_shows_the_next_visit_on_the_branch_clock_and_none_when_nothing_is_booked(w):
    j = w.started()
    bare = ok(get(w, f"/patients/{w.p1.id}/journeys"))["items"][0]
    assert bare["progress"]["next_visit"] is None and bare["progress"]["next_appointment_id"] is None
    assert bare["progress"]["done"] == 0
    linked(w, j, 4, time(14, 30))
    card = ok(get(w, f"/patients/{w.p1.id}/journeys"))["items"][0]
    assert card["progress"]["next_date"] == (today() + 4 * DAY).isoformat()
    assert card["progress"]["next_time"] == "14:30"


def test_cards_are_ordered_active_on_hold_completed_discontinued_then_newest_start_first(w):
    closed = w.started(start_date=(today() - 40 * DAY).isoformat())
    discontinued = w.started(start_date=(today() - 30 * DAY).isoformat())
    held = w.started(start_date=(today() - 20 * DAY).isoformat())
    old_active = w.started(start_date=(today() - 10 * DAY).isoformat())
    new_active = w.started(start_date=(today() - 1 * DAY).isoformat())
    ok(w.act(closed["id"], "complete", {"notes": "Invented outcome", "version": closed["version"]}))
    ok(
        w.act(
            discontinued["id"],
            "discontinue",
            {"notes": "Invented outcome", "version": discontinued["version"]},
        )
    )
    ok(w.act(held["id"], "hold", {"version": held["version"]}))
    cards = ok(get(w, f"/patients/{w.p1.id}/journeys"))["items"]
    assert ids(cards) == [new_active["id"], old_active["id"], held["id"], closed["id"], discontinued["id"]]
    assert [c["status"] for c in cards] == ["active", "active", "on_hold", "completed", "discontinued"]
    assert cards[3]["closed_at"] is not None and cards[0]["closed_at"] is None


def test_the_cards_of_another_patient_are_not_mixed_in_and_an_unseen_patient_answers_not_found(
    w, other_world, db
):
    mine = w.started()
    other = w.started(patient_id=w.p2.id)
    assert ids(ok(get(w, f"/patients/{w.p1.id}/journeys"))["items"]) == [mine["id"]]
    assert ids(ok(get(w, f"/patients/{w.p2.id}/journeys"))["items"]) == [other["id"]]
    error(get(w, f"/patients/{10**12}/journeys"), 404, "not_found")
    foreign = patient(db, other_world.branches[0], "ZJR9001", "Invented Foreign Quist", "+919000072901")
    error(get(w, f"/patients/{foreign.id}/journeys"), 404, "not_found")


def test_cards_need_the_view_right_but_not_the_notes_or_sessions_rights(w):
    w.started()
    nothing = w.user(permissions=["patients.view"])
    error(get(w, f"/patients/{w.p1.id}/journeys", nothing), 403, "forbidden")
    reception = ok(get(w, f"/patients/{w.p1.id}/journeys", w.users["reception"]))["items"]
    assert len(reception) == 1 and reception[0]["progress"]["done"] == 0
    assert "notes" not in reception[0]


# --- The journey detail ---------------------------------------------------------------------------


def test_the_detail_holds_the_header_progress_scheduled_appointments_and_the_notes(w):
    j = w.started()
    ok(w.client.post(f"{J}/{j['id']}/notes", json={"text": SECRET_NOTE}, headers={**w.admin, **key()}), 201)
    appt = linked(w, j, 3, time(10))
    linked(w, j, -2, time(10), status="cancelled")
    body = ok(get(w, f"/journeys/{j['id']}"))
    assert body["journey"]["id"] == j["id"] and body["journey"]["status"] == "active"
    assert body["journey"]["progress"]["done"] == 0
    assert ids(body["scheduled"]) == [appt.id]  # the Scheduled one that has not ended
    assert body["patient"] == {"id": w.p1.id, "name": w.p1.full_name, "number": w.p1.patient_number}
    (note,) = body["notes"]
    assert (note["kind"], note["text"]) == ("note", SECRET_NOTE)
    assert note["author"] and note["written_at"]


def test_the_detail_leaves_out_the_notes_without_the_notes_right_and_the_patient_without_patients_view(w):
    j = w.started()
    ok(w.client.post(f"{J}/{j['id']}/notes", json={"text": SECRET_NOTE}, headers={**w.admin, **key()}), 201)
    ok(w.act(j["id"], "complete", {"notes": SECRET_NOTE, "version": j["version"]}))
    reception = get(w, f"/journeys/{j['id']}", w.users["reception"])
    body = ok(reception)
    assert "notes" not in body and SECRET_NOTE not in reception.text
    assert body["journey"]["status"] == "completed"
    plain = w.user(permissions=[*VIEW, "journeys.notes.view"])  # no patients.view
    assert ok(get(w, f"/journeys/{j['id']}", plain))["patient"] is None
    assert ok(get(w, f"/journeys/{j['id']}", w.users["manager"]))["notes"]  # the manager holds notes.view


def test_the_detail_lists_the_actions_the_user_may_take_and_none_for_reception(w):
    j = w.started()
    doctor = ok(get(w, f"/journeys/{j['id']}", w.users["doctor"]))["actions"]
    assert doctor == {
        "edit": True, "hold": True, "resume": False, "complete": True, "discontinue": True,
        "reopen": False, "add_note": True, "record_session": True, "undo_session": True,
        "complete_session": True,
    }  # fmt: skip
    assert not any(ok(get(w, f"/journeys/{j['id']}", w.users["reception"]))["actions"].values())
    staff = ok(get(w, f"/journeys/{j['id']}", w.users["procedure_staff"]))["actions"]
    assert {k for k, v in staff.items() if v} == {"add_note", "complete_session"}
    closed = ok(w.act(j["id"], "discontinue", {"notes": "Invented outcome", "version": j["version"]}))[
        "journey"
    ]
    after = ok(get(w, f"/journeys/{closed['id']}", w.admin))["actions"]
    assert {k for k, v in after.items() if v} == {"reopen"}


def test_with_the_switch_off_the_detail_shows_no_action_and_marks_the_journey_read_only(w, set_setting):
    j = w.started()
    set_setting("journeys.enabled", False, organisation_id=w.org, branch_id=w.a1.id)
    body = ok(get(w, f"/journeys/{j['id']}"))
    assert body["journey"]["writable"] is False
    assert not any(body["actions"].values())


# --- The sessions ----------------------------------------------------------------------------------


def test_the_sessions_route_is_refused_for_reception_and_the_manager_reads_it(w):
    j = w.started()
    error(get(w, f"/journeys/{j['id']}/sessions", w.users["reception"]), 403, "forbidden")
    assert ok(get(w, f"/journeys/{j['id']}/sessions", w.users["manager"]))["items"] == []


def test_the_sessions_list_numbers_completed_sessions_by_date_and_names_who_completed_them(w):
    j = w.started()
    late = session(w, j, days=-1)
    early = session(w, j, days=-9)
    arrived = linked(w, j, 0, time(9), status="arrived")
    waiting = session(w, j, days=0, status="attended", appt=arrived)
    body = ok(get(w, f"/journeys/{j['id']}/sessions", w.users["procedure_staff"]))
    by_id = {s["id"]: s for s in body["items"]}
    assert (by_id[early.id]["number"], by_id[late.id]["number"]) == (1, 2)
    assert by_id[waiting.id]["number"] is None and by_id[waiting.id]["status"] == "attended"
    assert by_id[waiting.id]["appointment_id"] == arrived.id
    assert by_id[early.id]["source"] == "manual" and by_id[early.id]["version"] >= 1
    assert body["progress"]["done"] == 2 and body["progress"]["attended"] == 1


def test_an_undone_session_shows_its_reason_only_with_the_notes_right(w):
    j = w.started()
    made = ok(w.client.post(f"{J}/{j['id']}/sessions", json={"session_date": today().isoformat()},
                            headers={**w.admin, **key()}), 201)["session"]  # fmt: skip
    ok(w.client.post(f"{J}/{j['id']}/sessions/{made['id']}/undo",
                     json={"reason": SECRET_REASON, "version": made["version"]},
                     headers={**w.admin, **key()}))  # fmt: skip
    seeing = ok(get(w, f"/journeys/{j['id']}/sessions", w.users["doctor"]))["items"]
    assert [(s["status"], s["number"], s["reason"]) for s in seeing] == [("undone", None, SECRET_REASON)]
    only_sessions = w.user(permissions=[*VIEW, "journeys.sessions.view"])
    plain = get(w, f"/journeys/{j['id']}/sessions", only_sessions)
    assert ok(plain)["items"][0]["reason"] is None and SECRET_REASON not in plain.text


# --- AC2: the timeline ------------------------------------------------------------------------------


def test_a_timeline_holds_only_its_own_events_sessions_and_appointment_events_and_never_a_note_text(w):
    j1 = w.started()
    j2 = w.started()
    ok(w.client.post(f"{J}/{j1['id']}/notes", json={"text": SECRET_NOTE}, headers={**w.admin, **key()}), 201)
    ok(w.client.post(f"{J}/{j1['id']}/sessions", json={"session_date": today().isoformat()},
                     headers={**w.admin, **key()}), 201)  # fmt: skip
    ok(
        w.client.post(
            f"{J}/{j2['id']}/notes", json={"text": "Invented other note"}, headers={**w.admin, **key()}
        ),
        201,
    )
    mine = linked(w, j1, 2, time(10))
    theirs = linked(w, j2, 2, time(11))
    appointment_event(w, mine, "booked", 1)
    appointment_event(w, mine, "arrived", 2)
    appointment_event(w, theirs, "booked", 3)
    response = get(w, f"/journeys/{j1['id']}/timeline")
    body = ok(response)
    own = {e.id for e in w.db.scalars(select(JourneyEvent).where(JourneyEvent.journey_id == j1["id"]))}
    other = {e.id for e in w.db.scalars(select(JourneyEvent).where(JourneyEvent.journey_id == j2["id"]))}
    from_journey = [i["journey_event_id"] for i in body["items"] if i["source"] == "journey"]
    assert set(from_journey) == own and not (set(from_journey) & other)
    appointments = [i for i in body["items"] if i["source"] == "appointment"]
    assert {i["appointment_id"] for i in appointments} == {mine.id}
    assert {i["kind"] for i in appointments} == {"booked", "arrived"}
    assert appointments[0]["appointment"]["doctor"] == w.d1.name
    kinds = {i["kind"] for i in body["items"] if i["source"] == "journey"}
    assert kinds == {"started", "note_added", "session_completed"}
    assert all(i["label"] for i in body["items"])
    assert SECRET_NOTE not in response.text and "Invented other note" not in response.text
    times = [i["at"] for i in body["items"]]
    assert times == sorted(times, reverse=True)  # newest first


def test_the_timeline_carries_the_names_of_edited_fields_and_the_close_event_without_its_text(w):
    j = w.started()
    edited = ok(w.patch(j["id"], {"planned_sessions": 8, "version": j["version"]}))["journey"]
    done = ok(w.act(j["id"], "complete", {"notes": SECRET_NOTE, "version": edited["version"]}))["journey"]
    ok(w.act(j["id"], "reopen", {"reason": SECRET_REASON, "version": done["version"]}))
    response = get(w, f"/journeys/{j['id']}/timeline")
    items = ok(response)["items"]
    assert [i["kind"] for i in items] == ["reopened", "completed", "edited", "started"]
    change = next(i for i in items if i["kind"] == "edited")
    assert change["fields"] == "planned_sessions"
    assert SECRET_NOTE not in response.text and SECRET_REASON not in response.text
    assert all(i["note_id"] is not None for i in items if i["kind"] in ("completed", "reopened"))


@pytest.mark.parametrize(
    ("permissions", "notes", "sessions"),
    [
        ([*VIEW], False, False),
        ([*VIEW, "journeys.notes.view"], True, False),
        ([*VIEW, "journeys.sessions.view"], False, True),
        ([*VIEW, "journeys.notes.view", "journeys.sessions.view"], True, True),
    ],
)
def test_the_timeline_follows_the_notes_and_sessions_rights(w, permissions, notes, sessions):
    j = w.started()
    ok(w.client.post(f"{J}/{j['id']}/notes", json={"text": SECRET_NOTE}, headers={**w.admin, **key()}), 201)
    made = ok(w.client.post(f"{J}/{j['id']}/sessions", json={"session_date": today().isoformat()},
                            headers={**w.admin, **key()}), 201)["session"]  # fmt: skip
    ok(w.client.post(f"{J}/{j['id']}/sessions/{made['id']}/undo",
                     json={"reason": SECRET_REASON, "version": made["version"]},
                     headers={**w.admin, **key()}))  # fmt: skip
    ok(w.act(j["id"], "complete", {"notes": "Invented outcome", "version": j["version"]}))
    items = ok(get(w, f"/journeys/{j['id']}/timeline", w.user(permissions=permissions)))["items"]
    kinds = [i["kind"] for i in items]
    assert ("note_added" in kinds) is notes
    assert any(k.startswith("session_") for k in kinds) is sessions
    if not notes:
        assert all(i["note_id"] is None for i in items)
    else:
        assert any(i["note_id"] is not None for i in items)
    if not sessions:
        assert all(i["session_id"] is None for i in items)
    assert {"started", "completed"} <= set(kinds)


def test_the_timeline_pages_newest_first_with_load_more(w, set_setting):
    j = w.started()
    for n in range(5):
        ok(w.client.post(f"{J}/{j['id']}/notes", json={"text": f"Invented note {n}"},
                         headers={**w.admin, **key()}), 201)  # fmt: skip
    set_setting("patients.page_size", 5, organisation_id=w.org)
    first = ok(get(w, f"/journeys/{j['id']}/timeline"))
    assert (first["page"], first["page_size"], first["total"], first["has_more"]) == (1, 5, 6, True)
    assert len(first["items"]) == 5
    second = ok(get(w, f"/journeys/{j['id']}/timeline", page=2))
    assert (len(second["items"]), second["has_more"]) == (1, False)
    assert second["items"][0]["kind"] == "started"  # the oldest comes last


def test_a_timeline_shows_a_linked_appointment_as_booked_moved_cancelled_arrived_or_missed(w):
    j = w.started()
    appt = linked(w, j, 2, time(10))
    for minutes, kind in enumerate(
        ("booked", "rescheduled", "cancelled", "arrived", "missed", "missed_closed")
    ):
        appointment_event(w, appt, kind, minutes)
    items = ok(get(w, f"/journeys/{j['id']}/timeline"))["items"]
    assert [i["kind"] for i in items if i["source"] == "appointment"] == [
        "missed_closed", "missed", "arrived", "cancelled", "rescheduled", "booked"
    ]  # fmt: skip


# --- The booking picker -----------------------------------------------------------------------------


def test_the_picker_lists_the_patients_active_journeys_only_with_a_label(w):
    active = w.started()
    held = w.started()
    done = w.started()
    other_patient = w.started(patient_id=w.p2.id)
    ok(w.act(held["id"], "hold", {"version": held["version"]}))
    ok(w.act(done["id"], "complete", {"notes": "Invented outcome", "version": done["version"]}))
    for who in (w.admin, w.users["reception"]):
        body = ok(get(w, "/journeys/active", who, patient_id=w.p1.id))
        assert ids(body["items"]) == [active["id"]]
        assert other_patient["id"] not in ids(body["items"])
    item = ok(get(w, "/journeys/active", patient_id=w.p1.id))["items"][0]
    assert item["label"] == w.t1.name and item["doctor"] == w.d1.name
    assert item["start_date"] == today().isoformat() and item["doctor_id"] == w.d1.id


def test_the_picker_label_is_the_category_for_a_journey_without_a_treatment(w, set_setting):
    set_setting("journeys.require_treatment", False, organisation_id=w.org)
    j = w.started(treatment_id=None)
    item = ok(get(w, "/journeys/active", patient_id=w.p1.id))["items"][0]
    assert item["id"] == j["id"] and item["label"] == w.cat.name


def test_the_picker_is_empty_with_the_switch_off_and_answers_for_the_branch_asked(w, set_setting):
    j = w.started()
    assert ids(ok(get(w, "/journeys/active", patient_id=w.p1.id, branch_id=w.a1.id))["items"]) == [j["id"]]
    assert ok(get(w, "/journeys/active", patient_id=w.p1.id, branch_id=w.a2.id))["items"] == []
    set_setting("journeys.enabled", False, organisation_id=w.org, branch_id=w.a1.id)
    assert ok(get(w, "/journeys/active", patient_id=w.p1.id))["items"] == []
    assert ids(ok(get(w, f"/patients/{w.p1.id}/journeys"))["items"]) == [j["id"]]  # still readable


def test_the_picker_needs_the_view_or_booking_right_and_a_visible_patient(w):
    w.started()
    booker = w.user(permissions=["appointments.manage", "journeys.view_all"])
    assert len(ok(get(w, "/journeys/active", booker, patient_id=w.p1.id))["items"]) == 1
    nothing = w.user(permissions=["patients.view"])
    error(get(w, "/journeys/active", nothing, patient_id=w.p1.id), 403, "forbidden")
    error(get(w, "/journeys/active", patient_id=10**12), 404, "not_found")


# --- The Treatments list ----------------------------------------------------------------------------


def _search(w: World, headers: dict[str, str] | None = None, **body: Any) -> Any:
    return w.client.post(f"{J}/search", json=body, headers=headers or w.admin)


def test_the_list_defaults_to_active_and_counts_every_status(w):
    a = w.started()
    b = w.started(patient_id=w.p2.id)
    held = w.started()
    done = w.started()
    ok(w.act(held["id"], "hold", {"version": held["version"]}))
    ok(w.act(done["id"], "complete", {"notes": "Invented outcome", "version": done["version"]}))
    body = ok(_search(w))
    assert sorted(ids(body["items"])) == sorted([a["id"], b["id"]])
    assert body["total"] == 2 and body["page"] == 1
    assert body["counts"] == {"active": 2, "on_hold": 1, "completed": 1, "discontinued": 0}
    assert ids(ok(_search(w, status="completed"))["items"]) == [done["id"]]
    assert ids(ok(_search(w, status="on_hold"))["items"]) == [held["id"]]
    error(_search(w, status="paused"), 422, "invalid_value")


def test_the_list_filters_by_category_doctor_and_patient_text_and_the_counts_follow(w):
    acne = w.started()
    hair = w.started(treatment_category_id=w.cat2.id, treatment_id=w.t_other.id, doctor_id=w.d2.id)
    second = w.started(patient_id=w.p2.id)
    assert ids(ok(_search(w, treatment_category_id=w.cat2.id))["items"]) == [hair["id"]]
    assert ids(ok(_search(w, doctor_id=w.d2.id))["items"]) == [hair["id"]]
    by_name = ok(_search(w, q="Second Quist"))
    assert ids(by_name["items"]) == [second["id"]]
    assert by_name["counts"]["active"] == 1  # counts follow the filters other than the status
    assert sorted(ids(ok(_search(w, q="ZJR000"))["items"])) == sorted([acne["id"], hair["id"], second["id"]])
    assert ids(ok(_search(w, q="9000072002"))["items"]) == [second["id"]]
    assert ok(_search(w, q="No Such Person"))["items"] == []


def test_the_list_shows_the_patient_only_with_patients_view(w):
    w.started()
    row = ok(_search(w))["items"][0]
    assert (row["patient_name"], row["patient_number"]) == (w.p1.full_name, w.p1.patient_number)
    assert row["treatment"] == w.t1.name and row["progress"]["planned"] == 6
    quiet = w.user(permissions=[*VIEW])
    plain = _search(w, quiet)
    hidden = ok(plain)["items"][0]
    assert hidden["patient_name"] is None and hidden["patient_number"] is None
    assert w.p1.full_name not in plain.text and w.p1.patient_number not in plain.text
    error(_search(w, quiet, q="Orlena"), 403, "forbidden")  # no probing of names without patients.view


def test_the_list_pages_by_the_patients_page_size(w, set_setting):
    for _ in range(6):
        w.started()
    set_setting("patients.page_size", 5, organisation_id=w.org)
    first, second = ok(_search(w)), ok(_search(w, page=2))
    assert (first["total"], first["page_size"], len(first["items"]), len(second["items"])) == (6, 5, 5, 1)
    assert not set(ids(first["items"])) & set(ids(second["items"]))


def test_the_list_needs_the_view_right_and_answers_with_the_switch_off(w, set_setting):
    w.started()
    error(_search(w, w.user(permissions=["patients.view"])), 403, "forbidden")
    set_setting("journeys.enabled", False, organisation_id=w.org, branch_id=w.a1.id)
    body = ok(_search(w))
    assert len(body["items"]) == 1 and body["items"][0]["writable"] is False


# --- The own-journey rule ---------------------------------------------------------------------------


def test_a_doctor_without_view_all_sees_only_their_own_journeys_on_cards_the_list_and_the_picker(w):
    mine = w.started(doctor_id=w.d1.id)
    theirs = w.started(doctor_id=w.d2.id)
    doctor, doctor2, unlinked = w.users["doctor"], w.users["doctor2"], w.users["unlinked_doctor"]
    assert ids(ok(get(w, f"/patients/{w.p1.id}/journeys", doctor))["items"]) == [mine["id"]]
    assert ids(ok(get(w, f"/patients/{w.p1.id}/journeys", doctor2))["items"]) == [theirs["id"]]
    assert ok(get(w, f"/patients/{w.p1.id}/journeys", unlinked))["items"] == []
    assert ids(ok(_search(w, doctor))["items"]) == [mine["id"]]
    assert ids(ok(_search(w, doctor, doctor_id=w.d2.id))["items"]) == []  # another doctor's filter finds none
    assert ok(_search(w, doctor))["counts"]["active"] == 1
    assert ids(ok(get(w, "/journeys/active", doctor, patient_id=w.p1.id))["items"]) == [mine["id"]]
    error(get(w, f"/journeys/{theirs['id']}", doctor), 404, "not_found")
    error(get(w, f"/journeys/{theirs['id']}/timeline", doctor), 404, "not_found")
    error(get(w, f"/journeys/{theirs['id']}/sessions", doctor), 404, "not_found")
    both = ok(get(w, f"/patients/{w.p1.id}/journeys"))["items"]  # the administrator sees both
    assert sorted(ids(both)) == sorted([mine["id"], theirs["id"]])
    assert sorted(ids(ok(_search(w, w.users["reception"]))["items"])) == sorted([mine["id"], theirs["id"]])


# --- The options -------------------------------------------------------------------------------------


def test_the_options_hold_what_the_start_dialog_and_the_screens_need(w):
    body = ok(get(w, "/journeys/options", {**w.admin, BRANCH_HEADER: str(w.a1.id)}))
    assert {c["id"] for c in body["categories"]} == {w.cat.id, w.cat2.id}  # not the inactive one
    treatment_ids = {t["id"] for t in body["treatments"]}
    assert treatment_ids == {w.t1.id, w.t1b.id, w.t_other.id}  # clinical and active only
    one = next(t for t in body["treatments"] if t["id"] == w.t_other.id)
    assert one["treatment_category_id"] == w.cat2.id and "default_sessions" in one
    assert {d["id"] for d in body["doctors"]} == {w.d1.id, w.d2.id}  # the doctors of the active branch
    assert [s["value"] for s in body["statuses"]] == ["active", "on_hold", "completed", "discontinued"]
    assert body["enabled"] is True and body["require_treatment"] is True
    assert body["max_future_start_days"] == 30 and body["today"] == today().isoformat()
    assert body["branch_id"] == w.a1.id and body["doctor_id"] is None
    assert set(body["can"]) == {c for c in PERMISSIONS if c.startswith("journeys.")}
    assert all(body["can"].values())  # the administrator holds all eleven


def test_the_options_follow_the_user_and_the_switch(w, set_setting):
    doctor = ok(get(w, "/journeys/options", {**w.users["doctor"], BRANCH_HEADER: str(w.a1.id)}))
    assert [d["id"] for d in doctor["doctors"]] == [w.d1.id] and doctor["doctor_id"] == w.d1.id
    assert doctor["can"]["journeys.create"] is True and doctor["can"]["journeys.view_all"] is False
    reception = ok(get(w, "/journeys/options", {**w.users["reception"], BRANCH_HEADER: str(w.a1.id)}))
    assert reception["can"]["journeys.close"] is False and reception["can"]["journeys.view"] is True
    assert {d["id"] for d in reception["doctors"]} == {w.d1.id, w.d2.id}
    set_setting("journeys.enabled", False, organisation_id=w.org, branch_id=w.a1.id)
    off = ok(get(w, "/journeys/options", {**w.admin, BRANCH_HEADER: str(w.a1.id)}))
    assert off["enabled"] is False
    other = ok(get(w, "/journeys/options", {**w.admin, BRANCH_HEADER: str(w.a2.id)}))
    assert other["enabled"] is True and [d["id"] for d in other["doctors"]] == [w.d3.id]
    set_setting("journeys.require_treatment", False, organisation_id=w.org)
    assert ok(get(w, "/journeys/options"))["require_treatment"] is False


# --- Journey labels and type flags in F-08's answers -------------------------------------------------


def test_appointment_answers_carry_the_journey_id_and_label(w):
    j = w.started()
    on_day = today() + 5 * DAY
    linked_row = appointment(w.db, w.p1, w.d1, on_day, time(10))
    linked_row.journey_id = j["id"]
    free_row = appointment(w.db, w.p2, w.d1, on_day, time(11))
    w.db.flush()
    day = ok(w.client.get(f"{API}/appointments/day", params={"date": on_day.isoformat()}, headers=w.admin))
    rows = {r["id"]: r for r in day["appointments"]}
    assert rows[linked_row.id]["journey"] == {"id": j["id"], "label": w.t1.name}
    assert rows[free_row.id]["journey"] is None
    one = ok(w.client.get(f"{API}/appointments/{linked_row.id}", headers=w.admin))
    assert one["appointment"]["journey"] == {"id": j["id"], "label": w.t1.name}
    assert one["appointment"]["journey_id"] == j["id"]


def test_appointment_answers_name_another_doctors_journey_only_with_view_all(w):
    """Review #66 F1 (PRD req. 23): the label of a journey the user may not see is not sent; the id stays."""
    theirs = w.started(doctor_id=w.d2.id)
    on_day = today() + 5 * DAY
    row = appointment(w.db, w.p1, w.d1, on_day, time(10))  # the doctor user's, linked to d2's journey
    row.journey_id = theirs["id"]
    w.db.flush()
    params = {"date": on_day.isoformat()}
    doctor = w.users["doctor"]
    day = ok(w.client.get(f"{API}/appointments/day", params=params, headers=doctor))
    seen = {r["id"]: r for r in day["appointments"]}[row.id]
    assert seen["journey_id"] == theirs["id"] and seen["journey"] is None
    one = ok(w.client.get(f"{API}/appointments/{row.id}", headers=doctor))["appointment"]
    assert one["journey_id"] == theirs["id"] and one["journey"] is None
    no_view_all = w.user(permissions=["appointments.view", "appointments.view_all", "journeys.view"])
    day = ok(w.client.get(f"{API}/appointments/day", params=params, headers=no_view_all))
    assert {r["id"]: r for r in day["appointments"]}[row.id]["journey"] is None
    for headers in (w.users["reception"], w.admin):  # journeys.view_all
        day = ok(w.client.get(f"{API}/appointments/day", params=params, headers=headers))
        label = {r["id"]: r for r in day["appointments"]}[row.id]["journey"]
        assert label == {"id": theirs["id"], "label": w.t1.name}


def test_the_appointment_options_carry_the_type_flags_and_journeys_enabled(w, set_setting):
    from app.modules.masters.models.lists import AppointmentType

    flagged = AppointmentType(
        organisation_id=w.org, name="Invented Course Visit", needs_journey=True, counts_as_session=True
    )
    w.db.add(flagged)
    w.db.flush()
    body = ok(w.client.get(f"{API}/appointments/options", headers={**w.admin, BRANCH_HEADER: str(w.a1.id)}))
    types = {t["id"]: t for t in body["appointment_types"]}
    assert (types[flagged.id]["needs_journey"], types[flagged.id]["counts_as_session"]) == (True, True)
    assert all(
        isinstance(t["needs_journey"], bool) and isinstance(t["counts_as_session"], bool)
        for t in types.values()
    )
    assert body["journeys_enabled"] is True
    assert {b["id"]: b["journeys_enabled"] for b in body["branches"]} == {w.a1.id: True, w.a2.id: True}
    set_setting("journeys.enabled", False, organisation_id=w.org, branch_id=w.a1.id)
    off = ok(w.client.get(f"{API}/appointments/options", headers={**w.admin, BRANCH_HEADER: str(w.a1.id)}))
    assert off["journeys_enabled"] is False
    assert {b["id"]: b["journeys_enabled"] for b in off["branches"]} == {w.a1.id: False, w.a2.id: True}


# --- F-09-T5: the consultation source of the timeline (task #83; AC-CON-03; tech spec #78 Journey history) -
# The deliberate extension of this file (tech spec #78 §Testing): the cases above are unchanged; a
# consultation's submitted versions show on the timelines of the journeys their snapshot links, ids and
# labels only, and only for a user holding ``consultations.view``.


def test_filter_timeline_drops_consultation_items_only_without_the_consultations_right():
    from app.modules.journeys import rules

    at = datetime.now(UTC)
    own = rules.TimelineItem(source=rules.JOURNEY_SOURCE, event_id=1, kind="started", label="Started", at=at)
    consulted = rules.TimelineItem(
        source=rules.CONSULTATION_SOURCE,
        event_id=2,
        kind="consultation_submitted",
        label="Consultation submitted",
        at=at,
        consultation_id=7,
    )
    items = [own, consulted]
    assert rules.filter_timeline(items, True, True) == items  # the default keeps them (existing callers)
    kept = rules.filter_timeline(items, True, True, can_consultations=False)
    assert [i.source for i in kept] == [rules.JOURNEY_SOURCE]


@pytest.fixture
def cs(client, db, world):
    """The consultation scene (``tests/consultations_support.py``)."""
    from tests.consultations_support import build

    return build(client, db, world)


def _consulted(cs: Any, journey_ids: list[int], allergies: str) -> int:
    from tests.test_consultation_content import _save
    from tests.test_consultation_lifecycle import _submit

    cid = cs.started(cs.visit(cs.p1))["id"]
    for journey_id in journey_ids:
        ok(cs.link(cid, journey_id), 201)
    ok(_save(cs, cid, {"follow_up": {"kind": "not_required"}, "allergies": allergies}))
    ok(_submit(cs, cid), 201)
    return cid


def test_the_timeline_shows_each_submitted_version_of_a_linked_consultation_without_clinical_text(cs):
    from tests.test_consultation_content import _save
    from tests.test_consultation_lifecycle import _reopen, _submit

    linked_one, other = cs.journey(cs.p1), cs.journey(cs.p1)
    cid = _consulted(cs, [linked_one.id], SECRET_NOTE)
    ok(_reopen(cs, cid, SECRET_REASON), 200)
    ok(_save(cs, cid, {"follow_up": {"kind": "not_required"}, "allergies": SECRET_NOTE}))
    ok(_submit(cs, cid), 201)
    response = cs.client.get(f"{API}/journeys/{linked_one.id}/timeline", headers=cs.admin)
    items = ok(response)["items"]
    shown = [i for i in items if i["source"] == "consultation"]
    assert [i["label"] for i in shown] == ["Consultation amended · version 2", "Consultation submitted"]
    assert {i["consultation_id"] for i in shown} == {cid}
    assert all(i["user"] and i["consultation"]["doctor"] == cs.d1.name for i in shown)
    assert [i["consultation"]["number"] for i in shown] == [2, 1]
    assert SECRET_NOTE not in response.text and SECRET_REASON not in response.text
    assert all(i["consultation_id"] is None for i in items if i["source"] != "consultation")
    # A journey the consultation does not link has no consultation item.
    unlinked = ok(cs.client.get(f"{API}/journeys/{other.id}/timeline", headers=cs.admin))["items"]
    assert not [i for i in unlinked if i["source"] == "consultation"]


def test_the_timelines_consultation_items_need_the_consultations_view_right(cs):
    journey = cs.journey(cs.p1)
    _consulted(cs, [journey.id], "Invented: none")
    url = f"{API}/journeys/{journey.id}/timeline"
    without = cs.user(permissions=["journeys.view", "journeys.view_all"])
    assert not [i for i in ok(cs.client.get(url, headers=without))["items"] if i["source"] == "consultation"]
    with_view = cs.user(permissions=["journeys.view", "journeys.view_all", "consultations.view"])
    assert [i["source"] for i in ok(cs.client.get(url, headers=with_view))["items"]].count(
        "consultation"
    ) == 1
    # A draft never submitted has no version and so no timeline item.
    draft = cs.started(cs.visit(cs.p1))["id"]
    ok(cs.link(draft, journey.id), 201)
    assert [i["source"] for i in ok(cs.client.get(url, headers=cs.admin))["items"]].count("consultation") == 1
