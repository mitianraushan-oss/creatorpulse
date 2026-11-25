import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Float, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, enum_type
from app.models.enums import ConnectionStatus, Platform


class PlatformConnection(Base, TimestampMixin):
    """OAuth credentials granted by a user for one platform."""

    __tablename__ = "platform_connections"
    __table_args__ = (UniqueConstraint("user_id", "platform"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    platform: Mapped[Platform] = mapped_column(enum_type(Platform))
    provider_user_id: Mapped[str | None] = mapped_column(String(128))
    encrypted_access_token: Mapped[str] = mapped_column(Text)
    encrypted_refresh_token: Mapped[str | None] = mapped_column(Text)
    token_expires_at: Mapped[datetime | None]
    scopes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[ConnectionStatus] = mapped_column(enum_type(ConnectionStatus), default=ConnectionStatus.ACTIVE)
    last_error: Mapped[str | None] = mapped_column(Text)
    last_synced_at: Mapped[datetime | None]

    user: Mapped["User"] = relationship(back_populates="connections")  # noqa: F821
    accounts: Mapped[list["SocialAccount"]] = relationship(
        back_populates="connection", cascade="all, delete-orphan"
    )


class SocialAccount(Base, TimestampMixin):
    """A channel / page / business profile owned by the creator on a platform."""

    __tablename__ = "social_accounts"
    __table_args__ = (UniqueConstraint("user_id", "platform", "external_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("platform_connections.id", ondelete="CASCADE"), index=True
    )
    platform: Mapped[Platform] = mapped_column(enum_type(Platform))
    external_id: Mapped[str] = mapped_column(String(128))
    handle: Mapped[str | None] = mapped_column(String(255))
    display_name: Mapped[str | None] = mapped_column(String(255))
    avatar_url: Mapped[str | None] = mapped_column(Text)
    follower_count: Mapped[int | None] = mapped_column(BigInteger)
    # Page-scoped token for Meta platforms (encrypted). YouTube uses the connection token.
    encrypted_access_token: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    creator_score: Mapped[float | None] = mapped_column(Float)
    creator_score_updated_at: Mapped[datetime | None]

    connection: Mapped[PlatformConnection] = relationship(back_populates="accounts")
    posts: Mapped[list["Post"]] = relationship(  # noqa: F821
        back_populates="account", cascade="all, delete-orphan"
    )
