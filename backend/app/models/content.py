import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, enum_type, utcnow
from app.models.enums import AlertType, ContentType, InsightType, Platform


class Post(Base, TimestampMixin):
    __tablename__ = "posts"
    __table_args__ = (
        UniqueConstraint("social_account_id", "external_id"),
        Index("ix_posts_platform_published_at", "platform", "published_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    social_account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("social_accounts.id", ondelete="CASCADE"), index=True
    )
    platform: Mapped[Platform] = mapped_column(enum_type(Platform))
    external_id: Mapped[str] = mapped_column(String(128))
    content_type: Mapped[ContentType] = mapped_column(enum_type(ContentType))
    title: Mapped[str | None] = mapped_column(String(500))
    caption: Mapped[str | None] = mapped_column(Text)
    thumbnail_url: Mapped[str | None] = mapped_column(Text)
    permalink: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime]
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    latest_views: Mapped[int] = mapped_column(BigInteger, default=0)
    latest_likes: Mapped[int] = mapped_column(BigInteger, default=0)
    latest_comments: Mapped[int] = mapped_column(BigInteger, default=0)
    latest_shares: Mapped[int | None] = mapped_column(BigInteger)
    growth_rate: Mapped[float | None] = mapped_column(Float)
    views_per_hour: Mapped[float | None] = mapped_column(Float)
    creator_score: Mapped[float | None] = mapped_column(Float)
    last_synced_at: Mapped[datetime | None]

    account: Mapped["SocialAccount"] = relationship(back_populates="posts")  # noqa: F821
    snapshots: Mapped[list["MetricsSnapshot"]] = relationship(
        back_populates="post", cascade="all, delete-orphan", order_by="MetricsSnapshot.captured_at"
    )


class MetricsSnapshot(Base):
    __tablename__ = "metrics_snapshots"
    __table_args__ = (Index("ix_metrics_snapshots_post_captured", "post_id", "captured_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"))
    captured_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    views: Mapped[int] = mapped_column(BigInteger, default=0)
    likes: Mapped[int] = mapped_column(BigInteger, default=0)
    comments: Mapped[int] = mapped_column(BigInteger, default=0)
    shares: Mapped[int | None] = mapped_column(BigInteger)
    saves: Mapped[int | None] = mapped_column(BigInteger)
    reach: Mapped[int | None] = mapped_column(BigInteger)
    impressions: Mapped[int | None] = mapped_column(BigInteger)
    retention_pct: Mapped[float | None] = mapped_column(Float)
    growth_rate: Mapped[float | None] = mapped_column(Float)
    views_per_hour: Mapped[float | None] = mapped_column(Float)
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    post: Mapped[Post] = relationship(back_populates="snapshots")


class AIInsight(Base):
    __tablename__ = "ai_insights"
    __table_args__ = (Index("ix_ai_insights_user_created", "user_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    post_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("posts.id", ondelete="SET NULL"))
    platform: Mapped[Platform | None] = mapped_column(enum_type(Platform))
    insight_type: Mapped[InsightType] = mapped_column(enum_type(InsightType))
    title: Mapped[str] = mapped_column(String(255))
    summary: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    model: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AlertEvent(Base):
    __tablename__ = "alert_events"
    __table_args__ = (Index("ix_alert_events_post_type", "post_id", "alert_type"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"))
    alert_type: Mapped[AlertType] = mapped_column(enum_type(AlertType))
    message: Mapped[str] = mapped_column(Text)
    delivered: Mapped[bool] = mapped_column(default=False)
    triggered_at: Mapped[datetime] = mapped_column(default=utcnow)
