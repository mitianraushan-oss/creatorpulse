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


def test_leaderboard_ranks_creators_by_window_views(client, db, fake_platforms):
    headers = register_and_login(client)
    fake_platforms.clients[Platform.INSTAGRAM].accounts[0].display_name = "Insta Creator"
    connect(client, headers, "youtube")
    connect(client, headers, "instagram")
    fake_platforms.clients[Platform.YOUTUBE].content = [
        make_content("yt-old", ContentType.VIDEO, views=10_000, hours_ago=72),
        make_content("yt-new", ContentType.SHORT, views=3_000, hours_ago=2),
    ]
    fake_platforms.clients[Platform.INSTAGRAM].content = [
        make_content("ig-reel", ContentType.REEL, views=2_000, hours_ago=72),
        # Instagram omits views for some media; its likes must not inflate engagement.
        make_content("ig-no-views", ContentType.REEL, views=0, likes=500, hours_ago=30),
    ]
    client.post("/api/v1/connections/sync", headers=headers)

    # History: values before the previous window (-48h) and the current window (-24h).
    now = datetime.now(UTC)
    posts = {p.external_id: p for p in db.query(Post).all()}
    for external_id, before_prev, before_start in (("yt-old", 2_000, 6_000), ("ig-reel", 1_500, 1_800)):
        db.add(MetricsSnapshot(post_id=posts[external_id].id, captured_at=now - timedelta(hours=50),
                               views=before_prev, likes=0, comments=0))
        db.add(MetricsSnapshot(post_id=posts[external_id].id, captured_at=now - timedelta(hours=25),
                               views=before_start, likes=0, comments=0))
    db.add(MetricsSnapshot(post_id=posts["ig-no-views"].id, captured_at=now - timedelta(hours=25),
                           views=0, likes=0, comments=0))
    db.commit()

    body = client.get("/api/v1/dashboard/leaderboard?range=24h", headers=headers).json()
    assert body["total"] == 2
    yt, ig = body["entries"]
    # YouTube: 4,000 gained on the old video + 3,000 on the new short; previous window gained 4,000.
    assert (yt["rank"], yt["platform"], yt["views"], yt["growth_pct"], yt["posts"]) == (1, "youtube", 7_000, 75.0, 1)
    assert yt["engagement_rate"] == round((50 + 5) * 2 / 7_000 * 100, 2)
    assert (ig["rank"], ig["display_name"], ig["views"], ig["growth_pct"], ig["posts"]) == (
        2, "Insta Creator", 200, -33.3, 0)
    assert ig["engagement_rate"] == round((50 + 5) / 200 * 100, 2)
    assert body["top_by_platform"]["instagram"]["views"] == 200
    assert body["top_by_platform"]["facebook"] is None

    assert {t["platform"] for t in body["trending"]} == {"youtube", "instagram"}
    assert all(0 <= t["viral_score"] <= 100 for t in body["trending"])
    insights = body["insights"]
    assert insights["fastest_growing"]["platform"] == "youtube"
    assert insights["top_category"]["content_type"] == "video"
    assert insights["top_category"]["share_pct"] == round(4_000 / 7_200 * 100, 1)
    assert any("No new Instagram content" in tip for tip in insights["opportunities"])

    filtered = client.get("/api/v1/dashboard/leaderboard?platform=instagram", headers=headers).json()
    assert [(e["rank"], e["platform"]) for e in filtered["entries"]] == [(1, "instagram")]
    assert {t["platform"] for t in filtered["trending"]} == {"instagram"}

    page = client.get("/api/v1/dashboard/leaderboard?sort=posts&limit=1&offset=1", headers=headers).json()
    assert (page["total"], [e["platform"] for e in page["entries"]]) == (2, ["instagram"])
    assert client.get("/api/v1/dashboard/leaderboard?range=1y", headers=headers).status_code == 422

    other = register_and_login(client, "other@example.com")
    assert client.get("/api/v1/dashboard/leaderboard", headers=other).json()["entries"] == []


def test_youtube_trending_requires_connection_and_caches_chart(client, fake_platforms):
    from app.api.deps import get_youtube_trending_fetcher
    from app.core.exceptions import PlatformAPIError
    from app.integrations.base import ContentMetrics, FetchedContent
    from app.integrations.youtube import TrendingVideo
    from app.main import app
    from app.services import youtube_trending

    youtube_trending.clear_cache()
    calls = []

    def fetch(token, region, category_id, limit):
        calls.append((token, region, category_id))
        if category_id == "10":
            raise PlatformAPIError("chart not found", status=400)
        content = FetchedContent(
            external_id="t1", content_type=ContentType.VIDEO, published_at=datetime.now(UTC) - timedelta(hours=10),
            metrics=ContentMetrics(views=100_000, likes=4_000, comments=1_000), title="Big match",
        )
        return [TrendingVideo("t1", "UCx", "Cricket TV", None, content)]

    app.dependency_overrides[get_youtube_trending_fetcher] = lambda: fetch
    headers = register_and_login(client)
    missing = client.get("/api/v1/dashboard/youtube-trending", headers=headers)
    assert missing.status_code == 400
    assert "Connect your YouTube account" in missing.json()["error"]["message"]

    connect(client, headers, "youtube")
    body = client.get("/api/v1/dashboard/youtube-trending?region=IN&category=sports", headers=headers).json()
    (video,) = body["videos"]
    assert (video["rank"], video["channel_title"], video["views_per_hour"], video["engagement_rate"]) == (
        1, "Cricket TV", 10_000.0, 5.0)
    client.get("/api/v1/dashboard/youtube-trending?region=IN&category=sports", headers=headers)
    assert calls == [("valid-token-123", "IN", "17")]  # second request served from cache

    music = client.get("/api/v1/dashboard/youtube-trending?category=music", headers=headers).json()
    assert music["videos"] == [] and "no trending chart" in music["note"]
    assert client.get("/api/v1/dashboard/youtube-trending?region=XX", headers=headers).status_code == 422
    youtube_trending.clear_cache()


def test_instagram_watchlist_add_growth_top_posts_and_refresh(client, db, fake_platforms):
    from app.api.deps import get_instagram_discovery_fetcher
    from app.core.exceptions import PlatformAPIError
    from app.integrations.instagram import DiscoveredPost, DiscoveredProfile
    from app.main import app
    from app.models import WatchedAccount, WatchedAccountSnapshot

    now = datetime.now(UTC)
    followers = {"icc": 1_000_000, "bcci": 500_000}
    calls = []

    def fetch(viewer_id, token, username):
        calls.append((viewer_id, username))
        if username not in followers:
            raise PlatformAPIError("Invalid user id", status=400, details={"code": 110})
        posts = [
            DiscoveredPost(f"{username}-new", "VIDEO", "REELS", "Final over", None, None, now - timedelta(hours=5),
                           likes=followers[username] // 50, comments=100, views=followers[username] // 2),
            DiscoveredPost(f"{username}-old", "IMAGE", "FEED", "Old post", None, None, now - timedelta(days=9),
                           likes=999_999, comments=0),
        ]
        return DiscoveredProfile("id-" + username, username, username.upper(), None, followers[username], 100, posts)

    app.dependency_overrides[get_instagram_discovery_fetcher] = lambda: fetch
    headers = register_and_login(client)
    no_connection = client.post("/api/v1/watchlist", json={"username": "icc"}, headers=headers)
    assert no_connection.status_code == 400 and "Connect your Instagram" in no_connection.json()["error"]["message"]

    connect(client, headers, "instagram")
    added = client.post("/api/v1/watchlist", json={"username": "https://www.instagram.com/ICC/"}, headers=headers)
    assert added.status_code == 201, added.text
    assert calls == [("instagram-acct", "icc")]
    assert client.post("/api/v1/watchlist", json={"username": "@icc"}, headers=headers).status_code == 409
    missing = client.post("/api/v1/watchlist", json={"username": "nobody.here"}, headers=headers)
    assert missing.status_code == 400 and "wasn't found" in missing.json()["error"]["message"]
    assert client.post("/api/v1/watchlist", json={"username": "bad name!"}, headers=headers).status_code == 422
    client.post("/api/v1/watchlist", json={"username": "bcci"}, headers=headers)

    # Follower history: ICC had 900k followers 8 days ago.
    icc = db.query(WatchedAccount).filter_by(username="icc").one()
    db.add(WatchedAccountSnapshot(watched_account_id=icc.id, captured_at=now - timedelta(days=8),
                                  follower_count=900_000, media_count=90))
    db.commit()

    body = client.get("/api/v1/watchlist", headers=headers).json()
    accounts = {a["username"]: a for a in body["accounts"]}
    assert (accounts["icc"]["follower_change"], accounts["icc"]["follower_growth_pct"]) == (100_000, 11.11)
    assert accounts["bcci"]["follower_growth_pct"] is None  # no history yet
    assert accounts["icc"]["avg_engagement_pct"] == round(((20_000 + 100) / 1e6 * 100 + 1_000_000 / 1e6 * 100) / 2, 3)
    # Posts older than 7 days are excluded; default sort is views.
    assert [(p["id"], p["views"]) for p in body["top_posts"]] == [("icc-new", 500_000), ("bcci-new", 250_000)]
    assert (accounts["icc"]["avg_reel_views"], accounts["icc"]["views_last_7d"]) == (500_000, 500_000)
    assert body["top_posts"][0]["format"] == "reel"
    assert len(calls) == 3  # fresh data is not re-fetched on read

    by_engagement = client.get("/api/v1/watchlist?sort=engagement", headers=headers).json()["top_posts"]
    assert {p["engagement_pct"] for p in by_engagement} == {2.01, 2.02}

    imported = client.put("/api/v1/watchlist/following", headers=headers, json={"usernames": [
        "espncricinfo", "@ICC", "https://www.instagram.com/_u/bcci", "espncricinfo", "not valid!"]}).json()
    assert imported == {"imported": 3, "skipped": 2}
    body = client.get("/api/v1/watchlist", headers=headers).json()
    # Already-watched accounts are left out of the picker.
    assert (body["following"], body["following_count"]) == (["espncricinfo"], 3)

    db.query(WatchedAccount).update({"last_synced_at": now - timedelta(hours=1)})
    db.commit()
    client.get("/api/v1/watchlist", headers=headers)
    assert len(calls) == 5  # both stale accounts refreshed

    other = register_and_login(client, "other@example.com")
    assert client.get("/api/v1/watchlist", headers=other).json()["accounts"] == []
    assert client.delete(f"/api/v1/watchlist/{icc.id}", headers=other).status_code == 404
    assert client.delete(f"/api/v1/watchlist/{icc.id}", headers=headers).status_code == 204
    assert [a["username"] for a in client.get("/api/v1/watchlist", headers=headers).json()["accounts"]] == ["bcci"]
