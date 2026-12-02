"""Pure analytics functions (no I/O) used by sync, dashboard, alert and AI services."""

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import mean
from typing import Protocol
from zoneinfo import ZoneInfo

RANGE_CONFIG: dict[str, tuple[timedelta, timedelta]] = {
    "24h": (timedelta(hours=24), timedelta(hours=1)),
    "7d": (timedelta(days=7), timedelta(hours=6)),
    "30d": (timedelta(days=30), timedelta(days=1)),
}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class SnapshotLike(Protocol):
    captured_at: datetime
    views: int
    likes: int
    comments: int


def hours_between(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds() / 3600


def growth_pct(baseline: int | None, current: int) -> float | None:
    if baseline is None or baseline <= 0:
        return None
    return round((current - baseline) / baseline * 100, 2)


def views_per_hour(
    current_views: int,
    captured_at: datetime,
    published_at: datetime,
    prev_views: int | None = None,
    prev_captured_at: datetime | None = None,
) -> float | None:
    """Velocity between consecutive snapshots, or lifetime average for the first snapshot."""
    if prev_views is not None and prev_captured_at is not None:
        hours = hours_between(prev_captured_at, captured_at)
        if hours <= 0:
            return None
        return round(max(current_views - prev_views, 0) / hours, 2)
    hours = hours_between(published_at, captured_at)
    if hours <= 0:
        return None
    return round(current_views / max(hours, 1 / 60), 2)


def engagement_rate(likes: int, comments: int, views: int, shares: int | None = None) -> float | None:
    if views <= 0:
        return None
    return (likes + comments + (shares or 0)) / views


def viral_score(
    views: int, creator_average_views: float | None, engagement_pct: float | None, growth: float | None
) -> int:
    """0-100 momentum score for a post within a time window.

    Weighted blend of velocity relative to the creator's other active posts (50%, saturating at 3x),
    engagement rate (30%, saturating at 10%) and period growth (20%, saturating at +100%).
    """
    if views <= 0:
        return 0
    relative = views / creator_average_views if creator_average_views else 1.0
    velocity = min(relative / 3, 1.0)
    engagement = min(max(engagement_pct or 0.0, 0.0) / 10, 1.0)
    momentum = min(max(growth or 0.0, 0.0) / 100, 1.0)
    return round(100 * (0.5 * velocity + 0.3 * engagement + 0.2 * momentum))


def predict_views(points: Sequence[tuple[float, int]], horizons_hours: Iterable[float]) -> dict[float, int]:
    """Project views with a logarithmic decay model ``v(t) = a + b * ln(1 + t)``.

    ``points`` are ``(hours_since_publish, views)``. Predictions never fall below the latest
    observed value, because cumulative views are monotonic.
    """
    pts = [(t, v) for t, v in points if t >= 0]
    horizons = list(horizons_hours)
    if not pts:
        return {h: 0 for h in horizons}
    latest_t, latest_v = max(pts, key=lambda p: p[0])
    xs = [math.log1p(t) for t, _ in pts]
    ys = [float(v) for _, v in pts]

    if len(pts) >= 2 and max(xs) - min(xs) > 1e-9:
        x_bar, y_bar = mean(xs), mean(ys)
        b = sum((x - x_bar) * (y - y_bar) for x, y in zip(xs, ys, strict=True)) / sum(
            (x - x_bar) ** 2 for x in xs
        )
        b = max(b, 0.0)
        a = y_bar - b * x_bar
    else:
        x = math.log1p(latest_t)
        b = latest_v / x if x > 0 else 0.0
        a = 0.0

    result = {}
    for h in horizons:
        if h <= latest_t:
            result[h] = int(latest_v)
        else:
            result[h] = int(max(a + b * math.log1p(h), latest_v))
    return result


def views_at_age(snapshots: Sequence[SnapshotLike], published_at: datetime, age_hours: float) -> int | None:
    """Views of a post at a given age, using the latest snapshot taken before that age."""
    cutoff = published_at + timedelta(hours=age_hours)
    eligible = [s for s in snapshots if s.captured_at <= cutoff]
    if not eligible:
        return None
    return max(eligible, key=lambda s: s.captured_at).views


@dataclass
class PostingSlot:
    best_day: str
    best_hour: int
    timezone: str
    sample_size: int
    day_averages: dict[str, float]
    hour_averages: dict[int, float]


def best_posting_slot(
    posts: Sequence[tuple[datetime, int]], timezone: str = "UTC", min_posts: int = 3
) -> PostingSlot | None:
    """Pick the weekday and hour whose posts have the highest average views."""
    if len(posts) < min_posts:
        return None
    tz = ZoneInfo(timezone)
    by_day: dict[int, list[int]] = defaultdict(list)
    by_hour: dict[int, list[int]] = defaultdict(list)
    for published_at, views in posts:
        local = published_at.astimezone(tz)
        by_day[local.weekday()].append(views)
        by_hour[local.hour].append(views)
    day_avg = {d: mean(v) for d, v in by_day.items()}
    hour_avg = {h: mean(v) for h, v in by_hour.items()}
    best_day = max(day_avg, key=lambda d: (day_avg[d], len(by_day[d])))
    best_hour = max(hour_avg, key=lambda h: (hour_avg[h], len(by_hour[h])))
    return PostingSlot(
        best_day=WEEKDAYS[best_day],
        best_hour=best_hour,
        timezone=timezone,
        sample_size=len(posts),
        day_averages={WEEKDAYS[d]: round(v, 1) for d, v in sorted(day_avg.items())},
        hour_averages={h: round(v, 1) for h, v in sorted(hour_avg.items())},
    )


def bucket_trend(
    snapshots_by_post: dict[object, Sequence[SnapshotLike]],
    start: datetime,
    end: datetime,
    bucket: timedelta,
) -> list[dict]:
    """Aggregate cumulative metrics across posts into time buckets (carrying values forward)."""
    ordered = {k: sorted(v, key=lambda s: s.captured_at) for k, v in snapshots_by_post.items()}
    points = []
    boundary = start + bucket
    while True:
        bucket_end = min(boundary, end)
        totals = {"views": 0, "likes": 0, "comments": 0}
        for snaps in ordered.values():
            last = None
            for s in snaps:
                if s.captured_at <= bucket_end:
                    last = s
                else:
                    break
            if last is not None:
                totals["views"] += last.views
                totals["likes"] += last.likes
                totals["comments"] += last.comments
        points.append({"timestamp": bucket_end, **totals})
        if boundary >= end:
            break
        boundary += bucket
    return points
