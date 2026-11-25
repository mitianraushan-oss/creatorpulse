import logging
import time
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.exceptions import PlatformAPIError, PlatformAuthError

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
# Meta Graph API error codes that indicate an invalid/expired token.
META_AUTH_ERROR_CODES = {102, 190, 463, 467}


class ApiHttpClient:
    """Thin httpx wrapper with retries, backoff and normalized platform errors."""

    def __init__(self, client: httpx.Client | None = None, max_retries: int | None = None,
                 backoff_seconds: float = 0.5) -> None:
        settings = get_settings()
        self._client = client or httpx.Client(timeout=settings.http_timeout_seconds)
        self._max_retries = settings.http_max_retries if max_retries is None else max_retries
        self._backoff = backoff_seconds

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        attempt = 0
        while True:
            try:
                response = self._client.request(method, url, **kwargs)
            except httpx.TransportError as exc:
                if attempt >= self._max_retries:
                    raise PlatformAPIError(f"Network error calling {url}: {exc}") from exc
                self._sleep(attempt)
                attempt += 1
                continue
            if response.status_code in RETRYABLE_STATUS and attempt < self._max_retries:
                logger.warning("Retrying platform call", extra={"url": url, "status": response.status_code})
                self._sleep(attempt, response.headers.get("Retry-After"))
                attempt += 1
                continue
            return response

    def get_json(self, url: str, params: dict[str, Any] | None = None,
                 headers: dict[str, str] | None = None) -> dict[str, Any]:
        response = self.request("GET", url, params=params, headers=headers)
        return self._parse(response, url)

    def post_json(self, url: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        response = self.request("POST", url, data=data)
        return self._parse(response, url)

    def probe_status(self, url: str) -> int | None:
        """Return the HTTP status without following redirects (None on network error)."""
        try:
            return self._client.request("HEAD", url, follow_redirects=False).status_code
        except httpx.HTTPError:
            return None

    def _sleep(self, attempt: int, retry_after: str | None = None) -> None:
        delay = self._backoff * (2**attempt)
        if retry_after and retry_after.isdigit():
            delay = max(delay, min(float(retry_after), 30.0))
        time.sleep(delay)

    @staticmethod
    def _parse(response: httpx.Response, url: str) -> dict[str, Any]:
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.is_success:
            return body if isinstance(body, dict) else {"data": body}

        error = body.get("error") if isinstance(body, dict) else None
        message = f"Platform request failed with HTTP {response.status_code}"
        code = None
        if isinstance(error, dict):
            message = error.get("message", message)
            code = error.get("code")
        elif isinstance(error, str):
            message = body.get("error_description", error)

        is_auth = response.status_code == 401 or code in META_AUTH_ERROR_CODES or error == "invalid_grant"
        exc_cls = PlatformAuthError if is_auth else PlatformAPIError
        raise exc_cls(message, status=response.status_code, details={"url": url.split("?")[0], "code": code})
