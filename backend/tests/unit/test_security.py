import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.fernet import Fernet

from app.core.config import get_settings
from app.core.encryption import TokenCipher
from app.core.exceptions import AppError, AuthenticationError
from app.core.security import (
    ACCESS,
    REFRESH,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)


def test_password_hash_roundtrip():
    hashed = hash_password("CorrectHorse9")
    assert hashed != "CorrectHorse9"
    assert verify_password("CorrectHorse9", hashed)
    assert not verify_password("WrongHorse9", hashed)


def test_access_token_contains_role_and_rejects_wrong_type():
    user_id = uuid.uuid4()
    token = create_access_token(user_id, "creator").token
    payload = decode_token(token, ACCESS)
    assert payload["sub"] == str(user_id)
    assert payload["role"] == "creator"
    with pytest.raises(AuthenticationError, match="type"):
        decode_token(token, REFRESH)


def test_expired_and_tampered_tokens_are_rejected():
    settings = get_settings()
    expired = jwt.encode(
        {"sub": "x", "jti": "j", "type": ACCESS, "iss": settings.app_name,
         "exp": datetime.now(UTC) - timedelta(minutes=1)},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(AuthenticationError, match="expired"):
        decode_token(expired, ACCESS)

    token = create_refresh_token(uuid.uuid4(), uuid.uuid4()).token
    with pytest.raises(AuthenticationError):
        decode_token(token[:-2] + ("aa" if not token.endswith("aa") else "bb"), REFRESH)


def test_token_cipher_roundtrip_and_key_rotation():
    old_key, new_key = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    old_cipher = TokenCipher([old_key])
    ciphertext = old_cipher.encrypt("ya29.secret-oauth-token")
    assert "secret" not in ciphertext

    rotated_cipher = TokenCipher([new_key, old_key])
    assert rotated_cipher.decrypt(ciphertext) == "ya29.secret-oauth-token"
    rotated = rotated_cipher.rotate(ciphertext)
    assert TokenCipher([new_key]).decrypt(rotated) == "ya29.secret-oauth-token"

    with pytest.raises(AppError):
        TokenCipher([Fernet.generate_key().decode()]).decrypt(ciphertext)
