from fastapi import APIRouter

from app.api.v1.routes import admin, analytics, auth, connections, users, watchlist

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(connections.router)
api_router.include_router(analytics.dashboard_router)
api_router.include_router(analytics.posts_router)
api_router.include_router(analytics.insights_router)
api_router.include_router(analytics.alerts_router)
api_router.include_router(watchlist.router)
api_router.include_router(admin.admin_router)
