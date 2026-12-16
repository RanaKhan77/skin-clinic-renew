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
from app.modules.org.models import Branch, Department, Organisation

__all__ = [
    "AppUser",
    "AuditLog",
    "AuthSession",
    "Base",
    "Branch",
    "Department",
    "IdempotencyRequest",
    "Organisation",
    "Permission",
    "Role",
    "RolePermission",
    "UserBranch",
    "UserDepartment",
    "StoredFile",
    "UserRole",
]
