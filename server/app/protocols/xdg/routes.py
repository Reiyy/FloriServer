from __future__ import annotations

import html
from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.responses import HTMLResponse

from app.protocols.common import resolve_sdk_section
from app.protocols.leancloud.deps import get_container
from app.services.container import ServiceContainer
from app.services.save_helpers import resolve_display_name


router = APIRouter(tags=["XDG SDK"])


def _xdg_ok(data: Any = None) -> dict[str, Any]:
    return {"code": 200, "msg": "ok", "detail": "", "data": data}


def _xdg_section(container: ServiceContainer, section_key: str) -> dict[str, Any]:
    return resolve_sdk_section(
        container,
        container.resources.xdg_presets.model_dump(),
        "xdg_config",
        section_key,
    )


def _resolve_active_user(
    container: ServiceContainer,
    payload: dict[str, Any] | None = None,
    fallback_uid: str | None = None,
) -> dict[str, Any] | None:
    req = payload or {}
    req_uid = req.get("uid") or req.get("userId")
    req_short = req.get("appRoleId")
    return container.auth_service.resolve_active_or_bound_user(
        xdg_uid=str(req_uid) if req_uid is not None else None,
        short_id=str(req_short) if req_short is not None else None,
        fallback_xdg_uid=str(fallback_uid) if fallback_uid is not None else None,
    )


def _active_xdg_profile(container: ServiceContainer, payload: dict[str, Any]) -> dict[str, Any]:
    info = _xdg_section(container, "account_info")
    data = dict(info.get("data") or {})

    user = _resolve_active_user(container, payload, fallback_uid=data.get("userId"))
    if user is not None:
        if user.get("xdg_uid"):
            data["userId"] = user["xdg_uid"]
        save_row = container.cloudsave_repo.get_by_user_id(user["object_id"])
        cloud_save = save_row.get("cloudSave") if isinstance(save_row, dict) else None
        resolved_name = resolve_display_name(user, cloud_save, default_name="")
        if resolved_name:
            data["username"] = resolved_name
            data["nickName"] = resolved_name
        if user.get("short_id"):
            data["userCode"] = user["short_id"]
    info["code"] = 200
    info["msg"] = "ok"
    info["detail"] = ""
    info["data"] = data
    return info


@router.get("/api/init/v1/config")
async def get_init_config(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return _xdg_section(container, "init_config")


@router.get("/myloc2")
async def get_ip_region(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    """Return XDGRegionInfo expected by IpApiService (ip.xindong.com)."""
    return _xdg_section(container, "ip_region")


@router.get("/api/init/v2/agreement")
async def get_init_agreement(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return _xdg_section(container, "init_agreement")


@router.post("/api/account/v1/agreement/confirm")
async def confirm_agreement(
    body: dict[str, Any] = Body(default_factory=dict),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    """Return AgreementConfirmResult expected by AgreementManager.uploadAgreementConfirm()."""
    version = str(body.get("agreementVersion") or "").strip()
    if not version:
        init_agr = _xdg_section(container, "init_agreement")
        version = str((init_agr.get("data") or {}).get("agreementVersion") or "1.0.5").strip() or "1.0.5"
    return _xdg_ok({"isSuccess": True, "agreementVersion": version})


@router.post("/api/config/v1/device/set")
async def set_device_config(
    body: dict[str, Any] = Body(default_factory=dict),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return _xdg_section(container, "device_set")


@router.get("/api/account/v2/info")
async def get_account_info(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return _active_xdg_profile(container, {})


@router.get("/api/account/v1/bind/list")
async def get_bind_list(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return _xdg_section(container, "bind_list")


@router.post("/api/login/v1/token/refresh")
async def refresh_login_token(
    body: dict[str, Any] = Body(default_factory=dict),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return _xdg_section(container, "token_refresh")


@router.post("/api/login/v1/syn")
async def sync_xdg_login(
    body: dict[str, Any] = Body(default_factory=dict),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    """Return TapSessionToken expected by AccountApi.getTapSessionToken()."""
    user = _resolve_active_user(container, body)
    return _xdg_ok({"sessionToken": user["session_token"] if user else ""})


@router.post("/api/login/v1/union")
async def union_login(
    body: dict[str, Any] = Body(default_factory=dict),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    """Return XDAccessToken expected by AccountApi.unionLogin()."""
    union_defaults = _xdg_section(container, "union_login_defaults")
    user = _resolve_active_user(container, body)
    xdg_auth = ((user or {}).get("auth_data") or {}).get("xdg") or {}
    raw_stored = str(xdg_auth.get("access_token") or "").strip()
    stored_parts = raw_stored.split(" ", 1) if raw_stored else []
    stored_kid = stored_parts[0] if stored_parts else ""
    stored_mac = stored_parts[1].strip() if len(stored_parts) > 1 else ""

    mac_key = str(body.get("secret") or stored_mac or union_defaults.get("default_mac_key", "local-xd-mac-key")).strip()
    raw_body_token = str(body.get("token") or "").strip()
    body_kid = raw_body_token.split(" ", 1)[0] if raw_body_token else ""
    kid = stored_kid or body_kid or str(union_defaults.get("default_kid", "local-xd-kid-token"))
    if mac_key:
        suffix = f"+{mac_key}"
        while len(kid) > len(suffix) and kid.endswith(suffix):
            kid = kid[: -len(suffix)]
    return _xdg_ok(
        {
            "kid": kid,
            "macKey": mac_key,
            "macAlgorithm": str(union_defaults.get("mac_algorithm", "hmac-sha-1")),
            "tokenType": str(union_defaults.get("token_type", "mac")),
            "expireIn": int(union_defaults.get("expire_in", 2592000)),
            "expired": False,
        }
    )


@router.get("/order/v1/user/repayOrders")
async def get_repay_orders(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    """Return RepayOrdersResponse expected after XDG login."""
    return _xdg_section(container, "repay_orders")


@router.get("/payment/product/v1/query/game/skus")
@router.get("/payment/product/v2/query/game/skus")
async def query_game_product_skus(
    skus: str = Query(default=""),
    region: str | None = Query(default="CN"),
    user_id: str | None = Query(default=None, alias="userId"),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    """Return XDG ProductSkuInfo list for CN IAP gem packs."""
    sku_list = [part.strip() for part in skus.split(",") if part.strip()]
    return _xdg_ok(container.economy_service.query_game_skus(sku_list, region=region, user_identifier=user_id))


@router.post("/trade/v1/client/createOrder")
async def create_payment_order(
    request: Request,
    body: dict[str, Any] = Body(default_factory=dict),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    """Create a local simulated XDG payment order (CheckPayResult)."""
    user = _resolve_active_user(container, body)
    if user is None:
        return {"code": 404, "msg": "User not found", "detail": "", "data": None}
    req_host = (request.headers.get("host") or "").strip()
    base_url_override: str | None = None
    if (
        container.settings.host in ("0.0.0.0", "::", "")
        and req_host
        and not req_host.startswith("testserver")
    ):
        base_url_override = f"{request.url.scheme}://{req_host}"
    product_id = str(body.get("productId") or "").strip()
    result = container.economy_service.create_recharge_order(
        user=user,
        product_id=product_id,
        out_trade_no=str(body.get("outTradeNo") or ""),
        price=body.get("price"),
        currency=body.get("currency"),
        channel_type=int(body["channelType"]) if body.get("channelType") is not None else None,
        xdg_uid=str(body.get("userId") or user.get("xdg_uid") or ""),
        base_url_override=base_url_override,
    )
    return _xdg_ok(result)


@router.get("/pay/mock/{trade_no}", response_class=HTMLResponse)
async def render_mock_payment_page(
    trade_no: str,
    complete: bool = Query(default=False),
    container: ServiceContainer = Depends(get_container),
) -> HTMLResponse:
    """Serve a local simulated payment confirmation page for XDG payUrl WebViews."""
    order = container.economy_service.get_order(trade_no)
    if order is None:
        return HTMLResponse(
            content="<!doctype html><html><body><h3>Order not found</h3></body></html>",
            status_code=404,
        )
    if complete and order.get("status") == "pending":
        container.economy_service.complete_recharge_order(trade_no)
        order = container.economy_service.get_order(trade_no) or order

    safe_trade = html.escape(str(order.get("trade_no") or trade_no))
    safe_prod = html.escape(str(order.get("product_id") or ""))
    safe_status = html.escape(str(order.get("status") or "pending"))
    gems = int(order.get("gems_amount") or 0)
    price_yuan = f"{int(order.get('price_cents') or 0) / 100:.2f}"
    body_html = (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>FloriServer Mock Pay - {safe_trade}</title>"
        "<style>body{font-family:sans-serif;background:#0f172a;color:#e2e8f0;padding:24px;}"
        ".card{max-width:420px;margin:24px auto;padding:20px;border-radius:12px;background:#1e293b;border:1px solid #334155;}"
        ".btn{display:inline-block;margin-top:14px;padding:10px 18px;border-radius:8px;background:#38bdf8;color:#082f49;text-decoration:none;font-weight:700;}"
        "</style></head><body><div class='card'>"
        "<h2>本地模拟充值</h2>"
        f"<p>订单号：<code>{safe_trade}</code></p>"
        f"<p>商品：{safe_prod}（{gems} 星钻 / ¥{price_yuan}）</p>"
        f"<p>状态：<strong>{safe_status}</strong></p>"
        + (
            f"<a class='btn' href='/pay/mock/{safe_trade}?complete=1'>确认完成支付</a>"
            if safe_status == "pending"
            else "<p>已完成，游戏轮询会自动发放星钻。</p>"
        )
        + "</div></body></html>"
    )
    return HTMLResponse(content=body_html, status_code=200)


@router.get("/order/v1/web/{app_id}/{trade_no}")
async def query_scan_qr_order_status(
    app_id: str,
    trade_no: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    """Complete a local QR scan recharge order on poll and credit paid gems."""
    return _xdg_ok(container.economy_service.complete_recharge_order(trade_no))


@router.post("/callback/v1/client/pay/notify")
async def upload_pay_certificate() -> dict[str, Any]:
    """Acknowledge client pay certificate upload."""
    return _xdg_ok({"isSuccess": True})


@router.post("/payment/config/v1/google/thirdParty")
async def check_google_third_party() -> dict[str, Any]:
    """Return disabled Google third-party web pay URL in local CN mode."""
    return _xdg_ok({"url": ""})
