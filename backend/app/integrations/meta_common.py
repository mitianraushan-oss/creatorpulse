import logging
from datetime import UTC, datetime
from typing import Any

from app.core.config import get_settings
from app.core.exceptions import PlatformAPIError, PlatformAuthError
from app.integrations.http import ApiHttpClient

logger = logging.getLogger(__name__)


def parse_meta_time(value: str) -> datetime:
    # Meta returns e.g. "2024-05-01T12:00:00+0000".
    if value.endswith("+0000"):
        value = value[:-5] + "+00:00"
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def _metric_value(entry: dict[str, Any]) -> Any:
    if "total_value" in entry:
        return entry["total_value"].get("value")
    values = entry.get("values") or []
    return values[-1].get("value") if values else None


class MetaGraphClient:
    """Shared helpers for the Instagram and Facebook Graph APIs."""

    def __init__(self, http: ApiHttpClient, graph_version: str | None = None) -> None:
        self.http = http
        self.base = f"https://graph.facebook.com/{graph_version or get_settings().meta_graph_version}"

    def get(self, path: str, token: str, **params: Any) -> dict[str, Any]:
        return self.http.get_json(f"{self.base}/{path.lstrip('/')}", params={**params, "access_token": token})

    def list_pages(self, user_token: str) -> list[dict[str, Any]]:
        data = self.get(
            "me/accounts",
            user_token,
            fields=(
                "id,name,access_token,fan_count,followers_count,picture{url},"
                "instagram_business_account{id,username,name,profile_picture_url,followers_count}"
            ),
            limit=100,
        )
        return data.get("data", [])

    def insights(self, object_id: str, token: str, metrics: list[str], edge: str = "insights") -> dict[str, Any]:
        """Fetch metrics; on failure, retry one metric at a time so unsupported metrics don't sink the rest.

        Meta frequently deprecates or restricts individual metrics per media type, so partial results
        are expected and missing values are simply omitted.
        """
        try:
            return self._insights_call(object_id, token, metrics, edge)
        except PlatformAuthError:
            raise
        except PlatformAPIError:
            if len(metrics) == 1:
                return {}
        result: dict[str, Any] = {}
        for metric in metrics:
            try:
                result.update(self._insights_call(object_id, token, [metric], edge))
            except PlatformAuthError:
                raise
            except PlatformAPIError as exc:
                logger.debug("Metric unavailable", extra={"metric": metric, "error": exc.message})
        return result

    def _insights_call(self, object_id: str, token: str, metrics: list[str], edge: str) -> dict[str, Any]:
        data = self.get(f"{object_id}/{edge}", token, metric=",".join(metrics))
        return {entry["name"]: _metric_value(entry) for entry in data.get("data", []) if "name" in entry}


def as_int(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, dict):
        return sum(as_int(v) or 0 for v in value.values())
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def summary_count(obj: dict[str, Any], key: str) -> int:
    return int(((obj.get(key) or {}).get("summary") or {}).get("total_count", 0) or 0)
