"""Organisation and branch scoping for queries (REQ-ACC-004, REQ-ACC-005, TR-BE-06).

Every read of an organisation- or branch-owned table goes through ``scoped``; services never build
an unscoped query for user-facing data.
"""

from typing import Any

from sqlalchemy import Select, false

from app.core.errors import NotFound
from app.core.request_context import Actor


def scoped[T: tuple[Any, ...]](
    query: Select[T], model: Any, actor: Actor, *, branch_id: int | None = None
) -> Select[T]:
    """Limit a query to the actor's organisation and, for branch-owned tables, to their branches.

    ``branch_id`` narrows to one branch (normally the active branch); it must be one the actor holds.
    """
    if hasattr(model, "organisation_id"):
        query = query.where(model.organisation_id == actor.organisation_id)
    if hasattr(model, "branch_id"):
        if branch_id is not None:
            if not actor.can_see_branch(branch_id):
                return query.where(false())
            query = query.where(model.branch_id == branch_id)
        elif not actor.all_branches:
            query = query.where(model.branch_id.in_(actor.branch_ids))
    return query


def ensure_visible(record: Any, actor: Actor) -> Any:
    """Raise NotFound when a fetched record belongs to another organisation or branch.

    NotFound (not Forbidden) so another branch's record ids cannot be probed.
    """
    if record is None:
        raise NotFound("Record not found.")
    if getattr(record, "organisation_id", actor.organisation_id) != actor.organisation_id:
        raise NotFound("Record not found.")
    branch_id = getattr(record, "branch_id", None)
    if branch_id is not None and not actor.can_see_branch(branch_id):
        raise NotFound("Record not found.")
    return record
