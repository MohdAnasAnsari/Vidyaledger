"""Secrets and tokens: argon2id hashing, JWT access tokens, opaque refresh tokens (brief §7)."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core import clock
from app.core.config import Settings, get_settings
from app.core.errors import Unauthorized

JWT_ALGORITHM = "HS256"
_LEEWAY_SECONDS = 5
_PIN_ALPHABET = "0123456789"
# No 0/O, 1/l/I: temporary passwords are read aloud or copied from paper.
_PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # noqa: S105


@lru_cache
def _hasher() -> PasswordHasher:
    settings = get_settings()
    return PasswordHasher(
        time_cost=settings.argon2_time_cost, memory_cost=settings.argon2_memory_kib
    )


@lru_cache
def _dummy_hash() -> str:
    return _hasher().hash("timing-equaliser")


def hash_secret(secret: str) -> str:
    return _hasher().hash(secret)


def verify_secret(secret_hash: str | None, secret: str) -> bool:
    """Constant-ish time: an unknown user still costs one argon2 verification."""
    try:
        return _hasher().verify(secret_hash or _dummy_hash(), secret) and secret_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def generate_pin() -> str:
    while True:
        pin = "".join(secrets.choice(_PIN_ALPHABET) for _ in range(6))
        if len(set(pin)) > 1:  # never 000000, 111111, ...
            return pin


def generate_temp_password(length: int = 10) -> str:
    return "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(length))


# ------------------------------------------------------------------ access tokens


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: uuid.UUID
    school_id: uuid.UUID
    role: str


def create_access_token(
    *, user_id: uuid.UUID, school_id: uuid.UUID, role: str, settings: Settings | None = None
) -> tuple[str, int]:
    settings = settings or get_settings()
    now = clock.utcnow()
    ttl = timedelta(minutes=settings.access_token_minutes)
    payload = {
        "sub": str(user_id),
        "sch": str(school_id),
        "role": role,
        "typ": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM)
    return token, int(ttl.total_seconds())


def decode_access_token(token: str, settings: Settings | None = None) -> AccessClaims:
    settings = settings or get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[JWT_ALGORITHM],
            # Expiry is checked below against app.core.clock (testable), not PyJWT's wall clock.
            options={
                "require": ["sub", "sch", "role", "exp", "typ"],
                "verify_iat": False,
                "verify_exp": False,
            },
        )
    except jwt.PyJWTError as exc:
        raise Unauthorized("Invalid session.", code="TOKEN_INVALID") from exc
    if payload.get("typ") != "access":
        raise Unauthorized("Invalid session.", code="TOKEN_INVALID")
    exp = payload.get("exp")
    if not isinstance(exp, int | float) or exp + _LEEWAY_SECONDS < clock.utcnow().timestamp():
        raise Unauthorized("Your session expired.", code="TOKEN_EXPIRED")
    try:
        return AccessClaims(
            user_id=uuid.UUID(payload["sub"]),
            school_id=uuid.UUID(payload["sch"]),
            role=str(payload["role"]),
        )
    except (ValueError, TypeError) as exc:
        raise Unauthorized("Invalid session.", code="TOKEN_INVALID") from exc


# ------------------------------------------------------------------ refresh tokens


def new_refresh_token() -> tuple[str, str]:
    """Returns (raw token for the cookie, sha256 hash for the database)."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()
