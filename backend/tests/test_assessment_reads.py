"""Assessment reads: the form's options, the patient panel, the detail, one version and the Update
pre-fill (F-07-T4; task #74; Master PRD F-07-T02/T04; PRD #70 req. 7, 8, 9, 11; REQ-ASM-005,
REQ-ASM-009; D-06; tech spec #70 §Architecture (returning patient, doctor's view), §Contracts read
routes, Open architecture decision 2, §Testing T4).

AC1 (AC-ASM-02) a patient with no assessment on today's visit shows "not done" with the fill action for
a user holding ``assessments.fill``, and nothing else is blocked. AC2 ``suggest_update`` is true only for
an Active journey started after the last assessment that the user may see. AC3 the detail shows its own
template version with deactivated items marked; a version lists what it changed; the pre-fill drops
removed questions and options. AC4b no read leaks free text where it is not the record's own content,
journey data or another patient's answers. Every name, question, option and answer is invented (inv#8).
"""

import logging
import zlib
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select

from app.core.ratelimit import sign_in_limiter
from app.devdata.synthetic import Synthetic
from app.modules.access.models import AppUser
from app.modules.assessments import rules
from app.modules.assessments.models import AssessmentVersion
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters.models.doctors import Doctor
from app.modules.patients.models import Patient
from tests.appointments_support import close_patient, doctor, error, ok
from tests.conftest import PASSWORD, sign_in
from tests.test_assessments import (
    API,
    SECRET_ANSWER,
    SECRET_OBSERVATION,
    A,
    World,
    payload,
)
from tests.test_assessments import w as assessments_world  # noqa: F401

SECRETS = (SECRET_ANSWER, SECRET_OBSERVATION)


def _no_secret(text: str) -> None:
    for secret in SECRETS:
        assert secret not in text


def panel(w: World, who: Patient, headers: dict[str, str] | None = None, **params: Any) -> Any:
    return w.client.get(
        f"{API}/patients/{who.id}/assessments", params=params, headers=headers or w.users["reception"]
    )


def user(w: World, username: str, permissions: list[str], *, doctor_id: int | None = None) -> dict[str, str]:
    gen = Synthetic(w.db, seed=zlib.crc32(username.encode()) % 10_000 + 100)
    role = gen.role(w.world.organisation, f"invented_{username.replace('.', '_')}", permissions)
    made = gen.user(w.world.organisation, username, PASSWORD, roles=[role], branches=[w.a1, w.a2])
    if doctor_id is not None:
        made.doctor_id = doctor_id
        w.db.flush()
    sign_in_limiter.reset()
    return sign_in(w.client, made.username)


def journey(
    w: World, who: Patient, *, doc: Doctor, after: datetime, status: str = "active"
) -> TreatmentJourney:
    """An invented journey of ``who`` recorded at ``after`` (its ``created_at``)."""
    row = TreatmentJourney(
        organisation_id=w.org,
        branch_id=w.a1.id,
        patient_id=who.id,
        treatment_category_id=w.cat.id,
        doctor_id=doc.id,
        start_date=after.date(),
        status=status,
        closed_at=None if status in ("active", "on_hold") else after,
        created_at=after,
    )
    w.db.add(row)
    w.db.flush()
    return row


def last_filled_at(w: World, assessment_id: int) -> datetime:
    w.db.expire_all()
    return max(
        w.db.scalars(
            select(AssessmentVersion.filled_at).where(AssessmentVersion.assessment_id == assessment_id)
        )
    )


@pytest.fixture
def w(request: pytest.FixtureRequest) -> World:
    return request.getfixturevalue("assessments_world")  # type: ignore[no-any-return]


# --- The pure rule (inv#9) ------------------------------------------------------------------------------


def test_suggest_update_is_true_only_for_a_journey_started_after_the_last_assessment():
    at = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    assert rules.suggest_update(at, [at + timedelta(minutes=1)]) is True
    assert rules.suggest_update(at, [at - timedelta(days=3), at + timedelta(seconds=1)]) is True
    assert rules.suggest_update(at, [at - timedelta(days=3)]) is False
    assert rules.suggest_update(at, [at]) is False
    assert rules.suggest_update(at, []) is False
    assert rules.suggest_update(None, [at]) is False  # no assessment: Fill, not Update


# --- Options --------------------------------------------------------------------------------------------


def test_the_options_hold_the_active_masters_the_current_version_the_rights_and_today(w):
    body = ok(w.client.get(f"{A}/options", headers=w.users["reception"]))
    concerns = {c["id"] for c in body["concerns"]}
    assert {w.concern.id, w.concern2.id} <= concerns and w.concern_off.id not in concerns
    assert w.area.id in {a["id"] for a in body["areas"]}
    assert w.area_off.id not in {a["id"] for a in body["areas"]}
    categories = {c["id"] for c in body["treatment_categories"]}
    assert w.cat.id in categories and w.cat_off.id not in categories
    current = w.current()
    template = body["template"]
    assert (template["id"], template["number"], template["version"]) == (
        current["id"],
        current["number"],
        current["version"],
    )
    assert template["template_id"] == w.template_id and template["ready"] is True
    assert [q["id"] for q in template["questions"]] == [q["id"] for q in current["questions"]]
    assert body["can"] == {
        "assessments.view": True,
        "assessments.fill": True,
        "assessments.update": False,
        "checklists.manage": False,
    }
    assert body["branch_id"] == w.a1.id and body["today"]


def test_the_options_say_when_the_version_is_not_ready(w):
    w.save_template([*payload(w.current()), {"text": "Invented: new choice", "kind": "multiple_choice"}])
    template = ok(w.client.get(f"{A}/options", headers=w.users["doctor"]))["template"]
    assert template["ready"] is False and len(template["not_ready"]) == 1


# --- The patient panel (AC1, AC-ASM-02) -----------------------------------------------------------------


def test_a_patient_with_no_assessment_today_shows_not_done_and_fill_and_nothing_else_is_blocked(w):
    visit = w.visit(w.p1)
    body = ok(panel(w, w.p1))
    [today] = body["visits"]
    assert today["visit_id"] == visit.id and today["visit_number"] == visit.visit_number
    assert today["status"] == "not_done" and today["assessment"] is None and today["can_fill"] is True
    assert body["latest"] is None and body["items"] == [] and body["total"] == 0
    assert body["suggest_update"] is False
    # A user without fill sees the status, not the action.
    [seen] = ok(panel(w, w.p1, w.users["manager"]))["visits"]
    assert seen["status"] == "not_done" and seen["can_fill"] is False
    # Nothing else is blocked (D-06): the patient's details and journeys answer, and a new visit for
    # the patient is assessed independently.
    ok(w.client.get(f"{API}/patients/{w.p1.id}", headers=w.users["doctor"]))
    ok(w.client.get(f"{API}/patients/{w.p1.id}/journeys", headers=w.users["doctor"]))
    made = w.filled(w.visit(w.p1), w.users["doctor"])
    states = {v["visit_id"]: v["status"] for v in ok(panel(w, w.p1, w.users["doctor"]))["visits"]}
    assert states == {visit.id: "not_done", made["visit_id"]: "done"}


def test_the_panel_lists_only_todays_visits_at_the_active_branch(w):
    w.visit(w.p1, days_ago=1)
    w.visit(w.p1, branch=w.a2)
    today = w.visit(w.p1)
    assert [v["visit_id"] for v in ok(panel(w, w.p1))["visits"]] == [today.id]


def test_a_done_visit_shows_the_status_and_the_latest_summary_without_free_text(w):
    visit = w.visit(w.p1)
    made = w.filled(visit)
    ok(w.update(made), 201)
    r = panel(w, w.p1)
    body = ok(r)
    [today] = body["visits"]
    assert today["status"] == "done" and today["can_fill"] is False
    assert today["assessment"]["id"] == made["id"] and today["assessment"]["number"] == 2
    latest = body["latest"]
    assert latest["id"] == made["id"] and latest["number"] == 2 and latest["kind"] == "updated"
    assert latest["filled_by"] == w.user_ids["doctor"] and latest["filled_by_name"]
    assert latest["primary_concern"] == {"id": w.concern.id, "name": w.concern.name, "is_active": True}
    assert [c["id"] for c in latest["secondary_concerns"]] == [w.concern2.id]
    assert [c["id"] for c in latest["treatment_interests"]] == [w.cat.id]
    assert [c["id"] for c in latest["areas"]] == [w.area.id]
    assert [i["id"] for i in body["items"]] == [made["id"]] and body["total"] == 1
    assert "observations" not in r.text and "text_value" not in r.text and "answers" not in latest
    _no_secret(r.text)


def test_a_returning_patient_sees_the_latest_assessment_and_the_list_is_newest_first(w):
    first = w.filled(w.visit(w.p1, days_ago=0))
    second = ok(w.carry(w.visit(w.p1), first["id"]), 201)["assessment"]
    w.visit(w.p1)  # a third visit today, not assessed yet
    body = ok(panel(w, w.p1))
    assert body["latest"]["id"] == second["id"] and body["latest"]["origin"] == "carry_forward"
    assert [i["id"] for i in body["items"]] == [second["id"], first["id"]]
    assert sorted(v["status"] for v in body["visits"]) == ["done", "done", "not_done"]


def test_the_panel_is_paged_by_the_patients_page_size(w, set_setting):
    size = 5
    set_setting("patients.page_size", size, organisation_id=w.org)
    made = [w.filled(w.visit(w.p1)) for _ in range(size + 1)]
    one = ok(panel(w, w.p1))
    two = ok(panel(w, w.p1, page=2))
    assert one["total"] == size + 1 and one["page_size"] == size and len(one["items"]) == size
    assert [i["id"] for i in two["items"]] == [made[0]["id"]]
    error(panel(w, w.p1, page=0), 422, "validation_error")


def test_the_panel_never_shows_another_patients_assessments(w):
    w.filled(w.visit(w.p2))
    body = ok(panel(w, w.p1))
    assert body["latest"] is None and body["items"] == []


def test_the_panel_of_a_closed_patient_offers_no_fill(w):
    visit = w.visit(w.p1)
    close_patient(w.db, w.p1, w.p2, w.world.users["admin"].id)
    [today] = ok(panel(w, w.p1))["visits"]
    assert today["visit_id"] == visit.id and today["status"] == "not_done" and today["can_fill"] is False


def test_doctors_see_every_patients_assessments_at_their_branches(w):
    other_doc = doctor(w.db, w.a1, "Dr Invented Otherone")
    linked = user(w, "inv.asr.linked", ["assessments.view"], doctor_id=other_doc.id)
    made = w.filled(w.visit(w.p1))  # the visit's doctor is w.doc, not the linked doctor
    assert ok(panel(w, w.p1, linked))["latest"]["id"] == made["id"]
    assert ok(w.client.get(f"{A}/{made['id']}", headers=linked))["assessment"]["id"] == made["id"]


# --- Suggest Update (AC2; Open architecture decision 2) -------------------------------------------------


def test_suggest_update_for_an_active_journey_started_after_the_last_assessment(w):
    made = w.filled(w.visit(w.p1))
    journey(w, w.p1, doc=w.doc, after=last_filled_at(w, made["id"]) + timedelta(minutes=5))
    assert ok(panel(w, w.p1))["suggest_update"] is True


def test_no_suggestion_for_an_older_or_closed_journey(w):
    made = w.filled(w.visit(w.p1))
    at = last_filled_at(w, made["id"])
    journey(w, w.p1, doc=w.doc, after=at - timedelta(days=2))
    journey(w, w.p1, doc=w.doc, after=at + timedelta(minutes=5), status="completed")
    journey(w, w.p1, doc=w.doc, after=at + timedelta(minutes=5), status="discontinued")
    journey(w, w.p1, doc=w.doc, after=at + timedelta(minutes=5), status="on_hold")
    assert ok(panel(w, w.p1))["suggest_update"] is False


def test_no_suggestion_for_a_journey_the_user_may_not_see(w):
    made = w.filled(w.visit(w.p1))
    at = last_filled_at(w, made["id"])
    other_doc = doctor(w.db, w.a1, "Dr Invented Elsewhere")
    journey(w, w.p1, doc=other_doc, after=at + timedelta(minutes=5))
    # Reception holds journeys.view_all and sees it; a doctor sees only the journeys of the doctor linked
    # to their account (F-10's own-journey rule); a user without journeys.view sees none.
    assert ok(panel(w, w.p1))["suggest_update"] is True
    assert ok(panel(w, w.p1, w.users["doctor"]))["suggest_update"] is False
    own = w.db.scalar(select(AppUser).where(AppUser.id == w.user_ids["doctor"]))
    assert own is not None
    own.doctor_id = other_doc.id
    w.db.flush()
    assert ok(panel(w, w.p1, w.users["doctor"]))["suggest_update"] is True
    no_journeys = user(w, "inv.asr.nojourney", ["assessments.view", "journeys.view_all"])
    assert ok(panel(w, w.p1, no_journeys))["suggest_update"] is False


def test_the_panel_carries_no_journey_data(w):
    made = w.filled(w.visit(w.p1))
    journey(w, w.p1, doc=w.doc, after=last_filled_at(w, made["id"]) + timedelta(minutes=5))
    body = ok(panel(w, w.p1))
    assert body["suggest_update"] is True
    assert [k for k in _keys(body) if "journey" in k] == []  # only the boolean, never a journey


def _keys(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [*value, *(k for v in value.values() for k in _keys(v))]
    if isinstance(value, list):
        return [k for v in value for k in _keys(v)]
    return []


# --- Detail and one version (AC3) -----------------------------------------------------------------------


def test_the_detail_shows_its_own_template_version_with_deactivated_items_marked(w):
    old = w.current()
    made = w.filled(w.visit(w.p1))
    changed = payload(old)
    changed[2]["is_active"] = False  # the free-text question is removed
    changed[0]["options"][0]["is_active"] = False  # the chosen option is removed
    changed.append({"text": "Invented: sun exposure", "kind": "yes_no"})
    assert w.save_template(changed)["created"] is True
    w.concern2.is_active = False
    w.db.flush()
    body = ok(w.client.get(f"{A}/{made['id']}", headers=w.users["doctor"]))
    template = body["template"]
    assert template["id"] == old["id"] and template["number"] == 1
    assert [q["id"] for q in template["questions"]] == [q["id"] for q in old["questions"]]
    free = next(q for q in template["questions"] if q["kind"] == "free_text" and q["required"] is False)
    assert free["is_active"] is True  # its own version is unchanged
    retired = next(q for q in template["questions"] if not q["is_active"])
    assert retired["text"] == "Invented: an old question"  # deactivated in its own version: marked
    single = template["questions"][0]
    assert [o["is_active"] for o in single["options"]] == [True, True, False]
    latest = body["latest"]
    assert latest["number"] == 1 and latest["observations"] == SECRET_OBSERVATION
    assert latest["secondary_concerns"] == [
        {"id": w.concern2.id, "name": w.concern2.name, "is_active": False}
    ]
    answers = {a["question_id"]: a for a in latest["answers"]}
    assert answers[free["id"]]["text_value"] == SECRET_ANSWER
    assert answers[single["id"]]["option_ids"] == [single["options"][0]["id"]]
    assert body["assessment"]["template_version_id"] == old["id"]
    assert body["can"]["assessments.update"] is True


def test_the_version_history_is_newest_first_with_who_when_and_what_changed(w):
    made = w.filled(w.visit(w.p1))
    single = w.q("single_choice")
    answers = w.body(w.visit(w.p2))["answers"]
    answers[0]["option_ids"] = [single["options"][1]["id"]]
    ok(w.update(made, answers=answers), 201)
    body = ok(w.client.get(f"{A}/{made['id']}", headers=w.users["manager"]))
    two, one = body["versions"]
    assert (two["number"], two["kind"], two["filled_by"]) == (2, "updated", w.user_ids["doctor"])
    assert (one["number"], one["kind"], one["filled_by"]) == (1, "filled", w.user_ids["reception"])
    assert two["filled_by_name"] and one["filled_by_name"] and two["filled_at"] and one["filled_at"]
    assert two["changed"] == {"fields": [], "question_ids": [single["id"]]}
    assert set(one["changed"]["fields"]) >= {"primary_concern_id", "observations"}
    assert body["latest"]["number"] == 2
    # One version and what it changed (AC-ASM-03: both versions readable with who and when).
    v1 = ok(w.client.get(f"{A}/{made['id']}/versions/1", headers=w.users["manager"]))["version"]
    v2 = ok(w.client.get(f"{A}/{made['id']}/versions/2", headers=w.users["manager"]))["version"]
    assert (v1["number"], v1["filled_by"]) == (1, w.user_ids["reception"])
    assert (v2["number"], v2["filled_by"]) == (2, w.user_ids["doctor"])
    assert {a["question_id"]: a["option_ids"] for a in v1["answers"]}[single["id"]] == [
        single["options"][0]["id"]
    ]
    assert v2["changed"] == {"fields": [], "question_ids": [single["id"]]}
    error(w.client.get(f"{A}/{made['id']}/versions/3", headers=w.users["manager"]), 404, "not_found")
    error(w.client.get(f"{A}/{made['id']}/versions/0", headers=w.users["manager"]), 404, "not_found")


# --- The Update pre-fill (AC3) --------------------------------------------------------------------------


def test_the_prefill_maps_the_last_answers_onto_the_current_version(w):
    old = w.current()
    made = w.filled(w.visit(w.p1))
    changed = payload(old)
    changed[2]["is_active"] = False  # the free-text question is removed: its answer is dropped
    multi = changed[1]
    multi["options"][0]["is_active"] = False  # one chosen option is removed: dropped, the other kept
    changed.append({"text": "Invented: sun exposure", "kind": "yes_no"})  # new: starts empty
    assert w.save_template(changed)["created"] is True
    new = w.current()
    w.area.is_active = False  # an inactive master value is dropped from the fixed fields
    w.db.flush()
    body = ok(w.client.get(f"{A}/{made['id']}/prefill", headers=w.users["reception"]))
    assert body["carried_from_id"] == made["id"]
    assert body["template"]["id"] == new["id"] and body["template"]["ready"] is True
    content = body["content"]
    assert content["primary_concern_id"] == w.concern.id
    assert content["secondary_concern_ids"] == [w.concern2.id]
    assert content["treatment_interest_ids"] == [w.cat.id]
    assert content["area_ids"] == []
    by_key = {q["question_key"]: q for q in new["questions"]}
    got = {
        next(q["question_key"] for q in new["questions"] if q["id"] == a["question_id"]): a
        for a in content["answers"]
    }
    single_key, multi_key, free_key, yes_key = (q["question_key"] for q in old["questions"][:4])
    assert set(got) == {single_key, multi_key, yes_key}
    assert free_key not in got
    kept = [o["id"] for o in by_key[multi_key]["options"] if o["is_active"]]
    assert got[multi_key]["option_ids"] == kept and len(kept) == 1
    assert got[yes_key]["yes_no"] is True
    assert all(a["question_id"] in {q["id"] for q in new["questions"]} for a in content["answers"])
    assert body["last"]["number"] == 1 and body["last"]["filled_by"] == w.user_ids["reception"]


def test_the_prefill_answers_not_ready_and_needs_fill(w):
    made = w.filled(w.visit(w.p1))
    error(w.client.get(f"{A}/{made['id']}/prefill", headers=w.users["manager"]), 403, "forbidden")
    w.save_template([*payload(w.current()), {"text": "Invented: new choice", "kind": "multiple_choice"}])
    r = w.client.get(f"{A}/{made['id']}/prefill", headers=w.users["reception"])
    error(r, 409, "checklist_not_ready")
    _no_secret(r.text)


# --- AC4b: nothing leaks into an error body or the log --------------------------------------------------


def test_no_read_puts_a_typed_value_in_an_error_body_or_the_log(w, caplog):
    caplog.set_level(logging.DEBUG)
    made = w.filled(w.visit(w.p1))
    ok(w.client.get(f"{A}/{made['id']}", headers=w.users["doctor"]))
    ok(w.client.get(f"{A}/{made['id']}/versions/1", headers=w.users["doctor"]))
    ok(w.client.get(f"{A}/{made['id']}/prefill", headers=w.users["doctor"]))
    ok(panel(w, w.p1))
    for r in (
        w.client.get(f"{A}/{made['id']}/versions/9", headers=w.users["doctor"]),
        w.client.get(f"{A}/{made['id'] + 10_000}", headers=w.users["doctor"]),
        w.client.get(f"{A}/{made['id']}/prefill", headers=w.users["manager"]),
    ):
        assert 400 <= r.status_code < 500
        _no_secret(r.text)
    _no_secret("\n".join(r.getMessage() for r in caplog.records))
