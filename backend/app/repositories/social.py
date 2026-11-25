import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models import ConnectionStatus, Platform, PlatformConnection, SocialAccount
from app.repositories.base import BaseRepository


class ConnectionRepository(BaseRepository[PlatformConnection]):
    model = PlatformConnection

    def get_for_user(self, user_id: uuid.UUID, platform: Platform) -> PlatformConnection | None:
        return self.db.scalar(
            select(PlatformConnection).where(
                PlatformConnection.user_id == user_id, PlatformConnection.platform == platform
            )
        )

    def list_for_user(self, user_id: uuid.UUID) -> Sequence[PlatformConnection]:
        return self.db.scalars(
            select(PlatformConnection)
            .where(PlatformConnection.user_id == user_id)
            .options(selectinload(PlatformConnection.accounts))
            .order_by(PlatformConnection.platform)
        ).all()

    def list_syncable(self, user_id: uuid.UUID | None = None) -> Sequence[PlatformConnection]:
        stmt = select(PlatformConnection).where(
            PlatformConnection.status.in_([ConnectionStatus.ACTIVE, ConnectionStatus.ERROR])
        )
        if user_id:
            stmt = stmt.where(PlatformConnection.user_id == user_id)
        return self.db.scalars(stmt.options(selectinload(PlatformConnection.accounts))).all()


class SocialAccountRepository(BaseRepository[SocialAccount]):
    model = SocialAccount

    def get_by_external(self, user_id: uuid.UUID, platform: Platform, external_id: str) -> SocialAccount | None:
        return self.db.scalar(
            select(SocialAccount).where(
                SocialAccount.user_id == user_id,
                SocialAccount.platform == platform,
                SocialAccount.external_id == external_id,
            )
        )

    def list_for_user(self, user_id: uuid.UUID, platform: Platform | None = None) -> Sequence[SocialAccount]:
        stmt = select(SocialAccount).where(SocialAccount.user_id == user_id, SocialAccount.is_active.is_(True))
        if platform:
            stmt = stmt.where(SocialAccount.platform == platform)
        return self.db.scalars(stmt).all()
