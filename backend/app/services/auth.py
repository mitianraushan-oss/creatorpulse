import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import (
    REFRESH,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models import RefreshToken, User, UserRole
from app.repositories import RefreshTokenRepository, UserRepository

logger = logging.getLogger(__name__)


@dataclass
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int


class AuthService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.users = UserRepository(db)
        self.tokens = RefreshTokenRepository(db)

    def register(self, email: str, password: str, full_name: str | None) -> User:
        email = email.lower()
        if self.users.get_by_email(email):
            raise ConflictError("An account with this email already exists")
        # The very first account bootstraps the installation as administrator.
        role = UserRole.ADMIN if self.users.count() == 0 else UserRole.CREATOR
        user = User(email=email, hashed_password=hash_password(password), full_name=full_name, role=role)
        self.users.add(user)
        self.db.commit()
        logger.info("User registered", extra={"user_id": str(user.id), "role": role.value})
        return user

    def authenticate(self, email: str, password: str) -> User:
        user = self.users.get_by_email(email.lower())
        if not user or not verify_password(password, user.hashed_password):
            raise AuthenticationError("Invalid email or password")
        if not user.is_active:
            raise AuthenticationError("Account is disabled")
        return user

    def login(self, email: str, password: str, user_agent: str | None = None) -> TokenPair:
        user = self.authenticate(email, password)
        pair = self._issue(user, family_id=uuid.uuid4(), user_agent=user_agent)
        self.db.commit()
        return pair

    def refresh(self, refresh_token: str, user_agent: str | None = None) -> TokenPair:
        payload = decode_token(refresh_token, REFRESH)
        stored = self.tokens.get_by_jti(payload["jti"])
        now = datetime.now(UTC)
        if stored is None or stored.token_hash != hash_token(refresh_token):
            raise AuthenticationError("Refresh token not recognised")
        if stored.revoked_at is not None:
            # A rotated token was replayed: assume theft and revoke the whole session family.
            self.tokens.revoke_family(stored.family_id, now)
            self.db.commit()
            logger.warning("Refresh token reuse detected", extra={"user_id": str(stored.user_id)})
            raise AuthenticationError("Refresh token has been revoked")
        if stored.expires_at <= now:
            raise AuthenticationError("Refresh token has expired")
        user = self.users.get(stored.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("Account is disabled")

        pair = self._issue(user, family_id=stored.family_id, user_agent=user_agent)
        stored.revoked_at = now
        stored.replaced_by_jti = decode_token(pair.refresh_token, REFRESH)["jti"]
        self.db.commit()
        return pair

    def logout(self, refresh_token: str) -> None:
        try:
            payload = decode_token(refresh_token, REFRESH)
        except AuthenticationError:
            return
        stored = self.tokens.get_by_jti(payload["jti"])
        if stored:
            self.tokens.revoke_family(stored.family_id, datetime.now(UTC))
            self.db.commit()

    def _issue(self, user: User, family_id: uuid.UUID, user_agent: str | None) -> TokenPair:
        access = create_access_token(user.id, user.role.value)
        refresh = create_refresh_token(user.id, family_id)
        self.tokens.add(
            RefreshToken(
                user_id=user.id,
                jti=refresh.jti,
                family_id=family_id,
                token_hash=hash_token(refresh.token),
                expires_at=refresh.expires_at,
                user_agent=(user_agent or "")[:512] or None,
            )
        )
        return TokenPair(
            access_token=access.token,
            refresh_token=refresh.token,
            expires_in=get_settings().access_token_expire_minutes * 60,
        )
