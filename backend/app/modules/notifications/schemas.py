"""Shapes of the bell API (F-21-T01)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, computed_field

from app.modules.notifications.kinds import KINDS


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    title: str
    branch_id: int
    record_table: str | None
    record_id: str | None
    link: str | None
    created_at: datetime
    read_at: datetime | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def kind_label(self) -> str:
        spec = KINDS.get(self.kind)
        return spec.label if spec else self.kind

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_read(self) -> bool:
        return self.read_at is not None


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    total: int
    unread: int
    page: int
    page_size: int


class UnreadOut(BaseModel):
    unread: int
    poll_seconds: int
    # The organisation's switch: the top bar hides the bell while it is off.
    enabled: bool


class MarkedOut(BaseModel):
    marked: int
    unread: int
