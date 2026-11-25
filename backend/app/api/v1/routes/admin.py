from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_sync_service, require_admin
from app.db.session import get_db
from app.schemas import SyncReport
from app.services.sync import SyncService

admin_router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])
health_router = APIRouter(tags=["health"])


@admin_router.post("/sync", response_model=SyncReport)
def sync_all(sync: SyncService = Depends(get_sync_service)) -> SyncReport:
    """Run the sync workflow for every connected account."""
    return sync.sync()


@admin_router.get("/scheduler")
def scheduler_status(request: Request) -> dict:
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is None:
        return {"running": False, "jobs": []}
    return {
        "running": scheduler.running,
        "jobs": [{"id": j.id, "next_run_time": j.next_run_time} for j in scheduler.get_jobs()],
    }


@health_router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@health_router.get("/health/ready")
def readiness(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ready"}
