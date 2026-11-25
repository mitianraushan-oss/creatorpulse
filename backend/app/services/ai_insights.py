import json
import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from statistics import mean
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import AIInsight, ContentType, InsightType, MetricsSnapshot, Platform, Post, User
from app.repositories import InsightRepository, MetricsRepository, PostRepository
from app.services.analytics import (
    best_posting_slot,
    engagement_rate,
    hours_between,
    predict_views,
    views_at_age,
)

logger = logging.getLogger(__name__)

TYPE_LABELS = {
    ContentType.VIDEO: "video",
    ContentType.SHORT: "Short",
    ContentType.REEL: "Reel",
    ContentType.POST: "post",
    ContentType.STORY: "Story",
}
PLATFORM_LABELS = {Platform.YOUTUBE: "YouTube", Platform.INSTAGRAM: "Instagram", Platform.FACEBOOK: "Facebook"}
SYSTEM_PROMPT = (
    "You are a social media growth analyst for content creators. You receive computed statistics as JSON. "
    "Use only the numbers provided; never invent metrics. Respond with a JSON object with keys: "
    '"summary" (2-3 sentences, lead with the outperformance comparison when available), '
    '"posting_tip" (1 sentence), and "content_ideas" (array of 3-5 objects with "title", "description", '
    '"format"). Content ideas must build on themes of the top-performing content.'
)


class LLMClient(Protocol):
    model: str

    def complete_json(self, system: str, user: str) -> dict[str, Any]: ...


class OpenAILLMClient:
    def __init__(self, api_key: str, model: str) -> None:
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key, timeout=60, max_retries=2)
        self.model = model

    def complete_json(self, system: str, user: str) -> dict[str, Any]:
        response = self._client.chat.completions.create(
            model=self.model,
            response_format={"type": "json_object"},
            temperature=0.4,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        return json.loads(response.choices[0].message.content or "{}")


def get_llm_client(settings: Settings) -> LLMClient | None:
    if not settings.openai_api_key:
        return None
    return OpenAILLMClient(settings.openai_api_key, settings.openai_model)


@dataclass
class PlatformContext:
    platform: Platform
    latest_post: Post
    content_label: str
    current_views: int
    age_hours: float
    peer_count: int
    peer_average_views: float | None
    outperformance_pct: float | None
    predicted_24h: int
    predicted_7d: int
    best_slot: dict[str, Any] | None
    top_posts: list[dict[str, Any]] = field(default_factory=list)

    def to_prompt(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("latest_post")
        data["platform"] = PLATFORM_LABELS[self.platform]
        data["latest_title"] = self.latest_post.title
        data["latest_engagement_rate"] = engagement_rate(
            self.latest_post.latest_likes, self.latest_post.latest_comments, self.current_views
        )
        return data


def build_context(
    platform: Platform,
    posts: Sequence[Post],
    snapshots: dict[Any, Sequence[MetricsSnapshot]],
    timezone: str,
    now: datetime,
) -> PlatformContext | None:
    """Assemble the statistics that drive insights for one platform (``posts`` newest first)."""
    candidates = [p for p in posts if p.content_type != ContentType.STORY] or list(posts)
    if not candidates:
        return None
    latest = candidates[0]
    age = max(hours_between(latest.published_at, now), 0.0)

    # Compare against peers of the same format at the same age, so new posts aren't unfairly judged.
    peer_views = []
    for peer in candidates[1:]:
        if peer.content_type != latest.content_type:
            continue
        at_age = views_at_age(snapshots.get(peer.id, []), peer.published_at, age)
        peer_views.append(at_age if at_age is not None else peer.latest_views)
    peer_avg = mean(peer_views) if peer_views else None
    outperformance = (
        round((latest.latest_views - peer_avg) / peer_avg * 100, 1) if peer_avg else None
    )

    points = [(hours_between(latest.published_at, s.captured_at), s.views) for s in snapshots.get(latest.id, [])]
    if not points:
        points = [(age, latest.latest_views)]
    predictions = predict_views(points, [24, 168])

    slot = best_posting_slot([(p.published_at, p.latest_views) for p in candidates], timezone)
    top = sorted(candidates, key=lambda p: p.latest_views, reverse=True)[:5]
    return PlatformContext(
        platform=platform,
        latest_post=latest,
        content_label=TYPE_LABELS[latest.content_type],
        current_views=latest.latest_views,
        age_hours=round(age, 1),
        peer_count=len(peer_views),
        peer_average_views=round(peer_avg, 1) if peer_avg is not None else None,
        outperformance_pct=outperformance,
        predicted_24h=predictions[24],
        predicted_7d=predictions[168],
        best_slot=asdict(slot) if slot else None,
        top_posts=[
            {
                "title": p.title,
                "format": TYPE_LABELS[p.content_type],
                "views": p.latest_views,
                "engagement_rate": engagement_rate(p.latest_likes, p.latest_comments, p.latest_views),
            }
            for p in top
        ],
    )


def _humanize_age(hours: float) -> str:
    return f"{hours:.0f} hours" if hours < 48 else f"{hours / 24:.0f} days"


def template_summary(ctx: PlatformContext) -> str:
    platform = PLATFORM_LABELS[ctx.platform]
    if ctx.outperformance_pct is None:
        return (
            f"Your latest {platform} {ctx.content_label} has {ctx.current_views:,} views after "
            f"{_humanize_age(ctx.age_hours)}. Publish more {ctx.content_label}s to unlock comparisons."
        )
    direction = "outperforming" if ctx.outperformance_pct >= 0 else "underperforming"
    return (
        f"This {platform} {ctx.content_label} is {direction} your average {ctx.content_label}s "
        f"by {abs(ctx.outperformance_pct):.0f}%."
    )


def template_ideas(ctx: PlatformContext) -> list[dict[str, str]]:
    ideas = []
    for post in ctx.top_posts[:3]:
        title = post["title"] or "your top content"
        ideas.append({
            "title": f"Follow-up to \"{title[:60]}\"",
            "description": f"Create a sequel or behind-the-scenes {post['format']} building on what resonated "
                           f"({post['views']:,} views).",
            "format": post["format"],
        })
    return ideas


class AIInsightsService:
    def __init__(self, db: Session, llm: LLMClient | None) -> None:
        self.db = db
        self.llm = llm
        self.posts = PostRepository(db)
        self.metrics = MetricsRepository(db)
        self.insights = InsightRepository(db)

    def generate(self, user: User, platform: Platform | None = None) -> list[AIInsight]:
        now = datetime.now(UTC)
        created: list[AIInsight] = []
        for p in [platform] if platform else list(Platform):
            posts = list(self.posts.list_for_user(user.id, platform=p, limit=50))
            if not posts:
                continue
            snaps: dict[Any, list[MetricsSnapshot]] = {}
            for s in self.metrics.list_for_posts([post.id for post in posts]):
                snaps.setdefault(s.post_id, []).append(s)
            ctx = build_context(p, posts, snaps, user.timezone, now)
            if ctx:
                created.extend(self._create_insights(user, ctx))
        self.db.commit()
        return created

    def _llm_narrative(self, ctx: PlatformContext) -> dict[str, Any] | None:
        if self.llm is None:
            return None
        try:
            result = self.llm.complete_json(SYSTEM_PROMPT, json.dumps(ctx.to_prompt(), default=str))
        except Exception:  # noqa: BLE001 - AI is best-effort; fall back to deterministic output
            logger.exception("LLM insight generation failed; using template fallback")
            return None
        return result if isinstance(result.get("summary"), str) else None

    def _create_insights(self, user: User, ctx: PlatformContext) -> list[AIInsight]:
        narrative = self._llm_narrative(ctx) or {}
        model = self.llm.model if narrative and self.llm else "heuristic"
        label = PLATFORM_LABELS[ctx.platform]
        common = {"user_id": user.id, "post_id": ctx.latest_post.id, "platform": ctx.platform, "model": model}

        ideas = narrative.get("content_ideas")
        if not isinstance(ideas, list) or not ideas:
            ideas = template_ideas(ctx)

        slot = ctx.best_slot
        if slot:
            posting_summary = (
                f"Best time to post on {label}: {slot['best_day']} around {slot['best_hour']:02d}:00 "
                f"({slot['timezone']}), based on {slot['sample_size']} posts."
            )
        else:
            posting_summary = f"Publish at least 3 {label} posts to get a posting-time recommendation."
        if narrative.get("posting_tip"):
            posting_summary = f"{posting_summary} {narrative['posting_tip']}"

        insights = [
            AIInsight(
                **common, insight_type=InsightType.PERFORMANCE_SUMMARY, title=f"{label} performance",
                summary=narrative.get("summary") or template_summary(ctx),
                payload={
                    "outperformance_pct": ctx.outperformance_pct,
                    "peer_average_views": ctx.peer_average_views,
                    "peer_count": ctx.peer_count,
                    "current_views": ctx.current_views,
                    "content_type": ctx.latest_post.content_type.value,
                },
            ),
            AIInsight(
                **{**common, "model": "log-curve-v1"}, insight_type=InsightType.PREDICTION,
                title=f"{label} view forecast",
                summary=(
                    f"Projected to reach {ctx.predicted_24h:,} views at 24 hours and "
                    f"{ctx.predicted_7d:,} views at 7 days."
                ),
                payload={
                    "current_views": ctx.current_views,
                    "age_hours": ctx.age_hours,
                    "views_24h": ctx.predicted_24h,
                    "views_7d": ctx.predicted_7d,
                },
            ),
            AIInsight(
                **{**common, "model": "historical-average-v1"},
                insight_type=InsightType.POSTING_RECOMMENDATION,
                title=f"Best time to post on {label}", summary=posting_summary, payload=slot or {},
            ),
            AIInsight(
                **common, insight_type=InsightType.CONTENT_IDEAS, title=f"{label} content ideas",
                summary=f"{len(ideas)} ideas based on your top-performing {label} content.",
                payload={"ideas": ideas, "based_on": ctx.top_posts},
            ),
        ]
        for insight in insights:
            self.insights.add(insight)
        return insights
