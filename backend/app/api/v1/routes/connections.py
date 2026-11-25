import logging
import uuid
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import RedirectResponse, Response

from app.api.deps import get_connection_service, get_sync_service, require_creator, require_viewer
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.models import Platform, User
from app.schemas import AuthorizeResponse, ConnectionRead, ManualTokenRequest, SyncReport
from app.services.connections import ConnectionService
from app.services.sync import SyncService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/connections", tags=["connections"])


@router.get("", response_model=list[ConnectionRead])
def list_connections(
    user: User = Depends(require_viewer), service: ConnectionService = Depends(get_connection_service)
):
    return service.list_for_user(user)


@router.get("/{platform}/authorize", response_model=AuthorizeResponse)
def authorize(
    platform: Platform,
    user: User = Depends(require_creator),
    service: ConnectionService = Depends(get_connection_service),
) -> AuthorizeResponse:
    """Return the provider consent URL. The browser should navigate to it."""
    return AuthorizeResponse(authorization_url=service.authorization_url(user, platform))


@router.get("/{platform}/callback", include_in_schema=True, response_class=RedirectResponse)
def oauth_callback(
    platform: Platform,
    code: str | None = Query(None),
    state: str | None = Query(None),
    error: str | None = Query(None),
    service: ConnectionService = Depends(get_connection_service),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    """OAuth redirect target. Authenticated via the signed ``state`` parameter."""
    target = f"{settings.frontend_url.rstrip('/')}/connections"
    if error or not code or not state:
        query = {"platform": platform.value, "status": "error", "message": error or "missing_code"}
        return RedirectResponse(f"{target}?{urlencode(query)}", status_code=status.HTTP_302_FOUND)
    try:
        service.complete_oauth(platform, code, state)
        query = {"platform": platform.value, "status": "connected"}
    except AppError as exc:
        logger.warning("OAuth callback failed", extra={"platform": platform.value, "error": exc.message})
        query = {"platform": platform.value, "status": "error", "message": exc.message}
    return RedirectResponse(f"{target}?{urlencode(query)}", status_code=status.HTTP_302_FOUND)


@router.post("/{platform}/token", response_model=ConnectionRead, status_code=status.HTTP_201_CREATED)
def connect_with_token(
    platform: Platform,
    body: ManualTokenRequest,
    user: User = Depends(require_creator),
    service: ConnectionService = Depends(get_connection_service),
):
    """Connect using an existing access token (e.g. from Graph API Explorer / OAuth Playground)."""
    return service.connect_with_token(user, platform, body.access_token, body.refresh_token)


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(
    connection_id: uuid.UUID,
    user: User = Depends(require_creator),
    service: ConnectionService = Depends(get_connection_service),
) -> Response:
    service.disconnect(user, connection_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/sync", response_model=SyncReport)
def sync_now(user: User = Depends(require_creator), sync: SyncService = Depends(get_sync_service)) -> SyncReport:
    """Run the metrics sync immediately for the current user's connections."""
    return sync.sync(user_id=user.id)
