import base64
import hashlib
import logging
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import get_settings
from app.core.exceptions import AppError

logger = logging.getLogger(__name__)


class TokenCipher:
    """Symmetric encryption for OAuth tokens at rest, with key-rotation support."""

    def __init__(self, keys: list[str]) -> None:
        if not keys:
            raise ValueError("At least one encryption key is required")
        self._fernet = MultiFernet([Fernet(k.encode() if isinstance(k, str) else k) for k in keys])

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise AppError("Stored credential could not be decrypted") from exc

    def rotate(self, ciphertext: str) -> str:
        """Re-encrypt a value with the current primary key."""
        return self._fernet.rotate(ciphertext.encode("utf-8")).decode("utf-8")

    def encrypt_optional(self, plaintext: str | None) -> str | None:
        return self.encrypt(plaintext) if plaintext else None

    def decrypt_optional(self, ciphertext: str | None) -> str | None:
        return self.decrypt(ciphertext) if ciphertext else None


@lru_cache
def get_cipher() -> TokenCipher:
    settings = get_settings()
    keys = settings.encryption_key_list
    if not keys:
        # Development convenience only: production settings validation requires explicit keys.
        logger.warning("TOKEN_ENCRYPTION_KEYS not set; deriving a key from JWT_SECRET_KEY (dev only)")
        derived = base64.urlsafe_b64encode(hashlib.sha256(settings.jwt_secret_key.encode()).digest())
        keys = [derived.decode()]
    return TokenCipher(keys)
