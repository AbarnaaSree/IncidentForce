"""Password and access-token helpers for M9 authentication."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

ALGORITHM = "HS256"
# Used for unknown-account login attempts so they still perform a bcrypt
# verification. This is not a credential and is generated independently by
# each application process at startup.
DUMMY_PASSWORD_HASH = bcrypt.hashpw(
    b"incidentforce-unknown-account-dummy-password",
    bcrypt.gensalt(rounds=12),
).decode("ascii")


class AuthConfigurationError(RuntimeError):
    pass


def signing_key() -> str:
    key = os.getenv("INCIDENTFORCE_SECRET_KEY", "").strip()
    if len(key) < 32:
        raise AuthConfigurationError("Authentication is unavailable: configure INCIDENTFORCE_SECRET_KEY with at least 32 characters.")
    return key


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, encoded: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), encoded.encode("ascii"))
    except (ValueError, TypeError):
        return False


def issue_token(user_id: str, expires_minutes: int = 60 * 8) -> tuple[str, str, datetime]:
    try:
        expires_minutes = int(os.getenv("INCIDENTFORCE_ACCESS_TOKEN_MINUTES", str(expires_minutes)))
    except ValueError as exc:
        raise AuthConfigurationError("INCIDENTFORCE_ACCESS_TOKEN_MINUTES must be an integer") from exc
    if not 5 <= expires_minutes <= 24 * 60:
        raise AuthConfigurationError("INCIDENTFORCE_ACCESS_TOKEN_MINUTES must be between 5 and 1440")
    now = datetime.now(timezone.utc)
    expiry = now + timedelta(minutes=expires_minutes)
    jti = str(uuid.uuid4())
    token = jwt.encode({"sub": user_id, "jti": jti, "iat": now, "exp": expiry}, signing_key(), algorithm=ALGORITHM)
    return token, jti, expiry.replace(tzinfo=None)


def decode_token(token: str) -> dict:
    return jwt.decode(token, signing_key(), algorithms=[ALGORITHM], options={"require": ["sub", "jti", "exp"]})
