"""Authentication endpoints for the single-operator session."""

import logging

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.auth import (
    SessionInfo,
    clear_session_cookie,
    client_source_address,
    login_rate_limiter,
    operator_credentials,
    require_session,
    session_manager,
    set_session_cookie,
)
from app.core.config import settings

logger = logging.getLogger("app.auth")
router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class OperatorResponse(BaseModel):
    username: str


@router.post("/login", response_model=OperatorResponse)
@router.post("/login/", response_model=OperatorResponse, include_in_schema=False)
async def login(payload: LoginRequest, request: Request, response: Response) -> Response | OperatorResponse:
    if not operator_credentials.is_configured:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "Operator password is not configured."},
        )

    source = client_source_address(request)
    retry_after = login_rate_limiter.retry_after(source)
    if retry_after > 0:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": f"Too many failed login attempts. Try again in {retry_after} seconds."},
            headers={"Retry-After": str(retry_after)},
        )

    if not operator_credentials.verify(payload.username, payload.password, settings.OPERATOR_USERNAME):
        lockout = login_rate_limiter.record_failure(source)
        if lockout > 0:
            logger.warning("Login locked out for source %s after repeated failed attempts", source)
        else:
            logger.warning("Failed login attempt from source %s", source)
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": "Invalid username or password."},
        )

    login_rate_limiter.record_success(source)
    token = session_manager.create_token(
        settings.OPERATOR_USERNAME,
        settings.SECRET_KEY,
        settings.SESSION_TTL_SECONDS,
    )
    set_session_cookie(response, token, request)
    logger.info("Operator logged in from source %s", source)
    return OperatorResponse(username=settings.OPERATOR_USERNAME)


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    session: SessionInfo = Depends(require_session),
) -> dict[str, str]:
    session_manager.revoke(session)
    clear_session_cookie(response, request)
    logger.info("Operator logged out from source %s", client_source_address(request))
    return {"detail": "Logged out."}


@router.get("/me", response_model=OperatorResponse)
async def current_operator(session: SessionInfo = Depends(require_session)) -> OperatorResponse:
    return OperatorResponse(username=session.username)
