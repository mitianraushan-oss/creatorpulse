import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.enums import (
    AlertType,
    ConnectionStatus,
    ContentType,
    InsightType,
    Platform,
    UserRole,
)


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth ----------
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str | None = Field(default=None, max_length=200)

    @field_validator("password")
    @classmethod
    def _password_strength(cls, value: str) -> str:
        if not any(c.isdigit() for c in value) or not any(c.isalpha() for c in value):
            raise ValueError("Password must contain letters and digits")
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str | None = Field(
        default=None, description="Optional when the refresh token cookie is sent instead."
    )


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


# ---------- Users ----------
class UserRead(ORMModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str | None
    role: UserRole
    is_active: bool
    timezone: str
    alert_email_enabled: bool
    views_alert_threshold: int | None
    created_at: datetime


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    timezone: str | None = Field(default=None, max_length=64)
    alert_email_enabled: bool | None = None
    views_alert_threshold: int | None = Field(default=None, ge=1)

    @field_validator("timezone")
    @classmethod
    def _valid_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return value
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown timezone") from exc
        return value


class AdminUserUpdate(BaseModel):
    role: UserRole | None = None
    is_active: bool | None = None


# ---------- Connections ----------
class SocialAccountRead(ORMModel):
    id: uuid.UUID
    platform: Platform
    external_id: str
    handle: str | None
    display_name: str | None
    avatar_url: str | None
    follower_count: int | None
    creator_score: float | None


class ConnectionRead(ORMModel):
    id: uuid.UUID
    platform: Platform
    status: ConnectionStatus
    token_expires_at: datetime | None
    last_synced_at: datetime | None
    last_error: str | None
    accounts: list[SocialAccountRead] = []


class AuthorizeResponse(BaseModel):
    authorization_url: str


class ManualTokenRequest(BaseModel):
    access_token: str = Field(min_length=10)
    refresh_token: str | None = None


class SyncReport(BaseModel):
    connections: int = 0
    accounts: int = 0
    posts_updated: int = 0
    snapshots_created: int = 0
    alerts_triggered: int = 0
    errors: list[str] = []


# ---------- Content & metrics ----------
class SnapshotRead(ORMModel):
    captured_at: datetime
    views: int
    likes: int
    comments: int
    shares: int | None
    saves: int | None
    reach: int | None
    impressions: int | None
    retention_pct: float | None
    growth_rate: float | None
    views_per_hour: float | None


class PostRead(ORMModel):
    id: uuid.UUID
    platform: Platform
    content_type: ContentType
    external_id: str
    title: str | None
    thumbnail_url: str | None
    permalink: str | None
    published_at: datetime
    duration_seconds: int | None
    latest_views: int
    latest_likes: int
    latest_comments: int
    latest_shares: int | None
    growth_rate: float | None
    views_per_hour: float | None
    creator_score: float | None
    last_synced_at: datetime | None


class PostDetail(PostRead):
    caption: str | None
    snapshots: list[SnapshotRead]


TrendRange = Literal["24h", "7d", "30d"]


class TrendPoint(BaseModel):
    timestamp: datetime
    views: int
    likes: int
    comments: int


class TrendSeries(BaseModel):
    platform: Platform
    range: TrendRange
    bucket_minutes: int
    points: list[TrendPoint]


class PlatformCard(BaseModel):
    platform: Platform
    connected: bool
    latest_post: PostRead | None = None
    views: int = 0
    likes: int = 0
    comments: int = 0
    growth_pct: float | None = None
    creator_score: float | None = None
    likes_label: str = "likes"


class DashboardOverview(BaseModel):
    creator_score: float | None
    cards: list[PlatformCard]
    generated_at: datetime


class CreatorScoreComponent(BaseModel):
    name: str
    value: float | None
    weight: float
    score: float | None


class CreatorScoreRead(BaseModel):
    score: float | None
    platforms: dict[str, float | None]
    components: list[CreatorScoreComponent]


# ---------- Leaderboard ----------
LeaderboardSort = Literal["views", "growth", "engagement", "posts"]


class LeaderboardEntry(BaseModel):
    rank: int = Field(description="Position by views within the selected platform filter and range.")
    account_id: uuid.UUID
    platform: Platform
    display_name: str
    handle: str | None
    avatar_url: str | None
    follower_count: int | None
    views: int = Field(description="Views gained during the selected range.")
    growth_pct: float | None = Field(description="Views vs. the previous period of the same length.")
    engagement_rate: float | None = Field(description="(likes + comments + shares) / views in range, as a %.")
    posts: int = Field(description="Posts published during the selected range.")


class TrendingPost(BaseModel):
    post_id: uuid.UUID
    account_id: uuid.UUID
    creator_name: str
    platform: Platform
    content_type: ContentType
    title: str | None
    thumbnail_url: str | None
    permalink: str | None
    views: int = Field(description="Views gained during the selected range.")
    growth_pct: float | None
    viral_score: int = Field(ge=0, le=100)


class CategoryInsight(BaseModel):
    content_type: ContentType
    platform: Platform | None
    views: int
    share_pct: float
    posts: int


class FastestGrowingInsight(BaseModel):
    account_id: uuid.UUID
    creator_name: str
    platform: Platform
    growth_pct: float


class LeaderboardInsights(BaseModel):
    top_category: CategoryInsight | None
    fastest_growing: FastestGrowingInsight | None
    opportunities: list[str]
    model: str = "heuristic"


class LeaderboardResponse(BaseModel):
    range: TrendRange
    platform: Platform | None
    sort: LeaderboardSort
    total: int
    limit: int
    offset: int
    top_by_platform: dict[str, LeaderboardEntry | None]
    entries: list[LeaderboardEntry]
    trending: list[TrendingPost]
    insights: LeaderboardInsights
    generated_at: datetime


# ---------- YouTube trending ----------
TrendingRegion = Literal["IN", "US", "GB", "AU", "CA", "PK", "LK"]
TrendingCategory = Literal[
    "all", "sports", "music", "gaming", "entertainment", "news", "people", "comedy", "howto", "science"
]


class YouTubeTrendingVideo(BaseModel):
    rank: int
    video_id: str
    title: str | None
    channel_id: str
    channel_title: str
    channel_avatar_url: str | None
    thumbnail_url: str | None
    permalink: str | None
    content_type: ContentType
    published_at: datetime
    duration_seconds: int | None
    views: int
    likes: int
    comments: int
    views_per_hour: float | None = Field(description="Average views per hour since publishing.")
    engagement_rate: float | None = Field(description="(likes + comments) / views, as a %.")


class YouTubeTrendingResponse(BaseModel):
    region: TrendingRegion
    category: TrendingCategory
    fetched_at: datetime
    videos: list[YouTubeTrendingVideo]
    note: str | None = None


# ---------- Watchlist (benchmark other creators) ----------
_IG_USERNAME = re.compile(r"^[A-Za-z0-9._]{1,30}$")
WatchedPostSort = Literal["views", "interactions", "engagement", "recent"]


def normalize_instagram_username(value: str) -> str | None:
    """Accept a username, @username or profile URL; return the lowercase username or None if invalid."""
    value = value.strip()
    match = re.search(r"instagram\.com/(?:_u/)?([^/?#]+)", value, re.IGNORECASE)
    if match:
        value = match.group(1)
    value = value.lstrip("@").strip().lower()
    return value if _IG_USERNAME.match(value) else None


class WatchlistAddRequest(BaseModel):
    username: str = Field(min_length=1, max_length=200, description="Username, @username or profile URL.")

    @field_validator("username")
    @classmethod
    def _normalize(cls, value: str) -> str:
        normalized = normalize_instagram_username(value)
        if normalized is None:
            raise ValueError("Enter a valid Instagram username (letters, numbers, '.' and '_').")
        return normalized


class FollowingImportRequest(BaseModel):
    usernames: list[str] = Field(max_length=10_000, description="Usernames or profile URLs; invalid ones are skipped.")


class FollowingImportResult(BaseModel):
    imported: int
    skipped: int


class WatchedAccountRead(BaseModel):
    id: uuid.UUID
    platform: Platform
    username: str
    display_name: str | None
    avatar_url: str | None
    profile_url: str
    follower_count: int | None
    media_count: int | None
    follower_change: int | None = Field(description="Followers gained over growth_window_days.")
    follower_growth_pct: float | None
    growth_window_days: float | None
    avg_engagement_pct: float | None = Field(description="Mean (likes + comments) / followers of recent posts, %.")
    avg_reel_views: int | None = Field(description="Mean views of recent Reels/videos.")
    views_last_7d: int | None = Field(description="Total views of Reels/videos published in the last 7 days.")
    posts_last_7d: int
    last_synced_at: datetime | None
    last_error: str | None


class WatchedPostRead(BaseModel):
    id: str
    account_id: uuid.UUID
    username: str
    display_name: str | None
    avatar_url: str | None
    format: Literal["reel", "video", "carousel", "post"]
    caption: str | None
    image_url: str | None
    permalink: str | None
    published_at: datetime
    likes: int | None
    comments: int | None
    views: int | None = Field(description="Public play count; only Reels/videos have one.")
    engagement_pct: float | None = Field(description="(likes + comments) / followers, %.")


class WatchlistResponse(BaseModel):
    platform: Platform
    accounts: list[WatchedAccountRead]
    top_posts: list[WatchedPostRead]
    max_accounts: int
    following: list[str] = Field(description="Imported followed usernames not yet on the watchlist.")
    following_count: int
    note: str | None = None
    generated_at: datetime


# ---------- AI insights & alerts ----------
class InsightRead(ORMModel):
    id: uuid.UUID
    platform: Platform | None
    post_id: uuid.UUID | None
    insight_type: InsightType
    title: str
    summary: str
    payload: dict[str, Any]
    model: str | None
    created_at: datetime


class GenerateInsightsRequest(BaseModel):
    platform: Platform | None = None


class AlertRead(ORMModel):
    id: uuid.UUID
    post_id: uuid.UUID
    alert_type: AlertType
    message: str
    delivered: bool
    triggered_at: datetime


class ErrorResponse(BaseModel):
    error: dict[str, Any]
