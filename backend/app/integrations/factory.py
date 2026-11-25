from collections.abc import Callable

from app.core.config import get_settings
from app.integrations.base import OAuthProvider, PlatformClient
from app.integrations.facebook import FacebookClient
from app.integrations.http import ApiHttpClient
from app.integrations.instagram import InstagramClient
from app.integrations.oauth import GoogleOAuthProvider, MetaOAuthProvider
from app.integrations.youtube import YouTubeClient
from app.models.enums import Platform

PlatformClientFactory = Callable[[Platform], PlatformClient]
OAuthProviderFactory = Callable[[Platform], OAuthProvider]


def default_client_factory(platform: Platform) -> PlatformClient:
    http = ApiHttpClient()
    if platform == Platform.YOUTUBE:
        return YouTubeClient(http)
    if platform == Platform.INSTAGRAM:
        return InstagramClient(http)
    if platform == Platform.FACEBOOK:
        return FacebookClient(http)
    raise ValueError(f"Unsupported platform: {platform}")


def default_oauth_factory(platform: Platform) -> OAuthProvider:
    settings = get_settings()
    http = ApiHttpClient()
    if platform == Platform.YOUTUBE:
        return GoogleOAuthProvider(settings, http)
    return MetaOAuthProvider(settings, http, platform)
