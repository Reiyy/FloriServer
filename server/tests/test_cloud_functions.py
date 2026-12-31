from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.core.clock import format_lc_iso
from app.core.crypto import generate_object_id, generate_session_token
from app.services.errors import ApiErrorCode


def _extract_inner_error(resp_json: dict) -> dict:
    return json.loads(resp_json["error"])


def test_check_for_updates_and_purchased_items(
    client: TestClient, auth_headers: dict[str, str], expected_listings_count: int
) -> None:
    upd = client.post(
        "/1.1/call/CheckForUpdatesV2",
        json={"PlatformCode": "taptap", "ClientVersion": "2.99.0"},
        headers=auth_headers,
    )
    assert upd.status_code == 200
    res = upd.json()["result"]
    assert len(res["itemListings"]) == expected_listings_count
    assert res["latestVersion"]
    assert "serverTimeUtc" in res
    assert "allSeasonOnlineData" in res

    upd_gp = client.post(
        "/1.1/call/CheckForUpdatesV2",
        json={"PlatformCode": "googleplay", "ClientVersion": "2.99.0"},
        headers=auth_headers,
    )
    assert upd_gp.status_code == 200
    assert len(upd_gp.json()["result"]["itemListings"]) == expected_listings_count

    legacy = client.post("/1.1/call/CheckForUpdates", json={}, headers=auth_headers)
    assert legacy.status_code == 200
    assert len(legacy.json()["result"]["itemListings"]) == expected_listings_count

    purchased = client.post("/1.1/call/GetPurchasedItemDataV2", json={}, headers=auth_headers)
    assert purchased.status_code == 200
    assert isinstance(purchased.json()["result"]["data"], dict)


def test_purchase_item_spend_gems_and_redeem_code(
    client: TestClient, auth_headers: dict[str, str], primary_user: dict[str, object]
) -> None:
    listings = client.get("/admin/api/v1/catalog/listings").json()["items"]
    owned = set(primary_user["inventory_sids"])
    candidate = next((x for x in listings if x["item"]["sid"] not in owned), None)
    assert candidate is not None
    sid = candidate["item"]["sid"]
    price = int(candidate.get("currentPrice", candidate.get("basePrice", 0)))

    patch = client.patch(
        f"/admin/api/v1/users/{primary_user['object_id']}",
        json={"gem_free": price + 500, "gem_paid": 0},
    )
    assert patch.status_code == 200

    bad_price = client.post(
        "/1.1/call/PurchaseItem",
        json={"ItemSid": sid, "TryPurchasePrice": price + 999},
        headers=auth_headers,
    )
    assert bad_price.status_code == 400
    assert _extract_inner_error(bad_price.json())["code"] == int(ApiErrorCode.ITEM_PRICE_CHANGED)

    ok_buy = client.post(
        "/1.1/call/PurchaseItem",
        json={"ItemSid": sid, "TryPurchasePrice": price},
        headers=auth_headers,
    )
    assert ok_buy.status_code == 200
    assert ok_buy.json()["result"]["item"]["sid"] == sid

    dup_buy = client.post(
        "/1.1/call/PurchaseItem",
        json={"ItemSid": sid, "TryPurchasePrice": price},
        headers=auth_headers,
    )
    assert dup_buy.status_code == 400
    assert _extract_inner_error(dup_buy.json())["code"] == int(ApiErrorCode.ITEM_ALREADY_OWNED)

    purchased = client.post("/1.1/call/GetPurchasedItemDataV2", json={}, headers=auth_headers)
    assert sid in purchased.json()["result"]["data"]
    assert purchased.json()["result"]["data"][sid]["key"] == ""

    spend_id = "spend-event-1"
    check_before = client.post(
        "/1.1/call/CheckLocalSpendHasBeenMade",
        json={"LocalSpendId": spend_id},
        headers=auth_headers,
    )
    assert check_before.json()["result"]["isAlreadySpent"] is False

    spend_resp = client.post(
        "/1.1/call/SpendGemsOnLocalContent",
        json={"GemsToSpend": 100, "LocalSpendType": "Event", "LocalSpendId": spend_id, "LocalEventId": "evt1"},
        headers=auth_headers,
    )
    assert spend_resp.status_code == 200
    assert spend_resp.json()["result"]["message"] == "Success"

    check_after = client.post(
        "/1.1/call/CheckLocalSpendHasBeenMade",
        json={"LocalSpendId": spend_id},
        headers=auth_headers,
    )
    assert check_after.json()["result"]["isAlreadySpent"] is True

    rc_create = client.post(
        "/admin/api/v1/redeem-codes",
        json={"code": "ROTAENO2026", "rewards": [{"Type": "Gems", "Amount": 250}], "max_uses": 5},
    )
    assert rc_create.status_code == 200

    rc_use = client.post("/1.1/call/UseRedeemCode", json={"Code": "ROTAENO2026"}, headers=auth_headers)
    assert rc_use.status_code == 200
    assert rc_use.json()["result"]["redeemedRewards"][0]["Amount"] == 250

    rc_reuse = client.post("/1.1/call/UseRedeemCode", json={"Code": "ROTAENO2026"}, headers=auth_headers)
    assert rc_reuse.status_code == 400
    assert _extract_inner_error(rc_reuse.json())["code"] == int(ApiErrorCode.REDEEM_CODE_ALREADY_USED)


def test_season_social_and_misc_cloud_functions(
    client: TestClient, auth_headers: dict[str, str], settings, primary_user: dict[str, object]
) -> None:
    # Season grant + idempotency
    s1 = client.post(
        "/1.1/call/ReportSeasonLevelGrant",
        json={"SeasonId": "season_test_1", "LevelGrantId": "lv_01", "SeasonTokenCost": 50},
        headers=auth_headers,
    )
    assert s1.status_code == 200
    assert s1.json()["result"]["alreadyGranted"] is False

    s2 = client.post(
        "/1.1/call/ReportSeasonLevelGrant",
        json={"SeasonId": "season_test_1", "LevelGrantId": "lv_01", "SeasonTokenCost": 50},
        headers=auth_headers,
    )
    assert s2.status_code == 200
    assert s2.json()["result"]["alreadyGranted"] is True

    friend_id = generate_object_id()
    now = format_lc_iso()
    client.app.state.container.user_repo.upsert_user(
        {
            "object_id": friend_id,
            "username": f"friend_{friend_id}",
            "short_id": "frd123",
            "session_token": generate_session_token(),
            "xdg_uid": "friend-uid-999",
            "display_name": "FriendPilot",
            "gem_free": 0,
            "gem_paid": 0,
            "friend_cap": 10,
            "filled_survey_count": 0,
            "total_online_spent_season_token": 0,
            "inventory_sids": [],
            "season_data": {"SeasonDataById": {}, "TotalOnlineSpentSeasonToken": 0},
            "private_social_data": {
                "FriendCap": 10,
                "UserData": {
                    "DisplayName": "FriendPilot",
                    "Rating": 12.5,
                    "ShowRating": True,
                    "ShowCompletion": True,
                    "CompletionPoint": 80.0,
                    "Exp": 5000,
                    "SongRecords": {
                        "test-song": {
                            "Levels": {
                                "IV": {"Score": 1000000, "Flag": "FC", "IsCleared": True}
                            }
                        }
                    },
                },
            },
            "login_record": {"Devices": {}},
            "auth_data": {},
            "extra_fields": {},
            "created_at": now,
            "updated_at": now,
        }
    )

    follow = client.post("/1.1/call/FollowPlayer", json={"ShortId": "frd123"}, headers=auth_headers)
    assert follow.status_code == 200
    assert follow.json()["result"]["displayName"] == "FriendPilot"
    assert follow.json()["result"]["playStats"]["iv"]["fcCount"] == 1

    all_friends = client.post("/1.1/call/GetAllFolloweeSocialData", json={}, headers=auth_headers)
    assert all_friends.status_code == 200
    assert len(all_friends.json()["result"]["socialDatas"]) == 1

    cap = client.post("/1.1/call/IncreaseFriendCap", json={}, headers=auth_headers)
    assert cap.status_code == 200
    assert cap.json()["result"]["newFriendCap"] > int(primary_user["friend_cap"])

    unfollow = client.post("/1.1/call/UnfollowPlayer", json={"ShortId": "frd123"}, headers=auth_headers)
    assert unfollow.status_code == 200

    safe = client.post("/1.1/call/CheckSafeText", json={"Text": "Rotaeno"}, headers=auth_headers)
    assert safe.status_code == 200
    assert safe.json()["result"]["isSafe"] is True

    missing_fn = client.post("/1.1/call/NonExistentFunction", json={}, headers=auth_headers)
    assert missing_fn.status_code == 404
