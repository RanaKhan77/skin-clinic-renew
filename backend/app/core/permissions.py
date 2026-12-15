"""Permission declarations (REQ-ACC-003, TR-BE-05).

Every route declares exactly one access rule through a dependency:
- ``require("code")``: signed in and holding the permission,
- ``signed_in()``: any signed-in user (own profile, sign-out),
- ``public()``: no sign-in (sign-in itself, health).

tests/test_permissions_declared.py fails any route without one. The permission list lives here
in code and is synced into the ``permission`` table (``python -m app.cli sync-permissions``).
"""

from collections.abc import Callable
from typing import Any

from fastapi import Depends

from app.core.errors import Forbidden
from app.core.request_context import Actor

# code -> (module, description). Features add their own entries.
PERMISSIONS: dict[str, tuple[str, str]] = {
    "audit.view": ("audit", "View the activity history"),
    "files.upload": ("files", "Upload files"),
    "files.view": ("files", "Open files (photos, consent pages, reports)"),
    "files.original": ("files", "Download an original image with its embedded details"),
    "admin.users.manage": ("admin", "Manage users, roles and branches"),
    "admin.settings.manage": ("admin", "Change settings"),
}

ACCESS_ATTR = "__access_rule__"


def _actor_dependency() -> Callable[..., Actor]:
    # Imported lazily: auth.deps imports models, which import this module indirectly in tests.
    from app.modules.auth.deps import get_actor

    return get_actor


def require(permission: str) -> Any:
    if permission not in PERMISSIONS:
        raise ValueError(f"Unknown permission {permission!r}: add it to app.core.permissions.PERMISSIONS")

    get_actor = _actor_dependency()

    def dependency(actor: Actor = Depends(get_actor)) -> Actor:
        if not actor.can(permission):
            raise Forbidden("You do not have permission for this action.")
        return actor

    setattr(dependency, ACCESS_ATTR, ("permission", permission))
    return Depends(dependency)


def signed_in() -> Any:
    get_actor = _actor_dependency()

    def dependency(actor: Actor = Depends(get_actor)) -> Actor:
        return actor

    setattr(dependency, ACCESS_ATTR, ("signed_in", None))
    return Depends(dependency)


def public() -> Any:
    def dependency() -> None:
        return None

    setattr(dependency, ACCESS_ATTR, ("public", None))
    return Depends(dependency)
