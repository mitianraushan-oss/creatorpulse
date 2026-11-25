from collections import defaultdict
from datetime import UTC, datetime
from statistics import mean
from typing import Any

from sqlalchemy.orm import Session

from app.models import ContentType, Platform, Post, User
from app.repositories import ConnectionRepository, MetricsRepository, PostRepository, SocialAccountRepository
from app.schemas import (
    CreatorScoreComponent,
    CreatorScoreRead,
    DashboardOverview,
    PlatformCard,
    PostRead,
    TrendPoint,
    TrendSeries,
)
from app.services.analytics import RANGE_CONFIG, bucket_trend, hours_between
from app.services.creator_score import ScoreInputs, calculate_creator_score


class DashboardService:
    def __init__(self, db: Session) -> None:
        self.posts = PostRepository(db)
        self.metrics = MetricsRepository(db)
        self.accounts = SocialAccountRepository(db)
        self.connections = ConnectionRepository(db)

    def _latest_post(self, user: User, platform: Platform) -> Post | None:
        recent = self.posts.list_for_user(user.id, platform=platform, limit=10)
        non_story = [p for p in recent if p.content_type != ContentType.STORY]
        return (non_story or list(recent) or [None])[0]

    def platform_scores(self, user: User) -> dict[str, float | None]:
        by_platform: dict[Platform, list[float]] = defaultdict(list)
        for account in self.accounts.list_for_user(user.id):
            if account.creator_score is not None:
                by_platform[account.platform].append(account.creator_score)
        return {p.value: round(mean(by_platform[p]), 1) if by_platform[p] else None for p in Platform}

    def overview(self, user: User) -> DashboardOverview:
        connected = {c.platform for c in self.connections.list_for_user(user.id)}
        scores = self.platform_scores(user)
        cards = []
        for platform in Platform:
            post = self._latest_post(user, platform)
            card = PlatformCard(
                platform=platform,
                connected=platform in connected,
                creator_score=scores[platform.value],
                likes_label="reactions" if platform == Platform.FACEBOOK else "likes",
            )
            if post is not None:
                card.latest_post = PostRead.model_validate(post)
                card.views = post.latest_views
                card.likes = post.latest_likes
                card.comments = post.latest_comments
                card.growth_pct = post.growth_rate
            cards.append(card)
        valid = [s for s in scores.values() if s is not None]
        return DashboardOverview(
            creator_score=round(mean(valid), 1) if valid else None,
            cards=cards,
            generated_at=datetime.now(UTC),
        )

    def trends(self, user: User, platform: Platform, range_key: str, now: datetime | None = None) -> TrendSeries:
        now = now or datetime.now(UTC)
        window, bucket = RANGE_CONFIG[range_key]
        start = now - window
        posts = self.posts.list_for_user(user.id, platform=platform, limit=200)
        snapshots: dict[Any, list] = defaultdict(list)
        for snap in self.metrics.list_for_posts([p.id for p in posts], since=start):
            snapshots[snap.post_id].append(snap)
        points = bucket_trend(snapshots, start, now, bucket)
        return TrendSeries(
            platform=platform,
            range=range_key,
            bucket_minutes=int(bucket.total_seconds() // 60),
            points=[TrendPoint(**p) for p in points],
        )

    def creator_score(self, user: User) -> CreatorScoreRead:
        scores = self.platform_scores(user)
        valid = [s for s in scores.values() if s is not None]
        latest = self.posts.list_for_user(user.id, limit=1)
        components: list[CreatorScoreComponent] = []
        if latest:
            post = latest[0]
            snap = self.metrics.latest_for_post(post.id)
            now = datetime.now(UTC)
            breakdown = calculate_creator_score(
                ScoreInputs(
                    platform=post.platform,
                    views=post.latest_views,
                    likes=post.latest_likes,
                    comments=post.latest_comments,
                    retention_pct=snap.retention_pct if snap else None,
                    views_per_hour=post.latest_views / max(hours_between(post.published_at, now), 1.0),
                )
            )
            components = [CreatorScoreComponent(**c.__dict__) for c in breakdown.components]
        return CreatorScoreRead(
            score=round(mean(valid), 1) if valid else None, platforms=scores, components=components
        )
