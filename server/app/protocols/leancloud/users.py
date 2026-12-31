from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Header

from app.protocols.leancloud.deps import get_container, get_current_user, verify_leancloud_headers
from app.protocols.leancloud.errors import LeanCloudError
from app.protocols.leancloud.schemas import LoginWithAuthDataRequest
from app.services.container import ServiceContainer
from app.services.errors import ApiErrorCode


router = APIRouter(prefix="/1.1", tags=["LeanCloud Users"], dependencies=[Depends(verify_leancloud_headers)])


@router.post("/users")
async def login_or_signup(
    body: LoginWithAuthDataRequest,
    x_lc_session: str | None = Header(default=None, alias="X-LC-Session"),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    user = container.auth_service.login_with_auth_data(body.authData, incoming_session=x_lc_session)
    return container.auth_service.serialize_leancloud_user(user)


@router.get("/users/me")
async def get_current_user_me(
    current_user: dict[str, Any] = Depends(get_current_user),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.auth_service.serialize_leancloud_user(current_user)


@router.get("/users/{object_id}")
async def get_user_by_id(
    object_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    if object_id != current_user["object_id"]:
        target = container.user_repo.get_by_object_id(object_id)
        if not target:
            raise LeanCloudError("User not found", lc_code=211, api_code=ApiErrorCode.UNAUTHORIZED, status_code=404)
        return container.auth_service.serialize_leancloud_user(target)
    return container.auth_service.serialize_leancloud_user(current_user)


@router.put("/users/{object_id}")
async def update_user_fields(
    object_id: str,
    body: dict[str, Any] = Body(default_factory=dict),
    current_user: dict[str, Any] = Depends(get_current_user),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    if object_id != current_user["object_id"]:
        raise LeanCloudError("Forbidden", lc_code=403, status_code=403)
    saved = container.auth_service.update_user_fields(current_user, body)
    return {"objectId": saved["object_id"], "updatedAt": saved["updated_at"]}
