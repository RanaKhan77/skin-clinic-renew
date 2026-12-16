"""Imports every model so Base.metadata is complete (Alembic, data dictionary, tests)."""

from app.models.base import Base
from app.modules.access.models import (
    AppUser,
    Permission,
    Role,
    RolePermission,
    UserBranch,
    UserDepartment,
    UserRole,
)
from app.modules.audit.models import AuditLog
from app.modules.auth.models import AuthSession, IdempotencyRequest
from app.modules.files.models import StoredFile
from app.modules.notifications.models import Notification
from app.modules.org.models import Branch, Department, Organisation
from app.modules.settings.models import NumberSeries, NumberSeriesCounter, SettingValue

__all__ = [
    "AppUser",
    "AuditLog",
    "AuthSession",
    "Base",
    "Branch",
    "Department",
    "IdempotencyRequest",
    "Notification",
    "NumberSeries",
    "NumberSeriesCounter",
    "Organisation",
    "Permission",
    "Role",
    "RolePermission",
    "SettingValue",
    "UserBranch",
    "UserDepartment",
    "StoredFile",
    "UserRole",
]
