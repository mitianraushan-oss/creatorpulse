import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select

from app.models import (
    AIInsight,
    AlertEvent,
    AlertType,
    ContentType,
    InsightType,
    MetricsSnapshot,
    Platform,
    Post,
    SocialAccount,
)
from app.repositories.base import BaseRepository


class PostRepository(BaseRepository[Post]):
    model = Post

    def get_by_external(self, account_id: uuid.UUID, external_id: str) -> Post | None:
        return self.db.scalar(
            select(Post).where(Post.social_account_id == account_id, Post.external_id == external_id)
        )

    def get_for_user(self, post_id: uuid.UUID, user_id: uuid.UUID) -> Post | None:
        return self.db.scalar(
            select(Post)
            .join(SocialAccount, Post.social_account_id == SocialAccount.id)
            .where(Post.id == post_id, SocialAccount.user_id == user_id)
        )

    def list_for_user(
        self,
        user_id: uuid.UUID,
        platform: Platform | None = None,
        content_type: ContentType | None = None,
        since: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[Post]:
        stmt = (
            select(Post)
            .join(SocialAccount, Post.social_account_id == SocialAccount.id)
            .where(SocialAccount.user_id == user_id)
        )
        if platform:
            stmt = stmt.where(Post.platform == platform)
        if content_type:
            stmt = stmt.where(Post.content_type == content_type)
        if since:
            stmt = stmt.where(Post.published_at >= since)
        return self.db.scalars(stmt.order_by(Post.published_at.desc()).offset(offset).limit(limit)).all()

    def list_for_account(self, account_id: uuid.UUID, limit: int = 100) -> Sequence[Post]:
        return self.db.scalars(
            select(Post)
            .where(Post.social_account_id == account_id)
            .order_by(Post.published_at.desc())
            .limit(limit)
        ).all()


class MetricsRepository(BaseRepository[MetricsSnapshot]):
    model = MetricsSnapshot

    def latest_for_post(self, post_id: uuid.UUID) -> MetricsSnapshot | None:
        return self.db.scalar(
            select(MetricsSnapshot)
            .where(MetricsSnapshot.post_id == post_id)
            .order_by(MetricsSnapshot.captured_at.desc())
            .limit(1)
        )

    def growth_baseline(self, post_id: uuid.UUID, at_or_before: datetime) -> MetricsSnapshot | None:
        """Latest snapshot at/before ``at_or_before``; falls back to the earliest snapshot."""
        baseline = self.db.scalar(
            select(MetricsSnapshot)
            .where(MetricsSnapshot.post_id == post_id, MetricsSnapshot.captured_at <= at_or_before)
            .order_by(MetricsSnapshot.captured_at.desc())
            .limit(1)
        )
        if baseline is not None:
            return baseline
        return self.db.scalar(
            select(MetricsSnapshot)
            .where(MetricsSnapshot.post_id == post_id)
            .order_by(MetricsSnapshot.captured_at)
            .limit(1)
        )

    def list_for_post(self, post_id: uuid.UUID, since: datetime | None = None) -> Sequence[MetricsSnapshot]:
        stmt = select(MetricsSnapshot).where(MetricsSnapshot.post_id == post_id)
        if since:
            stmt = stmt.where(MetricsSnapshot.captured_at >= since)
        return self.db.scalars(stmt.order_by(MetricsSnapshot.captured_at)).all()

    def list_for_posts(self, post_ids: list[uuid.UUID], since: datetime | None = None) -> Sequence[MetricsSnapshot]:
        if not post_ids:
            return []
        stmt = select(MetricsSnapshot).where(MetricsSnapshot.post_id.in_(post_ids))
        if since:
            stmt = stmt.where(MetricsSnapshot.captured_at >= since)
        return self.db.scalars(stmt.order_by(MetricsSnapshot.captured_at)).all()


class InsightRepository(BaseRepository[AIInsight]):
    model = AIInsight

    def list_for_user(
        self,
        user_id: uuid.UUID,
        platform: Platform | None = None,
        insight_type: InsightType | None = None,
        limit: int = 20,
    ) -> Sequence[AIInsight]:
        stmt = select(AIInsight).where(AIInsight.user_id == user_id)
        if platform:
            stmt = stmt.where(AIInsight.platform == platform)
        if insight_type:
            stmt = stmt.where(AIInsight.insight_type == insight_type)
        return self.db.scalars(stmt.order_by(AIInsight.created_at.desc()).limit(limit)).all()


class AlertRepository(BaseRepository[AlertEvent]):
    model = AlertEvent

    def exists_since(self, post_id: uuid.UUID, alert_type: AlertType, since: datetime | None) -> bool:
        stmt = select(AlertEvent.id).where(AlertEvent.post_id == post_id, AlertEvent.alert_type == alert_type)
        if since:
            stmt = stmt.where(AlertEvent.triggered_at >= since)
        return self.db.scalar(stmt.limit(1)) is not None

    def list_for_user(self, user_id: uuid.UUID, limit: int = 50) -> Sequence[AlertEvent]:
        return self.db.scalars(
            select(AlertEvent)
            .where(AlertEvent.user_id == user_id)
            .order_by(AlertEvent.triggered_at.desc())
            .limit(limit)
        ).all()
