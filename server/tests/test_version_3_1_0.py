from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.core.clock import calculate_season_pack_ratio_price
from app.services.errors import ApiErrorCode


def _extract_err(resp_json: dict) -> dict:
    return json.loads(resp_json["error"])


def test_season_pack_ratio_price_formula_matches_client() -> None:
    assert calculate_season_pack_ratio_price(600, 6, 0) == 600
    assert calculate_season_pack_ratio_price(600, 6, 1) == 500
    assert calculate_season_pack_ratio_price(600, 6, 2) == 400
    assert calculate_season_pack_ratio_price(600, 6, 4) == 200
    assert calculate_season_pack_ratio_price(600, 6, 5) == 100
    assert calculate_season_pack_ratio_price(600, 6, 6) == 0
    # Non-multiple: (5 * 500) / (6 * 10) = 41.66 -> ceil = 42 -> 420
    assert calculate_season_pack_ratio_price(500, 6, 1) == 420
    assert calculate_season_pack_ratio_price(0, 6, 0) == 0
    assert calculate_season_pack_ratio_price(600, 0, 0) == 0


def test_310_listings_season_pack_pricing_and_purchase(
    client: TestClient, auth_headers: dict[str, str], primary_user: dict[str, object]
) -> None:
    uid = str(primary_user["object_id"])

    r_cfu0 = client.post(
        "/1.1/call/CheckForUpdatesV2",
        json={"PlatformCode": "googleplay", "ClientVersion": "3.1.0"},
        headers=auth_headers,
    )
    assert r_cfu0.status_code == 200
    res0 = r_cfu0.json()["result"]
    assert len(res0["itemListings"]) == 102

    by_sid = {entry["item"]["sid"]: entry for entry in res0["itemListings"]}
    for expected_sid in (
        "dlc-pack-main-ch2",
        "dlc-pack-main-ch4",
        "dlc-character-hoppe_lakeside",
        "dlc-single-hanatachi-ni-kibou-wo",
        "dlc-single-synthesis",
        "dlc-pack-season-s0",
        "dlc-pack-collab-sano",
        "dlc-single-king",
    ):
        assert expected_sid in by_sid

    s0_item = by_sid["dlc-pack-season-s0"]
    assert s0_item["item"]["typeString"] == "SeasonPack"
    assert s0_item["item"]["typeEnum"] == 2
    assert s0_item["item"]["hasSeasonPackSidPrefix"] is True
    assert s0_item["item"]["seasonId"] == "s0"
    assert s0_item["item"]["totalSongCount"] == 6
    assert s0_item["seasonPackPricingData"] == {
        "totalSongCount": 6,
        "ownedSongCount": 0,
        "isFullyOwnedBySeason": False,
    }
    assert s0_item["currentPrice"] == 600

    for gid in ("s0", "e1:catchup", "d2:catchup", "e3:catchup"):
        r_g = client.post(
            "/1.1/call/ReportSeasonLevelGrant",
            json={"SeasonId": "s0", "LevelGrantId": gid, "SeasonTokenCost": 600},
            headers=auth_headers,
        )
        assert r_g.status_code == 200
    r_s1 = client.post(
        "/1.1/call/ReportSeasonLevelGrant",
        json={"SeasonId": "s1", "LevelGrantId": "s1", "SeasonTokenCost": 600},
        headers=auth_headers,
    )
    assert r_s1.status_code == 200
    s1_online = r_s1.json()["result"]["allSeasonOnlineData"]
    assert s1_online["seasonDataById"]["s0"]["onlineSpentSeasonToken"] == 2400
    assert s1_online["seasonDataById"]["s1"]["onlineSpentSeasonToken"] == 600
    assert s1_online["totalOnlineSpentSeasonToken"] == 3000

    # CheckForUpdatesV2 now reflects 4/6 owned -> pro-rata price = 200
    r_cfu1 = client.post(
        "/1.1/call/CheckForUpdatesV2",
        json={"PlatformCode": "googleplay", "ClientVersion": "3.1.0"},
        headers=auth_headers,
    )
    assert r_cfu1.status_code == 200
    res1 = r_cfu1.json()["result"]
    s0_after = next(e for e in res1["itemListings"] if e["item"]["sid"] == "dlc-pack-season-s0")
    assert s0_after["seasonPackPricingData"] == {
        "totalSongCount": 6,
        "ownedSongCount": 4,
        "isFullyOwnedBySeason": False,
    }
    assert s0_after["currentPrice"] == 200
    assert res1["allSeasonOnlineData"]["seasonDataById"]["s1"]["onlineSpentSeasonToken"] == 600

    # Stale full price 600 must be rejected; ratio price 200 succeeds
    client.patch(f"/admin/api/v1/users/{uid}", json={"gem_free": 1000})
    r_bad = client.post(
        "/1.1/call/PurchaseItem",
        json={"ItemSid": "dlc-pack-season-s0", "TryPurchasePrice": 600},
        headers=auth_headers,
    )
    assert r_bad.status_code == 400
    assert _extract_err(r_bad.json())["code"] == int(ApiErrorCode.ITEM_PRICE_CHANGED)

    r_ok = client.post(
        "/1.1/call/PurchaseItem",
        json={"ItemSid": "dlc-pack-season-s0", "TryPurchasePrice": 200},
        headers=auth_headers,
    )
    assert r_ok.status_code == 200
    assert client.get("/1.1/users/me", headers=auth_headers).json()["mirrorFreeGemAmount"] == 800

    hoppe_price = int(by_sid["dlc-character-hoppe_lakeside"]["currentPrice"])
    r_hoppe = client.post(
        "/1.1/call/PurchaseItem",
        json={"ItemSid": "dlc-character-hoppe_lakeside", "TryPurchasePrice": hoppe_price},
        headers=auth_headers,
    )
    assert r_hoppe.status_code == 200
    prof = client.get("/admin/api/v1/active-save/profile").json()
    assert "character_hoppe_lakeside" in prof["unlocked_collectables"]["characters"]


def test_310_season_s1_cycling_shop_events_and_metadata(client: TestClient) -> None:
    meta = client.get("/admin/api/v1/metadata").json()
    assert meta["game_version"] == "3.1.0"
    assert any(c["id"] == "character_flori" for c in meta["characters"])
    assert any(b["id"] == "background_ch4-carian-flower" for b in meta["backgrounds"])
    assert any(s["id"] == "startup_original-ch4" for s in meta["startups"])
    assert any(b["id"] == "sp-ch4-sunrite-calm" for b in meta["badges"])

    ov = client.get("/admin/api/v1/events/overview").json()
    assert ov["active_season_id"] == "s1"
    s1 = ov["seasons"]["s1"]
    assert s1["preset"]["title"] == "涟漪回音"
    assert s1["cycle_days"] == 14
    assert len(s1["preset"]["level_rewards"]) == 4
    assert len(s1["preset"]["level_sources"]) == 5
    assert len(s1["preset"]["shop_items"]) == 9

    ev_ids = {e["id"] for e in ov["events"]}
    assert "20261210-bounty-journey-to-vitru" in ev_ids
    assert "20261224-risk-sano" in ev_ids
    assert "s1" in ev_ids

    r_patch = client.patch(
        "/admin/api/v1/events/active-save/seasons/s1",
        json={
            "online_levels": ["s1", "e1", "e2"],
            "online_spent_token": 600,
            "total_online_spent_token": 4200,
            "shop_purchases": {"b1": 1, "ts@cycle2": 1, "sd@cycle2": 1, "tt": 7},
        },
    )
    assert r_patch.status_code == 200
    s1_after = r_patch.json()["seasons"]["s1"]
    assert s1_after["online_spent_token"] == 600
    assert s1_after["total_online_spent_token"] == 4200
    assert s1_after["shop_purchases"]["ts@cycle2"] == 1
    assert s1_after["shop_purchases"]["tt"] == 7
