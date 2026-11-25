import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.encryption import TokenCipher
from app.core.exceptions import PlatformAuthError
from app.integrations.base import FetchedContent
from app.integrations.factory import PlatformClientFactory
from app.models import ConnectionStatus, MetricsSnapshot, PlatformConnection, Post, SocialAccount
from app.repositories import ConnectionRepository, MetricsRepository, PostRepository
from app.schemas import SyncReport
from app.services.alerts import AlertService
from app.services.analytics import growth_pct, hours_between, views_per_hour
from app.services.connections import ConnectionService
from app.services.creator_score import ScoreInputs, aggregate_scores, calculate_creator_score

logger = logging.getLogger(__name__)

ALERT_MAX_POST_AGE = timedelta(days=14)


class SyncService:
    """Scheduler workflow: find latest content, fetch metrics, snapshot, compute growth, score, alert."""

    def __init__(
        self,
        db: Session,
        connection_service: ConnectionService,
        client_factory: PlatformClientFactory,
        cipher: TokenCipher,
        alert_service: AlertService | None = None,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.db = db
        self.connection_service = connection_service
        self.client_factory = client_factory
        self.cipher = cipher
        self.alert_service = alert_service
        self.now = now_fn or (lambda: datetime.now(UTC))
        self.connections = ConnectionRepository(db)
        self.posts = PostRepository(db)
        self.metrics = MetricsRepository(db)

    def sync(self, user_id: uuid.UUID | None = None) -> SyncReport:
        report = SyncReport()
        connection_ids = [c.id for c in self.connections.list_syncable(user_id)]
        for connection_id in connection_ids:
            conn = self.connections.get(connection_id)
            if conn is None:
                continue
            report.connections += 1
            platform = conn.platform.value
            try:
                self._sync_connection(conn, report)
                self.db.commit()
            except PlatformAuthError as exc:
                self.db.rollback()
                logger.warning("Platform credentials rejected", extra={"platform": platform, "error": exc.message})
                self._mark_failed(connection_id, ConnectionStatus.EXPIRED, exc.message)
                report.errors.append(f"{platform}: reconnect required ({exc.message})")
            except Exception as exc:
                self.db.rollback()
                logger.exception("Sync failed", extra={"platform": platform})
                self._mark_failed(connection_id, ConnectionStatus.ERROR, str(exc))
                report.errors.append(f"{platform}: {exc}")
        logger.info("Sync finished", extra=report.model_dump())
        return report

    def _mark_failed(self, connection_id: uuid.UUID, status: ConnectionStatus, message: str) -> None:
        conn = self.connections.get(connection_id)
        if conn is not None:
            conn.status = status
            conn.last_error = message[:2000]
            self.db.commit()

    def _fetch_all(
        self, conn: PlatformConnection, token: str
    ) -> list[tuple[SocialAccount, list[FetchedContent]]]:
        client = self.client_factory(conn.platform)
        results = []
        for account in conn.accounts:
            if not account.is_active:
                continue
            account_token = self.cipher.decrypt_optional(account.encrypted_access_token) or token
            results.append((account, client.fetch_latest_content(account.external_id, account_token)))
        return results

    def _sync_connection(self, conn: PlatformConnection, report: SyncReport) -> None:
        now = self.now()
        token = self.connection_service.get_access_token(conn, now)
        try:
            fetched = self._fetch_all(conn, token)
        except PlatformAuthError:
            if not conn.encrypted_refresh_token:
                raise
            fetched = self._fetch_all(conn, self.connection_service.get_access_token(conn, now, force=True))

        user = conn.user
        for account, items in fetched:
            report.accounts += 1
            recorded = [self._record(account, item, now) for item in items]
            report.posts_updated += len(recorded)
            report.snapshots_created += len(recorded)
            self.db.flush()

            peers = list(self.posts.list_for_account(account.id, limit=50))
            account.creator_score = aggregate_scores(
                [(p.creator_score, p.published_at) for p in peers if p.creator_score is not None], now
            )
            account.creator_score_updated_at = now

            if self.alert_service:
                for post, snapshot in recorded:
                    if now - post.published_at <= ALERT_MAX_POST_AGE:
                        report.alerts_triggered += len(self.alert_service.evaluate(user, post, snapshot, peers, now))

        conn.status = ConnectionStatus.ACTIVE
        conn.last_error = None
        conn.last_synced_at = now

    def _record(self, account: SocialAccount, item: FetchedContent, now: datetime) -> tuple[Post, MetricsSnapshot]:
        post = self.posts.get_by_external(account.id, item.external_id)
        if post is None:
            post = Post(
                social_account_id=account.id,
                platform=account.platform,
                external_id=item.external_id,
                content_type=item.content_type,
                published_at=item.published_at,
            )
            self.posts.add(post)
            previous = baseline = None
        else:
            previous = self.metrics.latest_for_post(post.id)
            baseline = self.metrics.growth_baseline(post.id, now - timedelta(hours=24))

        post.content_type = item.content_type
        post.title = item.title
        post.caption = item.caption
        post.thumbnail_url = item.thumbnail_url or post.thumbnail_url
        post.permalink = item.permalink or post.permalink
        post.duration_seconds = item.duration_seconds or post.duration_seconds

        m = item.metrics
        velocity = views_per_hour(
            m.views, now, post.published_at,
            prev_views=previous.views if previous else None,
            prev_captured_at=previous.captured_at if previous else None,
        )
        retention = m.retention_pct if m.retention_pct is not None else (previous.retention_pct if previous else None)
        snapshot = MetricsSnapshot(
            post_id=post.id,
            captured_at=now,
            views=m.views,
            likes=m.likes,
            comments=m.comments,
            shares=m.shares,
            saves=m.saves,
            reach=m.reach,
            impressions=m.impressions,
            retention_pct=retention,
            growth_rate=growth_pct(previous.views if previous else None, m.views),
            views_per_hour=velocity,
            extra=m.extra,
        )
        self.metrics.add(snapshot)

        post.latest_views = m.views
        post.latest_likes = m.likes
        post.latest_comments = m.comments
        post.latest_shares = m.shares
        post.growth_rate = growth_pct(baseline.views if baseline else None, m.views)
        post.views_per_hour = velocity
        post.last_synced_at = now
        lifetime_velocity = m.views / max(hours_between(post.published_at, now), 1.0)
        post.creator_score = calculate_creator_score(
            ScoreInputs(
                platform=post.platform, views=m.views, likes=m.likes, comments=m.comments,
                retention_pct=retention, views_per_hour=lifetime_velocity,
            )
        ).score
        return post, snapshot
