import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import AlertEvent, AlertType, MetricsSnapshot, Post, User
from app.repositories import AlertRepository
from app.services.analytics import engagement_rate
from app.services.email import Notifier

logger = logging.getLogger(__name__)

VIRAL_MIN_BASELINE_VPH = 10.0
REALERT_WINDOW = {
    AlertType.VIEWS_THRESHOLD: None,  # once per post
    AlertType.VIRAL_GROWTH: timedelta(hours=24),
    AlertType.ENGAGEMENT_DROP: timedelta(days=7),
}


@dataclass
class DetectedAlert:
    alert_type: AlertType
    message: str


def detect_alerts(
    post: Post,
    snapshot: MetricsSnapshot,
    peers: list[Post],
    settings: Settings,
    views_threshold: int,
) -> list[DetectedAlert]:
    """Pure alert rules; peers are other posts from the same account used as a baseline."""
    label = f"{post.platform.value.title()} {post.content_type.value} \"{(post.title or post.external_id)[:80]}\""
    alerts: list[DetectedAlert] = []

    if snapshot.views >= views_threshold:
        alerts.append(DetectedAlert(
            AlertType.VIEWS_THRESHOLD,
            f"{label} passed {views_threshold:,} views (now {snapshot.views:,}).",
        ))

    peer_vph = [p.views_per_hour for p in peers if p.id != post.id and p.views_per_hour]
    if snapshot.views_per_hour and snapshot.views >= settings.viral_min_views and peer_vph:
        baseline = max(median(peer_vph), VIRAL_MIN_BASELINE_VPH)
        if snapshot.views_per_hour >= settings.viral_velocity_multiplier * baseline:
            ratio = snapshot.views_per_hour / baseline
            alerts.append(DetectedAlert(
                AlertType.VIRAL_GROWTH,
                f"{label} is going viral: {snapshot.views_per_hour:,.0f} views/hour "
                f"({ratio:.1f}x your typical velocity).",
            ))

    current_er = engagement_rate(snapshot.likes, snapshot.comments, snapshot.views, snapshot.shares)
    peer_er = [
        er for p in peers
        if p.id != post.id and p.latest_views >= settings.engagement_min_views
        and (er := engagement_rate(p.latest_likes, p.latest_comments, p.latest_views, p.latest_shares))
    ]
    if current_er is not None and snapshot.views >= settings.engagement_min_views and peer_er:
        baseline_er = median(peer_er)
        if current_er < baseline_er * (1 - settings.engagement_drop_ratio):
            drop = (1 - current_er / baseline_er) * 100
            alerts.append(DetectedAlert(
                AlertType.ENGAGEMENT_DROP,
                f"{label} engagement is {drop:.0f}% below your average "
                f"({current_er:.2%} vs {baseline_er:.2%}).",
            ))
    return alerts


class AlertService:
    def __init__(self, db: Session, notifier: Notifier, settings: Settings) -> None:
        self.repo = AlertRepository(db)
        self.notifier = notifier
        self.settings = settings

    def evaluate(
        self, user: User, post: Post, snapshot: MetricsSnapshot, peers: list[Post], now: datetime
    ) -> list[AlertEvent]:
        threshold = user.views_alert_threshold or self.settings.default_views_alert_threshold
        events = []
        for detected in detect_alerts(post, snapshot, peers, self.settings, threshold):
            window = REALERT_WINDOW[detected.alert_type]
            if self.repo.exists_since(post.id, detected.alert_type, now - window if window else None):
                continue
            delivered = False
            if user.alert_email_enabled:
                delivered = self.notifier.send(
                    user.email,
                    f"[CreatorPulse] {detected.alert_type.value.replace('_', ' ').title()}",
                    f"{detected.message}\n\n{post.permalink or ''}\n\n— CreatorPulse",
                )
            event = AlertEvent(
                user_id=user.id, post_id=post.id, alert_type=detected.alert_type,
                message=detected.message, delivered=delivered, triggered_at=now,
            )
            self.repo.add(event)
            events.append(event)
            logger.info("Alert triggered", extra={"alert_type": detected.alert_type.value, "post_id": str(post.id)})
        return events
