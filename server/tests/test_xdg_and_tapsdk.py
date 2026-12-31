from __future__ import annotations

from fastapi.testclient import TestClient


def test_xdg_endpoints(client: TestClient, primary_user: dict[str, object]) -> None:
    expected_uid = str(primary_user["xdg_uid"])
    r_cfg = client.get("/api/init/v1/config")
    assert r_cfg.status_code == 200
    assert r_cfg.json()["code"] == 200
    assert r_cfg.json()["data"]["configs"]["appId"] == 2076001
    assert r_cfg.json()["data"]["configs"]["androidPaymentMethodConfig"][0]["channelType"] == 21

    r_loc = client.get("/myloc2")
    assert r_loc.status_code == 200
    assert r_loc.json()["country_code"] == "CN"
    assert r_loc.json()["timeZone"] == "Asia/Shanghai"

    r_agr = client.get("/api/init/v2/agreement")
    assert r_agr.status_code == 200
    agr_version = r_agr.json()["data"]["agreementVersion"]
    assert agr_version

    r_confirm = client.post("/api/account/v1/agreement/confirm", json={"agreementVersion": "1.0.5"})
    assert r_confirm.status_code == 200
    assert r_confirm.json()["data"] == {"isSuccess": True, "agreementVersion": "1.0.5"}

    r_confirm_fallback = client.post("/api/account/v1/agreement/confirm", json={})
    assert r_confirm_fallback.status_code == 200
    assert r_confirm_fallback.json()["data"] == {"isSuccess": True, "agreementVersion": agr_version}

    r_dev = client.post("/api/config/v1/device/set", json={"deviceId": "dev-1"})
    assert r_dev.status_code == 200
    assert r_dev.json()["data"] is True

    r_info = client.get("/api/account/v2/info")
    assert r_info.status_code == 200
    assert r_info.json()["data"]["userId"] == expected_uid

    r_bind = client.get("/api/account/v1/bind/list")
    assert r_bind.status_code == 200
    assert isinstance(r_bind.json()["data"], list)

    r_ref = client.post("/api/login/v1/token/refresh", json={})
    assert r_ref.status_code == 200
    assert r_ref.json()["data"]["isUpdated"] is False

    r_syn = client.post("/api/login/v1/syn", json={"uid": expected_uid})
    assert r_syn.status_code == 200
    assert r_syn.json()["code"] == 200
    assert r_syn.json()["data"]["sessionToken"]

    r_union = client.post("/api/login/v1/union", json={"token": "tap-tok", "secret": "tap-sec", "type": 5})
    assert r_union.status_code == 200
    union_data = r_union.json()["data"]
    assert union_data["kid"]
    assert union_data["macKey"] == "tap-sec"
    assert union_data["tokenType"] == "mac"
    assert union_data["expired"] is False

    r_repay = client.get("/order/v1/user/repayOrders", params={"userId": expected_uid})
    assert r_repay.status_code == 200
    assert r_repay.json()["data"]["list"] == []


def test_tapsdk_and_dreamengine_endpoints(client: TestClient, primary_user: dict[str, object]) -> None:
    r_oauth = client.post("/oauth2/v1/token", json={})
    assert r_oauth.status_code == 200
    assert r_oauth.json()["success"] is True
    assert isinstance(r_oauth.json()["now"], int)

    r_rn = client.get("/real-name/v2/get-global-config")
    assert r_rn.status_code == 200
    assert r_rn.json()["data"]["manual_auth_enable"] is True

    r_aa_tap = client.get("/real-name/v2/anti-addiction-token-taptap")
    assert r_aa_tap.status_code == 200
    assert r_aa_tap.json()["data"]["status"] == "pass"
    assert r_aa_tap.json()["data"]["anti_addiction_token"]

    r_aa_man = client.post("/real-name/v2/anti-addiction-token-manual", json={"id_card": "11010120000101001X", "name": "Test"})
    assert r_aa_man.status_code == 200
    assert r_aa_man.json()["data"]["status"] == "pass"

    r_pay = client.get("/anti-addiction/v2/payable", params={"amount": 100})
    assert r_pay.status_code == 200
    assert r_pay.json()["data"]["allow"] is True

    r_aa = client.get("/anti-addiction/v2/get-config-by-token")
    assert r_aa.status_code == 200
    assert r_aa.json()["data"]["real_name"]["is_adult"] is True

    r_hb = client.post("/anti-addiction/v2/heartbeat", json={})
    assert r_hb.status_code == 200
    assert r_hb.json()["data"]["remain_time"] == 9999

    r_status = client.get("/status")
    assert r_status.status_code == 200
    assert r_status.json()["success"] is True

    r_rec = client.post(
        "/putrecords/tds/tapsdk",
        content=b"\xf5m\n\xf2\xff",
        headers={"Content-Type": "application/x-protobuf"},
    )
    assert r_rec.status_code == 200
    assert r_rec.json()["success"] is True

    r_prof = client.get("/account/profile/v1", params={"client_id": "FTGgtd8jIDSwEbUyEf"})
    assert r_prof.status_code == 200
    assert r_prof.json()["success"] is True
    assert r_prof.json()["data"]["name"]

    r_val = client.post(
        "/v1/user/validateSessionToken",
        json={"sessionToken": primary_user["session_token"]},
    )
    assert r_val.status_code == 200
    assert r_val.json()["valid"] is True
    assert r_val.json()["userId"] == primary_user["object_id"]


def test_billboard_and_telemetry_endpoints(client: TestClient) -> None:
    r_pat = client.get("/billboard/rest-api/v1/pattern/detail-all")
    assert r_pat.status_code == 200
    assert r_pat.json()["success"] is True

    r_dot = client.post("/billboard/rest-api/v1/dot/read", json={})
    assert r_dot.status_code == 200
    assert r_dot.json()["success"] is True

    r_submit = client.post("/billboard/rest-api/v1/dot/submit", json={"read_all": 1})
    assert r_submit.status_code == 200
    assert r_submit.json()["success"] is True
    assert r_submit.json()["data"]["msg"] == "ok"

    r_act = client.post("/billboard/rest-api/v1/announcement/list", json={"template": "activity"})
    assert r_act.status_code == 200
    assert isinstance(r_act.json()["data"]["list"], list)

    r_game = client.post("/billboard/rest-api/v1/announcement/list", json={"template": "navigate"})
    assert r_game.status_code == 200
    game_list = r_game.json()["data"]["list"]
    assert len(game_list) >= 1
    first_id = int(game_list[0]["id"])

    r_det = client.get("/billboard/rest-api/v1/announcement/detail", params={"id": first_id})
    assert r_det.status_code == 200
    assert r_det.json()["data"]["id"] == first_id
    assert r_det.json()["data"]["content"]

    r_web = client.get("/webapp/FTGgtd8jIDSwEbUyEf")
    assert r_web.status_code == 200
    assert "FTGgtd8jIDSwEbUyEf" in r_web.text

    r_web_sub = client.get(f"/webapp/FTGgtd8jIDSwEbUyEf/game/{first_id}")
    assert r_web_sub.status_code == 200
    assert "FTGgtd8jIDSwEbUyEf" in r_web_sub.text

    assert client.get("/webapp/favicon.ico").status_code == 204

    assert client.post("/v2/event", json={"event": "boot"}).status_code == 200
    assert client.post("/ve/event", json={"event": "boot"}).status_code == 200
    assert client.get("/logstores/tapsdk/track").status_code == 200
    assert client.post("/api/12345/envelope/", json={}).status_code == 200


def test_proxypin_absolute_uri_normalization(client: TestClient) -> None:
    r = client.get("/http://127.0.0.1:8080/api/init/v1/config")
    assert r.status_code == 200
    assert r.json()["data"]["configs"]["appId"] == 2076001


def test_xdg_payment_recharge_and_purchase_flow(
    client: TestClient, auth_headers: dict[str, str], primary_user: dict[str, object]
) -> None:
    before_paid = int(primary_user["gem_paid"])
    before_total = int(primary_user["gem_free"]) + before_paid

    # Anti-addiction payable records price for dynamic SKU lookup
    r_payable = client.get(
        "/anti-addiction/v2/payable",
        params={"amount": 11800, "user_identifier": primary_user["xdg_uid"]},
    )
    assert r_payable.status_code == 200
    assert r_payable.json()["data"]["allow"] is True

    r_sku_v1 = client.get(
        "/payment/product/v1/query/game/skus",
        params={"skus": "rotaeno.cn.credits.2080", "region": "CN"},
    )
    assert r_sku_v1.status_code == 200
    sku_list = r_sku_v1.json()["data"]
    assert len(sku_list) == 1
    assert sku_list[0]["productSkuCode"] == "rotaeno.cn.credits.2080"
    assert sku_list[0]["salePrice"] == "118.00"
    assert sku_list[0]["currency"] == "CNY"

    r_sku_v2 = client.get(
        "/payment/product/v2/query/game/skus",
        params={"skus": "rotaeno.cn.credits.60,rotaeno.cn.credits.2080"},
    )
    assert r_sku_v2.status_code == 200
    assert len(r_sku_v2.json()["data"]) == 2

    # Create order & poll status (idempotent single credit)
    r_order = client.post(
        "/trade/v1/client/createOrder",
        json={
            "userId": primary_user["xdg_uid"],
            "appRoleId": primary_user["short_id"],
            "productId": "rotaeno.cn.credits.2080",
            "outTradeNo": "game-ord-001",
            "channelType": 21,
            "paymentType": 3,
            "currency": "CNY",
            "price": "118.00",
        },
    )
    assert r_order.status_code == 200
    order_data = r_order.json()["data"]
    trade_no = order_data["tradeNo"]
    assert order_data["payUrl"]
    assert order_data["pollingTime"] >= 1

    r_poll_1 = client.get(f"/order/v1/web/2076001/{trade_no}")
    assert r_poll_1.status_code == 200
    assert r_poll_1.json()["data"]["orderStatus"] == 0

    # Polling a second time must not double-credit gems
    r_poll_2 = client.get(f"/order/v1/web/2076001/{trade_no}")
    assert r_poll_2.status_code == 200
    assert r_poll_2.json()["data"]["orderStatus"] == 0

    r_me = client.get("/1.1/users/me", headers=auth_headers)
    assert r_me.status_code == 200
    assert r_me.json()["mirrorPaidGemAmount"] == before_paid + 2080
    assert r_me.json()["mirrorGemAmount"] == before_total + 2080

    r_cls_user = client.get(f"/1.1/classes/_User/{primary_user['object_id']}", headers=auth_headers)
    assert r_cls_user.status_code == 200
    assert r_cls_user.json()["mirrorGemAmount"] == before_total + 2080

    listings = client.get("/admin/api/v1/catalog/listings").json()["items"]
    owned = set(r_me.json()["mirrorInventoryItemSids"])
    candidate = next(
        (
            x
            for x in listings
            if x["item"]["sid"] not in owned
            and 0 < int(x.get("currentPrice", x.get("basePrice", 0))) <= 2080
        ),
        None,
    )
    assert candidate is not None
    target_sid = candidate["item"]["sid"]
    target_price = int(candidate.get("currentPrice", candidate.get("basePrice", 0)))

    r_buy = client.post(
        "/1.1/call/PurchaseItem",
        json={"ItemSid": target_sid, "TryPurchasePrice": target_price},
        headers=auth_headers,
    )
    assert r_buy.status_code == 200
    assert r_buy.json()["result"]["item"]["sid"] == target_sid

    r_me_after = client.get("/1.1/users/me", headers=auth_headers)
    assert r_me_after.json()["mirrorGemAmount"] == before_total + 2080 - target_price
    assert target_sid in r_me_after.json()["mirrorInventoryItemSids"]

    r_notify = client.post("/callback/v1/client/pay/notify", json={"tradeNo": trade_no})
    assert r_notify.status_code == 200
    assert r_notify.json()["data"]["isSuccess"] is True


def test_xdg_union_login_preserves_kid_without_mac_growth(
    client: TestClient,
    primary_user: dict[str, object],
    auth_headers: dict[str, str],
) -> None:
    uid = str(primary_user["xdg_uid"])
    clean_kid = "base64+kid/part=="
    mac_key = "local-tap-mac-secret"

    # Client stores XDG authData.xdg.access_token as "<kid> <mac_key>"
    r_login = client.post(
        "/1.1/users",
        json={"authData": {"xdg": {"uid": uid, "access_token": f"{clean_kid} {mac_key}"}}},
        headers=auth_headers,
    )
    assert r_login.status_code == 200

    r_union_1 = client.post("/api/login/v1/union", json={"uid": uid, "secret": mac_key, "type": 5})
    assert r_union_1.status_code == 200
    assert r_union_1.json()["data"]["kid"] == clean_kid
    assert r_union_1.json()["data"]["macKey"] == mac_key

    # Legacy rows already corrupted by "+<mac_key>" concatenation must also clean back to <kid>
    r_legacy = client.post(
        "/1.1/users",
        json={
            "authData": {
                "xdg": {"uid": uid, "access_token": f"{clean_kid}+{mac_key}+{mac_key} {mac_key}"}
            }
        },
        headers=auth_headers,
    )
    assert r_legacy.status_code == 200

    r_union_2 = client.post("/api/login/v1/union", json={"uid": uid, "secret": mac_key, "type": 5})
    assert r_union_2.status_code == 200
    assert r_union_2.json()["data"]["kid"] == clean_kid
    assert r_union_2.json()["data"]["macKey"] == mac_key
