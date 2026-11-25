from enum import Enum


class Platform(str, Enum):
    YOUTUBE = "youtube"
    INSTAGRAM = "instagram"
    FACEBOOK = "facebook"


class ContentType(str, Enum):
    VIDEO = "video"
    SHORT = "short"
    REEL = "reel"
    POST = "post"
    STORY = "story"


class UserRole(str, Enum):
    ADMIN = "admin"
    CREATOR = "creator"
    VIEWER = "viewer"


class ConnectionStatus(str, Enum):
    ACTIVE = "active"
    EXPIRED = "expired"
    ERROR = "error"
    REVOKED = "revoked"


class InsightType(str, Enum):
    PERFORMANCE_SUMMARY = "performance_summary"
    PREDICTION = "prediction"
    POSTING_RECOMMENDATION = "posting_recommendation"
    CONTENT_IDEAS = "content_ideas"


class AlertType(str, Enum):
    VIEWS_THRESHOLD = "views_threshold"
    VIRAL_GROWTH = "viral_growth"
    ENGAGEMENT_DROP = "engagement_drop"
