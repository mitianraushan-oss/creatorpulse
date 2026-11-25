import logging
from typing import Any

from app.core.exceptions import PlatformAPIError, PlatformAuthError
from app.integrations.base import AccountProfile, ContentMetrics, FetchedContent, PlatformClient
from app.integrations.http import ApiHttpClient
from app.integrations.meta_common import MetaGraphClient, as_int, parse_meta_time, summary_count
from app.models.enums import ContentType, Platform

logger = logging.getLogger(__name__)

ENGAGEMENT_FIELDS = "reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0),shares"
POST_FIELDS = f"id,message,created_time,permalink_url,full_picture,{ENGAGEMENT_FIELDS}"
REEL_FIELDS = "id,description,created_time,permalink_url,picture,length,post_id"
# Candidate metric names; Meta has been renaming impression metrics to "media view" metrics.
POST_VIEW_METRICS = ["post_media_view", "post_impressions", "post_impressions_unique"]
REEL_METRICS = [
    "fb_reels_total_plays",
    "blue_reels_play_count",
    "post_impressions_unique",
    "post_video_avg_time_watched",
    "post_video_likes_by_reaction_type",
    "post_video_social_actions",
]


class FacebookClient(PlatformClient):
    platform = Platform.FACEBOOK

    def __init__(self, http: ApiHttpClient, graph_version: str | None = None, limit: int = 10) -> None:
        self.graph = MetaGraphClient(http, graph_version)
        self.limit = limit

    def discover_accounts(self, access_token: str) -> list[AccountProfile]:
        return [
            AccountProfile(
                external_id=page["id"],
                display_name=page.get("name"),
                avatar_url=((page.get("picture") or {}).get("data") or {}).get("url"),
                follower_count=page.get("followers_count") or page.get("fan_count"),
                access_token=page.get("access_token"),
            )
            for page in self.graph.list_pages(access_token)
        ]

    def fetch_latest_content(self, account_external_id: str, access_token: str) -> list[FetchedContent]:
        reels = self._fetch_reels(account_external_id, access_token)
        reel_post_ids = {r.metrics.extra.get("post_id") for r in reels}

        posts_raw = self.graph.get(
            f"{account_external_id}/posts", access_token, fields=POST_FIELDS, limit=self.limit
        ).get("data", [])
        posts = [self._post_to_content(p) for p in posts_raw if p["id"] not in reel_post_ids]
        posts.sort(key=lambda c: c.published_at, reverse=True)
        if posts:
            self._apply_post_views(posts[0], access_token)

        return reels + posts

    def _fetch_reels(self, page_id: str, token: str) -> list[FetchedContent]:
        try:
            raw = self.graph.get(f"{page_id}/video_reels", token, fields=REEL_FIELDS, limit=self.limit)
        except PlatformAuthError:
            raise
        except PlatformAPIError as exc:
            logger.info("Facebook reels unavailable", extra={"error": exc.message})
            return []
        reels = [self._reel_to_content(r) for r in raw.get("data", [])]
        reels.sort(key=lambda c: c.published_at, reverse=True)
        if reels:
            self._enrich_reel(reels[0], token)
        return reels

    def _enrich_reel(self, reel: FetchedContent, token: str) -> None:
        insights = self.graph.insights(reel.external_id, token, REEL_METRICS, edge="video_insights")
        m = reel.metrics
        m.views = as_int(insights.get("fb_reels_total_plays")) or as_int(insights.get("blue_reels_play_count")) or 0
        m.reach = as_int(insights.get("post_impressions_unique"))
        reactions = insights.get("post_video_likes_by_reaction_type")
        if isinstance(reactions, dict):
            m.likes = as_int(reactions) or 0
            m.extra["reactions_breakdown"] = reactions
        social = insights.get("post_video_social_actions")
        if isinstance(social, dict):
            m.comments = int(social.get("COMMENT", 0) or 0)
            m.shares = int(social.get("SHARE", 0) or 0)
        if insights.get("post_video_avg_time_watched") is not None:
            m.extra["avg_time_watched_ms"] = insights["post_video_avg_time_watched"]

        post_id = m.extra.get("post_id")
        if post_id:
            # The reel's underlying post exposes authoritative reaction/comment/share totals.
            try:
                post = self.graph.get(post_id, token, fields=ENGAGEMENT_FIELDS)
                m.likes = summary_count(post, "reactions") or m.likes
                m.comments = summary_count(post, "comments") or m.comments
                m.shares = int((post.get("shares") or {}).get("count", 0)) or m.shares
            except PlatformAuthError:
                raise
            except PlatformAPIError as exc:
                logger.debug("Reel post engagement unavailable", extra={"error": exc.message})

    def _apply_post_views(self, post: FetchedContent, token: str) -> None:
        insights = self.graph.insights(post.external_id, token, POST_VIEW_METRICS)
        views = as_int(insights.get("post_media_view"))
        impressions = as_int(insights.get("post_impressions"))
        post.metrics.impressions = impressions
        post.metrics.reach = as_int(insights.get("post_impressions_unique"))
        post.metrics.views = views if views is not None else (impressions or 0)

    @staticmethod
    def _reel_to_content(reel: dict[str, Any]) -> FetchedContent:
        description = reel.get("description") or ""
        permalink = reel.get("permalink_url")
        if permalink and permalink.startswith("/"):
            permalink = f"https://www.facebook.com{permalink}"
        return FetchedContent(
            external_id=reel["id"],
            content_type=ContentType.REEL,
            published_at=parse_meta_time(reel["created_time"]),
            title=description.split("\n")[0][:200] or None,
            caption=description or None,
            thumbnail_url=reel.get("picture"),
            permalink=permalink,
            duration_seconds=int(float(reel["length"])) if reel.get("length") else None,
            metrics=ContentMetrics(extra={"post_id": reel.get("post_id")}),
        )

    @staticmethod
    def _post_to_content(post: dict[str, Any]) -> FetchedContent:
        message = post.get("message") or ""
        return FetchedContent(
            external_id=post["id"],
            content_type=ContentType.POST,
            published_at=parse_meta_time(post["created_time"]),
            title=message.split("\n")[0][:200] or None,
            caption=message or None,
            thumbnail_url=post.get("full_picture"),
            permalink=post.get("permalink_url"),
            metrics=ContentMetrics(
                likes=summary_count(post, "reactions"),
                comments=summary_count(post, "comments"),
                shares=int((post.get("shares") or {}).get("count", 0)),
                extra={"metric_labels": {"likes": "reactions"}},
            ),
        )
