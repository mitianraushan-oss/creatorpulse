import uuid
from collections.abc import Callable

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.encryption import TokenCipher, get_cipher
from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.core.security import ACCESS, decode_token
from app.db.session import get_db
from app.integrations.factory import (
    OAuthProviderFactory,
    PlatformClientFactory,
    default_client_factory,
    default_oauth_factory,
)
from app.integrations.http import ApiHttpClient
from app.integrations.instagram import business_discovery
from app.integrations.meta_common import MetaGraphClient
from app.integrations.youtube import YouTubeClient
from app.models import User, UserRole
from app.repositories import UserRepository
from app.services.ai_insights import LLMClient, get_llm_client
from app.services.alerts import AlertService
from app.services.connections import ConnectionService
from app.services.email import Notifier, get_notifier
from app.services.sync import SyncService
from app.services.watchlist import DiscoveryFetcher
from app.services.youtube_trending import TrendingFetcher

bearer_scheme = HTTPBearer(auto_error=False, description="JWT access token")


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise AuthenticationError("Not authenticated")
    payload = decode_token(credentials.credentials, ACCESS)
    try:
        user_id = uuid.UUID(payload["sub"])
    except ValueError as exc:
        raise AuthenticationError("Invalid token subject") from exc
    user = UserRepository(db).get(user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("User not found or inactive")
    return user


def require_roles(*roles: UserRole) -> Callable[[User], User]:
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise PermissionDeniedError(f"Requires role: {', '.join(r.value for r in roles)}")
        return user

    return checker


require_viewer = require_roles(UserRole.VIEWER, UserRole.CREATOR, UserRole.ADMIN)
require_creator = require_roles(UserRole.CREATOR, UserRole.ADMIN)
require_admin = require_roles(UserRole.ADMIN)


def get_client_factory() -> PlatformClientFactory:
    return default_client_factory


def get_oauth_factory() -> OAuthProviderFactory:
    return default_oauth_factory


def get_token_cipher() -> TokenCipher:
    return get_cipher()


def get_llm() -> LLMClient | None:
    return get_llm_client(get_settings())


def get_notifier_dep() -> Notifier:
    return get_notifier(get_settings())


def get_youtube_trending_fetcher() -> TrendingFetcher:
    return YouTubeClient(ApiHttpClient()).fetch_trending


def get_instagram_discovery_fetcher() -> DiscoveryFetcher:
    graph = MetaGraphClient(ApiHttpClient())
    return lambda viewer_id, token, username: business_discovery(graph, viewer_id, token, username)


def get_connection_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    cipher: TokenCipher = Depends(get_token_cipher),
    client_factory: PlatformClientFactory = Depends(get_client_factory),
    oauth_factory: OAuthProviderFactory = Depends(get_oauth_factory),
) -> ConnectionService:
    return ConnectionService(db, settings, cipher, client_factory, oauth_factory)


def get_sync_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    cipher: TokenCipher = Depends(get_token_cipher),
    connection_service: ConnectionService = Depends(get_connection_service),
    client_factory: PlatformClientFactory = Depends(get_client_factory),
    notifier: Notifier = Depends(get_notifier_dep),
) -> SyncService:
    return SyncService(db, connection_service, client_factory, cipher, AlertService(db, notifier, settings))
