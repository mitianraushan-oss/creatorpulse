from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.models import Platform
from app.services.analytics import (
    best_posting_slot,
    bucket_trend,
    growth_pct,
    predict_views,
    views_at_age,
    views_per_hour,
    viral_score,
)
from app.services.creator_score import ScoreInputs, aggregate_scores, calculate_creator_score

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)


@dataclass
class Snap:
    captured_at: datetime
    views: int
    likes: int = 0
    comments: int = 0


def test_growth_pct_handles_missing_and_zero_baseline():
    assert growth_pct(1000, 1340) == 34.0
    assert growth_pct(None, 10) is None
    assert growth_pct(0, 10) is None


def test_views_per_hour_between_snapshots_and_lifetime():
    published = NOW - timedelta(hours=10)
    assert views_per_hour(1500, NOW, published, 1000, NOW - timedelta(minutes=30)) == 1000.0
    assert views_per_hour(1000, NOW, published) == 100.0
    # Views never decrease velocity below zero (platforms occasionally correct counts down).
    assert views_per_hour(900, NOW, published, 1000, NOW - timedelta(hours=1)) == 0.0


def test_predict_views_is_monotonic_and_never_below_current():
    points = [(1, 1000), (2, 1500), (4, 2000), (8, 2500)]
    result = predict_views(points, [24, 168])
    assert result[24] >= 2500
    assert result[168] > result[24]


def test_predict_views_single_point_and_past_horizon():
    assert predict_views([(48, 5000)], [24])[24] == 5000
    assert predict_views([(2, 1000)], [24])[24] > 1000
    assert predict_views([], [24]) == {24: 0}


def test_views_at_age_uses_latest_snapshot_before_cutoff():
    published = NOW - timedelta(days=3)
    snaps = [Snap(published + timedelta(hours=h), v) for h, v in [(1, 100), (5, 400), (30, 900)]]
    assert views_at_age(snaps, published, 6) == 400
    assert views_at_age(snaps, published, 0.5) is None


def test_best_posting_slot_picks_highest_average_and_respects_timezone():
    friday_18 = datetime(2026, 11, 20, 18, 0, tzinfo=UTC)  # a Friday
    posts = [
        (friday_18, 10_000),
        (friday_18 - timedelta(days=7), 12_000),
        (friday_18 - timedelta(days=2, hours=10), 1_000),  # Wednesday 08:00
        (friday_18 - timedelta(days=3, hours=10), 800),
    ]
    slot = best_posting_slot(posts, "UTC")
    assert slot is not None
    assert (slot.best_day, slot.best_hour, slot.sample_size) == ("Friday", 18, 4)
    assert best_posting_slot(posts, "Asia/Kolkata").best_hour == 23
    assert best_posting_slot(posts[:2]) is None


def test_bucket_trend_sums_posts_and_carries_values_forward():
    start = NOW - timedelta(hours=3)
    series = bucket_trend(
        {
            "a": [Snap(start + timedelta(minutes=30), 100, 10), Snap(start + timedelta(hours=2, minutes=5), 300, 20)],
            "b": [Snap(start + timedelta(hours=1, minutes=30), 50, 5)],
        },
        start, NOW, timedelta(hours=1),
    )
    assert [p["views"] for p in series] == [100, 150, 350]
    assert [p["likes"] for p in series] == [10, 15, 25]
    assert series[-1]["timestamp"] == NOW


def test_creator_score_bounds_and_weight_renormalisation():
    excellent = calculate_creator_score(ScoreInputs(Platform.YOUTUBE, 1_000_000, 80_000, 10_000, 70, 50_000))
    assert excellent.score == 100.0
    zero = calculate_creator_score(ScoreInputs(Platform.YOUTUBE, 0, 0, 0, None, 0))
    assert zero.score == 0.0

    without_retention = calculate_creator_score(ScoreInputs(Platform.INSTAGRAM, 50_000, 3_000, 400, None, 500))
    assert without_retention.score == 100.0
    retention = next(c for c in without_retention.components if c.name == "retention")
    assert retention.score is None


def test_creator_score_rewards_engagement():
    low = calculate_creator_score(ScoreInputs(Platform.YOUTUBE, 10_000, 50, 2, 30, 100))
    high = calculate_creator_score(ScoreInputs(Platform.YOUTUBE, 10_000, 500, 60, 30, 100))
    assert 0 < low.score < high.score < 100


def test_aggregate_scores_weights_recent_posts_more():
    recent_good = aggregate_scores([(90, NOW), (30, NOW - timedelta(days=60))], NOW)
    recent_bad = aggregate_scores([(30, NOW), (90, NOW - timedelta(days=60))], NOW)
    assert recent_good > 80 > 40 > recent_bad
    assert aggregate_scores([], NOW) is None


def test_viral_score_blends_velocity_engagement_and_growth():
    assert viral_score(0, 100, 50, 500) == 0
    # 3x the creator's average, 10% engagement and +100% growth saturate every component.
    assert viral_score(300, 100, 10, 100) == 100
    # Average velocity (1/3 of the cap), 5% engagement, shrinking views.
    assert viral_score(100, 100, 5, -20) == 32
    assert viral_score(100, None, None, None) == 17
