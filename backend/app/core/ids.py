"""Ids beyond the database range (F-04 Verify R5).

Every id column is a PostgreSQL bigint. An integer path or query parameter past its range would
reach the database and fail there as a server error, so one dependency on the API router answers
it first, like any other id that does not exist: 404 not_found, without repeating the value.
"""

import types
from typing import Any, Union, get_args, get_origin

from fastapi import Request
from fastapi.routing import APIRoute

from app.core.errors import NotFound

MIN_ID = -(2**63)
MAX_ID = 2**63 - 1  # the largest bigint


def _is_int(annotation: Any) -> bool:
    if annotation is int:
        return True
    if get_origin(annotation) in (Union, types.UnionType):
        return int in get_args(annotation)
    return False


def _out_of_range(raw: str) -> bool:
    text = raw.strip()
    try:
        value = int(text)
    except ValueError:
        return False  # not a number: request validation answers it
    return not MIN_ID <= value <= MAX_ID


async def ids_in_range(request: Request) -> None:
    route = request.scope.get("route")
    if not isinstance(route, APIRoute):
        return
    for field in route.dependant.path_params:
        raw = request.path_params.get(field.alias)
        if raw is not None and _is_int(field.field_info.annotation) and _out_of_range(str(raw)):
            raise NotFound("Not found")
    for field in route.dependant.query_params:
        if not _is_int(field.field_info.annotation):
            continue
        if any(_out_of_range(raw) for raw in request.query_params.getlist(field.alias)):
            raise NotFound("Not found")
