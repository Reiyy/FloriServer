from __future__ import annotations

import base64
import copy
import json

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.services.errors import ApiErrorCode
from tests.conftest import build_lc_sign_headers


def test_login_and_user_profile_endpoints(client: TestClient, auth_headers: dict[str, str], primary_user: dict[str, object]) -> None:
    login_resp = client.post(
        "/1.1/users",
        json={
            "authData": {
                "xdg": {
                    "uid": "should_be_replaced_after_validation",
                    "access_token": "local-test-token",
                    "device_id": "Android_pytest_device",
                }
            }
        },
        headers=auth_headers,
    )
    assert login_resp.status_code == 200
    user_json = login_resp.json()
    assert user_json["objectId"] == primary_user["object_id"]
    assert user_json["sessionToken"] == primary_user["session_token"]
    assert "Android_pytest_device" in user_json["loginRecord"]["Devices"]

    me_resp = client.get("/1.1/users/me", headers=auth_headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["shortId"] == primary_user["short_id"]

    by_id = client.get(f"/1.1/users/{primary_user['object_id']}", headers=auth_headers)
    assert by_id.status_code == 200
    assert by_id.json()["mirrorGemAmount"] == primary_user["gem_total"]

    put_resp = client.put(
        f"/1.1/users/{primary_user['object_id']}",
        json={"customClientFlag": True},
        headers=auth_headers,
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["objectId"] == primary_user["object_id"]

    me_after = client.get("/1.1/users/me", headers=auth_headers)
    assert me_after.json()["customClientFlag"] is True


def test_strict_lc_sign_enforcement(
    strict_client: TestClient, strict_settings, expected_listings_count: int
) -> None:
    bad_resp = strict_client.get("/1.1/classes/Item")
    assert bad_resp.status_code == 401

    good_headers = build_lc_sign_headers(strict_settings)
    ok_resp = strict_client.get("/1.1/classes/Item", headers=good_headers)
    assert ok_resp.status_code == 200
    assert len(ok_resp.json()["results"]) == expected_listings_count


def test_cloudsave_query_and_update_mirrors_social_data(
    client: TestClient, auth_headers: dict[str, str], primary_user: dict[str, object]
) -> None:
    where = f'{{"user":{{"__type":"Pointer","className":"_User","objectId":"{primary_user["object_id"]}"}}}}'
    q_resp = client.get("/1.1/classes/CloudSave", params={"where": where}, headers=auth_headers)
    assert q_resp.status_code == 200
    results = q_resp.json()["results"]
    assert len(results) == 1

    save_obj = results[0]
    save_id = save_obj["objectId"]
    updated_cloud_save = copy.deepcopy(save_obj["cloudSave"])
    updated_cloud_save["CloudSaveCounter"] = int(updated_cloud_save.get("CloudSaveCounter", 0)) + 1
    inner = updated_cloud_save["data"]["data"]
    inner["profile"]["DisplayName"] = "SyncedPilot"
    inner.setdefault("songs", {}).setdefault("songs", {})["test-sync-song"] = {
        "levels": {
            "IV": {"Score": 1005000, "Flag": "APP", "IsCleared": True},
        }
    }

    put_resp = client.put(
        f"/1.1/classes/CloudSave/{save_id}",
        json={"cloudSave": updated_cloud_save},
        headers=auth_headers,
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["objectId"] == save_id

    me_resp = client.get("/1.1/users/me", headers=auth_headers)
    assert me_resp.status_code == 200
    ps = me_resp.json()["privateSocialData"]["UserData"]
    assert ps["DisplayName"] == "SyncedPilot"
    assert ps["SongRecords"]["test-sync-song"]["Levels"]["IV"]["Score"] == 1005000

    inv_resp = client.get("/1.1/classes/UserInventoryItem", headers=auth_headers)
    assert inv_resp.status_code == 200
    assert len(inv_resp.json()["results"]) >= 1


def test_cloudsave_version_validation_blocks_downgrade_and_allows_upgrade(
    client: TestClient, settings: Settings, auth_headers: dict[str, str], primary_user: dict[str, object]
) -> None:
    uid = str(primary_user["object_id"])
    where = f'{{"user":{{"__type":"Pointer","className":"_User","objectId":"{uid}"}}}}'
    q_resp = client.get("/1.1/classes/CloudSave", params={"where": where}, headers=auth_headers)
    assert q_resp.status_code == 200
    save_obj = q_resp.json()["results"][0]
    save_id = save_obj["objectId"]

    # 1. Upgrade 2.99.0 -> 3.1.0 succeeds
    save_310 = copy.deepcopy(save_obj["cloudSave"])
    save_310["ClientVersion"] = "3.1.0"
    save_310["CloudSaveCounter"] = int(save_310.get("CloudSaveCounter", 0)) + 1
    save_310["data"]["data"]["profile"]["DisplayName"] = "UpgradedPilot310"

    r_up = client.put(
        f"/1.1/classes/CloudSave/{save_id}",
        json={"cloudSave": save_310},
        headers=auth_headers,
    )
    assert r_up.status_code == 200

    # Equivalent version notation ("3.1" == "3.1.0") succeeds
    save_31 = copy.deepcopy(save_310)
    save_31["ClientVersion"] = "3.1"
    save_31["CloudSaveCounter"] += 1
    assert (
        client.put(
            f"/1.1/classes/CloudSave/{save_id}",
            json={"cloudSave": save_31},
            headers=auth_headers,
        ).status_code
        == 200
    )

    # Normalize stored ClientVersion back to explicit "3.1.0"
    save_310["CloudSaveCounter"] = save_31["CloudSaveCounter"] + 1
    assert (
        client.put(
            f"/1.1/classes/CloudSave/{save_id}",
            json={"cloudSave": save_310},
            headers=auth_headers,
        ).status_code
        == 200
    )

    # 2. Downgrade 3.1.0 -> 2.99.0 via PUT (exact id or mismatched id) & POST must be rejected
    downgrade_payload = copy.deepcopy(save_310)
    downgrade_payload["ClientVersion"] = "2.99.0"
    downgrade_payload["CloudSaveCounter"] += 1
    downgrade_payload["data"]["data"]["profile"]["DisplayName"] = "ShouldNotOverwrite"

    for method, url in (
        ("put", f"/1.1/classes/CloudSave/{save_id}"),
        ("put", "/1.1/classes/CloudSave/nonexistent_other_id"),
        ("post", "/1.1/classes/CloudSave"),
    ):
        resp = getattr(client, method)(url, json={"cloudSave": downgrade_payload}, headers=auth_headers)
        assert resp.status_code == 400
        body = resp.json()
        assert body["code"] == int(ApiErrorCode.CLOUD_CODE_VALIDATION_FAILED)
        assert json.loads(body["error"])["code"] == int(ApiErrorCode.CLIENT_VERSION_OUTDATED)

    # 3. Missing or invalid ClientVersion cannot overwrite an existing versioned save
    for bad_ver in (None, "", "invalid-ver"):
        bad_payload = copy.deepcopy(save_310)
        if bad_ver is None:
            bad_payload.pop("ClientVersion", None)
        else:
            bad_payload["ClientVersion"] = bad_ver
        bad_payload["data"]["data"]["profile"]["DisplayName"] = "BadVerOverwrite"
        resp_bad = client.put(
            f"/1.1/classes/CloudSave/{save_id}",
            json={"cloudSave": bad_payload},
            headers=auth_headers,
        )
        assert resp_bad.status_code == 400
        assert json.loads(resp_bad.json()["error"])["code"] == int(ApiErrorCode.INVALID_FUNCTION_PARAMETERS)

    q_after = client.get("/1.1/classes/CloudSave", params={"where": where}, headers=auth_headers).json()["results"][0]
    assert q_after["cloudSave"]["ClientVersion"] == "3.1.0"
    assert q_after["cloudSave"]["CloudSaveCounter"] == save_310["CloudSaveCounter"]
    assert q_after["cloudSave"]["data"]["data"]["profile"]["DisplayName"] == "UpgradedPilot310"
    assert client.get("/1.1/users/me", headers=auth_headers).json()["privateSocialData"]["UserData"]["DisplayName"] == "UpgradedPilot310"

    # 4. enforceMinClientVersion also blocks below-minimum CloudSave creation/upload
    cfgs = client.get("/admin/api/v1/configs").json()
    sc = dict(cfgs["season_config"])
    sc["enforceMinClientVersion"] = True
    assert client.put("/admin/api/v1/configs/season_config", json={"value": sc}).status_code == 200

    r_new = client.post(
        "/admin/api/v1/saves",
        json={"display_name": "FreshAccount", "short_id": "verchk", "grant_main_key": True, "activate": False},
    )
    assert r_new.status_code == 200
    new_uid = r_new.json()["object_id"]
    new_detail = client.get(f"/admin/api/v1/users/{new_uid}").json()
    new_cs_res = client.get(f"/admin/api/v1/users/{new_uid}/cloudsave").json()
    new_cs_id = new_cs_res["objectId"]
    new_cs = copy.deepcopy(new_cs_res["cloudSave"])
    new_cs["ClientVersion"] = "1.0.0"
    new_headers = build_lc_sign_headers(settings, session_token=str(new_detail["session_token"]))

    r_min_fail = client.put(
        f"/1.1/classes/CloudSave/{new_cs_id}",
        json={"cloudSave": new_cs},
        headers=new_headers,
    )
    assert r_min_fail.status_code == 400
    assert json.loads(r_min_fail.json()["error"])["code"] == int(ApiErrorCode.CLIENT_VERSION_OUTDATED)

    # 5. Admin explicit import overwrite allows restoring a 2.99.0 backup onto a 3.1.0 save
    backup_bundle = client.get(f"/admin/api/v1/saves/{uid}/export").json()
    backup_bundle["cloudSave"]["cloudSave"]["ClientVersion"] = "2.99.0"
    r_imp = client.post(
        "/admin/api/v1/saves/import",
        json={
            "gamesave_b64": base64.b64encode(json.dumps(backup_bundle).encode("utf-8")).decode("ascii"),
            "mode": "overwrite",
            "target_object_id": uid,
            "activate": True,
        },
    )
    assert r_imp.status_code == 200
    restored = client.get(f"/admin/api/v1/users/{uid}/cloudsave").json()["cloudSave"]
    assert restored["ClientVersion"] == "2.99.0"


def test_cloudsave_is_single_source_of_truth_for_social_and_display_name(
    client: TestClient, auth_headers: dict[str, str], primary_user: dict[str, object], settings: Settings
) -> None:
    uid = str(primary_user["object_id"])

    # UserData must not be duplicated into users.private_social_json when CloudSave exists
    r_alt = client.post(
        "/admin/api/v1/saves",
        json={"display_name": "AltCloudPilot", "short_id": "ssot01", "grant_main_key": True, "activate": False},
    )
    assert r_alt.status_code == 200
    alt_uid = r_alt.json()["object_id"]

    raw_alt = client.app.state.container.user_repo.get_by_object_id(alt_uid)
    assert raw_alt is not None
    assert "UserData" not in raw_alt["private_social_data"]

    # Direct CloudSave edit updates display name and song records across all read endpoints
    alt_cs_row = client.get(f"/admin/api/v1/users/{alt_uid}/cloudsave").json()
    alt_cs = copy.deepcopy(alt_cs_row["cloudSave"])
    alt_inner = alt_cs["data"]["data"]
    alt_inner["profile"]["DisplayName"] = "DirectCloudEdit"
    alt_inner["PlayerLevel"]["AccumXp"] = 12345
    alt_inner["friend"]["CachedRating"] = 15.75
    alt_inner["badges"]["EquippedBadgeId"] = "rt-15"
    alt_inner["collectable-background"]["EquippedBackgroundId"] = "background_cg-3rd-anniversary"
    alt_inner["collectable-character"]["EquippedCharacterId"] = "character_hoppe_summer"
    alt_inner["collectable-character"]["chars"]["hoppe_summer"] = {"equipForm": "swim"}
    alt_inner["songs"]["songs"]["ssot-song"] = {
        "levels": {"IV": {"Score": 1002000, "Flag": "AP", "IsCleared": True}}
    }
    r_put = client.put(
        f"/admin/api/v1/users/{alt_uid}/cloudsave",
        json={"cloud_save": alt_cs, "increment_counter": True},
    )
    assert r_put.status_code == 200

    # Ensure raw users table still doesn't store duplicated SongRecords/UserData
    raw_alt_after = client.app.state.container.user_repo.get_by_object_id(alt_uid)
    assert raw_alt_after is not None
    assert "UserData" not in raw_alt_after["private_social_data"]

    # Admin saves list & user detail derive from CloudSave
    saves = {s["object_id"]: s for s in client.get("/admin/api/v1/saves").json()["items"]}
    assert saves[alt_uid]["display_name"] == "DirectCloudEdit"
    alt_detail = client.get(f"/admin/api/v1/users/{alt_uid}").json()
    assert alt_detail["display_name"] == "DirectCloudEdit"
    assert alt_detail["private_social_data"]["UserData"]["DisplayName"] == "DirectCloudEdit"
    assert alt_detail["private_social_data"]["UserData"]["CharacterFormId"] == "swim"
    assert alt_detail["private_social_data"]["UserData"]["SongRecords"]["ssot-song"]["Levels"]["IV"]["Score"] == 1002000

    # LeanCloud /1.1/users/me and SocialService derive directly from CloudSave
    alt_headers = build_lc_sign_headers(settings, session_token=str(alt_detail["session_token"]))
    alt_me = client.get("/1.1/users/me", headers=alt_headers).json()
    assert alt_me["privateSocialData"]["UserData"]["DisplayName"] == "DirectCloudEdit"
    assert alt_me["privateSocialData"]["UserData"]["Exp"] == 12345

    follow = client.post("/1.1/call/FollowPlayer", json={"ShortId": "ssot01"}, headers=auth_headers)
    assert follow.status_code == 200
    f_res = follow.json()["result"]
    assert f_res["displayName"] == "DirectCloudEdit"
    assert f_res["characterId"] == "character_hoppe_summer"
    assert f_res["characterFormId"] == "swim"
    assert f_res["playStats"]["iv"]["apCount"] == 1

    # Activate alt save -> XDG, TapSDK, LiveOps, and Packs reflect CloudSave display name
    assert client.post(f"/admin/api/v1/saves/{alt_uid}/activate").status_code == 200
    xdg_info = client.get("/api/account/v2/info").json()["data"]
    assert xdg_info["nickName"] == "DirectCloudEdit"
    assert xdg_info["username"] == "DirectCloudEdit"
    tap_prof = client.get("/account/profile/v1").json()["data"]
    assert tap_prof["name"] == "DirectCloudEdit"
    assert client.get("/admin/api/v1/events/overview").json()["active_save"]["display_name"] == "DirectCloudEdit"
    assert client.get("/admin/api/v1/packs").json()["active_save"]["display_name"] == "DirectCloudEdit"

    assert client.post(f"/admin/api/v1/saves/{uid}/activate").status_code == 200
