"""F-05-T4 (task #41): the master review API and its sign-off (PRD #36 req. 10, 11, 12; Master PRD
F-05-T07; REQ-MD-004; tech spec #36 §Contracts, §Testing T4; AC1, AC2, AC3).

Every source is the invented ``sqlite3`` copy of the old table structure (tests/migration/fake_source);
no test connects to SQL Server or to any copy of the current application's data. The tests go
through the API only: the six routes under ``/api/v1/admin/migration``.
"""

import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from app.devdata.synthetic import Synthetic
from app.modules.access.models import AppUser
from app.modules.masters.models.lists import PaymentMode
from app.modules.masters.models.treatments import ProcedureMaster, TreatmentCategory
from app.modules.migration import engine
from app.modules.migration.models import MasterReviewSignoff, MigrationValueMap
from tests.conftest import PASSWORD, sign_in
from tests.migration import fake_source

API = "/api/v1/admin/migration"
MONEY_CATEGORY = "Not a treatment (money entries)"
MUST_MAP = ("bill_series", "role_template")


@pytest.fixture
def source(tmp_path: Path) -> Path:
    return fake_source.build(tmp_path / "source.db")


def _run(db, world, path, *, kind="trial"):
    run = engine.run_migration(
        db,
        organisation_id=world.organisation.id,
        operator_id=world.users["admin"].id,
        kind=kind,
        reader_factory=lambda: fake_source.reader(path),
    )
    assert run.status in ("succeeded", "rolled_back"), run.stop_reason
    return run


@pytest.fixture
def admin(client, world) -> dict[str, str]:
    return sign_in(client, world.users["admin"].username)


@pytest.fixture
def manager(db, client, world) -> dict[str, str]:
    """Holds migration.view only (the seeded manager role)."""
    user = Synthetic(db, seed=44).user(
        world.organisation, "orga.manager", PASSWORD, roles=[world.roles["manager"]], branches=world.branches
    )
    return sign_in(client, user.username)


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _review(client, headers) -> dict[str, Any]:
    r = client.get(f"{API}/review", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _maps(client, headers, kind) -> dict[str, Any]:
    r = client.get(f"{API}/value-maps", params={"kind": kind}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _item(client, headers, kind, old_key) -> dict[str, Any]:
    found = [i for i in _maps(client, headers, kind)["items"] if i["old_value"].casefold() == old_key]
    assert len(found) == 1, (kind, old_key, found)
    return found[0]


def _patch(client, headers, entry_id, body) -> Any:
    return client.patch(f"{API}/value-maps/{entry_id}", json=body, headers=headers)


def _sign(client, headers, run_id, key=None, version="current") -> Any:
    """Sign the review off with the review version the screen would send: the current one unless given."""
    if version == "current":
        loaded = client.get(f"{API}/review", headers=headers)
        version = loaded.json().get("version", "unknown") if loaded.status_code == 200 else "unknown"
    body = {"run_id": run_id} if version is None else {"run_id": run_id, "review_version": version}
    return client.post(f"{API}/review/sign-off", json=body, headers={**headers, **(key or _key())})


def _complete(client, headers, db, world, *, categories: bool = True, via_api: bool = True) -> None:
    """Resolve what keeps the review open: every value map without a target is marked as not a
    value, a treatment without a category gets one and a money entry stops counting as a treatment.
    ``via_api=False`` answers the value maps in the database instead of through the PATCH: a PATCH
    takes the organisation's lock for its transaction, which this harness keeps open for the whole
    test, so a test that then holds the lock from another connection would wait for itself."""
    if not via_api:
        _complete_in_db(client, headers, db, world)
    for kind in _review(client, headers)["value_maps"] if via_api else []:
        data = _maps(client, headers, kind["kind"])
        for item in data["items"]:
            if item["target_id"] is None and (kind["kind"] in MUST_MAP or not item["not_a_value"]):
                # Bill number series and role templates must be mapped (Product Owner decision).
                body = (
                    {"target_id": data["targets"][0]["id"], "version": item["version"]}
                    if kind["kind"] in MUST_MAP
                    else {"not_a_value": True, "version": item["version"]}
                )
                r = _patch(client, headers, item["id"], body)
                assert r.status_code == 200, r.text
    org = world.organisation.id
    peels = db.scalar(
        select(TreatmentCategory).where(
            TreatmentCategory.organisation_id == org, TreatmentCategory.name == "Peels"
        )
    )
    money = db.scalar(
        select(TreatmentCategory).where(
            TreatmentCategory.organisation_id == org, TreatmentCategory.name == MONEY_CATEGORY
        )
    )
    for p in db.scalars(select(ProcedureMaster).where(ProcedureMaster.organisation_id == org)):
        if categories and p.treatment_category_id is None:
            p.treatment_category_id = peels.id
        if p.treatment_category_id == money.id:
            p.is_clinical = False
    db.flush()


def _active_signoffs(db, world) -> list[MasterReviewSignoff]:
    return list(
        db.scalars(
            select(MasterReviewSignoff).where(
                MasterReviewSignoff.organisation_id == world.organisation.id,
                MasterReviewSignoff.is_active.is_(True),
            )
        )
    )


@pytest.fixture
def request_ended(monkeypatch):
    """For a test that signs off (or tries to) and then starts a run. The sign-off takes the run
    lock for its transaction; in the API that transaction ends with the request, but this harness
    keeps one database transaction open for the whole test, so the lock would still be held when
    the run asks for it on its own connection. The run takes its lock under another key here; the
    conflict itself is tested by ``test_sign_off_is_refused_while_a_run_holds_the_organisations_lock``."""
    monkeypatch.setattr(engine, "LOCK_NAMESPACE", engine.LOCK_NAMESPACE + 1)


def _signed_off(client, headers, db, world, source) -> int:
    run = _run(db, world, source)
    _complete(client, headers, db, world)
    r = _sign(client, headers, run.id)
    assert r.status_code == 201, r.text
    assert len(_active_signoffs(db, world)) == 1
    return run.id


# --- AC1: the review ------------------------------------------------------------------------------


def test_the_review_is_empty_before_any_run(client, admin):
    review = _review(client, admin)
    assert review["last_run"] is None
    assert review["masters"] == [] and review["inactive"] == [] and review["value_maps"] == []
    assert review["signoff"]["state"] == "none"
    runs = client.get(f"{API}/runs", headers=admin)
    assert runs.status_code == 200 and runs.json() == []


def test_the_runs_list_and_one_run_carry_counts_and_codes_only(client, admin, db, world, source):
    run = _run(db, world, source)
    response = client.get(f"{API}/runs", headers=admin)
    assert response.status_code == 200, response.text
    listed = response.json()
    assert [r["id"] for r in listed] == [run.id]
    assert listed[0]["kind"] == "trial" and listed[0]["status"] == "succeeded"
    one = client.get(f"{API}/runs/{run.id}", headers=admin)
    assert one.status_code == 200
    body = one.json()
    assert body["counts"]["tables"] and body["issues"]
    assert set(body["issues"][0]) >= {"table", "legacy_id", "rule", "field"}


def test_the_review_shows_counts_per_master(client, admin, db, world, source):
    _run(db, world, source)
    review = _review(client, admin)
    masters = {m["key"]: m for m in review["masters"]}
    gst = masters["gst-rates"]
    assert gst["loaded"] == 4 and gst["inactive"] >= 2 and gst["active"] == gst["loaded"] - gst["inactive"]
    assert gst["title"] == "GST rates" and gst["needs_attention"] >= 2
    assert masters["treatments"]["loaded"] >= 5
    last = review["last_run"]
    assert last["kind"] == "trial" and last["status"] == "succeeded"
    assert last["tables"] and {"table", "read", "added", "updated", "unchanged", "issues"} <= set(
        last["tables"][0]
    )


def test_the_review_lists_inactive_values_with_the_reason(client, admin, db, world, source):
    _run(db, world, source)
    inactive = _review(client, admin)["inactive"]

    def reasons(master: str, legacy_key: str) -> list[tuple[str, str | None]]:
        found = [i for i in inactive if i["master"] == master and i["legacy_key"] == legacy_key]
        assert len(found) == 1, (master, legacy_key, found)
        return [(r["rule"], r["field"]) for r in found[0]["reasons"]]

    assert ("invalid_gst_rate", "percent") in reasons("gst-rates", "3")
    assert ("required", "name") in reasons("item-brands", "2")  # an empty name is loaded as (missing name)
    assert [r for r, _ in reasons("item-brands", "99")] == ["legacy_master_created"]
    assert reasons("diagnosis-keywords", "2") == [("inactive_in_source", None)]
    assert all(set(i) >= {"master", "record_id", "name", "legacy_key", "reasons"} for i in inactive)


def test_the_review_lists_the_added_fields_the_clinic_must_fill(client, admin, db, world, source):
    _run(db, world, source)
    review = _review(client, admin)
    treatments = {m["key"]: m for m in review["masters"]}["treatments"]
    fields = {f["field"]: f for f in treatments["added_fields"]}
    assert fields["treatment_category_id"]["required"] and fields["treatment_category_id"]["missing"] >= 1
    assert fields["is_clinical"]["required"] and fields["is_clinical"]["missing"] == 1  # the money entry
    assert not fields["consent_required"]["required"]
    to_fill = [t for t in review["to_fill"] if t["field"] == "treatment_category_id"]
    assert any(t["name"] == "Invented Mystery Service" and t["proposed"] is None for t in to_fill)
    # A category still to be filled shows what the value map proposes; nothing is listed once filled.
    peels = db.scalar(select(TreatmentCategory).where(TreatmentCategory.name == "Peels"))
    row = db.scalar(select(ProcedureMaster).where(ProcedureMaster.name == "Invented Mystery Service"))
    row.treatment_category_id = peels.id
    db.flush()
    again = _review(client, admin)["to_fill"]
    assert not any(
        t["name"] == "Invented Mystery Service" and t["field"] == "treatment_category_id" for t in again
    )


def test_the_review_lists_the_seeded_lists_and_the_value_map_summary(client, admin, db, world, source):
    _run(db, world, source)
    review = _review(client, admin)
    seeded = {s["master"]: s for s in review["seeded"]}
    names = {v["name"] for v in seeded["treatment-categories"]["values"]}
    assert "Peels" in names and MONEY_CATEGORY in names
    assert {v["name"] for v in seeded["genders"]["values"]} == {"Not stated"}
    kinds = {k["kind"]: k for k in review["value_maps"]}
    assert {"payment_mode", "gender", "treatment_category", "bill_series"} <= set(kinds)
    assert kinds["bill_series"]["without_target"] >= 1 and kinds["payment_mode"]["without_target"] == 0


def test_value_maps_list_the_old_values_with_their_counts_and_the_selectable_targets(
    client, admin, db, world, source
):
    _run(db, world, source)
    data = _maps(client, admin, "payment_mode")
    cash = _item(client, admin, "payment_mode", "cash")
    assert cash["row_count"] == 3 and cash["target_name"] == "Cash" and not cash["reviewed"]
    nil = _item(client, admin, "payment_mode", "nil")
    assert nil["not_a_value"] and nil["target_id"] is None
    assert {"Cash", "CARD"} <= {t["name"] for t in data["targets"]}
    assert client.get(f"{API}/value-maps", params={"kind": "no_such_kind"}, headers=admin).status_code == 422


def test_a_value_map_change_is_saved_with_the_version_and_marks_it_reviewed(client, admin, db, world, source):
    _run(db, world, source)
    card = db.scalar(select(PaymentMode).where(PaymentMode.name == "CARD"))
    cash = _item(client, admin, "payment_mode", "cash")
    r = _patch(client, admin, cash["id"], {"target_id": card.id, "version": cash["version"]})
    assert r.status_code == 200, r.text
    assert (
        r.json()["target_id"] == card.id
        and r.json()["reviewed"]
        and r.json()["version"] == cash["version"] + 1
    )
    row = db.get(MigrationValueMap, cash["id"])
    db.refresh(row)
    assert row.target_id == card.id and row.reviewed_at is not None
    assert row.reviewed_by == world.users["admin"].id and not row.not_a_value
    # A value can instead be marked as not a value.
    r = _patch(client, admin, cash["id"], {"not_a_value": True, "version": r.json()["version"]})
    assert r.status_code == 200 and r.json()["not_a_value"] and r.json()["target_id"] is None


def test_a_value_map_change_with_an_outdated_version_answers_409_and_changes_nothing(
    client, admin, db, world, source
):
    _run(db, world, source)
    card = db.scalar(select(PaymentMode).where(PaymentMode.name == "CARD"))
    cash = _item(client, admin, "payment_mode", "cash")
    assert (
        _patch(client, admin, cash["id"], {"target_id": card.id, "version": cash["version"]}).status_code
        == 200
    )
    stale = _patch(client, admin, cash["id"], {"not_a_value": True, "version": cash["version"]})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "stale_record"
    row = db.get(MigrationValueMap, cash["id"])
    db.refresh(row)
    assert row.target_id == card.id and not row.not_a_value
    missing = _patch(client, admin, cash["id"], {"not_a_value": True})
    assert missing.status_code == 422


def test_a_value_map_target_must_be_a_value_of_the_kind_in_this_organisation(
    client, admin, db, world, other_world, source
):
    _run(db, world, source)
    cash = _item(client, admin, "payment_mode", "cash")
    foreign = db.scalar(
        select(PaymentMode).where(
            PaymentMode.organisation_id == other_world.organisation.id, PaymentMode.system_code == "cash"
        )
    )
    r = _patch(client, admin, cash["id"], {"target_id": foreign.id, "version": cash["version"]})
    assert r.status_code == 404
    # Neither a value that is not of this kind's master, nor an inactive one, nor both fields.
    r = _patch(client, admin, cash["id"], {"target_id": 2**40, "version": cash["version"]})
    assert r.status_code == 404
    card = db.scalar(select(PaymentMode).where(PaymentMode.name == "CARD"))
    card.is_active = False
    db.flush()
    r = _patch(client, admin, cash["id"], {"target_id": card.id, "version": cash["version"]})
    assert r.status_code == 422
    r = _patch(
        client, admin, cash["id"], {"target_id": card.id, "not_a_value": True, "version": cash["version"]}
    )
    assert r.status_code == 422
    r = _patch(client, admin, cash["id"], {"version": cash["version"]})
    assert r.status_code == 422
    row = db.get(MigrationValueMap, cash["id"])
    db.refresh(row)
    assert row.reviewed_at is None and row.version == cash["version"]


# --- AC2: the sign-off ----------------------------------------------------------------------------


def test_sign_off_is_refused_while_the_review_is_incomplete(client, admin, db, world, source):
    run = _run(db, world, source)
    r = _sign(client, admin, run.id)
    assert r.status_code == 409 and r.json()["error"]["code"] == "review_incomplete"
    assert "value map" in r.json()["error"]["message"]
    assert _active_signoffs(db, world) == []
    signoff = _review(client, admin)["signoff"]
    assert signoff["state"] == "none" and not signoff["complete"]
    assert signoff["open"]["value_maps_without_target"] >= 1 and signoff["open"]["required_fields"] >= 1


def test_sign_off_is_recorded_when_the_review_is_complete(client, admin, db, world, source):
    run = _run(db, world, source)
    _complete(client, admin, db, world)
    assert _review(client, admin)["signoff"]["complete"]
    r = _sign(client, admin, run.id)
    assert r.status_code == 201, r.text
    [row] = _active_signoffs(db, world)
    assert (row.run_id, row.signed_by) == (run.id, world.users["admin"].id) and row.signed_at is not None
    signoff = _review(client, admin)["signoff"]
    assert signoff["state"] == "signed" and signoff["run_id"] == run.id
    assert signoff["signed_by"] == world.users["admin"].full_name and signoff["signed_at"]


def test_a_repeated_sign_off_with_the_same_key_is_recorded_once(client, admin, db, world, source):
    run = _run(db, world, source)
    _complete(client, admin, db, world)
    key, version = _key(), _review(client, admin)["version"]
    first = _sign(client, admin, run.id, key, version)
    again = _sign(client, admin, run.id, key, version)  # the same request, as a retry sends it
    assert first.status_code == again.status_code == 201
    assert again.headers.get("Idempotent-Replay") == "true" and again.json() == first.json()
    rows = db.scalars(select(MasterReviewSignoff).where(MasterReviewSignoff.run_id == run.id)).all()
    assert len(rows) == 1
    # Another key for a review already signed is refused, not recorded twice.
    other = _sign(client, admin, run.id)
    assert other.status_code == 409 and other.json()["error"]["code"] == "already_signed_off"
    assert len(db.scalars(select(MasterReviewSignoff).where(MasterReviewSignoff.run_id == run.id)).all()) == 1
    # A sign-off needs a request id.
    r = client.post(
        f"{API}/review/sign-off",
        json={"run_id": run.id, "review_version": _review(client, admin).get("version", "x")},
        headers=admin,
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "idempotency_key_required"


def test_sign_off_covers_a_completed_trial_or_final_run_only(client, admin, db, world, source, request_ended):
    first = _run(db, world, source)
    _complete(client, admin, db, world)
    dry = _run(db, world, source, kind="dry")
    assert _sign(client, admin, dry.id).status_code == 409  # a dry run is not reviewed
    second = _run(db, world, source)
    assert _sign(client, admin, first.id).status_code == 409  # only the latest completed run
    assert _sign(client, admin, second.id).status_code == 201
    assert _sign(client, admin, 2**40).status_code == 404
    assert _active_signoffs(db, world)[0].run_id == second.id


def test_a_value_map_change_clears_the_sign_off(client, admin, db, world, source):
    _signed_off(client, admin, db, world, source)
    card = db.scalar(select(PaymentMode).where(PaymentMode.name == "CARD"))
    cash = _item(client, admin, "payment_mode", "cash")
    assert (
        _patch(client, admin, cash["id"], {"target_id": card.id, "version": cash["version"]}).status_code
        == 200
    )
    assert _active_signoffs(db, world) == []
    cleared = db.scalar(
        select(MasterReviewSignoff).where(MasterReviewSignoff.organisation_id == world.organisation.id)
    )
    assert cleared.cleared_at is not None and cleared.cleared_by_user_id == world.users["admin"].id
    signoff = _review(client, admin)["signoff"]
    assert signoff["state"] == "cleared" and signoff["cleared_at"] and signoff["signed_by"]


def test_a_later_run_that_changes_a_master_clears_the_sign_off(
    client, admin, db, world, source, tmp_path, request_ended
):
    _signed_off(client, admin, db, world, source)
    changed = dict(fake_source.ROWS)["tbl_Enqsource"] + [
        {"enqsourceid": 3, "enqsourcename": "Invented Radio"}
    ]
    path = fake_source.build(tmp_path / "changed.db", rows={"tbl_Enqsource": changed})
    run = _run(db, world, path)
    assert run.masters_changed
    assert _active_signoffs(db, world) == []
    cleared = db.scalar(
        select(MasterReviewSignoff).where(MasterReviewSignoff.organisation_id == world.organisation.id)
    )
    assert cleared.cleared_by_run_id == run.id
    assert _review(client, admin)["signoff"]["state"] == "cleared"


def test_a_dry_run_and_a_run_that_changes_nothing_keep_the_sign_off(
    client, admin, db, world, source, tmp_path, request_ended
):
    # The first run after the review loads what the mapped bill series and roles give; the run
    # signed off after it is the one nothing differs from.
    _run(db, world, source)
    _complete(client, admin, db, world)
    run_id = _signed_off(client, admin, db, world, source)
    changed = dict(fake_source.ROWS)["tbl_Enqsource"] + [
        {"enqsourceid": 3, "enqsourcename": "Invented Radio"}
    ]
    path = fake_source.build(tmp_path / "changed.db", rows={"tbl_Enqsource": changed})
    assert _run(db, world, path, kind="dry").status == "rolled_back"
    assert len(_active_signoffs(db, world)) == 1
    again = _run(db, world, source)  # nothing differs from the first run
    assert not again.masters_changed
    [row] = _active_signoffs(db, world)
    assert row.run_id == run_id
    assert _review(client, admin)["signoff"]["state"] == "signed"


# --- AC3: permissions, isolation, nothing but counts and master values ------------------------------


def test_a_manager_reads_but_cannot_change_or_sign(client, manager, admin, db, world, source):
    run = _run(db, world, source)
    assert client.get(f"{API}/runs", headers=manager).status_code == 200
    assert client.get(f"{API}/runs/{run.id}", headers=manager).status_code == 200
    assert client.get(f"{API}/review", headers=manager).status_code == 200
    cash = _item(client, manager, "payment_mode", "cash")
    card = db.scalar(select(PaymentMode).where(PaymentMode.name == "CARD"))
    before = db.get(MigrationValueMap, cash["id"])
    db.refresh(before)
    r = _patch(client, manager, cash["id"], {"target_id": card.id, "version": cash["version"]})
    assert r.status_code == 403
    _complete(client, admin, db, world)
    assert _sign(client, manager, run.id).status_code == 403
    assert _active_signoffs(db, world) == []
    after = db.get(MigrationValueMap, cash["id"])
    db.refresh(after)
    assert (after.target_id, after.version, after.reviewed_at) == (
        before.target_id,
        before.version,
        before.reviewed_at,
    )


def test_without_migration_view_no_route_answers(client, db, world, source):
    run = _run(db, world, source)
    desk = sign_in(client, world.users[f"desk_{world.branches[0].code}"].username)
    for url in (f"{API}/runs", f"{API}/runs/{run.id}", f"{API}/review", f"{API}/value-maps?kind=gender"):
        assert client.get(url, headers=desk).status_code == 403, url
    assert (
        client.patch(
            f"{API}/value-maps/1", json={"not_a_value": True, "version": 1}, headers=desk
        ).status_code
        == 403
    )
    assert _sign(client, desk, run.id).status_code == 403
    assert client.get(f"{API}/review").status_code == 401


def test_ids_of_another_organisation_answer_404_and_change_nothing(
    client, admin, db, world, other_world, tmp_path
):
    foreign_admin = other_world.users["admin"]
    other_path = fake_source.build(tmp_path / "other.db")
    run = engine.run_migration(
        db,
        organisation_id=other_world.organisation.id,
        operator_id=foreign_admin.id,
        kind="trial",
        reader_factory=lambda: fake_source.reader(other_path),
    )
    foreign_map = db.scalar(
        select(MigrationValueMap).where(
            MigrationValueMap.organisation_id == other_world.organisation.id,
            MigrationValueMap.kind == "payment_mode",
        )
    )
    snapshot = (foreign_map.target_id, foreign_map.version, foreign_map.reviewed_at, foreign_map.not_a_value)
    assert client.get(f"{API}/runs/{run.id}", headers=admin).status_code == 404
    listed = client.get(f"{API}/runs", headers=admin)
    assert listed.status_code == 200 and listed.json() == []
    r = _patch(client, admin, foreign_map.id, {"not_a_value": True, "version": foreign_map.version})
    assert r.status_code == 404
    assert _sign(client, admin, run.id).status_code == 404
    db.refresh(foreign_map)
    assert (
        foreign_map.target_id,
        foreign_map.version,
        foreign_map.reviewed_at,
        foreign_map.not_a_value,
    ) == snapshot
    assert _active_signoffs(db, other_world) == []
    review = _review(client, admin)
    assert review["last_run"] is None and review["masters"] == []


def test_responses_carry_no_secret_and_no_patient_text(client, admin, db, world, source):
    run = _run(db, world, source)
    texts = [
        client.get(f"{API}/runs/{run.id}", headers=admin).text,
        client.get(f"{API}/runs", headers=admin).text,
    ]
    texts.append(client.get(f"{API}/review", headers=admin).text)
    for kind in _review(client, admin)["value_maps"]:
        texts.append(client.get(f"{API}/value-maps", params={"kind": kind["kind"]}, headers=admin).text)
    body = "\n".join(texts)
    for marker in (
        fake_source.PASSWORD_SENTINEL,
        fake_source.PASSWORD_SENTINEL_2,
        fake_source.API_KEY_SENTINEL,
        "Invented Caller",  # appointment entries carry patient names: never read
        "Invented Walk-in",
        "password_hash",
    ):
        assert marker not in body, marker
    assert db.scalar(select(AppUser.id).where(AppUser.id == world.users["admin"].id)) is not None


# --- F1: a sign-off from an outdated review ------------------------------------------------------------


def test_a_sign_off_from_an_outdated_review_answers_409_and_signs_nothing(client, admin, db, world, source):
    run = _run(db, world, source)
    _complete(client, admin, db, world)
    loaded = _review(client, admin).get("version")  # administrator A loads a complete review
    card = db.scalar(select(PaymentMode).where(PaymentMode.name == "CARD"))
    cash = _item(client, admin, "payment_mode", "cash")  # administrator B changes a value map
    assert (
        _patch(client, admin, cash["id"], {"target_id": card.id, "version": cash["version"]}).status_code
        == 200
    )
    stale = _sign(client, admin, run.id, version=loaded)
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "stale_record"
    assert _active_signoffs(db, world) == []
    reloaded = _review(client, admin)
    assert (
        reloaded.get("version") is not None
        and reloaded["version"] != loaded
        and reloaded["signoff"]["complete"]
    )
    assert _sign(client, admin, run.id, version=reloaded.get("version")).status_code == 201


def test_a_sign_off_without_the_review_version_answers_422(client, admin, db, world, source):
    run = _run(db, world, source)
    _complete(client, admin, db, world)
    r = _sign(client, admin, run.id, version=None)
    assert r.status_code == 422 and r.json()["error"]["code"] == "version_required"
    assert _active_signoffs(db, world) == []


def test_the_review_version_changes_with_a_run_a_sign_off_and_a_clear(
    client, admin, db, world, source, tmp_path, request_ended
):
    run = _run(db, world, source)
    seen = [_review(client, admin).get("version")]
    assert _review(client, admin).get("version") == seen[0]  # reading changes nothing
    _complete(client, admin, db, world)
    seen.append(_review(client, admin).get("version"))
    assert _sign(client, admin, run.id).status_code == 201
    seen.append(_review(client, admin).get("version"))
    changed = dict(fake_source.ROWS)["tbl_Enqsource"] + [
        {"enqsourceid": 3, "enqsourcename": "Invented Radio"}
    ]
    _run(db, world, fake_source.build(tmp_path / "changed.db", rows={"tbl_Enqsource": changed}))
    seen.append(_review(client, admin).get("version"))  # a new run that cleared the sign-off
    assert None not in seen and len(set(seen)) == len(seen)


# --- Verify R1: bill number series and role templates must be mapped ----------------------------------


def test_not_a_value_is_refused_for_bill_series_and_role_templates(client, admin, db, world, source):
    _run(db, world, source)
    assert _maps(client, admin, "payment_mode")["not_a_value_allowed"] is True
    for kind in MUST_MAP:
        data = _maps(client, admin, kind)
        assert data["not_a_value_allowed"] is False, kind
        item = data["items"][0]
        r = _patch(client, admin, item["id"], {"not_a_value": True, "version": item["version"]})
        assert r.status_code == 422 and r.json()["error"]["code"] == "value_required", (kind, r.text)
        row = db.get(MigrationValueMap, item["id"])
        db.refresh(row)
        assert (row.not_a_value, row.version, row.reviewed_at) == (False, item["version"], None), kind
        # Mapping it to a value is accepted.
        r = _patch(
            client, admin, item["id"], {"target_id": data["targets"][0]["id"], "version": item["version"]}
        )
        assert r.status_code == 200, r.text


def test_a_series_or_role_left_as_not_a_value_keeps_the_review_open(client, admin, db, world, source):
    run = _run(db, world, source)
    _complete(client, admin, db, world)
    assert _review(client, admin)["signoff"]["complete"]
    # A row marked "not a value" before the rule (or by a rule) still needs a value.
    for kind in MUST_MAP:
        row = db.scalar(
            select(MigrationValueMap).where(
                MigrationValueMap.organisation_id == world.organisation.id, MigrationValueMap.kind == kind
            )
        )
        row.target_id, row.not_a_value = None, True
    db.flush()
    review = _review(client, admin)
    assert review["signoff"]["open"]["value_maps_without_target"] == 2 and not review["signoff"]["complete"]
    kinds = {k["kind"]: k for k in review["value_maps"]}
    assert kinds["bill_series"]["without_target"] == 1 and kinds["role_template"]["without_target"] == 1
    r = _sign(client, admin, run.id)
    assert r.status_code == 409 and r.json()["error"]["code"] == "review_incomplete"
    assert _active_signoffs(db, world) == []


# --- Verify R2: a reviewed treatment-category map fills the treatment's category ---------------------


def test_a_reviewed_category_map_counts_as_the_treatments_category(client, admin, db, world, source):
    run = _run(db, world, source)
    before = _review(client, admin)
    fields = {f["field"]: f for f in {m["key"]: m for m in before["masters"]}["treatments"]["added_fields"]}
    missing = fields["treatment_category_id"]["missing"]
    assert any(
        t["name"] == "Invented Mystery Service" and t["field"] == "treatment_category_id"
        for t in before["to_fill"]
    )
    peels = db.scalar(
        select(TreatmentCategory).where(
            TreatmentCategory.organisation_id == world.organisation.id, TreatmentCategory.name == "Peels"
        )
    )
    mystery = _item(client, admin, "treatment_category", "invented mystery service")
    assert mystery["target_id"] is None
    r = _patch(client, admin, mystery["id"], {"target_id": peels.id, "version": mystery["version"]})
    assert r.status_code == 200, r.text
    after = _review(client, admin)
    fields = {f["field"]: f for f in {m["key"]: m for m in after["masters"]}["treatments"]["added_fields"]}
    assert fields["treatment_category_id"]["missing"] == missing - 1
    assert not any(
        t["name"] == "Invented Mystery Service" and t["field"] == "treatment_category_id"
        for t in after["to_fill"]
    )
    assert after["signoff"]["open"]["required_fields"] == before["signoff"]["open"]["required_fields"] - 1
    # The treatment itself is not changed until a run applies the map; the review still signs off.
    row = db.scalar(select(ProcedureMaster).where(ProcedureMaster.name == "Invented Mystery Service"))
    assert row.treatment_category_id is None
    _complete_without_categories(client, admin, db, world)
    assert _review(client, admin)["signoff"]["complete"]
    assert _sign(client, admin, run.id).status_code == 201


def _complete_in_db(client, headers, db, world) -> None:
    """The value-map answers of ``_complete``, written as the PATCH writes them, without its lock."""
    from datetime import UTC, datetime

    for kind in _review(client, headers)["value_maps"]:
        targets = _maps(client, headers, kind["kind"])["targets"]
        for row in db.scalars(
            select(MigrationValueMap).where(
                MigrationValueMap.organisation_id == world.organisation.id,
                MigrationValueMap.kind == kind["kind"],
                MigrationValueMap.target_id.is_(None),
            )
        ):
            if kind["kind"] in MUST_MAP:
                row.target_id, row.not_a_value = targets[0]["id"], False
            elif row.not_a_value:
                continue
            else:
                row.not_a_value = True
            row.reviewed_by, row.reviewed_at = world.users["admin"].id, datetime.now(UTC)
    db.flush()


def _complete_without_categories(client, headers, db, world) -> None:
    """``_complete``, but each treatment without a category is answered on its category map."""
    org = world.organisation.id
    peels = db.scalar(
        select(TreatmentCategory).where(
            TreatmentCategory.organisation_id == org, TreatmentCategory.name == "Peels"
        )
    )
    for item in _maps(client, headers, "treatment_category")["items"]:
        if item["target_id"] is None and not item["not_a_value"]:
            r = _patch(client, headers, item["id"], {"target_id": peels.id, "version": item["version"]})
            assert r.status_code == 200, r.text
    _complete(client, headers, db, world, categories=False)


# --- Verify R17: two sign-offs are never both active ---------------------------------------------------


def test_the_database_refuses_a_second_active_sign_off(client, admin, db, world, source):
    from datetime import UTC, datetime

    from sqlalchemy.exc import IntegrityError

    run_id = _signed_off(client, admin, db, world, source)
    with pytest.raises(IntegrityError) as refused, db.begin_nested():
        db.add(
            MasterReviewSignoff(
                organisation_id=world.organisation.id,
                run_id=run_id,
                signed_by=world.users["admin"].id,
                signed_at=datetime.now(UTC),
            )
        )
        db.flush()
    assert "uq_master_review_signoff_active" in str(refused.value)
    assert len(_active_signoffs(db, world)) == 1


@pytest.fixture
def other_connection(engine):
    conn = engine.connect()
    try:
        yield conn
    finally:
        conn.close()


def test_sign_off_is_refused_while_a_run_holds_the_organisations_lock(
    client, admin, db, world, source, other_connection
):
    from sqlalchemy import text

    run = _run(db, world, source)
    _complete(client, admin, db, world, via_api=False)
    params = {"ns": engine.LOCK_NAMESPACE, "org": world.organisation.id}
    other_connection.execute(text("SELECT pg_advisory_lock(:ns, :org)"), params)
    try:
        r = _sign(client, admin, run.id)
        assert r.status_code == 409 and r.json()["error"]["code"] == "migration_running", r.text
        assert _active_signoffs(db, world) == []
    finally:
        other_connection.execute(text("SELECT pg_advisory_unlock(:ns, :org)"), params)
    assert _sign(client, admin, run.id).status_code == 201


# --- Verify R18: a capped list says so ----------------------------------------------------------------


def test_a_capped_list_carries_the_total_and_a_truncated_flag(client, admin, db, world, source, monkeypatch):
    from app.modules.migration import review as review_module

    _run(db, world, source)
    full = _review(client, admin)
    assert full["truncated"] == {"inactive": False, "to_fill": False}
    assert full["inactive_total"] == len(full["inactive"]) and full["to_fill_total"] == len(full["to_fill"])
    # A second treatment without a category, so one field has two records to fill.
    laser = db.scalar(select(ProcedureMaster).where(ProcedureMaster.name == "Invented Upper Lip Laser"))
    laser.treatment_category_id = None
    db.flush()
    monkeypatch.setattr(review_module, "MAX_LISTED", 1)
    capped = _review(client, admin)
    assert len(capped["inactive"]) == 1 and capped["inactive_total"] == full["inactive_total"] > 1
    assert capped["truncated"]["inactive"] is True
    category = [t for t in capped["to_fill"] if t["field"] == "treatment_category_id"]
    assert len(category) == 1 and capped["truncated"]["to_fill"] is True
    assert capped["to_fill_total"] == full["to_fill_total"] + 1 > len(capped["to_fill"])


# --- Verify R17b: the sign-off never leaves a session-level advisory lock on its connection ------------


def _session_lock_held(db, world) -> bool:
    """True when the connection holds the organisation's run lock at session level: only such a lock
    survives the request's commit or rollback and is released by ``pg_advisory_unlock`` (a
    transaction-level lock is not, and the call answers false)."""
    from sqlalchemy import text

    params = {"ns": engine.LOCK_NAMESPACE, "org": world.organisation.id}
    held = db.execute(
        text(
            "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()"
            " AND classid = :ns AND objid = :org AND objsubid = 2"
        ),
        params,
    ).scalar()
    released = held and db.execute(text("SELECT pg_advisory_unlock(:ns, :org)"), params).scalar()
    return bool(released)


def test_no_session_lock_is_left_after_a_sign_off_or_a_failed_one(
    client, admin, db, world, source, monkeypatch
):
    from datetime import UTC, datetime

    from app.core.request_context import Actor
    from app.modules.migration import review as review_module

    _signed_off(client, admin, db, world, source)
    assert not _session_lock_held(db, world)

    # A failed sign-off whose flush aborts the session (here a sign-off row pointing to no run).
    def failing_flush(db_, actor):
        db_.add(
            MasterReviewSignoff(
                organisation_id=world.organisation.id,
                run_id=2**40,
                signed_by=world.users["admin"].id,
                signed_at=datetime.now(UTC),
                is_active=False,
            )
        )
        db_.flush()

    monkeypatch.setattr(review_module, "review_run", failing_flush)
    latest = db.scalars(select(MasterReviewSignoff)).first().run_id  # the run signed off above
    actor = Actor(user_id=world.users["admin"].id, organisation_id=world.organisation.id, all_branches=True)
    with pytest.raises(Exception):  # noqa: B017 the flush's own error, whatever its class
        review_module.sign_off(db, actor, latest, "any-version")
    db.rollback()
    assert not _session_lock_held(db, world)


# --- Verify R20: a value-map change and a sign-off are taken one at a time -----------------------------


def test_a_value_map_change_is_refused_while_the_organisations_lock_is_held(
    client, admin, db, world, source, other_connection
):
    from sqlalchemy import text

    _run(db, world, source)
    card = db.scalar(select(PaymentMode).where(PaymentMode.name == "CARD"))
    cash = _item(client, admin, "payment_mode", "cash")
    params = {"ns": engine.LOCK_NAMESPACE, "org": world.organisation.id}
    other_connection.execute(text("SELECT pg_advisory_lock(:ns, :org)"), params)  # a sign-off or a run
    try:
        r = _patch(client, admin, cash["id"], {"target_id": card.id, "version": cash["version"]})
        assert r.status_code == 409 and r.json()["error"]["code"] == "migration_running", r.text
        row = db.get(MigrationValueMap, cash["id"])
        db.refresh(row)
        assert (row.target_id, row.version, row.reviewed_at) == (cash["target_id"], cash["version"], None)
    finally:
        other_connection.execute(text("SELECT pg_advisory_unlock(:ns, :org)"), params)
    r = _patch(client, admin, cash["id"], {"target_id": card.id, "version": cash["version"]})
    assert r.status_code == 200, r.text
