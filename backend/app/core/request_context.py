"""Per-request values.

The request id is a context variable (set by the logging middleware, read everywhere below it).
The signed-in actor is NOT a context variable: FastAPI runs sync dependencies in worker threads, so a
value set there would be lost. The actor travels on the database session (``session.info["actor"]``)
and on ``request.state`` instead.
"""

from contextvars import ContextVar
from dataclasses import dataclass, field

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


@dataclass(frozen=True)
class Actor:
    """The signed-in user for this request (or a system actor for jobs and migration)."""

    user_id: int | None
    organisation_id: int
    branch_ids: frozenset[int] = field(default_factory=frozenset)
    all_branches: bool = False
    active_branch_id: int | None = None
    permissions: frozenset[str] = field(default_factory=frozenset)
    session_id: int | None = None
    ip_address: str | None = None
    # Set after an administrator's password reset: until the user changes it, only the routes
    # declared with ``signed_in(allow_pending_password=True)`` answer (REQ-ACC-006, REQ-ACC-010).
    must_change_password: bool = False

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    def can_see_branch(self, branch_id: int) -> bool:
        return self.all_branches or branch_id in self.branch_ids


def current_request_id() -> str | None:
    return _request_id.get()


def set_request_id(value: str | None) -> None:
    _request_id.set(value)
