import logging
from collections.abc import Callable
from datetime import UTC, datetime

from apscheduler.schedulers.base import BaseScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.encryption import get_cipher
from app.integrations.factory import default_client_factory, default_oauth_factory
from app.services.alerts import AlertService
from app.services.connections import ConnectionService
from app.services.email import get_notifier
from app.services.sync import SyncService

logger = logging.getLogger(__name__)

SYNC_JOB_ID = "sync-latest-metrics"
# Arbitrary constant key for a Postgres advisory lock so only one replica runs the sync at a time.
SYNC_LOCK_KEY = 728_431_001


def _sync_once(db: Session) -> None:
    settings = get_settings()
    cipher = get_cipher()
    connection_service = ConnectionService(db, settings, cipher, default_client_factory, default_oauth_factory)
    alerts = AlertService(db, get_notifier(settings), settings)
    report = SyncService(db, connection_service, default_client_factory, cipher, alerts).sync()
    logger.info("Scheduled sync complete", extra={"report": report.model_dump()})


def run_sync_job(session_factory: Callable[[], Session]) -> None:
    with session_factory() as db:
        engine = db.get_bind()
        try:
            if engine.dialect.name != "postgresql":
                _sync_once(db)
                return
            # Session-level advisory locks live on one connection, so hold a dedicated autocommit
            # connection for the lock while the ORM session uses pooled connections for the work.
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as lock_conn:
                if not lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": SYNC_LOCK_KEY}).scalar():
                    logger.info("Sync already running on another instance; skipping")
                    return
                try:
                    _sync_once(db)
                finally:
                    lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": SYNC_LOCK_KEY})
        except Exception:
            logger.exception("Scheduled sync crashed")


def register_jobs(scheduler: BaseScheduler, session_factory: Callable[[], Session]) -> None:
    settings = get_settings()
    scheduler.add_job(
        run_sync_job,
        trigger=IntervalTrigger(minutes=settings.sync_interval_minutes),
        args=[session_factory],
        id=SYNC_JOB_ID,
        name="Fetch latest content metrics",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
        next_run_time=datetime.now(UTC),
        replace_existing=True,
    )
