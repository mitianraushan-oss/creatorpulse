"""Public YouTube trending chart ("most popular" by region and category).

Uses the user's connected YouTube token, so no extra API key is needed. The chart is the same for
every user, so results are cached in-process per region/category to protect the YouTube quota.
"""

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, PlatformAPIError, PlatformAuthError
from app.integrations.youtube import TrendingVideo
from app.models import ConnectionStatus, Platform, User
from app.repositories import ConnectionRepository
from app.schemas import TrendingCategory, TrendingRegion, YouTubeTrendingResponse, YouTubeTrendingVideo
from app.services.analytics import engagement_rate, hours_between
from app.services.connections import ConnectionService

TrendingFetcher = Callable[[str, str, str | None, int], list[TrendingVideo]]

CATEGORY_IDS: dict[str, str | None] = {
    "all": None,
    "music": "10",
    "sports": "17",
    "gaming": "20",
    "people": "22",
    "comedy": "23",
    "entertainment": "24",
    "news": "25",
    "howto": "26",
    "science": "28",
}
CACHE_TTL_SECONDS = 30 * 60
FETCH_LIMIT = 24

_cache: dict[tuple[str, str], tuple[float, datetime, list[YouTubeTrendingVideo]]] = {}
_cache_lock = threading.Lock()


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def to_schema(rank: int, item: TrendingVideo, now: datetime) -> YouTubeTrendingVideo:
    c = item.content
    age_hours = hours_between(c.published_at, now)
    rate = engagement_rate(c.metrics.likes, c.metrics.comments, c.metrics.views)
    if c.metrics.extra.get("likes_hidden"):
        rate = None
    return YouTubeTrendingVideo(
        rank=rank,
        video_id=item.video_id,
        title=c.title,
        channel_id=item.channel_id,
        channel_title=item.channel_title,
        channel_avatar_url=item.channel_avatar_url,
        thumbnail_url=c.thumbnail_url,
        permalink=c.permalink,
        content_type=c.content_type,
        published_at=c.published_at,
        duration_seconds=c.duration_seconds,
        views=c.metrics.views,
        likes=c.metrics.likes,
        comments=c.metrics.comments,
        views_per_hour=round(c.metrics.views / max(age_hours, 1.0), 1) if age_hours >= 0 else None,
        engagement_rate=round(rate * 100, 2) if rate is not None else None,
    )


class YouTubeTrendingService:
    def __init__(self, db: Session, connections: ConnectionService, fetch: TrendingFetcher) -> None:
        self.db = db
        self.connections = connections
        self.connection_repo = ConnectionRepository(db)
        self.fetch = fetch

    def _token(self, user: User) -> str:
        conn = self.connection_repo.get_for_user(user.id, Platform.YOUTUBE)
        if conn is None:
            raise BadRequestError("Connect your YouTube account to see what's trending on YouTube.")
        if conn.status != ConnectionStatus.ACTIVE:
            raise BadRequestError("Your YouTube connection needs to be reconnected to load trending videos.")
        token = self.connections.get_access_token(conn)
        self.db.commit()  # persist a refreshed token, if any
        return token

    def trending(
        self, user: User, region: TrendingRegion = "IN", category: TrendingCategory = "all", limit: int = 12
    ) -> YouTubeTrendingResponse:
        key = (region, category)
        with _cache_lock:
            cached = _cache.get(key)
        if cached and cached[0] > time.monotonic():
            _, fetched_at, videos = cached
            return YouTubeTrendingResponse(region=region, category=category, fetched_at=fetched_at,
                                           videos=videos[:limit])

        token = self._token(user)
        now = datetime.now(UTC)
        try:
            items = self.fetch(token, region, CATEGORY_IDS[category], FETCH_LIMIT)
        except PlatformAuthError:
            raise
        except PlatformAPIError as exc:
            # Some categories have no chart in some regions; YouTube answers 400/404 for those.
            if exc.status in (400, 404):
                return YouTubeTrendingResponse(region=region, category=category, fetched_at=now, videos=[],
                                               note="YouTube has no trending chart for this category in this region.")
            raise
        videos = [to_schema(i, item, now) for i, item in enumerate(items, start=1)]
        with _cache_lock:
            _cache[key] = (time.monotonic() + CACHE_TTL_SECONDS, now, videos)
        return YouTubeTrendingResponse(region=region, category=category, fetched_at=now, videos=videos[:limit])
