from __future__ import annotations

from fastapi import Depends, HTTPException, Request

from app.core.admin_auth import ADMIN_SESSION_COOKIE_NAME
from app.services.container import ServiceContainer


def get_container(request: Request) -> ServiceContainer:
    return request.app.state.container


def extract_admin_token(request: Request) -> str | None:
    auth_header = (request.headers.get("authorization") or "").strip()
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    header_token = (request.headers.get("x-admin-token") or "").strip()
    if header_token:
        return header_token
    cookie_token = (request.cookies.get(ADMIN_SESSION_COOKIE_NAME) or "").strip()
    return cookie_token or None


def require_admin_auth(
    request: Request,
    container: ServiceContainer = Depends(get_container),
) -> None:
    token = extract_admin_token(request)
    if not container.admin_auth.verify_token(token):
        raise HTTPException(status_code=401, detail="未登录或登录状态已失效，请重新输入管理密码")
