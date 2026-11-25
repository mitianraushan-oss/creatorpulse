from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.models.enums import ContentType, Platform


@dataclass
class ContentMetrics:
    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int | None = None
    saves: int | None = None
    reach: int | None = None
    impressions: int | None = None
    retention_pct: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class FetchedContent:
    external_id: str
    content_type: ContentType
    published_at: datetime
    metrics: ContentMetrics
    title: str | None = None
    caption: str | None = None
    thumbnail_url: str | None = None
    permalink: str | None = None
    duration_seconds: int | None = None


@dataclass
class AccountProfile:
    external_id: str
    handle: str | None = None
    display_name: str | None = None
    avatar_url: str | None = None
    follower_count: int | None = None
    # Account-scoped token (e.g. Facebook Page token), if the platform issues one.
    access_token: str | None = None


@dataclass
class OAuthTokens:
    access_token: str
    refresh_token: str | None = None
    expires_at: datetime | None = None
    scopes: str | None = None
    provider_user_id: str | None = None


class PlatformClient(ABC):
    platform: Platform

    @abstractmethod
    def discover_accounts(self, access_token: str) -> list[AccountProfile]:
        """Return accounts (channels/pages/profiles) available to the token."""

    @abstractmethod
    def fetch_latest_content(self, account_external_id: str, access_token: str) -> list[FetchedContent]:
        """Return the most recent content for an account with current metrics."""


class OAuthProvider(ABC):
    @abstractmethod
    def authorization_url(self, state: str, redirect_uri: str) -> str: ...

    @abstractmethod
    def exchange_code(self, code: str, redirect_uri: str) -> OAuthTokens: ...

    @abstractmethod
    def refresh(self, tokens: OAuthTokens) -> OAuthTokens: ...

    def needs_refresh(self, expires_at: datetime | None, now: datetime) -> bool:
        from datetime import timedelta

        return expires_at is not None and expires_at - now < timedelta(minutes=5)
