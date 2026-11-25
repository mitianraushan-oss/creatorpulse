"""Creator Score (0-100): a weighted blend of reach, retention, engagement and momentum."""

import math
from dataclasses import dataclass, field
from datetime import datetime

from app.models.enums import Platform

WEIGHTS = {"views": 0.25, "retention": 0.20, "likes": 0.20, "comments": 0.15, "velocity": 0.20}

# Benchmarks represent "excellent" performance; reaching them yields a full component score.
BENCHMARKS: dict[Platform, dict[str, float]] = {
    Platform.YOUTUBE: {"views": 100_000, "vph": 1_000, "like_rate": 0.04, "comment_rate": 0.005},
    Platform.INSTAGRAM: {"views": 50_000, "vph": 500, "like_rate": 0.06, "comment_rate": 0.008},
    Platform.FACEBOOK: {"views": 50_000, "vph": 500, "like_rate": 0.03, "comment_rate": 0.004},
}
EXCELLENT_RETENTION_PCT = 60.0
SCORE_HALF_LIFE_DAYS = 14.0


@dataclass
class ScoreInputs:
    platform: Platform
    views: int
    likes: int
    comments: int
    retention_pct: float | None = None
    views_per_hour: float | None = None


@dataclass
class ScoreComponent:
    name: str
    value: float | None
    weight: float
    score: float | None


@dataclass
class ScoreBreakdown:
    score: float
    components: list[ScoreComponent] = field(default_factory=list)


def _log_ratio(value: float, target: float) -> float:
    if value <= 0:
        return 0.0
    return min(1.0, math.log10(1 + value) / math.log10(1 + target))


def calculate_creator_score(inputs: ScoreInputs) -> ScoreBreakdown:
    bench = BENCHMARKS[inputs.platform]
    views = max(inputs.views, 0)
    raw: dict[str, tuple[float | None, float | None]] = {
        "views": (views, _log_ratio(views, bench["views"])),
        "retention": (
            inputs.retention_pct,
            None if inputs.retention_pct is None
            else min(1.0, max(inputs.retention_pct, 0) / EXCELLENT_RETENTION_PCT),
        ),
        "likes": (
            inputs.likes / views if views else None,
            min(1.0, (inputs.likes / views) / bench["like_rate"]) if views else None,
        ),
        "comments": (
            inputs.comments / views if views else None,
            min(1.0, (inputs.comments / views) / bench["comment_rate"]) if views else None,
        ),
        "velocity": (
            inputs.views_per_hour,
            None if inputs.views_per_hour is None else _log_ratio(inputs.views_per_hour, bench["vph"]),
        ),
    }
    components = [
        ScoreComponent(name=k, value=v, weight=WEIGHTS[k], score=None if s is None else round(s * 100, 1))
        for k, (v, s) in raw.items()
    ]
    # Unavailable factors (e.g. retention on Instagram) are excluded and weights re-normalised.
    available = [(WEIGHTS[k], s) for k, (_, s) in raw.items() if s is not None]
    total_weight = sum(w for w, _ in available)
    score = 100 * sum(w * s for w, s in available) / total_weight if total_weight else 0.0
    return ScoreBreakdown(score=round(score, 1), components=components)


def aggregate_scores(scored: list[tuple[float, datetime]], now: datetime) -> float | None:
    """Recency-weighted average of per-post scores (exponential decay, 14-day half-life)."""
    if not scored:
        return None
    weights = []
    for score, published_at in scored:
        age_days = max((now - published_at).total_seconds() / 86400, 0)
        weights.append((0.5 ** (age_days / SCORE_HALF_LIFE_DAYS), score))
    total = sum(w for w, _ in weights)
    return round(sum(w * s for w, s in weights) / total, 1) if total else None
