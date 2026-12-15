"""Audit log (F-01-T05, REQ-AUD-001): every write recorded with before and after; append-only."""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.request_context import Actor
from app.modules.audit.models import AuditLog
from app.modules.audit.service import MASK
from app.modules.org.models import Branch


def _rows(db, table, record_id):
    return db.scalars(
        select(AuditLog)
        .where(AuditLog.table_name == table, AuditLog.record_id == str(record_id))
        .order_by(AuditLog.id)
    ).all()


def test_create_update_deactivate_are_recorded_with_actor(db, world):
    admin = world.users["admin"]
    db.info["actor"] = Actor(admin.id, admin.organisation_id, frozenset(), True, None)
    branch = Branch(organisation_id=world.organisation.id, code="NEW1", name="Synthetic branch")
    db.add(branch)
    db.flush()
    assert branch.created_by == admin.id

    branch.name = "Renamed branch"
    db.flush()
    branch.is_active = False
    db.flush()

    rows = _rows(db, "branch", branch.id)
    assert [r.action for r in rows] == ["insert", "update", "deactivate"]
    assert rows[0].after["code"] == "NEW1" and rows[0].before is None
    assert rows[1].before == {"name": "Synthetic branch"} and rows[1].after == {"name": "Renamed branch"}
    assert rows[2].after == {"is_active": False}
    assert all(r.user_id == admin.id and r.organisation_id == world.organisation.id for r in rows)
    assert branch.version == 3
    db.info.pop("actor")


def test_secret_columns_are_masked(db, world):
    user = world.users["admin"]
    insert_row = _rows(db, "app_user", user.id)[0]
    assert insert_row.after["password_hash"] == MASK
    user.password_hash = "$argon2id$new-hash"
    db.flush()
    change = _rows(db, "app_user", user.id)[-1]
    assert change.before == {"password_hash": MASK} and change.after == {"password_hash": MASK}


def test_audit_log_is_append_only(db, world):
    row_id = _rows(db, "app_user", world.users["admin"].id)[0].id
    for sql in ("update audit_log set action = 'x' where id = :id", "delete from audit_log where id = :id"):
        with pytest.raises(DBAPIError, match="append-only"), db.begin_nested():
            db.execute(text(sql), {"id": row_id})
