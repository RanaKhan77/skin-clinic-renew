"""Password hashing (Argon2id, REQ-DM-010) and signed access tokens (TR-SEC-03)."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

_hasher = PasswordHasher()  # Argon2id with the library's recommended parameters
_ALGORITHM = "HS256"
# A real hash of a random value: verifying against it costs the same time as a real user,
# so a wrong username cannot be told apart from a wrong password by timing.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def token_digest(token: str) -> str:
    """Refresh tokens are stored only as a SHA-256 digest."""
    return hashlib.sha256(token.encode()).hexdigest()


def create_access_token(*, user_id: int, session_id: int, organisation_id: int, minutes: int) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "sid": session_id,
        "org": organisation_id,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
        "typ": "access",
    }
    return jwt.encode(claims, get_settings().JWT_SECRET, algorithm=_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any] | None:
    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            get_settings().JWT_SECRET,
            algorithms=[_ALGORITHM],
            options={"require": ["exp", "sub", "sid"]},
        )
    except jwt.PyJWTError:
        return None
    return claims if claims.get("typ") == "access" else None


def check_password_strength(password: str, *, min_length: int) -> str | None:
    """TR-SEC-02, Master PRD §11: at least ``min_length`` characters with at least one letter and at
    least one number (symbols are allowed in addition). Returns a readable problem, or None when the
    password is acceptable. Checked wherever a password is set; stored passwords are not re-checked."""
    if len(password) < min_length:
        return f"Password must be at least {min_length} characters."
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        return "Password must contain both letters and numbers."
    return None
