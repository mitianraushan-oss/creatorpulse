import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, enum_type, utcnow
from app.models.enums import Platform


class WatchedAccount(Base, TimestampMixin):
    """A public account someone else owns, tracked for benchmarking (e.g. via Instagram Business Discovery)."""

    __tablename__ = "watched_accounts"
    __table_args__ = (UniqueConstraint("user_id", "platform", "username"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    platform: Mapped[Platform] = mapped_column(enum_type(Platform))
    username: Mapped[str] = mapped_column(String(64))
    external_id: Mapped[str | None] = mapped_column(String(128))
    display_name: Mapped[str | None] = mapped_column(String(255))
    avatar_url: Mapped[str | None] = mapped_column(Text)
    follower_count: Mapped[int | None] = mapped_column(BigInteger)
    media_count: Mapped[int | None] = mapped_column(Integer)
    # Latest public posts as returned by the platform; replaced on every refresh.
    recent_media: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    last_synced_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)

    snapshots: Mapped[list["WatchedAccountSnapshot"]] = relationship(
        back_populates="account", cascade="all, delete-orphan", order_by="WatchedAccountSnapshot.captured_at"
    )


class WatchedAccountSnapshot(Base):
    __tablename__ = "watched_account_snapshots"
    __table_args__ = (Index("ix_watched_account_snapshots_account_captured", "watched_account_id", "captured_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    watched_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("watched_accounts.id", ondelete="CASCADE"))
    captured_at: Mapped[datetime] = mapped_column(default=utcnow)
    follower_count: Mapped[int | None] = mapped_column(BigInteger)
    media_count: Mapped[int | None] = mapped_column(Integer)

    account: Mapped[WatchedAccount] = relationship(back_populates="snapshots")


class FollowedAccount(Base):
    """Usernames the user follows, imported from Instagram's "Download your information" export.

    The Graph API exposes only the follows *count*, so the list itself must come from the user.
    """

    __tablename__ = "followed_accounts"
    __table_args__ = (UniqueConstraint("user_id", "platform", "username"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    platform: Mapped[Platform] = mapped_column(enum_type(Platform))
    username: Mapped[str] = mapped_column(String(64))
    imported_at: Mapped[datetime] = mapped_column(default=utcnow)
