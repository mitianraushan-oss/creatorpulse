import os

from cryptography.fernet import Fernet

# Configure the app for tests *before* any app module is imported.
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": "sqlite://",
        "JWT_SECRET_KEY": "test-secret-key-that-is-long-enough-for-hs256",
        "TOKEN_ENCRYPTION_KEYS": Fernet.generate_key().decode(),
        "LOG_JSON": "false",
        "LOG_LEVEL": "WARNING",
        "SMTP_HOST": "",
        "OPENAI_API_KEY": "",
        "SCHEDULER_ENABLED": "false",
        "GOOGLE_CLIENT_ID": "",
        "META_APP_ID": "",
    }
)

from collections.abc import Callable  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from datetime import UTC, datetime, timedelta  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.api.deps import get_client_factory, get_llm, get_notifier_dep, get_oauth_factory  # noqa: E402
from app.core.exceptions import PlatformAuthError  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.integrations.base import (  # noqa: E402
    AccountProfile,
    ContentMetrics,
    FetchedContent,
    OAuthProvider,
    OAuthTokens,
    PlatformClient,
)
from app.models import ContentType, Platform  # noqa: E402


class FakePlatformClient(PlatformClient):
    def __init__(self, platform: Platform) -> None:
        self.platform = platform
        self.accounts = [AccountProfile(external_id=f"{platform.value}-acct", display_name="Creator")]
        self.content: list[FetchedContent] = []
        self.fail_auth = False

    def discover_accounts(self, access_token: str) -> list[AccountProfile]:
        if access_token == "bad-token-value":
            raise PlatformAuthError("Invalid OAuth access token", status=401)
        return self.accounts

    def fetch_latest_content(self, account_external_id: str, access_token: str) -> list[FetchedContent]:
        if self.fail_auth:
            raise PlatformAuthError("Session has expired", status=401)
        return self.content


class FakeOAuthProvider(OAuthProvider):
    def authorization_url(self, state: str, redirect_uri: str) -> str:
        return f"https://auth.example.com/authorize?state={state}&redirect_uri={redirect_uri}"

    def exchange_code(self, code: str, redirect_uri: str) -> OAuthTokens:
        return OAuthTokens(access_token=f"access-from-{code}", refresh_token="refresh-1",
                           expires_at=datetime.now(UTC) + timedelta(hours=1))

    def refresh(self, tokens: OAuthTokens) -> OAuthTokens:
        return OAuthTokens(access_token="refreshed-access", refresh_token=tokens.refresh_token,
                           expires_at=datetime.now(UTC) + timedelta(hours=1))


@dataclass
class FakePlatforms:
    clients: dict[Platform, FakePlatformClient] = field(
        default_factory=lambda: {p: FakePlatformClient(p) for p in Platform}
    )

    @property
    def factory(self) -> Callable[[Platform], PlatformClient]:
        return lambda platform: self.clients[platform]


class RecordingNotifier:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send(self, to: str, subject: str, body: str) -> bool:
        self.sent.append((to, subject, body))
        return True


def make_content(
    external_id: str,
    content_type: ContentType = ContentType.SHORT,
    views: int = 1000,
    likes: int = 50,
    comments: int = 5,
    hours_ago: float = 2,
    retention: float | None = None,
) -> FetchedContent:
    return FetchedContent(
        external_id=external_id,
        content_type=content_type,
        published_at=datetime.now(UTC) - timedelta(hours=hours_ago),
        title=f"Title {external_id}",
        thumbnail_url=f"https://img.example.com/{external_id}.jpg",
        permalink=f"https://example.com/{external_id}",
        metrics=ContentMetrics(views=views, likes=likes, comments=comments, retention_pct=retention),
    )


@pytest.fixture(autouse=True)
def _schema():
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def db():
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def fake_platforms() -> FakePlatforms:
    return FakePlatforms()


@pytest.fixture
def notifier() -> RecordingNotifier:
    return RecordingNotifier()


@pytest.fixture
def client(fake_platforms: FakePlatforms, notifier: RecordingNotifier):
    from app.main import app

    app.dependency_overrides[get_client_factory] = lambda: fake_platforms.factory
    app.dependency_overrides[get_oauth_factory] = lambda: (lambda platform: FakeOAuthProvider())
    app.dependency_overrides[get_notifier_dep] = lambda: notifier
    app.dependency_overrides[get_llm] = lambda: None
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def register_and_login(client: TestClient, email: str = "creator@example.com",
                       password: str = "Sup3rSecretPass") -> dict[str, str]:
    response = client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert response.status_code == 201, response.text
    tokens = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()
    return {"Authorization": f"Bearer {tokens['access_token']}"}
