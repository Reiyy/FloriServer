from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import extract_admin_token, get_container
from app.core.admin_auth import ADMIN_SESSION_COOKIE_NAME, ADMIN_SESSION_TTL_SECONDS
from app.schemas.admin import AdminAuthStatusOut, AdminLoginIn
from app.services.container import ServiceContainer


router = APIRouter(prefix="/auth", tags=["Admin Auth"])


@router.get("/status", response_model=AdminAuthStatusOut)
def get_auth_status(
    request: Request,
    container: ServiceContainer = Depends(get_container),
) -> AdminAuthStatusOut:
    token = extract_admin_token(request)
    return AdminAuthStatusOut(
        authenticated=container.admin_auth.verify_token(token),
        app_name=container.settings.app_name,
    )


@router.post("/login")
def admin_login(
    body: AdminLoginIn,
    request: Request,
    response: Response,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, object]:
    client_ip = request.client.host if request.client else "unknown"
    token = container.admin_auth.login(body.password, client_ip=client_ip)
    response.set_cookie(
        key=ADMIN_SESSION_COOKIE_NAME,
        value=token,
        max_age=ADMIN_SESSION_TTL_SECONDS,
        path="/admin",
        httponly=True,
        samesite="lax",
        secure=(request.url.scheme == "https"),
    )
    return {
        "authenticated": True,
        "expires_in": ADMIN_SESSION_TTL_SECONDS,
    }


@router.post("/logout")
def admin_logout(
    request: Request,
    response: Response,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, bool]:
    token = extract_admin_token(request)
    container.admin_auth.revoke_token(token)
    response.delete_cookie(
        key=ADMIN_SESSION_COOKIE_NAME,
        path="/admin",
        httponly=True,
        samesite="lax",
    )
    return {"authenticated": False}
