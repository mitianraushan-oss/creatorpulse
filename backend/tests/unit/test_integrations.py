import httpx
import pytest

from app.core.exceptions import PlatformAPIError, PlatformAuthError
from app.integrations.facebook import FacebookClient
from app.integrations.http import ApiHttpClient
from app.integrations.instagram import InstagramClient
from app.integrations.youtube import YouTubeClient, parse_iso8601_duration
from app.models import ContentType


def make_http(handler) -> ApiHttpClient:
    return ApiHttpClient(httpx.Client(transport=httpx.MockTransport(handler)), max_retries=1, backoff_seconds=0)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("PT45S", 45), ("PT1M5S", 65), ("PT2H", 7200), ("P1DT1S", 86401), ("bogus", None), (None, None)],
)
def test_parse_iso8601_duration(value, expected):
    assert parse_iso8601_duration(value) == expected


def youtube_handler(request: httpx.Request) -> httpx.Response:
    path, params = request.url.path, request.url.params
    if request.url.host == "www.youtube.com":
        return httpx.Response(200 if path.endswith("/short1") else 303)
    if path.endswith("/channels"):
        return httpx.Response(200, json={"items": [{"id": "UC1", "contentDetails": {
            "relatedPlaylists": {"uploads": "UU1"}}}]})
    if path.endswith("/playlistItems"):
        assert params["playlistId"] == "UU1"
        return httpx.Response(200, json={"items": [
            {"contentDetails": {"videoId": "short1"}}, {"contentDetails": {"videoId": "vid1"}}]})
    if path.endswith("/videos"):
        def video(vid, published, duration, views):
            return {
                "id": vid,
                "snippet": {"title": vid, "publishedAt": published, "thumbnails": {"high": {"url": f"u/{vid}"}}},
                "statistics": {"viewCount": str(views), "likeCount": "10", "commentCount": "2"},
                "contentDetails": {"duration": duration},
            }
        return httpx.Response(200, json={"items": [
            video("vid1", "2026-11-01T10:00:00Z", "PT2M30S", 500),
            video("short1", "2026-11-02T10:00:00Z", "PT40S", 9000),
        ]})
    if "youtubeanalytics" in request.url.host:
        return httpx.Response(200, json={"rows": [[47.25]]})
    return httpx.Response(404)


def test_youtube_fetch_latest_detects_shorts_and_retention():
    content = YouTubeClient(make_http(youtube_handler)).fetch_latest_content("UC1", "token")
    assert [c.external_id for c in content] == ["short1", "vid1"]  # newest first
    short, video = content
    assert short.content_type == ContentType.SHORT
    assert short.permalink == "https://www.youtube.com/shorts/short1"
    assert video.content_type == ContentType.VIDEO  # <=180s but /shorts/ redirects
    assert (short.metrics.views, short.metrics.likes, short.metrics.comments) == (9000, 10, 2)
    assert short.metrics.retention_pct == 47.25
    assert short.thumbnail_url == "u/short1"


def test_youtube_long_videos_are_never_shorts_without_probe():
    client = YouTubeClient(make_http(lambda r: pytest.fail("should not probe")))
    assert client.is_short("x", 600, {}) is False


def test_http_client_maps_auth_errors_and_retries():
    calls = {"n": 0}

    def flaky(request):
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] == 1 else httpx.Response(200, json={"ok": True})

    assert make_http(flaky).get_json("https://api.example.com/x") == {"ok": True}
    assert calls["n"] == 2

    expired = make_http(lambda r: httpx.Response(400, json={"error": {"message": "expired", "code": 190}}))
    with pytest.raises(PlatformAuthError):
        expired.get_json("https://graph.facebook.com/me")
    bad = make_http(lambda r: httpx.Response(400, json={"error": {"message": "bad metric", "code": 100}}))
    with pytest.raises(PlatformAPIError):
        bad.get_json("https://graph.facebook.com/me")


def instagram_handler(request: httpx.Request) -> httpx.Response:
    path, params = request.url.path, request.url.params
    if path.endswith("/media"):
        return httpx.Response(200, json={"data": [
            {"id": "reel1", "media_type": "VIDEO", "media_product_type": "REELS", "thumbnail_url": "t1",
             "timestamp": "2026-11-03T10:00:00+0000", "like_count": 120, "comments_count": 8, "caption": "Reel!"},
            {"id": "post1", "media_type": "IMAGE", "media_product_type": "FEED", "media_url": "m2",
             "timestamp": "2026-11-02T10:00:00+0000", "like_count": 40, "comments_count": 3},
            {"id": "post0", "media_type": "IMAGE", "media_product_type": "FEED",
             "timestamp": "2026-11-01T10:00:00+0000", "like_count": 1, "comments_count": 0},
        ]})
    if path.endswith("/stories"):
        return httpx.Response(200, json={"data": [
            {"id": "story1", "media_type": "IMAGE", "media_url": "s1", "timestamp": "2026-11-03T12:00:00+0000"}]})
    if path.endswith("/insights"):
        metrics = params["metric"].split(",")
        if "impressions" in metrics and len(metrics) > 1:
            return httpx.Response(400, json={"error": {"message": "impressions deprecated", "code": 100}})
        if metrics == ["impressions"]:
            return httpx.Response(400, json={"error": {"message": "impressions deprecated", "code": 100}})
        values = {"views": 5000, "reach": 3000, "saved": 12, "shares": 7, "replies": 2, "total_interactions": 150}
        return httpx.Response(200, json={"data": [
            {"name": m, "values": [{"value": values[m]}]} for m in metrics if m in values]})
    return httpx.Response(404)


def test_instagram_classifies_media_and_tolerates_deprecated_metrics():
    content = InstagramClient(make_http(instagram_handler)).fetch_latest_content("ig1", "token")
    by_id = {c.external_id: c for c in content}
    assert by_id["reel1"].content_type == ContentType.REEL
    assert by_id["post1"].content_type == ContentType.POST
    assert by_id["story1"].content_type == ContentType.STORY
    reel, post = by_id["reel1"].metrics, by_id["post1"].metrics
    assert (reel.views, reel.reach, reel.likes, reel.comments) == (5000, 3000, 120, 8)
    # Post insights fell back to per-metric requests after "impressions" was rejected.
    assert (post.views, post.reach, post.impressions) == (5000, 3000, None)
    assert by_id["post0"].metrics.views == 0  # only the latest post of each type is enriched
    assert by_id["reel1"].thumbnail_url == "t1"


def facebook_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path.endswith("/video_reels"):
        return httpx.Response(200, json={"data": [
            {"id": "reel9", "description": "Reel", "created_time": "2026-11-04T10:00:00+0000",
             "permalink_url": "/reel/9", "post_id": "page_9", "length": 31.2}]})
    if path.endswith("/video_insights"):
        return httpx.Response(200, json={"data": [
            {"name": "fb_reels_total_plays", "values": [{"value": 7000}]},
            {"name": "post_video_likes_by_reaction_type", "values": [{"value": {"LIKE": 50, "LOVE": 10}}]},
            {"name": "post_video_social_actions", "values": [{"value": {"COMMENT": 4, "SHARE": 6}}]},
        ]})
    if path.endswith("/page_9"):
        return httpx.Response(400, json={"error": {"message": "unsupported", "code": 100}})
    if path.endswith("/posts"):
        return httpx.Response(200, json={"data": [
            {"id": "page_9", "created_time": "2026-11-04T10:00:00+0000"},  # the reel's post: skipped
            {"id": "page_1", "message": "Hello\nworld", "created_time": "2026-11-02T10:00:00+0000",
             "reactions": {"summary": {"total_count": 33}}, "comments": {"summary": {"total_count": 5}},
             "shares": {"count": 2}},
        ]})
    if path.endswith("/insights"):
        return httpx.Response(200, json={"data": [{"name": "post_media_view", "values": [{"value": 1200}]}]})
    return httpx.Response(404)


def test_facebook_reels_and_posts_metrics():
    content = FacebookClient(make_http(facebook_handler)).fetch_latest_content("page", "token")
    assert [c.external_id for c in content] == ["reel9", "page_1"]
    reel, post = content
    assert (reel.metrics.views, reel.metrics.likes, reel.metrics.comments, reel.metrics.shares) == (7000, 60, 4, 6)
    assert reel.permalink == "https://www.facebook.com/reel/9"
    assert reel.duration_seconds == 31
    assert (post.metrics.views, post.metrics.likes, post.metrics.comments, post.metrics.shares) == (1200, 33, 5, 2)
    assert post.title == "Hello"
