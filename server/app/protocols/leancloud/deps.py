from __future__ import annotations

from typing import Any

from fastapi import Header, Request

from app.core.crypto import verify_lc_sign
from app.protocols.leancloud.errors import LeanCloudError
from app.services.container import ServiceContainer
from app.services.errors import ApiErrorCode


def get_container(request: Request) -> ServiceContainer:
    return request.app.state.container


def verify_leancloud_headers(
    request: Request,
    x_lc_sign: str | None = Header(default=None, alias="X-LC-Sign"),
) -> None:
    container = get_container(request)
    if container.settings.strict_lc_sign and not verify_lc_sign(x_lc_sign, container.settings.lc_app_key):
        raise LeanCloudError("Invalid X-LC-Sign", lc_code=401, api_code=ApiErrorCode.UNAUTHORIZED, status_code=401)


def get_optional_user(
    request: Request,
    x_lc_session: str | None = Header(default=None, alias="X-LC-Session"),
) -> dict[str, Any] | None:
    container = get_container(request)
    if not x_lc_session:
        return None
    return container.user_repo.get_by_session_token(x_lc_session)


def get_current_user(
    request: Request,
    x_lc_session: str | None = Header(default=None, alias="X-LC-Session"),
) -> dict[str, Any]:
    container = get_container(request)
    return container.auth_service.get_by_session_token(x_lc_session)
