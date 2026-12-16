"""STUB(F-03): read a setting value.

F-03 replaces this with the settings registry (key, scope, type, default, range, permission). The
signature stays the same, so callers do not change. Defaults follow TR-SEC-02 and the Master PRD §11.
"""

from typing import Any

DEFAULTS: dict[str, Any] = {
    "security.password_min_length": 10,
    "security.lockout_attempts": 5,
    "security.lockout_minutes": 15,
    "security.access_token_minutes": 15,
    "security.refresh_token_hours": 12,
    "security.idle_lock_minutes": 15,
    "security.sign_in_attempts_per_minute": 10,
    "security.idempotency_hours": 24,
    "files.max_upload_mb": 20,
    "files.link_minutes": 5,
    "files.preview_max_px": 2048,
    "backup.keep_sets": 14,
    # REQ-LOC-007, D-32: outside locations (camps, visiting sites) are off until the clinic turns them on.
    "locations.outside_enabled": False,
    # REQ-ACC-009, D-01: warn the administrator when users or branches exceed the licence (never block).
    "licence.warn_over_limit": True,
}


def get_setting(key: str, *, organisation_id: int | None = None, branch_id: int | None = None) -> Any:
    """STUB(F-03): returns the default; F-03 reads the registry for the organisation and branch."""
    if key not in DEFAULTS:
        raise KeyError(f"Unknown setting {key!r}: add it to the settings registry")
    return DEFAULTS[key]
