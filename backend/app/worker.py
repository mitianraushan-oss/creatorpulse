"""Standalone scheduler process (run as a single-replica worker container)."""

import logging
import signal

from apscheduler.schedulers.blocking import BlockingScheduler

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.scheduler.jobs import register_jobs


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    logger = logging.getLogger("creatorpulse.worker")
    scheduler = BlockingScheduler(timezone="UTC")
    register_jobs(scheduler, SessionLocal)

    def shutdown(signum, _frame) -> None:
        logger.info("Stopping scheduler", extra={"signal": signum})
        scheduler.shutdown(wait=False)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    logger.info("Worker started", extra={"interval_minutes": settings.sync_interval_minutes})
    scheduler.start()


if __name__ == "__main__":
    main()
