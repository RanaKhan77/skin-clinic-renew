"""Request and response shapes of the settings API (F-03-T01)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The target: none for an organisation-wide value; one branch, role or user by the scope.
    branch_id: int | None = None
    role_id: int | None = None
    user_id: int | None = None


class SettingChange(_In):
    value: Any  # required; checked against the registry entry (type, range, choices)
    version: int | None  # the copy the screen loaded; null for a first value


class SettingReset(_In):
    version: int | None


class AreaOut(BaseModel):
    code: str
    title: str
    can_change: bool


class MasterOptionOut(BaseModel):
    id: int
    label: str
    offered: bool  # False: the stored value, no longer offered for a new choice


class SettingOut(BaseModel):
    key: str
    area: str
    label: str
    help: str
    scope: str
    type: str
    default: Any
    minimum: Any
    maximum: Any
    choices: list[str] | None
    nullable: bool
    stage: str
    feature: str | None
    secret: bool
    installation_only: bool  # read server-wide: shown read-only, "Set by the server installation"
    can_change: bool
    value: Any
    source: str
    version: int | None
    updated_by: int | None
    updated_by_name: str | None
    updated_at: datetime | None
    # A master_ref setting (F-11): the master it names and the rows the screen offers in its select.
    master: str | None = None
    options: list[MasterOptionOut] | None = None


# --- Number series (F-03-T03) ---------------------------------------------------------------------


class NumberSeriesChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_id: int | None = None  # none for an organisation-wide series
    key: str = Field(max_length=60)
    pattern: str  # checked by the engine: tokens {branch}, {fy}, {number}
    padding: int
    reset_rule: str
    next_number: int | None = Field(default=None, ge=1)  # null keeps it; it may only be raised
    version: int | None  # the copy the screen loaded; null when the series was not created yet


class NumberSeriesOut(BaseModel):
    id: int | None
    key: str
    label: str
    branch_id: int | None
    branch_code: str | None
    pattern: str
    padding: int
    reset_rule: str
    period: str
    next_number: int
    preview: str
    version: int | None


# --- Print header (F-03-T04) ----------------------------------------------------------------------


class PrintHeaderOut(BaseModel):
    """The resolved print header of a branch, for the preview on Admin › Settings."""

    model_config = ConfigDict(from_attributes=True)
    branch_id: int
    name: str
    logo_file_id: int | None
    header_lines: list[str]
    address: str | None
    phone: str | None
    email: str | None
    gstin: str | None
    drug_licence_numbers: str | None
