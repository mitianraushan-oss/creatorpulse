import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.encryption import TokenCipher
from app.core.exceptions import AppError, BadRequestError, NotFoundError, PlatformAPIError
from app.core.security import OAUTH_STATE, create_oauth_state, decode_token
from app.integrations.base import OAuthTokens
from app.integrations.factory import OAuthProviderFactory, PlatformClientFactory
from app.integrations.oauth import MetaOAuthProvider
from app.models import ConnectionStatus, Platform, PlatformConnection, SocialAccount, User
from app.repositories import ConnectionRepository, SocialAccountRepository, UserRepository

logger = logging.getLogger(__name__)


class ConnectionService:
    def __init__(
        self,
        db: Session,
        settings: Settings,
        cipher: TokenCipher,
        client_factory: PlatformClientFactory,
        oauth_factory: OAuthProviderFactory,
    ) -> None:
        self.db = db
        self.settings = settings
        self.cipher = cipher
        self.client_factory = client_factory
        self.oauth_factory = oauth_factory
        self.connections = ConnectionRepository(db)
        self.accounts = SocialAccountRepository(db)
        self.users = UserRepository(db)

    def redirect_uri(self, platform: Platform) -> str:
        base = self.settings.public_api_url.rstrip("/")
        return f"{base}{self.settings.api_v1_prefix}/connections/{platform.value}/callback"

    def authorization_url(self, user: User, platform: Platform) -> str:
        provider = self.oauth_factory(platform)
        state = create_oauth_state(user.id, platform.value)
        return provider.authorization_url(state, self.redirect_uri(platform))

    def complete_oauth(self, platform: Platform, code: str, state: str) -> PlatformConnection:
        payload = decode_token(state, OAUTH_STATE)
        if payload.get("platform") != platform.value:
            raise BadRequestError("OAuth state does not match platform")
        user = self.users.get(uuid.UUID(payload["sub"]))
        if user is None or not user.is_active:
            raise NotFoundError("User not found")
        tokens = self.oauth_factory(platform).exchange_code(code, self.redirect_uri(platform))
        return self._store(user, platform, tokens)

    def connect_with_token(
        self, user: User, platform: Platform, access_token: str, refresh_token: str | None = None
    ) -> PlatformConnection:
        tokens = OAuthTokens(access_token=access_token, refresh_token=refresh_token)
        if platform != Platform.YOUTUBE and self.settings.meta_app_id and self.settings.meta_app_secret:
            try:
                provider = self.oauth_factory(platform)
                if isinstance(provider, MetaOAuthProvider):
                    tokens = provider.exchange_long_lived(access_token)
            except PlatformAPIError as exc:
                logger.warning("Long-lived token exchange failed; storing token as-is", extra={"error": exc.message})
        return self._store(user, platform, tokens)

    def _store(self, user: User, platform: Platform, tokens: OAuthTokens) -> PlatformConnection:
        profiles = self.client_factory(platform).discover_accounts(tokens.access_token)
        if not profiles:
            hint = {
                Platform.YOUTUBE: "a YouTube channel",
                Platform.INSTAGRAM: "an Instagram Business/Creator account linked to a Facebook Page",
                Platform.FACEBOOK: "a Facebook Page you manage",
            }[platform]
            raise BadRequestError(f"No accounts found. Make sure the login has access to {hint}.")

        conn = self.connections.get_for_user(user.id, platform)
        if conn is None:
            conn = PlatformConnection(user_id=user.id, platform=platform, encrypted_access_token="")
            self.connections.add(conn)
        conn.encrypted_access_token = self.cipher.encrypt(tokens.access_token)
        if tokens.refresh_token:
            conn.encrypted_refresh_token = self.cipher.encrypt(tokens.refresh_token)
        conn.token_expires_at = tokens.expires_at
        conn.scopes = tokens.scopes
        conn.provider_user_id = tokens.provider_user_id
        conn.status = ConnectionStatus.ACTIVE
        conn.last_error = None
        self.db.flush()

        seen = set()
        for profile in profiles:
            seen.add(profile.external_id)
            account = self.accounts.get_by_external(user.id, platform, profile.external_id)
            if account is None:
                account = SocialAccount(
                    user_id=user.id, connection_id=conn.id, platform=platform, external_id=profile.external_id
                )
                self.accounts.add(account)
            account.connection_id = conn.id
            account.handle = profile.handle
            account.display_name = profile.display_name
            account.avatar_url = profile.avatar_url
            account.follower_count = profile.follower_count
            account.encrypted_access_token = self.cipher.encrypt_optional(profile.access_token)
            account.is_active = True
        for account in self.accounts.list_for_user(user.id, platform):
            if account.external_id not in seen:
                account.is_active = False

        self.db.commit()
        self.db.refresh(conn)
        logger.info("Platform connected", extra={"platform": platform.value, "accounts": len(profiles)})
        return conn

    def list_for_user(self, user: User) -> list[PlatformConnection]:
        return list(self.connections.list_for_user(user.id))

    def disconnect(self, user: User, connection_id: uuid.UUID) -> None:
        conn = self.connections.get(connection_id)
        if conn is None or conn.user_id != user.id:
            raise NotFoundError("Connection not found")
        self.connections.delete(conn)
        self.db.commit()

    def get_access_token(self, conn: PlatformConnection, now: datetime | None = None, force: bool = False) -> str:
        """Return a usable access token, refreshing it first when it is about to expire (or if forced)."""
        now = now or datetime.now(UTC)
        token = self.cipher.decrypt(conn.encrypted_access_token)
        try:
            provider = self.oauth_factory(conn.platform)
        except AppError:
            return token  # OAuth app not configured (manual token); use as-is.
        if not force and not provider.needs_refresh(conn.token_expires_at, now):
            return token
        current = OAuthTokens(
            access_token=token,
            refresh_token=self.cipher.decrypt_optional(conn.encrypted_refresh_token),
            expires_at=conn.token_expires_at,
            scopes=conn.scopes,
        )
        refreshed = provider.refresh(current)
        conn.encrypted_access_token = self.cipher.encrypt(refreshed.access_token)
        if refreshed.refresh_token:
            conn.encrypted_refresh_token = self.cipher.encrypt(refreshed.refresh_token)
        conn.token_expires_at = refreshed.expires_at
        logger.info("Refreshed platform token", extra={"platform": conn.platform.value})
        return refreshed.access_token
