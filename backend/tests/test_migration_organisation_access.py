"""F-05-T2 (task #39): organisation, branch, settings, departments, roles, users, doctors and timings;
passwords (PRD #36 req. 5, 8, 11; Master PRD F-05-T04 9.13.1, 9.13.3 to 9.13.5, F-05-T06; AC1 to AC3).

Every source is the invented ``sqlite3`` copy of the old table structure (tests/migration/fake_source);
no test connects to SQL Server or to any copy of the current application's data.
"""

import json
import logging
from datetime import UTC, datetime, time
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import func, or_, select

from app.core.errors import AppError
from app.core.security import hash_password
from app.models.registry import Base
from app.modules.access.models import AppUser, Permission, Role, RolePermission, UserBranch, UserRole
from app.modules.audit.models import AuditLog
from app.modules.masters.models.doctors import Doctor, DoctorBranch, DoctorSchedule
from app.modules.migration import engine
from app.modules.migration.command import ENV_VAR, run_command
from app.modules.migration.models import LegacyRecord, MigrationRun, MigrationValueMap
from app.modules.org.models import Branch, Department, Organisation
from app.modules.settings.models import SettingValue
from app.modules.settings.service import Target, get_setting, load_setting_value
from tests.conftest import sign_in
from tests.migration import fake_source

SENTINELS = (fake_source.PASSWORD_SENTINEL, fake_source.PASSWORD_SENTINEL_2)
CONN = "Driver={Invented Driver};Server=invented;Uid=invented;Pwd=invented"


@pytest.fixture
def source(tmp_path):
    return fake_source.build(tmp_path / "source.db")


def _run(db, world, path, *, kind="trial"):
    readers: list[Any] = []

    def factory():
        r = fake_source.reader(path)
        readers.append(r)
        return r

    run = engine.run_migration(
        db,
        organisation_id=world.organisation.id,
        operator_id=world.users["admin"].id,
        kind=kind,
        reader_factory=factory,
    )
    return run, readers


def _one(rows):
    """The single row a load must have made (an assertion, so a missing load fails as one)."""
    assert len(rows) == 1, rows
    return rows[0]


def _user(db, username) -> AppUser:
    return _one(db.scalars(select(AppUser).where(AppUser.username == username)).all())


def _branch(db, world) -> Branch:
    return _one(
        db.scalars(
            select(Branch).where(Branch.organisation_id == world.organisation.id, Branch.code == "INV")
        ).all()
    )


def _role_codes(db, role_id) -> set[str]:
    return set(
        db.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_id)
        )
    )


def _issues(run, rule) -> list[dict[str, Any]]:
    return [i for i in run.issues if i["rule"] == rule]


# --- AC1: organisation, branch and settings ------------------------------------------------------


def test_organisation_and_branch_are_matched_and_updated_by_legacy_key(db, world, source):
    org = world.organisation
    existing = Branch(organisation_id=org.id, code="INV", name="Invented Old Name")
    db.add(existing)
    db.flush()
    branches_before = db.scalar(select(func.count()).select_from(Branch))

    run, _ = _run(db, world, source)
    assert run.status == "succeeded", run.stop_reason
    db.refresh(org)
    assert (org.name, org.legacy_table, org.legacy_id) == ("Invented Skin Studio", "tbl_Hospital", "1")
    assert org.bill_header_lines == "Invented header line 1\nInvented header line 2"
    branch = _branch(db, world)
    assert branch.id == existing.id  # matched by its code, not added
    assert (branch.name, branch.address) == ("Invented Skin Studio", "1 Invented Street")
    assert (branch.legacy_table, branch.legacy_id) == ("tbl_Hospital", "1")
    assert db.scalar(select(func.count()).select_from(Branch)) == branches_before
    assert engine.resolve_in(db, org.id, "tbl_Hospital", 1, "organisation") == org.id
    assert engine.resolve_in(db, org.id, "tbl_Hospital", 1, "branch") == branch.id

    second, _ = _run(db, world, source)
    assert "added" not in second.counts["tables"]["tbl_Hospital"]
    assert db.scalar(select(func.count()).select_from(Branch)) == branches_before


def test_a_branch_not_present_is_created(db, world, source):
    before = db.scalar(select(func.count()).select_from(Branch))
    run, _ = _run(db, world, source)
    assert run.status == "succeeded", run.stop_reason
    assert db.scalar(select(func.count()).select_from(Branch)) == before + 1
    assert _branch(db, world).organisation_id == world.organisation.id


def test_settings_load_including_later_stage_ones(db, world, source):
    run, _ = _run(db, world, source)
    assert run.status == "succeeded", run.stop_reason
    org_id = world.organisation.id

    def value(key):
        return get_setting(key, organisation_id=org_id, db=db)

    assert value("org.clinic_type") == "Skin clinic"  # a Later-stage entry (F-11)
    assert value("billing.pharmacy_separate_series") is True
    assert value("pharmacy.gst_enabled") is False
    assert value("billing.payment_head_required") is False
    rows = db.scalar(
        select(func.count()).select_from(SettingValue).where(SettingValue.organisation_id == org_id)
    )
    second, _ = _run(db, world, source)
    assert second.status == "succeeded"
    assert (
        db.scalar(
            select(func.count()).select_from(SettingValue).where(SettingValue.organisation_id == org_id)
        )
        == rows
    )


def test_load_setting_value_checks_and_refuses_a_secret(db, world):
    org_id = world.organisation.id
    assert (
        load_setting_value(
            db, organisation_id=org_id, key="org.clinic_type", value="Invented", target=Target()
        )
        == "added"
    )
    assert get_setting("org.clinic_type", organisation_id=org_id, db=db) == "Invented"
    assert (
        load_setting_value(
            db, organisation_id=org_id, key="org.clinic_type", value="Invented", target=Target()
        )
        == "unchanged"
    )
    assert (
        load_setting_value(
            db, organisation_id=org_id, key="org.clinic_type", value="Invented 2", target=Target()
        )
        == "updated"
    )
    with pytest.raises(AppError) as secret:
        load_setting_value(
            db, organisation_id=org_id, key="messages.whatsapp_api_key", value="x", target=Target()
        )
    assert secret.value.code == "setting_secret"
    with pytest.raises(AppError) as invalid:
        load_setting_value(db, organisation_id=org_id, key="org.clinic_type", value="x" * 61, target=Target())
    assert invalid.value.code == "setting_invalid"
    with pytest.raises(AppError):
        load_setting_value(
            db, organisation_id=org_id, key="org.clinic_type", value="x", target=Target(branch_id=1)
        )


def test_require_change_after_migration_is_built():
    from app.modules.settings.catalogue import CATALOGUE

    assert CATALOGUE["security.require_change_after_migration"].stage == "built"


# --- AC2: departments, roles, users, doctors and timings -----------------------------------------


def test_departments_load_into_the_branch_with_the_payment_head(db, world, source):
    run, _ = _run(db, world, source)
    assert run.status == "succeeded", run.stop_reason
    branch = _branch(db, world)
    depts = db.scalars(
        select(Department).where(Department.legacy_table == "Tbl_Department").order_by(Department.legacy_id)
    ).all()
    assert [(d.code, d.name, d.branch_id, d.is_active) for d in depts] == [
        ("D1", "Invented Dermatology", branch.id, True),
        ("D2", "Invented Pharmacy", branch.id, True),
    ]
    assert [getattr(d, "is_payment_head", None) for d in depts] == [True, False]


def test_roles_start_from_the_role_template_and_an_unmatched_template_is_listed(db, world, source):
    run, _ = _run(db, world, source)
    assert run.status == "succeeded", run.stop_reason
    roles = {
        r.legacy_id: r
        for r in db.scalars(
            select(Role).where(
                Role.legacy_table == "tbl_Usertype", Role.organisation_id == world.organisation.id
            )
        )
    }
    assert sorted(roles) == ["1", "2", "3"]
    assert [roles[k].code for k in ("1", "2", "3")] == ["legacy_1", "legacy_2", "legacy_3"]
    assert roles["1"].name == "Admin"
    assert _role_codes(db, roles["1"].id) == _role_codes(db, world.roles["admin"].id)
    assert _role_codes(db, roles["2"].id) == _role_codes(db, world.roles["doctor"].id)
    assert _role_codes(db, roles["3"].id) == set()
    unmatched = _issues(run, "role_template_unmatched")
    assert [(i["table"], i["legacy_id"]) for i in unmatched] == [("tbl_Usertype", "3")]
    maps = {
        m.old_value: m
        for m in db.scalars(select(MigrationValueMap).where(MigrationValueMap.kind == "role_template"))
    }
    assert maps["Admin"].target_id == world.roles["admin"].id
    assert maps["Doctor"].target_id == world.roles["doctor"].id
    assert maps["Invented Desk Role"].target_id is None
    # Permissions are copied once: a template changed later does not re-copy them.
    assert run.counts["value_maps"]["role_template"]["values"] == 3


def test_users_load_with_roles_branches_doctor_link_and_last_sign_in_in_utc(db, world, source):
    run, _ = _run(db, world, source)
    assert run.status == "succeeded", run.stop_reason
    branch = _branch(db, world)
    user = _user(db, "invented.user")
    assert (user.full_name, user.is_active, user.is_employee, user.employee_code) == (
        "Invented User",
        True,
        False,
        None,
    )
    # 10:00 in the branch's time zone (Asia/Kolkata, UTC+05:30).
    assert user.last_sign_in_at == datetime(2026, 1, 2, 4, 30, tzinfo=UTC)
    assert user.doctor_id is None
    role_ids = set(db.scalars(select(UserRole.role_id).where(UserRole.user_id == user.id)))
    legacy_1 = _one(
        db.scalars(select(Role).where(Role.legacy_table == "tbl_Usertype", Role.legacy_id == "1")).all()
    )
    assert role_ids == {legacy_1.id}
    links = db.scalars(select(UserBranch).where(UserBranch.user_id == user.id)).all()
    assert [(b.branch_id, b.is_default) for b in links] == [(branch.id, True)]

    doctor_user = _user(db, "invented.doctor")
    doctor = _one(
        db.scalars(select(Doctor).where(Doctor.legacy_table == "Tbl_Doctor", Doctor.legacy_id == "1")).all()
    )
    assert doctor_user.doctor_id == doctor.id
    assert (doctor_user.is_employee, doctor_user.employee_code) == (True, "E-INV-8")
    assert doctor_user.last_sign_in_at is None  # 1 January 1900 is empty
    desk = _user(db, "invented.desk")
    assert desk.is_active is False


def test_doctors_and_weekly_timings_load_with_exact_values(db, world, source):
    run, _ = _run(db, world, source)
    assert run.status == "succeeded", run.stop_reason
    branch = _branch(db, world)
    one = _one(
        db.scalars(select(Doctor).where(Doctor.legacy_table == "Tbl_Doctor", Doctor.legacy_id == "1")).all()
    )
    dept = _one(
        db.scalars(
            select(Department).where(Department.legacy_table == "Tbl_Department", Department.legacy_id == "1")
        ).all()
    )
    assert (one.name, one.designation, one.department_id, one.is_active) == (
        "Invented Doctor One",
        "Invented Consultant",
        dept.id,
        True,
    )
    assert (one.consultation_fee, one.registration_fee) == (Decimal("500.00"), Decimal("100.50"))
    assert (one.consultation_commission_pct, one.procedure_commission_pct) == (Decimal("10.5"), Decimal("5"))
    assert (one.free_consultation_days, one.registration_validity_days) == (7, 365)
    links = db.scalars(select(DoctorBranch).where(DoctorBranch.doctor_id == one.id)).all()
    assert [(link.branch_id, link.is_active) for link in links] == [(branch.id, True)]
    timings = db.scalars(
        select(DoctorSchedule).where(DoctorSchedule.doctor_id == one.id).order_by(DoctorSchedule.weekday)
    ).all()
    assert [
        (t.branch_id, t.weekday, t.start_time, t.end_time, t.slot_minutes, t.is_active) for t in timings
    ] == [
        (branch.id, 0, time(10, 0), time(13, 0), 15, True),
        (branch.id, 3, time(16, 0), time(18, 30), 20, True),
    ]
    # A value that breaks a rule (a negative fee) is loaded inactive and listed, never dropped.
    two = _one(
        db.scalars(select(Doctor).where(Doctor.legacy_table == "Tbl_Doctor", Doctor.legacy_id == "2")).all()
    )
    assert two.is_active is False and two.consultation_fee is None
    assert [
        (i["legacy_id"], i["field"])
        for i in run.issues
        if i["table"] == "Tbl_Doctor" and i["rule"] == "out_of_range"
    ] == [("2", "consultation_fee")]


def _counts(db) -> dict[str, int]:
    return {
        t.name: db.scalar(select(func.count()).select_from(t))
        for t in Base.metadata.sorted_tables
        if t.name not in ("migration_run", "audit_log")
    }


def test_a_repeat_run_adds_nothing(db, world, source):
    first, _ = _run(db, world, source)
    assert first.status == "succeeded", first.stop_reason
    assert first.counts["tables"]["Tbl_Doctor"].get("added") == 4  # 2 doctors, 2 branch links
    before = _counts(db)
    second, _ = _run(db, world, source)
    assert second.status == "succeeded", second.stop_reason
    assert _counts(db) == before
    for table in (
        "tbl_Hospital",
        "Tbl_Department",
        "tbl_Usertype",
        "tbl_Login",
        "Tbl_Doctor",
        "Tbl_AppointmentSettings",
    ):
        counts = second.counts["tables"][table]
        assert "added" not in counts and "updated" not in counts, (table, counts)
    assert second.masters_changed is False


# --- AC3: passwords (adversarial) ----------------------------------------------------------------


def _selected(readers) -> set[tuple[str, str]]:
    return {(t.lower(), c.lower()) for r in readers for t, cols in r.selects for c in cols}


def test_a_trial_never_selects_the_password_and_leaves_no_usable_password(db, world, source):
    run, readers = _run(db, world, source)
    assert run.status == "succeeded", run.stop_reason
    assert ("tbl_login", "password") not in _selected(readers)
    assert ("tbl_login", "uid") in _selected(readers)  # the users were read
    for name in ("invented.user", "invented.doctor", "invented.desk"):
        assert _user(db, name).password_hash is None
    # A hash set between runs is never touched by a trial.
    user = _user(db, "invented.user")
    user.password_hash = hash_password("Invented-pass-1")
    db.flush()
    kept = user.password_hash
    second, readers = _run(db, world, source)
    assert second.status == "succeeded"
    db.refresh(user)
    assert user.password_hash == kept
    assert ("tbl_login", "password") not in _selected(readers)


def test_a_final_run_hashes_the_password_which_signs_in_and_must_be_changed(db, world, source, client):
    run, readers = _run(db, world, source, kind="final")
    assert run.status == "succeeded", run.stop_reason
    assert ("tbl_login", "password") in _selected(readers)
    user = _user(db, "invented.user")
    assert user.password_hash.startswith("$argon2id$")
    assert user.must_change_password is True
    headers = sign_in(client, "invented.user", fake_source.PASSWORD_SENTINEL)
    r = client.get("/api/v1/admin/users", headers=headers)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "password_change_required"


def test_a_final_run_with_the_setting_off_forces_no_change(db, world, source, client, set_setting):
    set_setting("security.require_change_after_migration", False, organisation_id=world.organisation.id)
    run, _ = _run(db, world, source, kind="final")
    assert run.status == "succeeded", run.stop_reason
    user = _user(db, "invented.user")
    assert user.must_change_password is False
    headers = sign_in(client, "invented.user", fake_source.PASSWORD_SENTINEL)
    assert client.get("/api/v1/admin/users", headers=headers).status_code == 200


def test_an_empty_source_password_gives_no_usable_password_and_is_listed(db, world, source):
    run, _ = _run(db, world, source, kind="final")
    assert run.status == "succeeded", run.stop_reason
    desk = _user(db, "invented.desk")
    assert desk.password_hash is None
    assert [(i["table"], i["legacy_id"]) for i in _issues(run, "empty_password")] == [("tbl_Login", "9")]


def test_a_repeat_final_run_keeps_a_hash_that_still_matches(db, world, source):
    _run(db, world, source, kind="final")
    kept = _user(db, "invented.user").password_hash
    second, _ = _run(db, world, source, kind="final")
    assert second.status == "succeeded"
    assert _user(db, "invented.user").password_hash == kept
    assert "updated" not in second.counts["tables"]["tbl_Login"]


def test_the_password_appears_in_no_record_report_audit_log_or_output(db, world, source, caplog):
    caplog.set_level(logging.DEBUG)

    def factory(connection_string):
        return fake_source.reader(source)

    code, lines = run_command(
        db,
        kind="final",
        organisation_code=world.organisation.code,
        operator_username=world.users["admin"].username,
        environ={ENV_VAR: CONN},
        reader_factory=factory,
        confirm_final=True,
    )
    assert code == 0, lines
    run = db.scalars(select(MigrationRun)).one()
    assert run.status == "succeeded"
    assert _user(db, "invented.user").password_hash is not None
    records = json.dumps([r.data for r in db.scalars(select(LegacyRecord))])
    stored = json.dumps([run.inventory, run.counts, run.issues, run.stop_reason])
    audit = json.dumps(
        [[a.before, a.after, a.description] for a in db.scalars(select(AuditLog))], default=str
    )
    for where in (records, stored, audit, caplog.text, "\n".join(lines)):
        for sentinel in SENTINELS:
            assert sentinel not in where


def test_a_final_run_without_the_password_column_stops(db, world, tmp_path):
    login = [{k: v for k, v in row.items() if k != "password"} for row in fake_source.ROWS["tbl_Login"]]
    path = fake_source.build(tmp_path / "s.db", rows={"tbl_Login": login})
    run, _ = _run(db, world, path, kind="final")
    assert run.status == "stopped"
    assert "tbl_Login.password" in run.stop_reason
    assert (
        db.scalar(select(func.count()).select_from(AppUser).where(AppUser.legacy_table == "tbl_Login")) == 0
    )
    assert db.scalar(select(Organisation.legacy_id).where(Organisation.id == world.organisation.id)) is None


# --- Review corrections (task #39 review F1 to F3) -----------------------------------------------


def test_a_repeat_final_run_never_overwrites_a_password_set_in_the_new_system(db, world, source, client):
    _run(db, world, source, kind="final")
    user = _user(db, "invented.user")
    user.password_hash, user.must_change_password = hash_password("Invented-new-1"), False
    desk = _user(db, "invented.desk")  # empty source password: an administrator gives one
    desk.password_hash = hash_password("Invented-new-2")
    db.flush()
    kept, desk_kept = user.password_hash, desk.password_hash
    second, _ = _run(db, world, source, kind="final")
    assert second.status == "succeeded", second.stop_reason
    db.refresh(user)
    db.refresh(desk)
    # Compared as booleans, so a failure never prints a hash.
    assert (user.password_hash == kept, user.must_change_password) == (True, False)
    assert (desk.password_hash == desk_kept) is True
    assert [(i["table"], i["legacy_id"]) for i in _issues(second, "password_kept")] == [("tbl_Login", "7")]
    assert _issues(second, "empty_password") == []
    sign_in(client, "invented.user", "Invented-new-1")
    r = client.post(
        "/api/v1/auth/login", json={"login": "invented.user", "password": fake_source.PASSWORD_SENTINEL}
    )
    assert r.status_code == 401


def test_a_repeat_run_never_reactivates_a_user_an_administrator_deactivated(db, world, tmp_path, source):
    _run(db, world, source)
    user = _user(db, "invented.user")
    user.is_active = False
    db.flush()
    second, _ = _run(db, world, source)
    assert second.status == "succeeded"
    db.refresh(user)
    assert user.is_active is False
    # The source may still deactivate a user.
    doctor_user = _user(db, "invented.doctor")
    assert doctor_user.is_active is True
    login = [
        {**row, "status": "Inactive"} if row["uid"] == 8 else row for row in fake_source.ROWS["tbl_Login"]
    ]
    path = fake_source.build(tmp_path / "inactive.db", rows={"tbl_Login": login})
    third, _ = _run(db, world, path)
    assert third.status == "succeeded"
    db.refresh(doctor_user)
    assert doctor_user.is_active is False


def _legacy_role(db, key) -> Role:
    return _one(
        db.scalars(select(Role).where(Role.legacy_table == "tbl_Usertype", Role.legacy_id == key)).all()
    )


def test_a_role_template_mapped_after_a_trial_is_applied_once(db, world, source):
    first, _ = _run(db, world, source)
    assert [i["legacy_id"] for i in _issues(first, "role_template_unmatched")] == ["3"]
    desk_role = _legacy_role(db, "3")
    assert _role_codes(db, desk_role.id) == set()
    # A later run still lists it while no template is chosen.
    second, _ = _run(db, world, source)
    assert [i["legacy_id"] for i in _issues(second, "role_template_unmatched")] == ["3"]
    # The clinic maps it on the review; the next run gives the role the template's permissions.
    maps = {
        m.old_value: m
        for m in db.scalars(select(MigrationValueMap).where(MigrationValueMap.kind == "role_template"))
    }
    template = world.roles["manager"]  # a seeded role with default grants
    maps["Invented Desk Role"].target_id = template.id
    maps["Invented Desk Role"].reviewed_by = world.users["admin"].id
    maps["Invented Desk Role"].reviewed_at = datetime.now(UTC)
    db.flush()
    third, _ = _run(db, world, source)
    assert third.status == "succeeded", third.stop_reason
    assert _issues(third, "role_template_unmatched") == []
    assert _role_codes(db, desk_role.id) == _role_codes(db, template.id) != set()
    # Copied once: a grant an administrator removes, or a template changed later, is not re-copied.
    admin_role = _legacy_role(db, "1")
    grants = db.scalars(select(RolePermission).where(RolePermission.role_id == desk_role.id)).all()
    grants[0].is_active = False
    maps["Admin"].target_id = template.id
    maps["Admin"].reviewed_at = datetime.now(UTC)
    db.flush()
    admin_codes = _active_codes(db, admin_role.id)
    desk_codes = _active_codes(db, desk_role.id)
    _run(db, world, source)
    assert _active_codes(db, desk_role.id) == desk_codes
    assert _active_codes(db, admin_role.id) == admin_codes


def _active_codes(db, role_id) -> set[str]:
    return set(
        db.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_id, RolePermission.is_active.is_(True))
        )
    )


# --- Verify R11: load_setting_value refuses installation settings and other organisations' targets ----


def test_load_setting_value_refuses_a_setting_of_the_installation(db, world):
    with pytest.raises(AppError) as refused:
        load_setting_value(
            db,
            organisation_id=world.organisation.id,
            key="security.password_min_length",
            value=10,
            target=Target(),
        )
    assert refused.value.code == "setting_installation_only"
    assert not db.scalars(
        select(SettingValue).where(
            SettingValue.organisation_id == world.organisation.id,
            SettingValue.key == "security.password_min_length",
        )
    ).all()


@pytest.mark.parametrize("scope", ["branch", "role", "user"])
def test_load_setting_value_answers_404_for_a_target_of_another_organisation(
    db, world, other_world, monkeypatch, scope
):
    from dataclasses import replace

    from app.modules.settings.catalogue import CATALOGUE

    key = "procedures.discount_limit_percent" if scope == "role" else "org.clinic_type"
    if scope != "role":  # the catalogue has no branch or user setting yet: one stands in for it
        monkeypatch.setitem(CATALOGUE, key, replace(CATALOGUE[key], scope=scope))
    value = Decimal("5") if scope == "role" else "Invented"
    foreign = {
        "branch": Target(branch_id=other_world.branches[0].id),
        "role": Target(role_id=other_world.roles["manager"].id),
        "user": Target(user_id=other_world.users["admin"].id),
    }[scope]
    own = {
        "branch": Target(branch_id=world.branches[0].id),
        # A role without a starting value (the manager has one since F-11-T2, decision 7).
        "role": Target(role_id=world.roles["reception"].id),
        "user": Target(user_id=world.users["admin"].id),
    }[scope]
    with pytest.raises(AppError) as refused:
        load_setting_value(db, organisation_id=world.organisation.id, key=key, value=value, target=foreign)
    assert refused.value.status_code == 404
    # Nothing under the foreign target (whichever organisation it names), nor under the own one yet.
    if scope == "role":
        starting = db.scalars(
            select(SettingValue).where(SettingValue.key == key, SettingValue.role_id == foreign.role_id)
        ).all()
        # The foreign manager's own starting limit only (F-11-T2, decision 7), unchanged.
        assert [(row.organisation_id, Decimal(str(row.value))) for row in starting] == [
            (other_world.organisation.id, Decimal(100))
        ]
    assert not db.scalars(
        select(SettingValue).where(
            SettingValue.organisation_id == world.organisation.id,
            SettingValue.key == key,
            or_(
                SettingValue.role_id.is_not_distinct_from(own.role_id),
                SettingValue.role_id == foreign.role_id,
            ),
        )
    ).all()
    assert (
        load_setting_value(db, organisation_id=world.organisation.id, key=key, value=value, target=own)
        == "added"
    )


# --- Verify R12: a suffixed username that is itself taken gets a further suffix ------------------------


def test_a_username_clash_after_the_suffix_takes_a_further_one_and_never_fails_the_run(
    db, world, other_world, source
):
    from app.devdata.synthetic import Synthetic
    from tests.conftest import PASSWORD

    maker = Synthetic(db, seed=45)
    maker.user(other_world.organisation, "invented.user", PASSWORD, roles=[], branches=other_world.branches)
    maker.user(other_world.organisation, "invented.user.7", PASSWORD, roles=[], branches=other_world.branches)
    run, _ = _run(db, world, source)
    assert run.status == "succeeded", run.stop_reason
    user = db.get(AppUser, engine.resolve_in(db, world.organisation.id, "tbl_Login", 7, "app_user"))
    assert user.username.lower() not in {"invented.user", "invented.user.7"}
    assert user.username.startswith("invented.user.7") and not user.is_active
    assert [i["legacy_id"] for i in _issues(run, "duplicate_value") if i["field"] == "username"] == ["7"]
    second, _ = _run(db, world, source)  # a repeat run keeps the name it found
    assert second.status == "succeeded", second.stop_reason
    db.refresh(user)
    assert user.username.startswith("invented.user.7")


# --- Verify R13: a role mapped to a template with no active grants is listed ---------------------------


def test_a_role_mapped_to_a_template_without_grants_is_listed(db, world, source):
    template = world.roles["reception"]
    for grant in db.scalars(select(RolePermission).where(RolePermission.role_id == template.id)):
        grant.is_active = False
    _run(db, world, source)
    desk = _one(
        db.scalars(
            select(MigrationValueMap).where(
                MigrationValueMap.kind == "role_template", MigrationValueMap.old_value == "Invented Desk Role"
            )
        ).all()
    )
    desk.target_id, desk.reviewed_by, desk.reviewed_at = (
        template.id,
        world.users["admin"].id,
        datetime.now(UTC),
    )
    db.flush()
    run, _ = _run(db, world, source)
    assert run.status == "succeeded", run.stop_reason
    desk_role = _legacy_role(db, "3")
    assert _role_codes(db, desk_role.id) == set()
    empty = _issues(run, "role_template_empty")
    assert [(i["legacy_id"], i["target_table"], i["target_id"]) for i in empty] == [
        ("3", "role", desk_role.id)
    ]
    assert _issues(run, "role_template_unmatched") == []
