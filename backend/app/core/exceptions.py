from typing import Any


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str = "An unexpected error occurred", details: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class BadRequestError(AppError):
    status_code = 400
    code = "bad_request"


class AuthenticationError(AppError):
    status_code = 401
    code = "authentication_failed"


class PermissionDeniedError(AppError):
    status_code = 403
    code = "permission_denied"


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class ExternalServiceError(AppError):
    status_code = 502
    code = "external_service_error"


class PlatformAPIError(ExternalServiceError):
    code = "platform_api_error"

    def __init__(self, message: str, status: int | None = None, details: Any = None) -> None:
        super().__init__(message, details)
        self.status = status


class PlatformAuthError(PlatformAPIError):
    """Raised when a platform rejects credentials (expired/revoked token)."""

    code = "platform_auth_error"
