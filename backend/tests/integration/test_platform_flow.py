from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from app.core.config import get_settings
from app.core.encryption import get_cipher
from app.models import ConnectionStatus, ContentType, MetricsSnapshot, Platform, PlatformConnection, Post
from app.services.alerts import AlertService
from app.services.connections import ConnectionService
from app.services.sync import SyncService
from tests.conftest import FakeOAuthProvider, make_content, register_and_login

pytestmark = pytest.mark.integration


def connect(client, headers, platform="youtube"):
    response = client.post(
        f"/api/v1/connections/{platform}/token", json={"access_token": "valid-token-123"}, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_manual_connect_encrypts_tokens_and_lists_accounts(client, db):
    headers = register_and_login(client)
    body = connect(client, headers)
    assert body["status"] == "active"
    assert body["accounts"][0]["external_id"] == "youtube-acct"

    stored = db.query(PlatformConnection).one()
    assert "valid-token-123" not in stored.encrypted_access_token
    assert get_cipher().decrypt(stored.encrypted_access_token) == "valid-token-123"
    assert len(client.get("/api/v1/connections", headers=headers).json()) == 1


def test_connect_with_rejected_token_returns_502(client):
    headers = register_and_login(client)
    response = client.post(
        "/api/v1/connections/instagram/token", json={"access_token": "bad-token-value"}, headers=headers
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "platform_auth_error"


def test_oauth_authorize_and_callback_flow(client, db):
    headers = register_and_login(client)
    url = client.get("/api/v1/connections/facebook/authorize", headers=headers).json()["authorization_url"]
    state = parse_qs(urlparse(url).query)["state"][0]

    callback = client.get(
        "/api/v1/connections/facebook/callback", params={"code": "abc", "state": state}, follow_redirects=False
    )
    assert callback.status_code == 302
    assert "status=connected" in callback.headers["location"]
    conn = db.query(PlatformConnection).one()
    assert get_cipher().decrypt(conn.encrypted_access_token) == "access-from-abc"

    # A state minted for another platform must be rejected.
    wrong = client.get(
        "/api/v1/connections/youtube/callback", params={"code": "abc", "state": state}, follow_redirects=False
    )
    assert "status=error" in wrong.headers["location"]


def test_sync_dashboard_trends_posts_and_insights(client, fake_platforms):
    headers = register_and_login(client)
    connect(client, headers, "youtube")
    connect(client, headers, "facebook")
    fake_platforms.clients[Platform.YOUTUBE].content = [
        make_content("short-new", ContentType.SHORT, views=12_000, likes=900, comments=80, retention=55),
        make_content("video-old", ContentType.VIDEO, views=40_000, likes=2_000, comments=150, hours_ago=72),
    ]
    fake_platforms.clients[Platform.FACEBOOK].content = [
        make_content("fb-post", ContentType.POST, views=3_000, likes=120, comments=10)
    ]

    report = client.post("/api/v1/connections/sync", headers=headers).json()
    assert report["connections"] == 2
    assert report["snapshots_created"] == 3
    assert report["errors"] == []

    overview = client.get("/api/v1/dashboard/overview", headers=headers).json()
    cards = {c["platform"]: c for c in overview["cards"]}
    assert cards["youtube"]["latest_post"]["external_id"] == "short-new"
    assert cards["youtube"]["views"] == 12_000
    assert cards["facebook"]["likes_label"] == "reactions"
    assert cards["instagram"]["connected"] is False
    assert 0 < overview["creator_score"] <= 100

    for range_key, expected_points in (("24h", 24), ("7d", 28), ("30d", 30)):
        series = client.get(f"/api/v1/dashboard/trends?range={range_key}&platform=youtube", headers=headers).json()
        assert len(series[0]["points"]) == expected_points
        assert series[0]["points"][-1]["views"] == 52_000
    assert client.get("/api/v1/dashboard/trends?range=1y", headers=headers).status_code == 422

    posts = client.get("/api/v1/posts?platform=youtube", headers=headers).json()
    detail = client.get(f"/api/v1/posts/{posts[0]['id']}", headers=headers).json()
    assert detail["snapshots"][0]["retention_pct"] == 55

    score = client.get("/api/v1/dashboard/creator-score", headers=headers).json()
    assert {c["name"] for c in score["components"]} == {"views", "retention", "likes", "comments", "velocity"}

    insights = client.post("/api/v1/insights/generate", json={"platform": "youtube"}, headers=headers)
    assert insights.status_code == 201
    assert {i["insight_type"] for i in insights.json()} == {
        "performance_summary", "prediction", "posting_recommendation", "content_ideas"}
    assert len(client.get("/api/v1/insights", headers=headers).json()) == 4


def test_users_cannot_read_other_users_posts(client, fake_platforms):
    owner = register_and_login(client, "owner@example.com")
    connect(client, owner)
    fake_platforms.clients[Platform.YOUTUBE].content = [make_content("s1")]
    client.post("/api/v1/connections/sync", headers=owner)
    post_id = client.get("/api/v1/posts", headers=owner).json()[0]["id"]

    other = register_and_login(client, "other@example.com")
    assert client.get(f"/api/v1/posts/{post_id}", headers=other).status_code == 404
    assert client.get("/api/v1/posts", headers=other).json() == []


def test_expired_platform_token_marks_connection(client, fake_platforms):
    headers = register_and_login(client)
    connect(client, headers)
    fake_platforms.clients[Platform.YOUTUBE].fail_auth = True
    report = client.post("/api/v1/connections/sync", headers=headers).json()
    assert "reconnect required" in report["errors"][0]
    conn = client.get("/api/v1/connections", headers=headers).json()[0]
    assert conn["status"] == ConnectionStatus.EXPIRED.value


def test_scheduled_sync_growth_rate_and_alerts(client, db, fake_platforms, notifier):
    headers = register_and_login(client, "alerts@example.com")
    connect(client, headers)
    client.patch("/api/v1/users/me", json={"views_alert_threshold": 10_000}, headers=headers)
    yt = fake_platforms.clients[Platform.YOUTUBE]

    clock = {"now": datetime.now(UTC)}
    settings = get_settings()

    def run_sync():
        conn_service = ConnectionService(db, settings, get_cipher(), fake_platforms.factory,
                                         lambda p: FakeOAuthProvider())
        alerts = AlertService(db, notifier, settings)
        return SyncService(db, conn_service, fake_platforms.factory, get_cipher(), alerts,
                           now_fn=lambda: clock["now"]).sync()

    yt.content = [make_content("viral", views=4_000, likes=300, comments=30)]
    run_sync()
    clock["now"] += timedelta(minutes=30)
    yt.content = [make_content("viral", views=12_000, likes=900, comments=90)]
    report = run_sync()

    post = db.query(Post).one()
    db.refresh(post)
    assert post.growth_rate == 200.0
    assert post.views_per_hour == 16_000.0
    assert db.query(MetricsSnapshot).count() == 2
    assert report.alerts_triggered == 1
    assert notifier.sent[0][0] == "alerts@example.com"
    assert "passed 10,000 views" in notifier.sent[0][2]

    # Same threshold alert is not re-sent on the next sync.
    clock["now"] += timedelta(minutes=30)
    assert run_sync().alerts_triggered == 0
    alerts = client.get("/api/v1/alerts", headers=headers).json()
    assert [a["alert_type"] for a in alerts] == ["views_threshold"]
