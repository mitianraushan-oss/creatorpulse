import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.exceptions import PlatformAPIError, PlatformAuthError
from app.integrations.base import AccountProfile, ContentMetrics, FetchedContent, PlatformClient
from app.integrations.http import ApiHttpClient
from app.models.enums import ContentType, Platform

logger = logging.getLogger(__name__)

YOUTUBE_API = "https://www.googleapis.com/youtube/v3"
YOUTUBE_ANALYTICS_API = "https://youtubeanalytics.googleapis.com/v2/reports"
SHORTS_MAX_SECONDS = 180  # YouTube Shorts may be up to 3 minutes long.
_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$"
)


def parse_iso8601_duration(value: str | None) -> int | None:
    if not value:
        return None
    match = _DURATION_RE.match(value)
    if not match:
        return None
    parts = {k: int(v) if v else 0 for k, v in match.groupdict().items()}
    return parts["days"] * 86400 + parts["hours"] * 3600 + parts["minutes"] * 60 + parts["seconds"]


def parse_rfc3339(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def best_thumbnail(thumbnails: dict[str, Any] | None) -> str | None:
    if not thumbnails:
        return None
    for key in ("maxres", "standard", "high", "medium", "default"):
        if key in thumbnails:
            return thumbnails[key].get("url")
    return None


def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


@dataclass
class TrendingVideo:
    video_id: str
    channel_id: str
    channel_title: str
    channel_avatar_url: str | None
    content: FetchedContent


class YouTubeClient(PlatformClient):
    platform = Platform.YOUTUBE

    def __init__(self, http: ApiHttpClient, recent_limit: int = 10, fetch_retention: bool = True) -> None:
        self.http = http
        self.recent_limit = recent_limit
        self.fetch_retention = fetch_retention

    @staticmethod
    def _auth(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def discover_accounts(self, access_token: str) -> list[AccountProfile]:
        data = self.http.get_json(
            f"{YOUTUBE_API}/channels",
            params={"part": "snippet,statistics", "mine": "true"},
            headers=self._auth(access_token),
        )
        accounts = []
        for item in data.get("items", []):
            snippet = item.get("snippet", {})
            stats = item.get("statistics", {})
            accounts.append(
                AccountProfile(
                    external_id=item["id"],
                    handle=snippet.get("customUrl"),
                    display_name=snippet.get("title"),
                    avatar_url=best_thumbnail(snippet.get("thumbnails")),
                    follower_count=_int(stats.get("subscriberCount")) or None,
                )
            )
        return accounts

    def fetch_latest_content(self, account_external_id: str, access_token: str) -> list[FetchedContent]:
        headers = self._auth(access_token)
        channel = self.http.get_json(
            f"{YOUTUBE_API}/channels",
            params={"part": "contentDetails", "id": account_external_id},
            headers=headers,
        )
        items = channel.get("items", [])
        if not items:
            raise PlatformAPIError(f"YouTube channel {account_external_id} not found", status=404)
        uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]

        playlist = self.http.get_json(
            f"{YOUTUBE_API}/playlistItems",
            params={"part": "contentDetails", "playlistId": uploads, "maxResults": self.recent_limit},
            headers=headers,
        )
        video_ids = [i["contentDetails"]["videoId"] for i in playlist.get("items", [])]
        if not video_ids:
            return []

        videos = self.http.get_json(
            f"{YOUTUBE_API}/videos",
            params={"part": "snippet,statistics,contentDetails", "id": ",".join(video_ids)},
            headers=headers,
        )
        results = [self._to_content(v) for v in videos.get("items", [])]
        results.sort(key=lambda c: c.published_at, reverse=True)

        if self.fetch_retention:
            # Retention requires the YouTube Analytics API; fetch it only for the newest video & short.
            seen: set[ContentType] = set()
            for content in results:
                if content.content_type not in seen:
                    seen.add(content.content_type)
                    content.metrics.retention_pct = self._fetch_retention(content, access_token)
        return results

    def fetch_trending(
        self, access_token: str, region: str, category_id: str | None = None, limit: int = 12
    ) -> list[TrendingVideo]:
        """YouTube's public "most popular" chart for a region (2 quota units per call)."""
        headers = self._auth(access_token)
        params: dict[str, Any] = {
            "part": "snippet,statistics,contentDetails",
            "chart": "mostPopular",
            "regionCode": region,
            "maxResults": min(limit, 50),
        }
        if category_id:
            params["videoCategoryId"] = category_id
        videos = self.http.get_json(f"{YOUTUBE_API}/videos", params=params, headers=headers).get("items", [])
        if not videos:
            return []

        channel_ids = sorted({v["snippet"]["channelId"] for v in videos})
        channels = self.http.get_json(
            f"{YOUTUBE_API}/channels", params={"part": "snippet", "id": ",".join(channel_ids)}, headers=headers
        ).get("items", [])
        avatars = {c["id"]: best_thumbnail(c.get("snippet", {}).get("thumbnails")) for c in channels}

        return [
            TrendingVideo(
                video_id=v["id"],
                channel_id=v["snippet"]["channelId"],
                channel_title=v["snippet"].get("channelTitle") or "Unknown channel",
                channel_avatar_url=avatars.get(v["snippet"]["channelId"]),
                # Probing /shorts/ per video is too slow for a 24-item chart; use metadata only.
                content=self._to_content(v, probe=False),
            )
            for v in videos
        ]

    def _to_content(self, video: dict[str, Any], probe: bool = True) -> FetchedContent:
        snippet = video.get("snippet", {})
        stats = video.get("statistics", {})
        duration = parse_iso8601_duration(video.get("contentDetails", {}).get("duration"))
        is_short = self.is_short(video["id"], duration, snippet) if probe else self.looks_like_short(duration, snippet)
        return FetchedContent(
            external_id=video["id"],
            content_type=ContentType.SHORT if is_short else ContentType.VIDEO,
            published_at=parse_rfc3339(snippet["publishedAt"]),
            title=snippet.get("title"),
            caption=snippet.get("description"),
            thumbnail_url=best_thumbnail(snippet.get("thumbnails")),
            permalink=(
                f"https://www.youtube.com/shorts/{video['id']}" if is_short
                else f"https://www.youtube.com/watch?v={video['id']}"
            ),
            duration_seconds=duration,
            metrics=ContentMetrics(
                views=_int(stats.get("viewCount")),
                likes=_int(stats.get("likeCount")),
                comments=_int(stats.get("commentCount")),
                extra={"favorites": _int(stats.get("favoriteCount")), "likes_hidden": "likeCount" not in stats},
            ),
        )

    @staticmethod
    def looks_like_short(duration: int | None, snippet: dict[str, Any]) -> bool:
        if duration is None or duration > SHORTS_MAX_SECONDS:
            return False
        text = " ".join([snippet.get("title", ""), snippet.get("description", "")] + snippet.get("tags", []))
        return duration <= 60 or "#shorts" in text.lower()

    def is_short(self, video_id: str, duration: int | None, snippet: dict[str, Any]) -> bool:
        if duration is not None and duration > SHORTS_MAX_SECONDS:
            return False
        # youtube.com/shorts/<id> answers 200 for Shorts and redirects (303) for regular videos.
        status = self.http.probe_status(f"https://www.youtube.com/shorts/{video_id}")
        if status == 200:
            return True
        if status in (301, 302, 303, 307, 308):
            return False
        text = " ".join([snippet.get("title", ""), snippet.get("description", "")] + snippet.get("tags", []))
        return "#shorts" in text.lower() or (duration is not None and duration <= 60)

    def _fetch_retention(self, content: FetchedContent, access_token: str) -> float | None:
        start = content.published_at.date()
        end = max(datetime.now(UTC).date(), start + timedelta(days=1))
        try:
            report = self.http.get_json(
                YOUTUBE_ANALYTICS_API,
                params={
                    "ids": "channel==MINE",
                    "startDate": start.isoformat(),
                    "endDate": end.isoformat(),
                    "metrics": "averageViewPercentage",
                    "filters": f"video=={content.external_id}",
                },
                headers=self._auth(access_token),
            )
        except PlatformAuthError:
            logger.info("YouTube Analytics scope not granted; skipping retention")
            return None
        except PlatformAPIError as exc:
            logger.warning("Could not fetch YouTube retention", extra={"error": exc.message})
            return None
        rows = report.get("rows") or []
        if rows and rows[0]:
            return round(float(rows[0][0]), 2)
        return None
