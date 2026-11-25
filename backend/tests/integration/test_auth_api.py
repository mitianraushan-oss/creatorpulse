import pytest

from tests.conftest import register_and_login

pytestmark = pytest.mark.integration


def test_register_login_me_and_first_user_is_admin(client):
    headers = register_and_login(client, "admin@example.com")
    me = client.get("/api/v1/users/me", headers=headers).json()
    assert me["role"] == "admin"

    second = register_and_login(client, "second@example.com")
    assert client.get("/api/v1/users/me", headers=second).json()["role"] == "creator"


def test_registration_validation_and_duplicates(client):
    weak = client.post("/api/v1/auth/register", json={"email": "a@example.com", "password": "short"})
    assert weak.status_code == 422
    assert weak.json()["error"]["code"] == "validation_error"
    register_and_login(client, "dup@example.com")
    dup = client.post("/api/v1/auth/register", json={"email": "DUP@example.com", "password": "Sup3rSecretPass"})
    assert dup.status_code == 409


def test_invalid_credentials_and_missing_token(client):
    register_and_login(client)
    bad = client.post("/api/v1/auth/login", json={"email": "creator@example.com", "password": "nope-nope-1"})
    assert bad.status_code == 401
    assert client.get("/api/v1/users/me").status_code == 401
    assert client.get("/api/v1/users/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_refresh_rotation_and_reuse_detection(client):
    client.post("/api/v1/auth/register", json={"email": "r@example.com", "password": "Sup3rSecretPass"})
    login = client.post("/api/v1/auth/login", json={"email": "r@example.com", "password": "Sup3rSecretPass"})
    original = login.json()["refresh_token"]
    assert "cp_refresh" in login.headers["set-cookie"]
    assert "HttpOnly" in login.headers["set-cookie"]

    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": original})
    assert rotated.status_code == 200
    new_refresh = rotated.json()["refresh_token"]
    assert new_refresh != original

    # Replaying the old token revokes the whole family, including the newly issued token.
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": original}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh}).status_code == 401


def test_refresh_via_cookie_and_logout(client):
    client.post("/api/v1/auth/register", json={"email": "c@example.com", "password": "Sup3rSecretPass"})
    client.post("/api/v1/auth/login", json={"email": "c@example.com", "password": "Sup3rSecretPass"})
    assert client.post("/api/v1/auth/refresh").status_code == 200  # cookie jar supplies the token
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_role_based_authorization(client):
    admin = register_and_login(client, "admin@example.com")
    creator = register_and_login(client, "creator@example.com")
    assert client.get("/api/v1/users", headers=creator).status_code == 403
    users = client.get("/api/v1/users", headers=admin).json()
    creator_id = next(u["id"] for u in users if u["email"] == "creator@example.com")

    demoted = client.patch(f"/api/v1/users/{creator_id}", json={"role": "viewer"}, headers=admin)
    assert demoted.json()["role"] == "viewer"
    # Viewers can read dashboards but cannot connect accounts or trigger syncs.
    assert client.get("/api/v1/dashboard/overview", headers=creator).status_code == 200
    blocked = client.post("/api/v1/connections/youtube/token", json={"access_token": "x" * 20}, headers=creator)
    assert blocked.status_code == 403
    assert client.post("/api/v1/admin/sync", headers=creator).status_code == 403

    me_id = client.get("/api/v1/users/me", headers=admin).json()["id"]
    assert client.patch(f"/api/v1/users/{me_id}", json={"role": "viewer"}, headers=admin).status_code == 400


def test_openapi_docs_available(client):
    schema = client.get("/openapi.json").json()
    assert "/api/v1/dashboard/overview" in schema["paths"]
    assert client.get("/docs").status_code == 200
    assert client.get("/health/ready").json() == {"status": "ready"}
