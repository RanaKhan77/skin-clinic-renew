"""GET /appointments/options (F-08-T4; task #59; review #57 finding F5): what the booking dialog needs in
one read, for the clinic branches the user holds. Every name and number is invented (inv#8)."""

import pytest

from app.modules.appointments.models import SOURCES
from tests.appointments_support import Scene, error, make_scene, ok, outside_branch, role_user, user_with
from tests.conftest import sign_in


@pytest.fixture
def scene(client, db, world) -> Scene:
    return make_scene(client, db, world)


def test_options_list_the_clinic_branches_with_their_doctors_types_and_sources(db, scene):
    outside_branch(db, scene.world)
    body = ok(scene.get("/options"))
    assert [b["id"] for b in body["branches"]] == [scene.a1.id, scene.a2.id]
    first = body["branches"][0]
    assert {d["id"] for d in first["doctors"]} == {scene.d1.id, scene.d2.id}
    assert body["branches"][1]["doctors"] == []
    assert body["active_branch_id"] == scene.a1.id
    assert "Consultation" in {t["name"] for t in body["appointment_types"]}
    default = next(t for t in body["appointment_types"] if t["id"] == body["default_appointment_type_id"])
    assert default["system_code"] == "consultation"
    assert {s["value"] for s in body["sources"]} == set(SOURCES)
    assert body["overbooking"] is False and body["can_overbook"] is False


def test_can_overbook_needs_the_setting_and_the_permission(db, scene, set_setting):
    set_setting("appointments.overbooking", True, organisation_id=scene.org)
    assert ok(scene.get("/options"))["can_overbook"] is True
    reception = sign_in(
        scene.client, role_user(db, scene.world, "orga.reception3", "reception", scene.a1).username
    )
    body = ok(scene.get("/options", headers=reception))
    assert body["overbooking"] is True and body["can_overbook"] is False


def test_a_doctor_without_view_all_is_offered_only_their_own_column(db, scene):
    from app.modules.access.models import AppUser

    mine = user_with(db, scene.world, "orga.doctor.opt", ["appointments.view"], scene.a1)
    db.get(AppUser, mine.id).doctor_id = scene.d1.id
    db.flush()
    body = ok(scene.get("/options", headers=sign_in(scene.client, mine.username)))
    assert [d["id"] for d in body["branches"][0]["doctors"]] == [scene.d1.id]


def test_options_need_appointments_view(db, scene):
    nobody = sign_in(scene.client, scene.world.users[f"desk_{scene.a1.code}"].username)
    assert scene.get("/options", headers=nobody).status_code == 403


def test_options_are_not_read_as_an_appointment_id(scene):
    r = scene.get("/options")
    assert r.status_code == 200 and "error" not in r.json()
    assert error(scene.get("/999999999"), 404, "not_found")
