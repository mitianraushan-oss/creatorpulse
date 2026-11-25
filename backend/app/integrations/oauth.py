from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from app.core.config import Settings
from app.core.exceptions import BadRequestError
from app.integrations.base import OAuthProvider, OAuthTokens
from app.integrations.http import ApiHttpClient
from app.models.enums import Platform

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - URL, not a secret
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
META_SCOPES = {
    Platform.INSTAGRAM: [
        "instagram_basic",
        "instagram_manage_insights",
        "pages_show_list",
        "pages_read_engagement",
        "business_management",
    ],
    Platform.FACEBOOK: [
        "pages_show_list",
        "pages_read_engagement",
        "pages_read_user_content",
        "read_insights",
        "business_management",
    ],
}


def _expiry(expires_in: int | None) -> datetime | None:
    return datetime.now(UTC) + timedelta(seconds=int(expires_in)) if expires_in else None


class GoogleOAuthProvider(OAuthProvider):
    def __init__(self, settings: Settings, http: ApiHttpClient) -> None:
        if not settings.google_client_id or not settings.google_client_secret:
            raise BadRequestError("Google OAuth is not configured (GOOGLE_CLIENT_ID/SECRET)")
        self.settings = settings
        self.http = http

    def authorization_url(self, state: str, redirect_uri: str) -> str:
        params = {
            "client_id": self.settings.google_client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(GOOGLE_SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"

    def exchange_code(self, code: str, redirect_uri: str) -> OAuthTokens:
        data = self.http.post_json(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": self.settings.google_client_id,
                "client_secret": self.settings.google_client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        return OAuthTokens(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token"),
            expires_at=_expiry(data.get("expires_in")),
            scopes=data.get("scope"),
        )

    def refresh(self, tokens: OAuthTokens) -> OAuthTokens:
        if not tokens.refresh_token:
            return tokens
        data = self.http.post_json(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": self.settings.google_client_id,
                "client_secret": self.settings.google_client_secret,
                "refresh_token": tokens.refresh_token,
                "grant_type": "refresh_token",
            },
        )
        return OAuthTokens(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token") or tokens.refresh_token,
            expires_at=_expiry(data.get("expires_in")),
            scopes=data.get("scope") or tokens.scopes,
        )


class MetaOAuthProvider(OAuthProvider):
    def __init__(self, settings: Settings, http: ApiHttpClient, platform: Platform) -> None:
        if not settings.meta_app_id or not settings.meta_app_secret:
            raise BadRequestError("Meta OAuth is not configured (META_APP_ID/SECRET)")
        self.settings = settings
        self.http = http
        self.platform = platform
        self.graph = f"https://graph.facebook.com/{settings.meta_graph_version}"

    def authorization_url(self, state: str, redirect_uri: str) -> str:
        params = {
            "client_id": self.settings.meta_app_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "response_type": "code",
            "scope": ",".join(META_SCOPES[self.platform]),
        }
        return f"https://www.facebook.com/{self.settings.meta_graph_version}/dialog/oauth?{urlencode(params)}"

    def exchange_code(self, code: str, redirect_uri: str) -> OAuthTokens:
        short = self.http.get_json(
            f"{self.graph}/oauth/access_token",
            params={
                "client_id": self.settings.meta_app_id,
                "client_secret": self.settings.meta_app_secret,
                "redirect_uri": redirect_uri,
                "code": code,
            },
        )
        return self.exchange_long_lived(short["access_token"])

    def exchange_long_lived(self, access_token: str) -> OAuthTokens:
        """Swap a (short- or long-lived) user token for a fresh ~60-day token."""
        data = self.http.get_json(
            f"{self.graph}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": self.settings.meta_app_id,
                "client_secret": self.settings.meta_app_secret,
                "fb_exchange_token": access_token,
            },
        )
        return OAuthTokens(
            access_token=data["access_token"],
            expires_at=_expiry(data.get("expires_in")),
            scopes=",".join(META_SCOPES[self.platform]),
        )

    def refresh(self, tokens: OAuthTokens) -> OAuthTokens:
        return self.exchange_long_lived(tokens.access_token)

    def needs_refresh(self, expires_at: datetime | None, now: datetime) -> bool:
        return expires_at is not None and expires_at - now < timedelta(days=7)
