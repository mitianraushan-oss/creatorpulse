import uuid
from datetime import UTC, datetime, timedelta

from app.core.config import get_settings
from app.models import AlertType, ContentType, InsightType, MetricsSnapshot, Platform, Post, User
from app.services.ai_insights import AIInsightsService, build_context, template_summary
from app.services.alerts import detect_alerts

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)


def make_post(views=1000, likes=50, comments=5, vph=None, hours_ago=5, ctype=ContentType.SHORT, title="t"):
    return Post(
        id=uuid.uuid4(), platform=Platform.YOUTUBE, content_type=ctype, external_id=uuid.uuid4().hex,
        title=title, published_at=NOW - timedelta(hours=hours_ago), latest_views=views, latest_likes=likes,
        latest_comments=comments, latest_shares=None, views_per_hour=vph,
    )


def snap(views, likes=0, comments=0, vph=None):
    return MetricsSnapshot(views=views, likes=likes, comments=comments, shares=None, views_per_hour=vph)


def test_alerts_views_threshold_viral_and_engagement_drop():
    settings = get_settings()
    peers = [make_post(views=5000, likes=400, comments=50, vph=100) for _ in range(3)]
    post = make_post()

    types = {a.alert_type for a in detect_alerts(post, snap(150_000, 15_000, 900, vph=50), peers, settings, 100_000)}
    assert types == {AlertType.VIEWS_THRESHOLD}

    viral = detect_alerts(post, snap(5000, 400, 40, vph=500), peers, settings, 100_000)
    assert [a.alert_type for a in viral] == [AlertType.VIRAL_GROWTH]
    assert "5.0x" in viral[0].message

    drop = detect_alerts(post, snap(5000, 50, 5, vph=50), peers, settings, 100_000)
    assert [a.alert_type for a in drop] == [AlertType.ENGAGEMENT_DROP]


def test_alerts_need_baseline_and_minimum_views():
    settings = get_settings()
    assert detect_alerts(make_post(), snap(400, 0, 0, vph=10_000), [], settings, 100_000) == []


def test_build_context_compares_peers_at_same_age():
    latest = make_post(views=1340, hours_ago=5)
    old = make_post(views=50_000, hours_ago=24 * 30)
    old_snaps = [
        MetricsSnapshot(captured_at=old.published_at + timedelta(hours=4), views=900),
        MetricsSnapshot(captured_at=old.published_at + timedelta(hours=10), views=3000),
    ]
    ctx = build_context(Platform.YOUTUBE, [latest, old], {old.id: old_snaps}, "UTC", NOW)
    assert ctx is not None
    assert ctx.peer_average_views == 900  # value at ~5h of age, not the lifetime 50k
    assert ctx.outperformance_pct == 48.9
    assert template_summary(ctx) == "This YouTube Short is outperforming your average Shorts by 49%."
    assert ctx.predicted_7d >= ctx.predicted_24h >= 1340


class FakeLLM:
    model = "fake-gpt"

    def __init__(self, fail=False):
        self.fail = fail
        self.prompts = []

    def complete_json(self, system, user):
        self.prompts.append(user)
        if self.fail:
            raise RuntimeError("rate limited")
        return {"summary": "AI says great job.", "posting_tip": "Post consistently.",
                "content_ideas": [{"title": "Idea", "description": "Do it", "format": "Short"}]}


def _seed(db):
    user = User(email="ai@example.com", hashed_password="x")
    db.add(user)
    db.flush()
    from app.models import PlatformConnection, SocialAccount

    conn = PlatformConnection(user_id=user.id, platform=Platform.YOUTUBE, encrypted_access_token="x")
    db.add(conn)
    db.flush()
    account = SocialAccount(user_id=user.id, connection_id=conn.id, platform=Platform.YOUTUBE, external_id="UC")
    db.add(account)
    db.flush()
    for i in range(4):
        db.add(Post(social_account_id=account.id, platform=Platform.YOUTUBE, external_id=f"v{i}",
                    content_type=ContentType.SHORT, title=f"Video {i}", latest_views=1000 * (i + 1),
                    published_at=datetime.now(UTC) - timedelta(days=i * 2 + 1)))
    db.commit()
    return user


def test_ai_service_uses_llm_and_stores_all_insight_types(db):
    user = _seed(db)
    llm = FakeLLM()
    insights = AIInsightsService(db, llm).generate(user)
    by_type = {i.insight_type: i for i in insights}
    assert set(by_type) == set(InsightType)
    assert by_type[InsightType.PERFORMANCE_SUMMARY].summary == "AI says great job."
    assert by_type[InsightType.PERFORMANCE_SUMMARY].model == "fake-gpt"
    assert by_type[InsightType.CONTENT_IDEAS].payload["ideas"][0]["title"] == "Idea"
    assert "Post consistently." in by_type[InsightType.POSTING_RECOMMENDATION].summary
    assert by_type[InsightType.PREDICTION].payload["views_7d"] >= by_type[InsightType.PREDICTION].payload["views_24h"]
    assert len(llm.prompts) == 1


def test_ai_service_falls_back_when_llm_fails(db):
    user = _seed(db)
    insights = AIInsightsService(db, FakeLLM(fail=True)).generate(user, Platform.YOUTUBE)
    summary = next(i for i in insights if i.insight_type == InsightType.PERFORMANCE_SUMMARY)
    assert summary.model == "heuristic"
    assert "average Shorts" in summary.summary
    ideas = next(i for i in insights if i.insight_type == InsightType.CONTENT_IDEAS)
    assert ideas.payload["ideas"]
