import uuid

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_connection_service, get_instagram_discovery_fetcher, require_creator, require_viewer
from app.db.session import get_db
from app.models import User
from app.schemas import (
    FollowingImportRequest,
    FollowingImportResult,
    WatchedPostSort,
    WatchlistAddRequest,
    WatchlistResponse,
)
from app.services.connections import ConnectionService
from app.services.watchlist import DiscoveryFetcher, WatchlistService

router = APIRouter(prefix="/watchlist", tags=["watchlist"])


def get_watchlist_service(
    db: Session = Depends(get_db),
    connections: ConnectionService = Depends(get_connection_service),
    fetch: DiscoveryFetcher = Depends(get_instagram_discovery_fetcher),
) -> WatchlistService:
    return WatchlistService(db, connections, fetch)


@router.get("", response_model=WatchlistResponse)
def get_watchlist(
    sort: WatchedPostSort = Query("views"),
    user: User = Depends(require_viewer),
    service: WatchlistService = Depends(get_watchlist_service),
) -> WatchlistResponse:
    """Watched Instagram accounts and their top posts of the last 7 days. Data older than 30 min is refreshed."""
    return service.overview(user, sort)


@router.post("", response_model=WatchlistResponse, status_code=status.HTTP_201_CREATED)
def add_to_watchlist(
    body: WatchlistAddRequest,
    sort: WatchedPostSort = Query("views"),
    user: User = Depends(require_creator),
    service: WatchlistService = Depends(get_watchlist_service),
) -> WatchlistResponse:
    """Look up a public Instagram business/creator account and start tracking it."""
    service.add(user, body.username)
    return service.overview(user, sort, refresh_stale=False)


@router.post("/refresh", response_model=WatchlistResponse)
def refresh_watchlist(
    sort: WatchedPostSort = Query("views"),
    user: User = Depends(require_creator),
    service: WatchlistService = Depends(get_watchlist_service),
) -> WatchlistResponse:
    service.refresh(user)
    return service.overview(user, sort, refresh_stale=False)


@router.put("/following", response_model=FollowingImportResult)
def import_following(
    body: FollowingImportRequest,
    user: User = Depends(require_creator),
    service: WatchlistService = Depends(get_watchlist_service),
) -> FollowingImportResult:
    """Replace the imported list of accounts you follow (from Instagram's "Download your information")."""
    return service.import_following(user, body.usernames)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_from_watchlist(
    account_id: uuid.UUID,
    user: User = Depends(require_creator),
    service: WatchlistService = Depends(get_watchlist_service),
) -> Response:
    service.remove(user, account_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
