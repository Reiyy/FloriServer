from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Body, Depends, Query

from app.protocols.common import resolve_sdk_section
from app.protocols.leancloud.deps import get_container
from app.schemas.common import pick_field
from app.services.container import ServiceContainer
from app.services.save_helpers import resolve_display_name


router = APIRouter(tags=["TapSDK & DreamEngine"])


def _tap_section(container: ServiceContainer, section_key: str, *, refresh_now: bool = True) -> dict[str, Any]:
    return resolve_sdk_section(
        container,
        container.resources.tapsdk_presets.model_dump(),
        "tapsdk_config",
        section_key,
        refresh_now=refresh_now,
    )


@router.post("/oauth2/v1/token")
async def oauth_token(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return _tap_section(container, "oauth_token", refresh_now=True)


@router.get("/real-name/v2/get-global-config")
async def get_real_name_global_config(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return _tap_section(container, "real_name_global_config", refresh_now=True)


@router.get("/real-name/v2/anti-addiction-token-taptap")
@router.get("/real-name/v2/anti-addiction-token")
@router.post("/real-name/v2/anti-addiction-token-manual")
async def get_real_name_anti_addiction_token(
    body: dict[str, Any] = Body(default_factory=dict),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return _tap_section(container, "real_name_token", refresh_now=True)


@router.get("/anti-addiction/v2/payable")
async def check_anti_addiction_payable(
    amount: int | None = Query(default=None),
    user_identifier: str | None = Query(default=None),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    container.economy_service.remember_payable_amount(user_identifier, amount)
    return _tap_section(container, "payable_default", refresh_now=True)


@router.post("/anti-addiction/v2/payment-submit")
async def submit_anti_addiction_payment() -> dict[str, Any]:
    return {"data": {}, "now": int(time.time()), "success": True}


@router.get("/anti-addiction/v2/get-config-by-token")
async def get_anti_addiction_config(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return _tap_section(container, "anti_addiction_config", refresh_now=True)


@router.post("/anti-addiction/v2/heartbeat")
async def anti_addiction_heartbeat(
    body: dict[str, Any] = Body(default_factory=dict),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return _tap_section(container, "anti_addiction_heartbeat", refresh_now=True)


@router.get("/status")
async def get_tapsdk_status(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return _tap_section(container, "status_default", refresh_now=True)


@router.post("/putrecords/tds/tapsdk")
async def put_tapsdk_records() -> dict[str, Any]:
    # Payload is LZ4-compressed protobuf (application/x-protobuf); ack without JSON decoding
    return {"data": {}, "now": int(time.time()), "success": True}


@router.get("/account/profile/v1")
async def get_tap_account_profile(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    user = container.auth_service.resolve_active_or_bound_user()
    xdg_account = resolve_sdk_section(
        container,
        container.resources.xdg_presets.model_dump(),
        "xdg_config",
        "account_info",
    )
    xdg_info = xdg_account.get("data") if isinstance(xdg_account.get("data"), dict) else {}

    res = _tap_section(container, "account_profile_defaults", refresh_now=True)
    # Also respect legacy config override key "account_profile" if set by admin
    tap_ov = container.liveops_repo.get_config_override("tapsdk_config")
    if isinstance(tap_ov, dict) and isinstance(tap_ov.get("account_profile"), dict):
        res = _tap_section(container, "account_profile", refresh_now=True)

    data = res.setdefault("data", {})
    if isinstance(data, dict):
        if xdg_info.get("avatar"):
            data["avatar"] = xdg_info["avatar"]
        if xdg_info.get("openId") and not data.get("openid"):
            data["openid"] = xdg_info["openId"]
        if xdg_info.get("unionId") and not data.get("unionid"):
            data["unionid"] = xdg_info["unionId"]
        if user is not None:
            save_row = container.cloudsave_repo.get_by_user_id(user["object_id"])
            cloud_save = save_row.get("cloudSave") if isinstance(save_row, dict) else None
            resolved_name = resolve_display_name(user, cloud_save, default_name="")
            if resolved_name:
                data["name"] = resolved_name
            elif xdg_info.get("nickName"):
                data["name"] = xdg_info["nickName"]
        elif xdg_info.get("nickName"):
            data["name"] = xdg_info["nickName"]
    return res


@router.post("/v1/user/validateSessionToken")
async def validate_session_token(
    body: dict[str, Any] = Body(default_factory=dict),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    token = pick_field(body, "sessionToken", "session_token")
    user = container.auth_service.resolve_active_or_bound_user(
        session_token=str(token) if token is not None else None
    )
    return {
        "success": True,
        "valid": user is not None,
        "userId": user["object_id"] if user else "",
        "xdgUid": user.get("xdg_uid") if user else "",
    }
