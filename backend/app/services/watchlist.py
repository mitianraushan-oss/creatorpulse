"""Instagram watchlist: benchmark public Business/Creator accounts the user doesn't own.

Data comes from Instagram Business Discovery through the user's own Instagram connection. It
exposes followers, post count and per-post likes/comments, but never views (an owner-only metric).
"""

import logging
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from statistics import mean
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError, PlatformAPIError, PlatformAuthError
from app.integrations.instagram import DiscoveredProfile
from app.models import (
    ConnectionStatus,
    FollowedAccount,
    Platform,
    SocialAccount,
    User,
    WatchedAccount,
    WatchedAccountSnapshot,
)
from app.repositories import ConnectionRepository
from app.schemas import (
    FollowingImportResult,
    WatchedAccountRead,
    WatchedPostRead,
    WatchedPostSort,
    WatchlistResponse,
    normalize_instagram_username,
)
from app.services.connections import ConnectionService

logger = logging.getLogger(__name__)

# (viewer Instagram user id, access token, username to look up) -> public profile
DiscoveryFetcher = Callable[[str, str, str], DiscoveredProfile]

MAX_ACCOUNTS = 50
STALE_AFTER = timedelta(minutes=30)
GROWTH_WINDOW = timedelta(days=7)
TOP_POSTS_WINDOW = timedelta(days=7)
TOP_POSTS_LIMIT = 12
NOT_FOUND_CODE = 110  # Meta: "Invalid user id" (no such user, or not a Business/Creator account)


def _post_format(post: dict[str, Any]) -> str:
    if post.get("product_type") == "REELS":
        return "reel"
    return {"VIDEO": "video", "CAROUSEL_ALBUM": "carousel"}.get(post.get("media_type", ""), "post")


def _engagement(post: dict[str, Any], followers: int | None) -> float | None:
    if post.get("likes") is None or not followers:
        return None
    return round((post["likes"] + (post.get("comments") or 0)) / followers * 100, 3)


class WatchlistService:
    def __init__(self, db: Session, connections: ConnectionService, fetch: DiscoveryFetcher) -> None:
        self.db = db
        self.connections = connections
        self.connection_repo = ConnectionRepository(db)
        self.fetch = fetch

    # ---------- credentials ----------
    def _viewer(self, user: User) -> tuple[str, str] | None:
        """The user's own Instagram account id + token, required to call Business Discovery."""
        account = self._viewer_account(user)
        if account is None:
            return None
        return account.external_id, self.connections.get_access_token(account.connection)

    def _viewer_account(self, user: User) -> SocialAccount | None:
        conn = self.connection_repo.get_for_user(user.id, Platform.INSTAGRAM)
        if conn is None or conn.status != ConnectionStatus.ACTIVE:
            return None
        return self.db.scalar(
            select(SocialAccount).where(
                SocialAccount.connection_id == conn.id, SocialAccount.is_active.is_(True)
            ).limit(1)
        )

    def _require_viewer(self, user: User) -> tuple[str, str]:
        viewer = self._viewer(user)
        if viewer is None:
            raise BadRequestError("Connect your Instagram business or creator account to use the watchlist.")
        return viewer

    # ---------- persistence ----------
    def _accounts(self, user: User) -> Sequence[WatchedAccount]:
        return self.db.scalars(
            select(WatchedAccount)
            .where(WatchedAccount.user_id == user.id, WatchedAccount.platform == Platform.INSTAGRAM)
            .order_by(WatchedAccount.created_at)
        ).all()

    def _apply(self, account: WatchedAccount, profile: DiscoveredProfile, now: datetime) -> None:
        account.username = profile.username.lower()
        account.external_id = profile.external_id or account.external_id
        account.display_name = profile.display_name
        account.avatar_url = profile.avatar_url
        account.follower_count = profile.follower_count
        account.media_count = profile.media_count
        account.recent_media = [
            {
                "id": p.external_id,
                "media_type": p.media_type,
                "product_type": p.product_type,
                "caption": (p.caption or "")[:500] or None,
                "image_url": p.image_url,
                "permalink": p.permalink,
                "published_at": p.published_at.isoformat(),
                "likes": p.likes,
                "comments": p.comments,
                "views": p.views,
            }
            for p in profile.posts
        ]
        account.last_synced_at = now
        account.last_error = None
        self.db.add(WatchedAccountSnapshot(
            account=account, captured_at=now, follower_count=profile.follower_count, media_count=profile.media_count
        ))

    def _lookup(self, viewer: tuple[str, str], username: str) -> DiscoveredProfile:
        try:
            return self.fetch(viewer[0], viewer[1], username)
        except PlatformAuthError:
            raise
        except PlatformAPIError as exc:
            if (exc.details or {}).get("code") == NOT_FOUND_CODE:
                raise BadRequestError(
                    f"@{username} wasn't found, or isn't a public Instagram business or creator account."
                ) from exc
            raise

    # ---------- commands ----------
    def add(self, user: User, username: str) -> WatchedAccount:
        accounts = self._accounts(user)
        if any(a.username == username for a in accounts):
            raise ConflictError(f"@{username} is already on your watchlist.")
        if len(accounts) >= MAX_ACCOUNTS:
            raise BadRequestError(f"The watchlist is limited to {MAX_ACCOUNTS} accounts.")
        profile = self._lookup(self._require_viewer(user), username)
        if any(a.username == profile.username.lower() for a in accounts):
            raise ConflictError(f"@{profile.username} is already on your watchlist.")
        account = WatchedAccount(user_id=user.id, platform=Platform.INSTAGRAM, username=username)
        self.db.add(account)
        self._apply(account, profile, datetime.now(UTC))
        self.db.commit()
        return account

    def remove(self, user: User, account_id: uuid.UUID) -> None:
        account = self.db.get(WatchedAccount, account_id)
        if account is None or account.user_id != user.id:
            raise NotFoundError("Watched account not found")
        self.db.delete(account)
        self.db.commit()

    def refresh(self, user: User, only_stale: bool = False, now: datetime | None = None) -> int:
        """Re-fetch watched accounts; per-account failures are recorded instead of raised."""
        now = now or datetime.now(UTC)
        targets = [
            a for a in self._accounts(user)
            if not only_stale or a.last_synced_at is None or now - a.last_synced_at >= STALE_AFTER
        ]
        if not targets:
            return 0
        viewer = self._viewer(user) if only_stale else self._require_viewer(user)
        if viewer is None:
            return 0
        refreshed = 0
        for account in targets:
            try:
                self._apply(account, self._lookup(viewer, account.username), now)
                refreshed += 1
            except PlatformAuthError as exc:
                for a in targets:
                    a.last_error = f"Instagram connection rejected: {exc.message}"
                break
            except (BadRequestError, PlatformAPIError) as exc:
                account.last_error = exc.message
                account.last_synced_at = now  # don't retry a failing account on every page load
                logger.warning("Watchlist refresh failed", extra={"username": account.username, "error": exc.message})
        self.db.commit()
        return refreshed

    def refresh_all(self, now: datetime | None = None) -> int:
        """Scheduler entry point: refresh stale watchlists for every user."""
        user_ids = self.db.scalars(select(WatchedAccount.user_id).distinct()).all()
        total = 0
        for user_id in user_ids:
            user = self.db.get(User, user_id)
            if user is not None and user.is_active:
                total += self.refresh(user, only_stale=True, now=now)
        return total

    # ---------- queries ----------
    def _growth(self, account: WatchedAccount, now: datetime) -> tuple[int | None, float | None, float | None]:
        if account.follower_count is None:
            return None, None, None
        cutoff = now - GROWTH_WINDOW
        snaps = [s for s in account.snapshots if s.follower_count is not None]
        older = [s for s in snaps if s.captured_at <= cutoff]
        baseline = older[-1] if older else (snaps[0] if snaps else None)
        if baseline is None or now - baseline.captured_at < timedelta(hours=1):
            return None, None, None
        change = account.follower_count - (baseline.follower_count or 0)
        pct = round(change / baseline.follower_count * 100, 2) if baseline.follower_count else None
        days = round((now - baseline.captured_at).total_seconds() / 86400, 1)
        return change, pct, days

    def _account_read(self, account: WatchedAccount, now: datetime) -> WatchedAccountRead:
        change, pct, days = self._growth(account, now)
        posts = account.recent_media or []
        rates = [r for p in posts if (r := _engagement(p, account.follower_count)) is not None]
        recent_cutoff = now - timedelta(days=7)
        recent = [p for p in posts if datetime.fromisoformat(p["published_at"]) >= recent_cutoff]
        reel_views = [p["views"] for p in posts if p.get("views") is not None]
        recent_views = [p["views"] for p in recent if p.get("views") is not None]
        return WatchedAccountRead(
            id=account.id,
            platform=account.platform,
            username=account.username,
            display_name=account.display_name,
            avatar_url=account.avatar_url,
            profile_url=f"https://www.instagram.com/{account.username}/",
            follower_count=account.follower_count,
            media_count=account.media_count,
            follower_change=change,
            follower_growth_pct=pct,
            growth_window_days=days,
            avg_engagement_pct=round(mean(rates), 3) if rates else None,
            avg_reel_views=round(mean(reel_views)) if reel_views else None,
            views_last_7d=sum(recent_views) if recent_views else None,
            posts_last_7d=len(recent),
            last_synced_at=account.last_synced_at,
            last_error=account.last_error,
        )

    @staticmethod
    def _top_posts(accounts: Sequence[WatchedAccount], sort: WatchedPostSort, now: datetime) -> list[WatchedPostRead]:
        cutoff = now - TOP_POSTS_WINDOW
        items = []
        for account in accounts:
            for p in account.recent_media or []:
                published = datetime.fromisoformat(p["published_at"])
                if published < cutoff:
                    continue
                items.append(WatchedPostRead(
                    id=p["id"],
                    account_id=account.id,
                    username=account.username,
                    display_name=account.display_name,
                    avatar_url=account.avatar_url,
                    format=_post_format(p),
                    caption=p.get("caption"),
                    image_url=p.get("image_url"),
                    permalink=p.get("permalink"),
                    published_at=published,
                    likes=p.get("likes"),
                    comments=p.get("comments"),
                    views=p.get("views"),
                    engagement_pct=_engagement(p, account.follower_count),
                ))

        def key(post: WatchedPostRead) -> tuple:
            if sort == "recent":
                return (-post.published_at.timestamp(),)
            if sort == "views":
                # Photos have no views; rank them after videos by interactions.
                return (post.views is None, -(post.views or 0), -((post.likes or 0) + (post.comments or 0)))
            if sort == "engagement":
                return (post.engagement_pct is None, -(post.engagement_pct or 0))
            return (post.likes is None, -((post.likes or 0) + (post.comments or 0)))

        return sorted(items, key=key)[:TOP_POSTS_LIMIT]

    def overview(
        self, user: User, sort: WatchedPostSort = "views", refresh_stale: bool = True
    ) -> WatchlistResponse:
        note = None
        if refresh_stale:
            try:
                self.refresh(user, only_stale=True)
            except PlatformAPIError as exc:
                note = f"Showing saved data; Instagram refresh failed: {exc.message}"
        if self._viewer_account(user) is None:
            note = "Connect your Instagram business or creator account to add and refresh watched accounts."
        now = datetime.now(UTC)
        accounts = self._accounts(user)
        watched = {a.username for a in accounts}
        following = self._following(user)
        return WatchlistResponse(
            platform=Platform.INSTAGRAM,
            accounts=[self._account_read(a, now) for a in accounts],
            top_posts=self._top_posts(accounts, sort, now),
            max_accounts=MAX_ACCOUNTS,
            following=[u for u in following if u not in watched],
            following_count=len(following),
            note=note,
            generated_at=now,
        )

    # ---------- followed accounts (imported) ----------
    def _following(self, user: User) -> list[str]:
        return list(self.db.scalars(
            select(FollowedAccount.username)
            .where(FollowedAccount.user_id == user.id, FollowedAccount.platform == Platform.INSTAGRAM)
            .order_by(FollowedAccount.username)
        ))

    def import_following(self, user: User, raw: list[str]) -> FollowingImportResult:
        """Replace the user's imported following list. Invalid entries are skipped, duplicates merged."""
        usernames: set[str] = set()
        for value in raw:
            normalized = normalize_instagram_username(value)
            if normalized:
                usernames.add(normalized)
        self.db.execute(delete(FollowedAccount).where(
            FollowedAccount.user_id == user.id, FollowedAccount.platform == Platform.INSTAGRAM
        ))
        now = datetime.now(UTC)
        self.db.add_all(
            FollowedAccount(user_id=user.id, platform=Platform.INSTAGRAM, username=u, imported_at=now)
            for u in sorted(usernames)
        )
        self.db.commit()
        return FollowingImportResult(imported=len(usernames), skipped=len(raw) - len(usernames))
