"""Creator leaderboard: ranks a user's tracked accounts by views gained within a time window.

Window metrics are derived from ``metrics_snapshots`` using one grouped "latest value at time T"
query per window edge, so the cost is a handful of indexed aggregate queries regardless of how
many creators are tracked. Ranking, sorting and pagination happen server-side.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from statistics import median
from typing import Any

from sqlalchemy import Select, and_, func, select
from sqlalchemy.orm import Session

from app.models import ContentType, MetricsSnapshot, Platform, Post, SocialAccount, User
from app.schemas import (
    CategoryInsight,
    FastestGrowingInsight,
    LeaderboardEntry,
    LeaderboardInsights,
    LeaderboardResponse,
    LeaderboardSort,
    TrendingPost,
)
from app.services.ai_insights import PLATFORM_LABELS, TYPE_LABELS
from app.services.analytics import RANGE_CONFIG, growth_pct, viral_score

Counts = tuple[int, int, int, int]  # views, likes, comments, shares
ZERO: Counts = (0, 0, 0, 0)
RANGE_LABELS = {"24h": "24 hours", "7d": "7 days", "30d": "30 days"}
TRENDING_LIMIT = 8
MAX_OPPORTUNITIES = 4


@dataclass
class PostWindow:
    post: Any
    gained: Counts
    start_views: int | None
    prev_views: int | None

    @property
    def interactions(self) -> int:
        return self.gained[1] + self.gained[2] + self.gained[3]


@dataclass
class AccountWindow:
    account: Any
    views: int = 0
    interactions: int = 0
    prev_views: int | None = None
    posts: int = 0

    @property
    def name(self) -> str:
        return self.account.display_name or self.account.handle or "Unknown creator"

    @property
    def growth(self) -> float | None:
        if self.prev_views is None:
            return None
        value = growth_pct(self.prev_views, self.views)
        return round(value, 1) if value is not None else None

    @property
    def engagement(self) -> float | None:
        return round(self.interactions / self.views * 100, 2) if self.views > 0 else None


def _counts(row: Any) -> Counts:
    return (row.views or 0, row.likes or 0, row.comments or 0, row.shares or 0)


def _pct_label(value: float) -> str:
    return f"{value:.0f}%" if abs(value) >= 10 else f"{value:.1f}%"


class LeaderboardService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ---------- queries ----------
    def _post_ids(self, user_id: uuid.UUID) -> Select:
        return (
            select(Post.id)
            .join(SocialAccount, Post.social_account_id == SocialAccount.id)
            .where(SocialAccount.user_id == user_id, SocialAccount.is_active.is_(True))
        )

    def _values_at(self, user_id: uuid.UUID, at: datetime | None) -> dict[uuid.UUID, Counts]:
        """Cumulative metrics of each post at ``at`` (latest snapshot at/before it).

        With ``at=None`` returns each post's earliest snapshot instead.
        """
        edge = func.max(MetricsSnapshot.captured_at) if at else func.min(MetricsSnapshot.captured_at)
        edges = select(MetricsSnapshot.post_id, edge.label("ts")).where(
            MetricsSnapshot.post_id.in_(self._post_ids(user_id))
        )
        if at:
            edges = edges.where(MetricsSnapshot.captured_at <= at)
        sub = edges.group_by(MetricsSnapshot.post_id).subquery()
        rows = self.db.execute(
            select(
                MetricsSnapshot.post_id,
                MetricsSnapshot.views,
                MetricsSnapshot.likes,
                MetricsSnapshot.comments,
                MetricsSnapshot.shares,
            ).join(sub, and_(MetricsSnapshot.post_id == sub.c.post_id, MetricsSnapshot.captured_at == sub.c.ts))
        )
        return {row.post_id: _counts(row) for row in rows}

    def _accounts(self, user_id: uuid.UUID) -> list[Any]:
        return list(
            self.db.execute(
                select(
                    SocialAccount.id,
                    SocialAccount.platform,
                    SocialAccount.display_name,
                    SocialAccount.handle,
                    SocialAccount.avatar_url,
                    SocialAccount.follower_count,
                ).where(SocialAccount.user_id == user_id, SocialAccount.is_active.is_(True))
            )
        )

    def _posts(self, user_id: uuid.UUID) -> list[Any]:
        return list(
            self.db.execute(
                select(
                    Post.id,
                    Post.social_account_id,
                    Post.platform,
                    Post.content_type,
                    Post.title,
                    Post.thumbnail_url,
                    Post.permalink,
                    Post.published_at,
                    Post.latest_views.label("views"),
                    Post.latest_likes.label("likes"),
                    Post.latest_comments.label("comments"),
                    Post.latest_shares.label("shares"),
                ).where(Post.id.in_(self._post_ids(user_id)))
            )
        )

    # ---------- window maths ----------
    @staticmethod
    def _known_at(post: Any, values: dict[uuid.UUID, Counts], at: datetime) -> Counts | None:
        if post.id in values:
            return values[post.id]
        return ZERO if post.published_at >= at else None

    def _post_windows(self, user_id: uuid.UUID, start: datetime, prev_start: datetime) -> list[PostWindow]:
        at_start = self._values_at(user_id, start)
        at_prev = self._values_at(user_id, prev_start)
        earliest = self._values_at(user_id, None)
        windows = []
        for post in self._posts(user_id):
            current = _counts(post)
            start_vals = self._known_at(post, at_start, start)
            # Tracking began mid-window: count only what we observed since the first snapshot.
            base = start_vals if start_vals is not None else earliest.get(post.id, current)
            gained: Counts = tuple(max(c - b, 0) for c, b in zip(current, base, strict=True))  # type: ignore[assignment]
            prev_vals = self._known_at(post, at_prev, prev_start)
            prev_views = (
                max(start_vals[0] - prev_vals[0], 0) if start_vals is not None and prev_vals is not None else None
            )
            windows.append(PostWindow(post, gained, start_vals[0] if start_vals else None, prev_views))
        return windows

    # ---------- public API ----------
    def leaderboard(
        self,
        user: User,
        range_key: str = "24h",
        platform: Platform | None = None,
        sort: LeaderboardSort = "views",
        limit: int = 25,
        offset: int = 0,
        now: datetime | None = None,
    ) -> LeaderboardResponse:
        now = now or datetime.now(UTC)
        window = RANGE_CONFIG[range_key][0]
        start, prev_start = now - window, now - 2 * window

        accounts = {a.id: AccountWindow(a) for a in self._accounts(user.id)}
        posts = [p for p in self._post_windows(user.id, start, prev_start) if p.post.social_account_id in accounts]
        for pw in posts:
            acc = accounts[pw.post.social_account_id]
            acc.views += pw.gained[0]
            # Some platforms omit views for older media; their likes would inflate engagement.
            if pw.gained[0] > 0:
                acc.interactions += pw.interactions
            if pw.prev_views is not None:
                acc.prev_views = (acc.prev_views or 0) + pw.prev_views
            if pw.post.published_at >= start:
                acc.posts += 1

        by_views = sorted(accounts.values(), key=lambda a: (-a.views, a.name.lower()))
        top_by_platform: dict[str, LeaderboardEntry | None] = {p.value: None for p in Platform}
        for acc in by_views:
            key = acc.account.platform.value
            if top_by_platform[key] is None:
                top_by_platform[key] = self._entry(acc, rank=1)

        visible = [a for a in by_views if platform is None or a.account.platform == platform]
        ranked = [self._entry(acc, rank=i) for i, acc in enumerate(visible, start=1)]
        ranked = self._sorted(ranked, sort)
        visible_posts = [p for p in posts if platform is None or p.post.platform == platform]
        trending = self._trending(visible_posts, accounts)

        return LeaderboardResponse(
            range=range_key,
            platform=platform,
            sort=sort,
            total=len(ranked),
            limit=limit,
            offset=offset,
            top_by_platform=top_by_platform,
            entries=ranked[offset : offset + limit],
            trending=trending,
            insights=self._insights(visible, visible_posts, trending, range_key),
            generated_at=now,
        )

    @staticmethod
    def _entry(acc: AccountWindow, rank: int) -> LeaderboardEntry:
        a = acc.account
        return LeaderboardEntry(
            rank=rank,
            account_id=a.id,
            platform=a.platform,
            display_name=acc.name,
            handle=a.handle,
            avatar_url=a.avatar_url,
            follower_count=a.follower_count,
            views=acc.views,
            growth_pct=acc.growth,
            engagement_rate=acc.engagement,
            posts=acc.posts,
        )

    @staticmethod
    def _sorted(entries: list[LeaderboardEntry], sort: LeaderboardSort) -> list[LeaderboardEntry]:
        if sort == "views":
            return entries
        field = {"growth": "growth_pct", "engagement": "engagement_rate", "posts": "posts"}[sort]

        def key(e: LeaderboardEntry) -> tuple[bool, float, int]:
            value = getattr(e, field)
            return (value is None, -(value or 0), e.rank)

        return sorted(entries, key=key)

    @staticmethod
    def _trending(posts: list[PostWindow], accounts: dict[uuid.UUID, AccountWindow]) -> list[TrendingPost]:
        active = [p for p in posts if p.gained[0] > 0]
        per_account: dict[uuid.UUID, list[int]] = defaultdict(list)
        for p in active:
            per_account[p.post.social_account_id].append(p.gained[0])

        items = []
        for p in active:
            views = p.gained[0]
            peers = per_account[p.post.social_account_id]
            growth = growth_pct(p.start_views, p.start_views + views) if p.start_views else None
            engagement = p.interactions / views * 100
            items.append(
                TrendingPost(
                    post_id=p.post.id,
                    account_id=p.post.social_account_id,
                    creator_name=accounts[p.post.social_account_id].name,
                    platform=p.post.platform,
                    content_type=p.post.content_type,
                    title=p.post.title,
                    thumbnail_url=p.post.thumbnail_url,
                    permalink=p.post.permalink,
                    views=views,
                    growth_pct=round(growth, 1) if growth is not None else None,
                    viral_score=viral_score(views, sum(peers) / len(peers), engagement, growth),
                )
            )
        items.sort(key=lambda t: (-t.viral_score, -t.views))
        return items[:TRENDING_LIMIT]

    def _insights(
        self,
        accounts: list[AccountWindow],
        posts: list[PostWindow],
        trending: list[TrendingPost],
        range_key: str,
    ) -> LeaderboardInsights:
        return LeaderboardInsights(
            top_category=self._top_category(posts),
            fastest_growing=self._fastest_growing(accounts),
            opportunities=self._opportunities(accounts, posts, trending, range_key),
        )

    @staticmethod
    def _top_category(posts: list[PostWindow]) -> CategoryInsight | None:
        views: dict[ContentType, int] = defaultdict(int)
        counts: dict[ContentType, int] = defaultdict(int)
        platforms: dict[ContentType, set[Platform]] = defaultdict(set)
        for p in posts:
            if p.gained[0] <= 0:
                continue
            views[p.post.content_type] += p.gained[0]
            counts[p.post.content_type] += 1
            platforms[p.post.content_type].add(p.post.platform)
        total = sum(views.values())
        if not total:
            return None
        best = max(views, key=lambda c: views[c])
        only = platforms[best]
        return CategoryInsight(
            content_type=best,
            platform=next(iter(only)) if len(only) == 1 else None,
            views=views[best],
            share_pct=round(views[best] / total * 100, 1),
            posts=counts[best],
        )

    @staticmethod
    def _fastest_growing(accounts: list[AccountWindow]) -> FastestGrowingInsight | None:
        growing = [a for a in accounts if a.growth is not None and a.views > 0]
        if not growing:
            return None
        best = max(growing, key=lambda a: a.growth or 0)
        return FastestGrowingInsight(
            account_id=best.account.id,
            creator_name=best.name,
            platform=best.account.platform,
            growth_pct=best.growth or 0,
        )

    @staticmethod
    def _opportunities(
        accounts: list[AccountWindow], posts: list[PostWindow], trending: list[TrendingPost], range_key: str
    ) -> list[str]:
        tips: list[str] = []

        if trending and trending[0].viral_score >= 50:
            top = trending[0]
            title = (top.title or "Your latest post")[:70]
            tips.append(
                f"\u201c{title}\u201d is gaining momentum (viral score {top.viral_score}). "
                f"Publish a follow-up {TYPE_LABELS[top.content_type]} on "
                f"{PLATFORM_LABELS[top.platform]} while interest is high."
            )

        # Format mix: lifetime average views per format on the same platform.
        by_format: dict[tuple[Platform, ContentType], list[int]] = defaultdict(list)
        for p in posts:
            if p.post.content_type != ContentType.STORY:
                by_format[(p.post.platform, p.post.content_type)].append(p.post.views or 0)
        for platform in Platform:
            formats = {c: median(v) for (pl, c), v in by_format.items() if pl == platform and len(v) >= 2}
            if len(formats) < 2:
                continue
            best = max(formats, key=lambda c: formats[c])
            worst = min(formats, key=lambda c: formats[c])
            if formats[worst] > 0 and formats[best] / formats[worst] >= 1.5:
                tips.append(
                    f"On {PLATFORM_LABELS[platform]}, {TYPE_LABELS[best]}s get "
                    f"{formats[best] / formats[worst]:.1f}x the median views of {TYPE_LABELS[worst]}s. "
                    f"Shift more output to {TYPE_LABELS[best]}s."
                )

        engaged = [a for a in accounts if a.engagement is not None]
        if len(engaged) >= 2:
            best_acc = max(engaged, key=lambda a: a.engagement or 0)
            tips.append(
                f"{best_acc.name} on {PLATFORM_LABELS[best_acc.account.platform]} has your highest engagement "
                f"({_pct_label(best_acc.engagement or 0)}). More posts there could compound reach."
            )

        for acc in accounts:
            if acc.posts == 0:
                tips.append(
                    f"No new {PLATFORM_LABELS[acc.account.platform]} content from {acc.name} in the last "
                    f"{RANGE_LABELS[range_key]}. A steady posting cadence keeps the algorithm engaged."
                )
        return tips[:MAX_OPPORTUNITIES]
