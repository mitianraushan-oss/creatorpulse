from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError
from app.db.session import get_db
from app.schemas import LoginRequest, RefreshRequest, RegisterRequest, TokenResponse, UserRead
from app.services.auth import AuthService, TokenPair

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_refresh_cookie(response: Response, pair: TokenPair, settings: Settings) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=pair.refresh_token,
        max_age=settings.refresh_token_expire_days * 86400,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="strict",
        path=f"{settings.api_v1_prefix}/auth",
    )


def _to_response(pair: TokenPair) -> TokenResponse:
    return TokenResponse(
        access_token=pair.access_token, refresh_token=pair.refresh_token, expires_in=pair.expires_in
    )


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: Session = Depends(get_db)) -> UserRead:
    """Create an account. The first registered account becomes an administrator."""
    return AuthService(db).register(body.email, body.password, body.full_name)


@router.post("/login", response_model=TokenResponse)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    pair = AuthService(db).login(body.email, body.password, request.headers.get("user-agent"))
    _set_refresh_cookie(response, pair, settings)
    return _to_response(pair)


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    response: Response,
    body: RefreshRequest | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Rotate the refresh token (from body or httpOnly cookie) and issue a new access token."""
    token = (body.refresh_token if body else None) or request.cookies.get(settings.refresh_cookie_name)
    if not token:
        raise AuthenticationError("Refresh token missing")
    pair = AuthService(db).refresh(token, request.headers.get("user-agent"))
    _set_refresh_cookie(response, pair, settings)
    return _to_response(pair)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    body: RefreshRequest | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    token = (body.refresh_token if body else None) or request.cookies.get(settings.refresh_cookie_name)
    if token:
        AuthService(db).logout(token)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(settings.refresh_cookie_name, path=f"{settings.api_v1_prefix}/auth")
    return response
