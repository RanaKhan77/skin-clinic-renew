"""Sign-in endpoints. The refresh token travels only in an httpOnly cookie (TR-FE-04)."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import NotFound
from app.core.permissions import public, signed_in
from app.core.request_context import Actor
from app.modules.access.models import AppUser
from app.modules.auth import service
from app.modules.auth.deps import client_ip
from app.modules.auth.schemas import (
    BranchOut,
    ChangePasswordRequest,
    MeBrandingOut,
    MeOut,
    SignInRequest,
    TokenOut,
)
from app.modules.files import service as files_service
from app.modules.files.routes import API_PREFIX
from app.modules.org import service as org_service
from app.modules.org.models import Branch
from app.modules.settings.service import get_setting

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "renew_refresh"
COOKIE_PATH = "/api/v1/auth"


def _set_refresh_cookie(response: Response, issued: service.IssuedTokens) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        issued.refresh_token,
        max_age=max(0, int((issued.refresh_expires_at - datetime.now(UTC)).total_seconds())),
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="strict",
        path=COOKIE_PATH,
    )


def _branding(db: Session, user: AppUser, active_branch_id: int | None) -> MeBrandingOut:
    """Branding of the active branch, else the organisation (F-02-T04, REQ-ACC-008)."""
    resolved = org_service.resolve_branding(db, user.organisation_id, active_branch_id)
    logo_url = logo_expires_in = None
    if resolved.logo_file_id is not None:
        # The logo is part of every user's shell, whichever branch it was uploaded in, so the
        # link is issued for the organisation as a whole; branding accepts only active logo files
        # of the organisation's own (org_service._check_logo), and the token opens only that file.
        link_actor = Actor(user_id=user.id, organisation_id=user.organisation_id, all_branches=True)
        try:
            link = files_service.issue_link(
                db, link_actor, resolved.logo_file_id, variant="view", api_prefix=API_PREFIX
            )
        except NotFound:  # the file was deactivated after it was chosen: show no logo
            pass
        else:
            logo_url, logo_expires_in = link.url, link.expires_in
    return MeBrandingOut(
        display_name=resolved.display_name,
        accent_colour=resolved.accent_colour,
        bill_header_lines=resolved.bill_header_lines,
        logo_url=logo_url,
        logo_expires_in=logo_expires_in,
    )


def _me(db: Session, user: AppUser, actor: Actor | None) -> MeOut:
    from app.modules.auth.deps import load_branches, load_permissions

    if actor is None:
        branch_ids, active = load_branches(db, user)
        permissions = load_permissions(db, user.id)
    else:
        branch_ids, active, permissions = actor.branch_ids, actor.active_branch_id, actor.permissions
    branches = db.scalars(select(Branch).where(Branch.id.in_(branch_ids)).order_by(Branch.name)).all()
    return MeOut(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        organisation_id=user.organisation_id,
        must_change_password=user.must_change_password,
        permissions=sorted(permissions),
        branches=[BranchOut.model_validate(b) for b in branches],
        active_branch_id=active,
        idle_lock_minutes=int(
            get_setting("security.idle_lock_minutes", organisation_id=user.organisation_id, db=db)
        ),
        branding=_branding(db, user, active),
    )


def _token_out(db: Session, issued: service.IssuedTokens) -> TokenOut:
    return TokenOut(
        access_token=issued.access_token,
        expires_in=issued.access_minutes * 60,
        user=_me(db, issued.user, None),
    )


@router.post("/login", response_model=TokenOut, dependencies=[public()])
def login(
    body: SignInRequest, request: Request, response: Response, db: Session = Depends(get_db)
) -> TokenOut:
    issued = service.sign_in(
        db, body.login, body.password, ip=client_ip(request), user_agent=request.headers.get("user-agent")
    )
    _set_refresh_cookie(response, issued)
    return _token_out(db, issued)


@router.post("/refresh", response_model=TokenOut, dependencies=[public()])
def refresh(request: Request, response: Response, db: Session = Depends(get_db)) -> TokenOut:
    issued = service.refresh(
        db,
        request.cookies.get(REFRESH_COOKIE),
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    _set_refresh_cookie(response, issued)
    return _token_out(db, issued)


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    actor: Actor = signed_in(allow_pending_password=True),
    db: Session = Depends(get_db),
) -> Response:
    assert actor.session_id is not None and actor.user_id is not None
    service.sign_out(
        db,
        actor.session_id,
        user_id=actor.user_id,
        organisation_id=actor.organisation_id,
        ip=client_ip(request),
    )
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)
    response.status_code = 204
    return response


@router.get("/me", response_model=MeOut)
def me(actor: Actor = signed_in(allow_pending_password=True), db: Session = Depends(get_db)) -> MeOut:
    user = db.get(AppUser, actor.user_id)
    assert user is not None
    return _me(db, user, actor)


@router.post("/change-password", status_code=204)
def change_password(
    body: ChangePasswordRequest,
    actor: Actor = signed_in(allow_pending_password=True),
    db: Session = Depends(get_db),
) -> Response:
    service.change_password(db, actor, body.current, body.new)
    return Response(status_code=204)
