import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError

ACCESS = "access"
REFRESH = "refresh"
OAUTH_STATE = "oauth_state"


def _pw_bytes(password: str) -> bytes:
    # bcrypt only considers the first 72 bytes; truncate explicitly for consistent behaviour.
    return password.encode("utf-8")[:72]


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_pw_bytes(password), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_pw_bytes(password), hashed.encode("utf-8"))
    except ValueError:
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class IssuedToken:
    token: str
    jti: str
    expires_at: datetime


def _encode(claims: dict[str, Any], lifetime: timedelta) -> IssuedToken:
    settings = get_settings()
    now = datetime.now(UTC)
    jti = uuid.uuid4().hex
    expires_at = now + lifetime
    payload = {**claims, "iat": now, "nbf": now, "exp": expires_at, "jti": jti, "iss": settings.app_name}
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return IssuedToken(token=token, jti=jti, expires_at=expires_at)


def create_access_token(user_id: uuid.UUID, role: str) -> IssuedToken:
    minutes = get_settings().access_token_expire_minutes
    return _encode({"sub": str(user_id), "role": role, "type": ACCESS}, timedelta(minutes=minutes))


def create_refresh_token(user_id: uuid.UUID, family_id: uuid.UUID) -> IssuedToken:
    days = get_settings().refresh_token_expire_days
    return _encode({"sub": str(user_id), "fam": str(family_id), "type": REFRESH}, timedelta(days=days))


def create_oauth_state(user_id: uuid.UUID, platform: str) -> str:
    return _encode(
        {"sub": str(user_id), "platform": platform, "type": OAUTH_STATE}, timedelta(minutes=15)
    ).token


def decode_token(token: str, expected_type: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.app_name,
            options={"require": ["exp", "sub", "jti", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Token has expired") from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid token") from exc
    if payload.get("type") != expected_type:
        raise AuthenticationError("Invalid token type")
    return payload
