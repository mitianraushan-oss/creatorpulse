import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.core.exceptions import PlatformAPIError, PlatformAuthError
from app.integrations.base import AccountProfile, ContentMetrics, FetchedContent, PlatformClient
from app.integrations.http import ApiHttpClient
from app.integrations.meta_common import MetaGraphClient, as_int, parse_meta_time
from app.models.enums import ContentType, Platform

logger = logging.getLogger(__name__)

MEDIA_FIELDS = (
    "id,caption,media_type,media_product_type,media_url,thumbnail_url,permalink,timestamp,"
    "like_count,comments_count"
)
REEL_METRICS = ["views", "reach", "saved", "shares", "total_interactions", "ig_reels_avg_watch_time"]
POST_METRICS = ["views", "reach", "impressions", "saved", "shares", "total_interactions"]
STORY_METRICS = ["views", "reach", "impressions", "replies", "shares", "total_interactions"]


class InstagramClient(PlatformClient):
    platform = Platform.INSTAGRAM

    def __init__(self, http: ApiHttpClient, graph_version: str | None = None, media_limit: int = 25) -> None:
        self.graph = MetaGraphClient(http, graph_version)
        self.media_limit = media_limit

    def discover_accounts(self, access_token: str) -> list[AccountProfile]:
        accounts = []
        for page in self.graph.list_pages(access_token):
            ig = page.get("instagram_business_account")
            if not ig:
                continue
            accounts.append(
                AccountProfile(
                    external_id=ig["id"],
                    handle=ig.get("username"),
                    display_name=ig.get("name") or ig.get("username"),
                    avatar_url=ig.get("profile_picture_url"),
                    follower_count=ig.get("followers_count"),
                    access_token=page.get("access_token"),
                )
            )
        return accounts

    def fetch_latest_content(self, account_external_id: str, access_token: str) -> list[FetchedContent]:
        media = self.graph.get(
            f"{account_external_id}/media", access_token, fields=MEDIA_FIELDS, limit=self.media_limit
        ).get("data", [])
        results = [self._to_content(m) for m in media]
        results.sort(key=lambda c: c.published_at, reverse=True)

        # Detailed insights are API-expensive, so enrich only the newest reel and newest post.
        enriched: set[ContentType] = set()
        for content in results:
            if content.content_type in enriched:
                continue
            enriched.add(content.content_type)
            metrics = REEL_METRICS if content.content_type == ContentType.REEL else POST_METRICS
            self._apply_insights(content, access_token, metrics)

        results.extend(self._fetch_stories(account_external_id, access_token))
        return results

    def _fetch_stories(self, account_external_id: str, access_token: str) -> list[FetchedContent]:
        try:
            stories = self.graph.get(
                f"{account_external_id}/stories",
                access_token,
                fields="id,media_type,media_url,thumbnail_url,permalink,timestamp",
            ).get("data", [])
        except PlatformAuthError:
            raise
        except PlatformAPIError as exc:
            logger.info("Instagram stories unavailable", extra={"error": exc.message})
            return []
        results = []
        for story in stories:
            content = self._to_content({**story, "media_product_type": "STORY"})
            self._apply_insights(content, access_token, STORY_METRICS)
            results.append(content)
        return results

    def _apply_insights(self, content: FetchedContent, token: str, metrics: list[str]) -> None:
        insights = self.graph.insights(content.external_id, token, metrics)
        if not insights:
            return
        m = content.metrics
        views = as_int(insights.get("views"))
        m.impressions = as_int(insights.get("impressions"))
        m.views = views if views is not None else (m.impressions or m.views)
        m.reach = as_int(insights.get("reach"))
        m.saves = as_int(insights.get("saved"))
        m.shares = as_int(insights.get("shares"))
        for key in ("total_interactions", "ig_reels_avg_watch_time", "replies"):
            if insights.get(key) is not None:
                m.extra[key] = insights[key]

    @staticmethod
    def _to_content(media: dict[str, Any]) -> FetchedContent:
        product = (media.get("media_product_type") or "FEED").upper()
        content_type = {"REELS": ContentType.REEL, "STORY": ContentType.STORY}.get(product, ContentType.POST)
        is_video = media.get("media_type") == "VIDEO"
        return FetchedContent(
            external_id=media["id"],
            content_type=content_type,
            published_at=parse_meta_time(media["timestamp"]),
            caption=media.get("caption"),
            title=(media.get("caption") or "").split("\n")[0][:200] or None,
            thumbnail_url=media.get("thumbnail_url") if is_video else media.get("media_url"),
            permalink=media.get("permalink"),
            metrics=ContentMetrics(
                likes=int(media.get("like_count") or 0),
                comments=int(media.get("comments_count") or 0),
                extra={"media_type": media.get("media_type")},
            ),
        )


@dataclass
class DiscoveredPost:
    external_id: str
    media_type: str
    product_type: str | None
    caption: str | None
    image_url: str | None
    permalink: str | None
    published_at: datetime
    likes: int | None
    comments: int | None
    # Public play count; Instagram returns it for Reels/videos only.
    views: int | None = None


@dataclass
class DiscoveredProfile:
    external_id: str
    username: str
    display_name: str | None
    avatar_url: str | None
    follower_count: int | None
    media_count: int | None
    posts: list[DiscoveredPost] = field(default_factory=list)


def business_discovery(
    graph: MetaGraphClient, viewer_ig_id: str, token: str, username: str, media_limit: int = 12
) -> DiscoveredProfile:
    """Public profile + recent posts of another Business/Creator account (views only for Reels/videos)."""
    fields = (
        f"business_discovery.username({username}){{id,username,name,profile_picture_url,followers_count,"
        f"media_count,media.limit({media_limit}){{{MEDIA_FIELDS},view_count}}}}"
    )
    data = graph.get(viewer_ig_id, token, fields=fields).get("business_discovery") or {}
    posts = [
        DiscoveredPost(
            external_id=m["id"],
            media_type=m.get("media_type", "IMAGE"),
            product_type=m.get("media_product_type"),
            caption=m.get("caption"),
            image_url=m.get("thumbnail_url") or (m.get("media_url") if m.get("media_type") != "VIDEO" else None),
            permalink=m.get("permalink"),
            published_at=parse_meta_time(m["timestamp"]),
            # Accounts can hide like counts; Meta then omits the field.
            likes=as_int(m.get("like_count")),
            comments=as_int(m.get("comments_count")),
            views=as_int(m.get("view_count")),
        )
        for m in (data.get("media") or {}).get("data", [])
        if m.get("timestamp")
    ]
    return DiscoveredProfile(
        external_id=data.get("id", ""),
        username=data.get("username", username),
        display_name=data.get("name"),
        avatar_url=data.get("profile_picture_url"),
        follower_count=as_int(data.get("followers_count")),
        media_count=as_int(data.get("media_count")),
        posts=posts,
    )
