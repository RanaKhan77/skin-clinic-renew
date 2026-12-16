"""Admin endpoints for users, blocking and password reset (F-02-T02), and for roles and the
permission matrix (F-02-T03).

Reads need ``admin.users.view``; changes to users need ``admin.users.manage``, changes to roles
and grants ``admin.roles.manage``. Creates take an ``Idempotency-Key`` header (``run_once``);
edits send the ``version`` they loaded. Changes that could remove the last administrator run
under the lock-out guard (409 ``last_administrator``).
"""

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.access import roles, service
from app.modules.access.schemas import (
    MatrixEntry,
    PasswordReset,
    PermissionGroupOut,
    RoleCreate,
    RoleOut,
    RoleUpdate,
    UserCreate,
    UserOut,
    UserUpdate,
)

router = APIRouter(prefix="/admin", tags=["admin"])

VIEW = "admin.users.view"
MANAGE = "admin.users.manage"
ROLES_MANAGE = "admin.roles.manage"


@router.get("/users", response_model=list[UserOut])
def list_users(
    q: str | None = Query(default=None, max_length=100),
    role_id: int | None = None,
    blocked: bool | None = None,
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    return service.list_users(db, actor, q=q, role_id=role_id, blocked=blocked)


@router.post("/users", status_code=201, response_model=UserOut)
def create_user(
    body: UserCreate,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    # The temporary password never enters the stored request record, not even inside its digest.
    payload = body.model_dump(mode="json", exclude={"temporary_password"})
    payload["temporary_password_set"] = body.temporary_password is not None
    return run_once(
        db, actor, idempotency_key, "POST /admin/users", payload,
        lambda: service.create_user(db, actor, body),
    )  # fmt: skip


@router.get("/users/{user_id}", response_model=UserOut)
def get_user(user_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> UserOut:
    return service.user_out(db, service.get_user(db, actor, user_id))


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int, body: UserUpdate, actor: Actor = require(MANAGE), db: Session = Depends(get_db)
) -> UserOut:
    out = service.update_user(db, actor, user_id, body)
    db.commit()
    return out


@router.post("/users/{user_id}/block", response_model=UserOut)
def block_user(user_id: int, actor: Actor = require(MANAGE), db: Session = Depends(get_db)) -> UserOut:
    out = service.block_user(db, actor, user_id)
    db.commit()
    return out


@router.post("/users/{user_id}/unblock", response_model=UserOut)
def unblock_user(user_id: int, actor: Actor = require(MANAGE), db: Session = Depends(get_db)) -> UserOut:
    out = service.unblock_user(db, actor, user_id)
    db.commit()
    return out


@router.post("/users/{user_id}/reset-password", response_model=UserOut)
def reset_password(
    user_id: int, body: PasswordReset, actor: Actor = require(MANAGE), db: Session = Depends(get_db)
) -> UserOut:
    out = service.reset_password(db, actor, user_id, body.temporary_password)
    db.commit()
    return out


# --- Roles and the permission matrix (F-02-T03) -------------------------------------------------


@router.get("/roles", response_model=list[RoleOut])
def list_roles(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> list[RoleOut]:
    return roles.list_roles(db, actor)


@router.get("/permissions", response_model=list[PermissionGroupOut])
def list_permissions(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> list[PermissionGroupOut]:
    return roles.permission_catalogue(db)


@router.post("/roles", status_code=201, response_model=RoleOut)
def create_role(
    body: RoleCreate,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(ROLES_MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /admin/roles", body.model_dump(mode="json"),
        lambda: roles.create_role(db, actor, body),
    )  # fmt: skip


# Declared before /roles/{role_id}: "matrix" is not an id.
@router.put("/roles/matrix", response_model=list[RoleOut])
def save_matrix(
    body: list[MatrixEntry], actor: Actor = require(ROLES_MANAGE), db: Session = Depends(get_db)
) -> list[RoleOut]:
    out = roles.save_matrix(db, actor, body)
    db.commit()
    return out


@router.patch("/roles/{role_id}", response_model=RoleOut)
def update_role(
    role_id: int, body: RoleUpdate, actor: Actor = require(ROLES_MANAGE), db: Session = Depends(get_db)
) -> RoleOut:
    out = roles.update_role(db, actor, role_id, body)
    db.commit()
    return out
