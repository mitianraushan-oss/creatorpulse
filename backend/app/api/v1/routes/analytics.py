import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import (
    get_connection_service,
    get_llm,
    get_youtube_trending_fetcher,
    require_creator,
    require_viewer,
)
from app.core.exceptions import NotFoundError
from app.db.session import get_db
from app.models import AIInsight, AlertEvent, ContentType, InsightType, Platform, Post, User
from app.repositories import AlertRepository, InsightRepository, MetricsRepository, PostRepository
from app.schemas import (
    AlertRead,
    CreatorScoreRead,
    DashboardOverview,
    GenerateInsightsRequest,
    InsightRead,
    LeaderboardResponse,
    LeaderboardSort,
    PostDetail,
    PostRead,
    SnapshotRead,
    TrendingCategory,
    TrendingRegion,
    TrendRange,
    TrendSeries,
    YouTubeTrendingResponse,
)
from app.services.ai_insights import AIInsightsService, LLMClient
from app.services.analytics import RANGE_CONFIG
from app.services.connections import ConnectionService
from app.services.dashboard import DashboardService
from app.services.leaderboard import LeaderboardService
from app.services.youtube_trending import TrendingFetcher, YouTubeTrendingService

dashboard_router = APIRouter(prefix="/dashboard", tags=["dashboard"])
posts_router = APIRouter(prefix="/posts", tags=["posts"])
insights_router = APIRouter(prefix="/insights", tags=["ai-insights"])
alerts_router = APIRouter(prefix="/alerts", tags=["alerts"])


@dashboard_router.get("/overview", response_model=DashboardOverview)
def overview(user: User = Depends(require_viewer), db: Session = Depends(get_db)) -> DashboardOverview:
    """Homepage cards: latest content per platform with views, likes, comments, growth % and score."""
    return DashboardService(db).overview(user)


@dashboard_router.get("/trends", response_model=list[TrendSeries])
def trends(
    range: TrendRange = Query("24h", description="24h, 7d or 30d"),  # noqa: A002
    platform: Platform | None = Query(None),
    user: User = Depends(require_viewer),
    db: Session = Depends(get_db),
) -> list[TrendSeries]:
    service = DashboardService(db)
    platforms = [platform] if platform else list(Platform)
    return [service.trends(user, p, range) for p in platforms]


@dashboard_router.get("/creator-score", response_model=CreatorScoreRead)
def creator_score(user: User = Depends(require_viewer), db: Session = Depends(get_db)) -> CreatorScoreRead:
    return DashboardService(db).creator_score(user)


@dashboard_router.get("/leaderboard", response_model=LeaderboardResponse)
def leaderboard(
    range: TrendRange = Query("24h", description="24h, 7d or 30d"),  # noqa: A002
    platform: Platform | None = Query(None),
    sort: LeaderboardSort = Query("views"),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(require_viewer),
    db: Session = Depends(get_db),
) -> LeaderboardResponse:
    """Tracked creators ranked by views gained in the range, plus trending content and insights."""
    return LeaderboardService(db).leaderboard(user, range, platform, sort, limit, offset)


@dashboard_router.get("/youtube-trending", response_model=YouTubeTrendingResponse)
def youtube_trending(
    region: TrendingRegion = Query("IN"),
    category: TrendingCategory = Query("all"),
    limit: int = Query(12, ge=1, le=24),
    user: User = Depends(require_viewer),
    db: Session = Depends(get_db),
    connections: ConnectionService = Depends(get_connection_service),
    fetch: TrendingFetcher = Depends(get_youtube_trending_fetcher),
) -> YouTubeTrendingResponse:
    """YouTube's public "most popular" chart for a region, fetched with the user's YouTube connection."""
    return YouTubeTrendingService(db, connections, fetch).trending(user, region, category, limit)


@posts_router.get("", response_model=list[PostRead])
def list_posts(
    platform: Platform | None = None,
    content_type: ContentType | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(require_viewer),
    db: Session = Depends(get_db),
) -> list[Post]:
    return list(PostRepository(db).list_for_user(user.id, platform, content_type, limit=limit, offset=offset))


@posts_router.get("/{post_id}", response_model=PostDetail)
def get_post(
    post_id: uuid.UUID,
    range: TrendRange = Query("7d"),  # noqa: A002
    user: User = Depends(require_viewer),
    db: Session = Depends(get_db),
) -> PostDetail:
    post = PostRepository(db).get_for_user(post_id, user.id)
    if post is None:
        raise NotFoundError("Post not found")
    since = datetime.now(UTC) - RANGE_CONFIG[range][0]
    snapshots = MetricsRepository(db).list_for_post(post.id, since=since)
    return PostDetail.model_validate(
        {**PostRead.model_validate(post).model_dump(), "caption": post.caption,
         "snapshots": [SnapshotRead.model_validate(s) for s in snapshots]}
    )


@insights_router.get("", response_model=list[InsightRead])
def list_insights(
    platform: Platform | None = None,
    insight_type: InsightType | None = None,
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(require_viewer),
    db: Session = Depends(get_db),
) -> list[AIInsight]:
    return list(InsightRepository(db).list_for_user(user.id, platform, insight_type, limit))


@insights_router.post("/generate", response_model=list[InsightRead], status_code=201)
def generate_insights(
    body: GenerateInsightsRequest | None = None,
    user: User = Depends(require_creator),
    db: Session = Depends(get_db),
    llm: LLMClient | None = Depends(get_llm),
) -> list[AIInsight]:
    """Generate performance summary, 24h/7d predictions, best posting time and content ideas."""
    return AIInsightsService(db, llm).generate(user, body.platform if body else None)


@alerts_router.get("", response_model=list[AlertRead])
def list_alerts(
    limit: int = Query(50, ge=1, le=200), user: User = Depends(require_viewer), db: Session = Depends(get_db)
) -> list[AlertEvent]:
    return list(AlertRepository(db).list_for_user(user.id, limit))
