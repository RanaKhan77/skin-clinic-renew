"""Shapes of Admin › Activity history (F-21-T02)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class ActivityOut(BaseModel):
    id: int
    occurred_at: datetime
    user_id: int | None
    user_name: str | None
    branch_id: int | None
    branch_code: str | None
    branch_name: str | None
    action: str
    type_label: str
    table_name: str | None
    table_label: str | None
    record_id: str | None
    record_label: str | None
    description: str
    reason: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class ActivityPage(BaseModel):
    items: list[ActivityOut]
    total: int
    page: int
    page_size: int


class Choice(BaseModel):
    code: str
    label: str


class UserChoice(BaseModel):
    id: int
    full_name: str


class BranchChoice(BaseModel):
    id: int
    code: str
    name: str


class ActivityOptions(BaseModel):
    types: list[Choice]
    users: list[UserChoice]
    branches: list[BranchChoice]
    tables: list[Choice]
