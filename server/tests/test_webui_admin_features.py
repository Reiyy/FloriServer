from __future__ import annotations

import base64
import copy

from fastapi.testclient import TestClient

from app.services.level_calculator import accum_xp_to_level_progress, level_to_accum_xp
from app.services.save_codec import (
    decrypt_item_key,
    encrypt_game_save,
    encrypt_item_key,
    encrypt_settings_save,
)
from tests.conftest import build_lc_sign_headers


def test_level_calculator_exact_curve() -> None:
    lv1 = accum_xp_to_level_progress(0)
    assert lv1.level == 1
    assert lv1.local_xp == 0
    assert lv1.total_xp_to_next_level == 100

    # Matches real save: AccumXp=769792 -> Lv.1557 (332/500)
    lv_real = accum_xp_to_level_progress(769792)
    assert lv_real.level == 1557
    assert lv_real.local_xp == 332
    assert lv_real.total_xp_to_next_level == 500
    assert level_to_accum_xp(1557, 332) == 769792

    for target_lv, target_local in [(1, 25), (10, 100), (46, 250), (120, 499)]:
        xp = level_to_accum_xp(target_lv, target_local)
        res = accum_xp_to_level_progress(xp)
        assert res.level == target_lv
        assert res.local_xp == target_local


def test_server_packs_bootstrap_and_save_switching_key_reencryption(
    client: TestClient, settings, primary_user: dict[str, object]
) -> None:
    primary_oid = str(primary_user["object_id"])
    r_packs = client.get("/admin/api/v1/packs")
    assert r_packs.status_code == 200
    body = r_packs.json()
    initial_server_total = body["summary"]["server_total"]
    assert initial_server_total >= 94
    assert body["summary"]["server_with_key"] >= 1
    assert body["summary"]["active_owned"] >= 1

    # Populated server catalog keys (arcaea pack & bolt_rabbit character) for multi-save grant tests
    expected_raw = bytes(range(1, 33))
    expected_rabbit = bytes(range(33, 65))
    assert (
        client.post(
            "/admin/api/v1/packs/server",
            json={
                "item_sid": "dlc-pack-collab-arcaea",
                "name": "Arcaea 联动",
                "category": "pack",
                "raw_key_input": expected_raw.hex(),
                "price": 500,
            },
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/admin/api/v1/packs/server",
            json={
                "item_sid": "dlc-character-bolt_rabbit",
                "name": "Bolt Rabbit",
                "category": "character",
                "raw_key_input": expected_rabbit.hex(),
                "price": 150,
            },
        ).status_code
        == 200
    )

    r_new = client.post(
        "/admin/api/v1/saves",
        json={"display_name": "小号测试", "short_id": "alt001", "grant_main_key": True, "activate": True},
    )
    assert r_new.status_code == 200
    new_save = r_new.json()
    new_oid = new_save["object_id"]
    assert new_oid != primary_oid
    assert new_save["is_active"] is True
    assert new_save["purchased_count"] == 1  # only 'main'

    # XDG/TapSDK endpoints now follow the newly activated save
    assert client.get("/api/account/v2/info").json()["data"]["userCode"] == "alt001"
    assert client.get("/account/profile/v1").json()["data"]["name"] == "小号测试"

    # Grant packs to the newly activated save -> backend must encrypt with new_oid
    r_grant = client.post(
        "/admin/api/v1/active-save/packs/grant",
        json={"item_sids": ["dlc-pack-collab-arcaea", "dlc-character-bolt_rabbit"], "sync_collectables": True},
    )
    assert r_grant.status_code == 200
    assert r_grant.json()["summary"]["active_owned"] == 3

    new_detail = client.get(f"/admin/api/v1/users/{new_oid}").json()
    new_headers = build_lc_sign_headers(settings, session_token=new_detail["session_token"])
    r_pi = client.post("/1.1/call/GetPurchasedItemDataV2", json={}, headers=new_headers)
    assert r_pi.status_code == 200
    pi_data = r_pi.json()["result"]["data"]
    assert decrypt_item_key(pi_data["dlc-pack-collab-arcaea"]["key"], new_oid) == expected_raw
    assert decrypt_item_key(pi_data["dlc-character-bolt_rabbit"]["key"], new_oid) == expected_rabbit

    r_prof = client.get("/admin/api/v1/active-save/profile")
    assert "character_bolt_rabbit" in r_prof.json()["unlocked_collectables"]["characters"]

    # Revoke pack from active save -> server catalog still keeps the item
    r_rev = client.post(
        "/admin/api/v1/active-save/packs/revoke",
        json={"item_sids": ["dlc-pack-collab-arcaea"]},
    )
    assert r_rev.status_code == 200
    assert r_rev.json()["summary"]["server_total"] == initial_server_total
    assert r_rev.json()["summary"]["active_owned"] == 2

    # Strict session mode rejects inactive save's session token
    r_strict_on = client.put("/admin/api/v1/saves/settings", json={"strict_active_save_session": True})
    assert r_strict_on.status_code == 200
    old_headers = build_lc_sign_headers(settings, session_token=str(primary_user["session_token"]))
    assert client.get("/1.1/users/me", headers=old_headers).status_code == 401
    assert client.get("/1.1/users/me", headers=new_headers).status_code == 200
    client.put("/admin/api/v1/saves/settings", json={"strict_active_save_session": False})
    assert client.get("/1.1/users/me", headers=old_headers).status_code == 200


def test_active_player_profile_edit_and_sync(client: TestClient) -> None:
    r_new = client.post(
        "/admin/api/v1/saves",
        json={"display_name": "BeforeName", "short_id": "p0001", "grant_main_key": True, "activate": True},
    )
    assert r_new.status_code == 200
    oid = r_new.json()["object_id"]

    payload = {
        "display_name": "音律旅人",
        "short_id": "p8888",
        "level": 88,
        "local_xp": 123,
        "xp_mode": "level",
        "rating": 16.425,
        "show_rating": False,
        "completion_point": 250.5,
        "show_completion": True,
        "equipped_badge_id": "rt-16",
        "equipped_badge_form_id": "gold",
        "equipped_character_id": "character_ilot_summer",
        "equipped_character_form_id": "swim",
        "equipped_background_id": "background_cg-3rd-anniversary",
        "equipped_startup_id": "startup_original-3rd",
        "traveler_badges": 77,
        "mileage": 4321,
        "gem_free": 500,
        "gem_paid": 1500,
        "stardust": 8888,
        "time_shard": 12,
        "friend_cap": 35,
    }
    r_upd = client.put("/admin/api/v1/active-save/profile", json=payload)
    assert r_upd.status_code == 200
    prof = r_upd.json()
    assert prof["display_name"] == "音律旅人"
    assert prof["short_id"] == "p8888"
    assert prof["level"] == 88
    assert prof["local_xp"] == 123
    assert prof["rating"] == 16.425
    assert prof["show_rating"] is False
    assert prof["equipped_badge_id"] == "rt-16"
    assert prof["equipped_badge_form_id"] == "gold"
    assert prof["equipped_character_id"] == "character_ilot_summer"
    assert prof["equipped_character_form_id"] == "swim"
    assert prof["equipped_background_id"] == "background_cg-3rd-anniversary"
    assert prof["equipped_startup_id"] == "startup_original-3rd"
    assert prof["traveler_badges"] == 77
    assert prof["mileage"] == 4321
    assert prof["gem_total"] == 2000
    assert prof["stardust"] == 8888
    assert prof["friend_cap"] == 35
    assert prof["cloud_save_counter"] >= 2

    # Verify LeanCloud _User & CloudSave both synced
    user_detail = client.get(f"/admin/api/v1/users/{oid}").json()
    ud = user_detail["private_social_data"]["UserData"]
    assert ud["DisplayName"] == "音律旅人"
    assert ud["CharacterId"] == "character_ilot_summer"
    assert ud["CharacterFormId"] == "swim"
    assert ud["BackgroundId"] == "background_cg-3rd-anniversary"
    assert ud["BadgeId"] == "rt-16"
    assert ud["Rating"] == 16.425

    cs = client.get(f"/admin/api/v1/users/{oid}/cloudsave").json()["cloudSave"]["data"]["data"]
    assert cs["journeyToken"]["AvailableAmount"] == 77
    assert cs["journeyMiles"]["milesAvalible"] == 4321
    assert cs["collectable-startup"]["EquippedStartupId"] == "startup_original-3rd"

    # Unlock all collectables (including 800+ badges) & rotate objectId
    r_meta = client.get("/admin/api/v1/metadata")
    assert r_meta.status_code == 200
    assert len(r_meta.json()["badges"]) >= 800
    assert isinstance(r_meta.json()["backgrounds"][0], dict)
    assert isinstance(r_meta.json()["startups"][0], dict)

    r_unlock = client.post(
        "/admin/api/v1/active-save/unlock-collectables",
        json={"categories": ["characters", "backgrounds", "startups", "badges"]},
    )
    assert r_unlock.status_code == 200
    assert len(r_unlock.json()["unlocked_collectables"]["characters"]) >= 50
    assert len(r_unlock.json()["unlocked_collectables"]["badges"]) >= 750

    # Equipping a song badge or custom non-preset badge also marks its mission completed
    r_eq_badge = client.put(
        "/admin/api/v1/active-save/profile",
        json={"equipped_badge_id": "song-after-rain"},
    )
    assert r_eq_badge.status_code == 200
    assert "song-after-rain" in r_eq_badge.json()["unlocked_collectables"]["badges"]

    r_custom_badge = client.put(
        "/admin/api/v1/active-save/profile",
        json={"equipped_badge_id": "custom-future-event-badge"},
    )
    assert r_custom_badge.status_code == 200
    assert "custom-future-event-badge" in r_custom_badge.json()["unlocked_collectables"]["badges"]

    r_rot = client.post("/admin/api/v1/active-save/rotate-object-id", json={})
    assert r_rot.status_code == 200
    new_oid = r_rot.json()["object_id"]
    assert new_oid != oid
    rot_detail = client.get(f"/admin/api/v1/users/{new_oid}").json()
    assert len(decrypt_item_key(rot_detail["purchased_items"]["main"]["key"], new_oid)) == 32


def test_future_pack_addition_settings_import_and_save_import_clone(
    client: TestClient, primary_user: dict[str, object]
) -> None:
    # 1. Add future pack via raw hex key + sync_to_listing
    future_raw_1 = bytes(range(10, 42))
    r_add1 = client.post(
        "/admin/api/v1/packs/server",
        json={
            "item_sid": "dlc-pack-future-2099",
            "name": "未来曲包 2099",
            "category": "pack",
            "raw_key_input": future_raw_1.hex(),
            "price": 600,
            "sync_to_listing": True,
        },
    )
    assert r_add1.status_code == 200
    assert r_add1.json()["item_sid"] == "dlc-pack-future-2099"

    client.post("/admin/api/v1/active-save/packs/grant", json={"item_sids": ["dlc-pack-future-2099"]})
    active_oid = str(primary_user["object_id"])
    detail = client.get(f"/admin/api/v1/users/{active_oid}").json()
    assert decrypt_item_key(detail["purchased_items"]["dlc-pack-future-2099"]["key"], active_oid) == future_raw_1

    # 2. Add future pack via encrypted ciphertext + foreign source objectId
    foreign_oid = "65797c78a5a5f27381eeb247"
    future_raw_2 = bytes(range(100, 132))
    foreign_enc = encrypt_item_key(future_raw_2, foreign_oid)
    r_add2 = client.post(
        "/admin/api/v1/packs/server",
        json={
            "item_sid": "dlc-single-future-boss",
            "name": "未来魔王单曲",
            "category": "single",
            "encrypted_key_b64": foreign_enc,
            "source_object_id": foreign_oid,
            "price": 100,
        },
    )
    assert r_add2.status_code == 200

    # 3. Batch import future pack via encrypted Settings file
    future_raw_3 = bytes(range(200, 232))
    settings_payload = {
        "data": {
            "rotaeno_user": {"offlineableUserCache": {"ObjectId": foreign_oid}},
            "purchasedItemData": {
                "Keys": {
                    "dlc-pack-future-settings": encrypt_item_key(future_raw_3, foreign_oid),
                }
            },
        }
    }
    enc_settings = encrypt_settings_save(settings_payload)
    r_imp_set = client.post(
        "/admin/api/v1/packs/server/import-settings",
        json={
            "settings_b64": base64.b64encode(enc_settings).decode("ascii"),
            "also_grant_to_active": True,
        },
    )
    assert r_imp_set.status_code == 200
    assert "dlc-pack-future-settings" in r_imp_set.json()["added"]
    detail2 = client.get(f"/admin/api/v1/users/{active_oid}").json()
    assert decrypt_item_key(detail2["purchased_items"]["dlc-pack-future-settings"]["key"], active_oid) == future_raw_3

    # 4. Clone, export, import encrypted GameSave, and delete
    r_clone = client.post(
        f"/admin/api/v1/saves/{active_oid}/clone",
        json={"display_name": "克隆档", "activate": False},
    )
    assert r_clone.status_code == 200
    clone_oid = r_clone.json()["object_id"]

    r_exp = client.get(f"/admin/api/v1/saves/{clone_oid}/export")
    assert r_exp.status_code == 200
    assert r_exp.json()["user"]["objectId"] == clone_oid

    fake_gs = copy.deepcopy(r_exp.json()["cloudSave"]["cloudSave"])
    fake_gs["data"]["data"]["profile"]["DisplayName"] = "导入测试档"
    enc_gs = encrypt_game_save(fake_gs, foreign_oid)
    r_imp_save = client.post(
        "/admin/api/v1/saves/import",
        json={
            "gamesave_b64": base64.b64encode(enc_gs).decode("ascii"),
            "source_object_id": foreign_oid,
            "settings_b64": base64.b64encode(enc_settings).decode("ascii"),
            "mode": "new",
            "activate": False,
        },
    )
    assert r_imp_save.status_code == 200
    imp_oid = r_imp_save.json()["object_id"]
    assert r_imp_save.json()["display_name"] == "导入测试档"

    assert client.delete(f"/admin/api/v1/saves/{imp_oid}").status_code == 200
    assert client.delete(f"/admin/api/v1/saves/{clone_oid}").status_code == 200


def test_admin_webui_static_serving_and_api_404_isolation(client: TestClient) -> None:
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert r_root.json()["admin_webui"] == "/admin"

    r_ui = client.get("/admin")
    assert r_ui.status_code == 200
    assert "text/html" in r_ui.headers["content-type"]
    assert '<div id="app"></div>' in r_ui.text

    # API routes under /admin/api/* must still return 404 JSON rather than SPA index.html
    r_api_missing = client.get("/admin/api/v1/does-not-exist")
    assert r_api_missing.status_code == 404
    assert "text/html" not in r_api_missing.headers.get("content-type", "")


def test_localized_metadata_names_and_icon_serving(client: TestClient) -> None:
    meta_resp = client.get("/admin/api/v1/metadata")
    assert meta_resp.status_code == 200
    meta = meta_resp.json()

    hoppe_summer = next(c for c in meta["characters"] if c["id"] == "character_hoppe_summer")
    assert "荷珀" in hoppe_summer["name"]
    assert hoppe_summer.get("subtitle") == "悠闲夏日"
    assert hoppe_summer.get("icon_url") == "/admin/icons/characters/character_hoppe_summer.webp"
    assert any(f.get("id") == "swim" and f.get("name") == "泳装" for f in hoppe_summer.get("form_items", []))

    bg_default = next(b for b in meta["backgrounds"] if b["id"] == "background_default")
    assert bg_default["name"] == "Rotaeno 驾驶舱"
    assert bg_default.get("icon_url") == "/admin/icons/backgrounds/background_default.webp"

    acc_badge = next(b for b in meta["badges"] if b["id"] == "acc-catch-1")
    assert acc_badge["name"] == "捉到了！"
    assert acc_badge.get("icon_url") == "/admin/icons/badges/acc-catch-1.webp"

    packs_resp = client.get("/admin/api/v1/packs")
    assert packs_resp.status_code == 200
    bms1 = next(p for p in packs_resp.json()["items"] if p["item_sid"] == "dlc-pack-bms-1")
    assert bms1["name"] == "机械都市"
    assert bms1.get("icon_url") == "/admin/icons/packs/dlc-pack-bms-1.webp"

    for url in (
        hoppe_summer["icon_url"],
        bg_default["icon_url"],
        acc_badge["icon_url"],
        bms1["icon_url"],
        "/admin/icons/startups/startup_default.webp",
    ):
        icon_resp = client.get(url)
        assert icon_resp.status_code == 200, url
        assert icon_resp.content[:4] == b"RIFF"

    assert client.get("/admin/icons/does-not-exist.webp").status_code == 404
    r_trav = client.get("/admin/icons/%2e%2e/game_profile.json")
    assert r_trav.status_code == 404
    assert "text/html" not in r_trav.headers.get("content-type", "")


def test_metadata_cache_coherence_gzip_and_static_cache_headers(client: TestClient) -> None:
    import re

    # 1. Index HTML uses no-cache; hashed asset files use immutable long-term caching + gzip
    r_index = client.get("/admin")
    assert r_index.status_code == 200
    assert r_index.headers.get("cache-control") == "no-cache"

    m_asset = re.search(r"/admin/(assets/[^\"'>\s]+\.js)", r_index.text)
    assert m_asset is not None
    r_asset = client.get(f"/admin/{m_asset.group(1)}", headers={"Accept-Encoding": "gzip"})
    assert r_asset.status_code == 200
    assert r_asset.headers.get("cache-control") == "public, max-age=31536000, immutable"
    assert r_asset.headers.get("content-encoding") == "gzip"

    # 2. Metadata endpoint supports gzip and immediately reflects custom collectables + active save + strict mode
    r_meta1 = client.get("/admin/api/v1/metadata", headers={"Accept-Encoding": "gzip"})
    assert r_meta1.status_code == 200
    assert r_meta1.headers.get("content-encoding") == "gzip"
    meta1 = r_meta1.json()
    first_active_id = meta1["active_save_id"]

    # Mutate custom badge on active save -> metadata cache must invalidate automatically
    r_eq = client.put(
        "/admin/api/v1/active-save/profile",
        json={"equipped_badge_id": "cache-test-custom-badge"},
    )
    assert r_eq.status_code == 200
    meta2 = client.get("/admin/api/v1/metadata").json()
    assert any(b["id"] == "cache-test-custom-badge" for b in meta2["badges"])

    # Create and activate another save, toggle strict mode -> metadata dynamic fields reflect immediately
    r_new = client.post(
        "/admin/api/v1/saves",
        json={"display_name": "CacheSwitchTest", "short_id": "cst001", "grant_main_key": True, "activate": True},
    )
    assert r_new.status_code == 200
    new_oid = r_new.json()["object_id"]
    assert new_oid != first_active_id

    client.put("/admin/api/v1/saves/settings", json={"strict_active_save_session": True})
    meta3 = client.get("/admin/api/v1/metadata").json()
    assert meta3["active_save_id"] == new_oid
    assert meta3["strict_active_save_session"] is True

    # Multi-save batch summary check
    saves_resp = client.get("/admin/api/v1/saves").json()
    assert saves_resp["active_save_id"] == new_oid
    assert len(saves_resp["items"]) == 2
    by_oid = {s["object_id"]: s for s in saves_resp["items"]}
    assert by_oid[new_oid]["is_active"] is True
    assert by_oid[new_oid]["purchased_count"] == 1
    assert by_oid[first_active_id]["is_active"] is False
    assert by_oid[first_active_id]["purchased_count"] >= 1


def test_redeem_delete_default_friend_cap_and_listing_sync_fixes(
    client: TestClient, primary_user: dict[str, object]
) -> None:
    # 1. Redeem code creation and deletion
    r_create = client.post(
        "/admin/api/v1/redeem-codes",
        json={
            "code": "TEMP_DEL_TEST",
            "rewards": [{"Type": "Gems", "Amount": 200}],
            "max_uses": 5,
            "enabled": True,
        },
    )
    assert r_create.status_code == 200
    assert any(c["code"] == "TEMP_DEL_TEST" for c in client.get("/admin/api/v1/redeem-codes").json())

    r_del = client.delete("/admin/api/v1/redeem-codes/TEMP_DEL_TEST")
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] == "TEMP_DEL_TEST"
    assert all(c["code"] != "TEMP_DEL_TEST" for c in client.get("/admin/api/v1/redeem-codes").json())
    assert client.delete("/admin/api/v1/redeem-codes/TEMP_DEL_TEST").status_code == 404

    # 2. defaultFriendCap in season_config applies to newly created blank saves
    cfgs = client.get("/admin/api/v1/configs").json()
    sc = dict(cfgs.get("season_config") or {})
    sc["defaultFriendCap"] = 25
    assert client.put("/admin/api/v1/configs/season_config", json={"value": sc}).status_code == 200

    r_save = client.post(
        "/admin/api/v1/saves",
        json={"display_name": "好友上限测试", "short_id": "cap025", "grant_main_key": True, "activate": True},
    )
    assert r_save.status_code == 200
    prof = client.get("/admin/api/v1/active-save/profile").json()
    assert prof["friend_cap"] == 25

    # 3. Updating pack base price with sync_to_listing preserves active discount currentPrice and syncs list_packs
    client.post(
        "/admin/api/v1/events/promos/batch",
        json={
            "item_sids": ["dlc-pack-bms-1"],
            "action": "set_discount",
            "discounted_price": 250,
            "permanent": True,
        },
    )
    r_upd_pack = client.post(
        "/admin/api/v1/packs/server",
        json={
            "item_sid": "dlc-pack-bms-1",
            "price": 750,
            "sync_to_listing": True,
        },
    )
    assert r_upd_pack.status_code == 200
    listings = client.get("/admin/api/v1/catalog/listings").json()["items"]
    bms1_listing = next(x for x in listings if x["item"]["sid"] == "dlc-pack-bms-1")
    assert bms1_listing["basePrice"] == 750
    assert bms1_listing["currentPrice"] == 250
    bms1_pack = next(p for p in client.get("/admin/api/v1/packs").json()["items"] if p["item_sid"] == "dlc-pack-bms-1")
    assert bms1_pack["price"] == 750

    # 4. Importing exported JSON bundle together with Settings merges extra Settings keys
    primary_oid = str(primary_user["object_id"])
    exp_bundle = client.get(f"/admin/api/v1/saves/{primary_oid}/export").json()
    foreign_oid = "65797c78a5a5f27381eeb299"
    extra_raw = bytes(range(50, 82))
    extra_settings = encrypt_settings_save(
        {
            "data": {
                "rotaeno_user": {"offlineableUserCache": {"ObjectId": foreign_oid}},
                "purchasedItemData": {"Keys": {"dlc-pack-extra-merge": encrypt_item_key(extra_raw, foreign_oid)}},
            }
        }
    )
    import json
    r_imp = client.post(
        "/admin/api/v1/saves/import",
        json={
            "gamesave_b64": base64.b64encode(json.dumps(exp_bundle).encode("utf-8")).decode("ascii"),
            "settings_b64": base64.b64encode(extra_settings).decode("ascii"),
            "source_object_id": foreign_oid,
            "display_name": "合并导入测试",
            "mode": "new",
            "activate": False,
        },
    )
    assert r_imp.status_code == 200
    imp_oid = r_imp.json()["object_id"]
    imp_detail = client.get(f"/admin/api/v1/users/{imp_oid}").json()
    assert "dlc-pack-extra-merge" in imp_detail["purchased_items"]
    assert decrypt_item_key(imp_detail["purchased_items"]["dlc-pack-extra-merge"]["key"], imp_oid) == extra_raw


def test_settings_import_preview_diagnostics_and_validation(
    client: TestClient, primary_user: dict[str, object]
) -> None:
    import json

    src_oid = "65797c78a5a5f27381eeb247"
    other_oid = "665c7faabd8b97410c3e11a8"
    raw_catalog_fill = bytes(range(10, 42))
    raw_new_custom = bytes(range(42, 74))

    # 1. Encrypted Settings with offlineableUserCache.ObjectId -> auto-detected preview & breakdown
    settings_with_cache = encrypt_settings_save(
        {
            "data": {
                "rotaeno_user": {"offlineableUserCache": {"ObjectId": src_oid}},
                "purchasedItemData": {
                    "Keys": {
                        "dlc-pack-bms-1": encrypt_item_key(raw_catalog_fill, src_oid),
                        "dlc-pack-preview-custom": encrypt_item_key(raw_new_custom, src_oid),
                    }
                },
            }
        }
    )
    settings_with_cache_b64 = base64.b64encode(settings_with_cache).decode("ascii")
    r_prev = client.post(
        "/admin/api/v1/packs/server/import-settings/preview",
        json={"settings_b64": settings_with_cache_b64},
    )
    assert r_prev.status_code == 200
    prev = r_prev.json()
    assert prev["can_import"] is True
    assert prev["file_format"] == "encrypted"
    assert prev["object_id_source"] == "settings_cache"
    assert prev["resolved_source_object_id"] == src_oid
    assert prev["total_keys"] == 2
    assert prev["summary"]["added"] == 1
    assert prev["summary"]["updated"] == 1
    assert prev["summary"]["missing_key_filled"] == 1
    by_sid = {item["item_sid"]: item for item in prev["items"]}
    assert by_sid["dlc-pack-bms-1"]["status"] == "updated"
    assert by_sid["dlc-pack-bms-1"]["had_existing_key"] is False
    assert by_sid["dlc-pack-preview-custom"]["status"] == "added"

    # 2. Uploading root files/.userdata (numeric UID) is flagged clearly
    wrong_userdata_b64 = base64.b64encode(
        json.dumps({"objectId": "564505221624307712", "sessionToken": "tap-tok"}).encode("utf-8")
    ).decode("ascii")
    r_wrong_ud = client.post(
        "/admin/api/v1/packs/server/import-settings/preview",
        json={"settings_b64": settings_with_cache_b64, "userdata_b64": wrong_userdata_b64},
    )
    assert r_wrong_ud.status_code == 200
    wrong_prev = r_wrong_ud.json()
    assert wrong_prev["can_import"] is False
    assert wrong_prev["userdata_invalid"] is True
    assert wrong_prev["needs_object_id"] is True
    assert "files/.userdata" in wrong_prev["error_message"]

    r_imp_wrong_ud = client.post(
        "/admin/api/v1/packs/server/import-settings",
        json={"settings_b64": settings_with_cache_b64, "userdata_b64": wrong_userdata_b64},
    )
    assert r_imp_wrong_ud.status_code == 400
    assert "files/.userdata" in r_imp_wrong_ud.json()["detail"]

    # 3. Settings without offline cache prompts for ObjectId, resolved by RotaenoLC/.userdata or manual OID
    settings_no_cache = encrypt_settings_save(
        {
            "data": {
                "purchasedItemData": {
                    "Keys": {
                        "dlc-pack-preview-custom": encrypt_item_key(raw_new_custom, src_oid),
                    }
                }
            }
        }
    )
    settings_no_cache_b64 = base64.b64encode(settings_no_cache).decode("ascii")
    r_no_oid = client.post(
        "/admin/api/v1/packs/server/import-settings/preview",
        json={"settings_b64": settings_no_cache_b64},
    )
    assert r_no_oid.status_code == 200
    no_oid_prev = r_no_oid.json()
    assert no_oid_prev["can_import"] is False
    assert no_oid_prev["needs_object_id"] is True
    assert no_oid_prev["object_id_source"] == "none"
    assert no_oid_prev["total_keys"] == 1
    assert no_oid_prev["items"][0]["status"] == "pending"

    good_userdata_b64 = base64.b64encode(
        json.dumps({"objectId": src_oid, "shortId": "abc123"}).encode("utf-8")
    ).decode("ascii")
    r_ud_ok = client.post(
        "/admin/api/v1/packs/server/import-settings/preview",
        json={"settings_b64": settings_no_cache_b64, "userdata_b64": good_userdata_b64},
    )
    assert r_ud_ok.status_code == 200
    assert r_ud_ok.json()["can_import"] is True
    assert r_ud_ok.json()["object_id_source"] == "userdata"

    # 4. Mismatched ObjectId surfaces decryption failure cleanly; manual OID overrides and succeeds
    r_mismatch = client.post(
        "/admin/api/v1/packs/server/import-settings/preview",
        json={"settings_b64": settings_no_cache_b64, "source_object_id": other_oid},
    )
    assert r_mismatch.status_code == 200
    assert r_mismatch.json()["can_import"] is False
    assert r_mismatch.json()["needs_object_id"] is True
    assert "解密曲包" in r_mismatch.json()["error_message"]

    r_manual_override = client.post(
        "/admin/api/v1/packs/server/import-settings/preview",
        json={
            "settings_b64": settings_no_cache_b64,
            "userdata_b64": wrong_userdata_b64,
            "source_object_id": src_oid,
        },
    )
    assert r_manual_override.status_code == 200
    assert r_manual_override.json()["can_import"] is True
    assert r_manual_override.json()["object_id_source"] == "manual"
    assert len(r_manual_override.json()["warnings"]) >= 1

    # 5. Atomic failure: if second key fails decryption during import, first key must NOT be persisted
    mixed_settings = encrypt_settings_save(
        {
            "data": {
                "rotaeno_user": {"offlineableUserCache": {"ObjectId": src_oid}},
                "purchasedItemData": {
                    "Keys": {
                        "dlc-pack-atomic-first": encrypt_item_key(raw_new_custom, src_oid),
                        "dlc-pack-atomic-broken": encrypt_item_key(raw_new_custom, other_oid),
                    }
                },
            }
        }
    )
    r_atomic_fail = client.post(
        "/admin/api/v1/packs/server/import-settings",
        json={"settings_b64": base64.b64encode(mixed_settings).decode("ascii")},
    )
    assert r_atomic_fail.status_code == 400
    all_sids = {p["item_sid"] for p in client.get("/admin/api/v1/packs").json()["items"]}
    assert "dlc-pack-atomic-first" not in all_sids

    # 6. Wrong file type (.userdata / GameSave) in settings slot returns clear 400
    r_wrong_file = client.post(
        "/admin/api/v1/packs/server/import-settings/preview",
        json={"settings_b64": wrong_userdata_b64},
    )
    assert r_wrong_file.status_code == 400
    assert ".userdata" in r_wrong_file.json()["detail"]

    # 7. Invalid source_object_id format rejected clearly on import & encrypted upsert
    r_bad_oid = client.post(
        "/admin/api/v1/packs/server/import-settings",
        json={"settings_b64": settings_no_cache_b64, "source_object_id": "flori1"},
    )
    assert r_bad_oid.status_code == 400
    assert "shortId" in r_bad_oid.json()["detail"]

    r_bad_upsert_oid = client.post(
        "/admin/api/v1/packs/server",
        json={
            "item_sid": "dlc-pack-bad-oid",
            "encrypted_key_b64": base64.b64encode(b"0" * 48).decode("ascii"),
            "source_object_id": "564505221624307712",
        },
    )
    assert r_bad_upsert_oid.status_code == 400
    assert "纯数字" in r_bad_upsert_oid.json()["detail"]

    # 8. Actual import succeeds and updates server pack pool
    r_imp_ok = client.post(
        "/admin/api/v1/packs/server/import-settings",
        json={"settings_b64": settings_with_cache_b64, "also_grant_to_active": False},
    )
    assert r_imp_ok.status_code == 200
    imp_body = r_imp_ok.json()
    assert imp_body["object_id_source"] == "settings_cache"
    assert "dlc-pack-preview-custom" in imp_body["added"]
    assert "dlc-pack-bms-1" in imp_body["updated"]
    assert imp_body["written_count"] == 2

    # 9. Server pack entries do not record source_object_id, and unchanged items must NOT be overwritten in SQLite
    import time

    packs_before = {p["item_sid"]: p for p in client.get("/admin/api/v1/packs").json()["items"]}
    bms_before = packs_before["dlc-pack-bms-1"]
    assert "source_object_id" not in bms_before
    assert bms_before["owned_by_active"] is False

    time.sleep(0.02)
    raw_extra_2 = bytes(range(80, 112))
    settings_from_other = encrypt_settings_save(
        {
            "data": {
                "rotaeno_user": {"offlineableUserCache": {"ObjectId": other_oid}},
                "purchasedItemData": {
                    "Keys": {
                        "dlc-pack-bms-1": encrypt_item_key(raw_catalog_fill, other_oid),
                        "dlc-pack-only-one-new": encrypt_item_key(raw_extra_2, other_oid),
                    }
                },
            }
        }
    )
    r_imp_diff = client.post(
        "/admin/api/v1/packs/server/import-settings",
        json={
            "settings_b64": base64.b64encode(settings_from_other).decode("ascii"),
            "also_grant_to_active": True,
        },
    )
    assert r_imp_diff.status_code == 200
    diff_body = r_imp_diff.json()
    assert diff_body["total_processed"] == 2
    assert diff_body["written_count"] == 1
    assert diff_body["added"] == ["dlc-pack-only-one-new"]
    assert diff_body["updated"] == []
    assert diff_body["unchanged"] == ["dlc-pack-bms-1"]
    assert set(diff_body["granted_to_active"]) == {"dlc-pack-bms-1", "dlc-pack-only-one-new"}

    packs_after = {p["item_sid"]: p for p in client.get("/admin/api/v1/packs").json()["items"]}
    bms_after = packs_after["dlc-pack-bms-1"]
    assert "source_object_id" not in bms_after
    assert bms_after["updated_at"] == bms_before["updated_at"]
    assert bms_after["owned_by_active"] is True
    assert "source_object_id" not in packs_after["dlc-pack-only-one-new"]
    assert packs_after["dlc-pack-only-one-new"]["has_raw_key"] is True

    assert client.delete("/admin/api/v1/packs/server/dlc-pack-preview-custom").status_code == 200
    assert client.delete("/admin/api/v1/packs/server/dlc-pack-only-one-new").status_code == 200


def test_save_import_wizard_preview_and_filename_locator(
    client: TestClient, primary_user: dict[str, object]
) -> None:
    import json
    from app.services.save_codec import account_save_filename

    src_oid = "65797c78a5a5f27381eeb247"
    other_oid = "665c7faabd8b97410c3e11a8"
    expected_fn = account_save_filename(src_oid, "GameSave")

    # 1. Uploading RotaenoLC/.userdata computes exact GameSave filename and account metadata
    good_userdata = {
        "objectId": src_oid,
        "shortId": "wiz001",
        "privateSocialData": {"UserData": {"DisplayName": "向导旅人"}},
        "mirrorInventoryItemSids": ["dlc-pack-bms-1", "dlc-pack-collab-arcaea"],
        "mirrorFreeGemAmount": 300,
        "mirrorPaidGemAmount": 120,
    }
    good_ud_b64 = base64.b64encode(json.dumps(good_userdata, ensure_ascii=False).encode("utf-8")).decode("ascii")
    r_step1 = client.post(
        "/admin/api/v1/saves/import/preview",
        json={"userdata_b64": good_ud_b64},
    )
    assert r_step1.status_code == 200
    step1 = r_step1.json()
    assert step1["has_gamesave"] is False
    assert step1["can_import"] is False
    assert step1["resolved_source_object_id"] == src_oid
    assert step1["object_id_source"] == "userdata"
    assert step1["expected_gamesave_filename"] == expected_fn
    assert step1["expected_gamesave_backup_filename"] == f"{expected_fn}_backup"
    assert step1["userdata_info"]["display_name"] == "向导旅人"
    assert step1["userdata_info"]["short_id"] == "wiz001"
    assert step1["userdata_info"]["inventory_count"] == 2

    # 2. Uploading root files/.userdata (numeric Tap UID) is rejected clearly
    wrong_ud_b64 = base64.b64encode(
        json.dumps({"objectId": "564505221624307712", "sessionToken": "tap-tok"}).encode("utf-8")
    ).decode("ascii")
    r_bad_ud = client.post(
        "/admin/api/v1/saves/import/preview",
        json={"userdata_b64": wrong_ud_b64},
    )
    assert r_bad_ud.status_code == 400
    assert "files/.userdata" in r_bad_ud.json()["detail"]

    # 3. Encrypted GameSave + RotaenoLC/.userdata + Settings returns full save & settings preview
    primary_oid = str(primary_user["object_id"])
    exp_bundle = client.get(f"/admin/api/v1/saves/{primary_oid}/export").json()
    sample_cs = copy.deepcopy(exp_bundle["cloudSave"]["cloudSave"])
    sample_cs["CloudSaveCounter"] = 42
    sample_cs["data"]["data"]["profile"]["DisplayName"] = "实机存档预览"
    sample_cs["data"]["data"].setdefault("songs", {})["songs"] = {"song-a": {}, "song-b": {}}
    enc_gs_b64 = base64.b64encode(encrypt_game_save(sample_cs, src_oid)).decode("ascii")

    raw_k = bytes(range(10, 42))
    mixed_settings_b64 = base64.b64encode(
        encrypt_settings_save(
            {
                "data": {
                    "rotaeno_user": {"offlineableUserCache": {"ObjectId": src_oid}},
                    "purchasedItemData": {
                        "Keys": {
                            "dlc-pack-bms-1": encrypt_item_key(raw_k, src_oid),
                            "dlc-pack-other-oid": encrypt_item_key(raw_k, other_oid),
                        }
                    },
                }
            }
        )
    ).decode("ascii")

    r_step2 = client.post(
        "/admin/api/v1/saves/import/preview",
        json={
            "userdata_b64": good_ud_b64,
            "gamesave_b64": enc_gs_b64,
            "settings_b64": mixed_settings_b64,
        },
    )
    assert r_step2.status_code == 200
    step2 = r_step2.json()
    assert step2["can_import"] is True
    assert step2["has_gamesave"] is True
    assert step2["expected_gamesave_filename"] == expected_fn
    assert step2["save_preview"]["gamesave_kind"] == "encrypted"
    assert step2["save_preview"]["display_name"] == "实机存档预览"
    assert step2["save_preview"]["cloud_save_counter"] == 42
    assert step2["save_preview"]["song_count"] == 2
    assert step2["settings_preview"]["total_keys"] == 2
    assert step2["settings_preview"]["decryptable_keys"] == 1
    assert step2["settings_preview"]["skipped_keys"] == 1

    # 4. Wrong GameSave / encrypted Settings in GameSave slot produces clear guidance
    wrong_gs_b64 = base64.b64encode(encrypt_game_save(sample_cs, other_oid)).decode("ascii")
    r_mismatch = client.post(
        "/admin/api/v1/saves/import/preview",
        json={"userdata_b64": good_ud_b64, "gamesave_b64": wrong_gs_b64},
    )
    assert r_mismatch.status_code == 200
    mm = r_mismatch.json()
    assert mm["can_import"] is False
    assert mm["needs_source_identity"] is True
    assert expected_fn in mm["gamesave_error"]

    r_settings_in_gs = client.post(
        "/admin/api/v1/saves/import/preview",
        json={"userdata_b64": good_ud_b64, "gamesave_b64": mixed_settings_b64},
    )
    assert r_settings_in_gs.status_code == 200
    assert r_settings_in_gs.json()["can_import"] is False
    assert "Settings" in r_settings_in_gs.json()["gamesave_error"]

    # 5. Direct JSON bundle preview & manual OID GameSave filename calculation
    bundle_b64 = base64.b64encode(json.dumps(exp_bundle).encode("utf-8")).decode("ascii")
    r_bundle = client.post(
        "/admin/api/v1/saves/import/preview",
        json={"gamesave_b64": bundle_b64},
    )
    assert r_bundle.status_code == 200
    assert r_bundle.json()["can_import"] is True
    assert r_bundle.json()["save_preview"]["gamesave_kind"] == "bundle"

    r_manual_oid = client.post(
        "/admin/api/v1/saves/import/preview",
        json={"source_object_id": src_oid},
    )
    assert r_manual_oid.status_code == 200
    assert r_manual_oid.json()["object_id_source"] == "manual"
    assert r_manual_oid.json()["expected_gamesave_filename"] == expected_fn
    assert r_manual_oid.json()["expected_gamesave_backup_filename"] == f"{expected_fn}_backup"

    # 6. Random unrelated JSON is rejected on import & preview
    bogus_json_b64 = base64.b64encode(b'{"hello": "world"}').decode("ascii")
    r_bogus = client.post(
        "/admin/api/v1/saves/import",
        json={"gamesave_b64": bogus_json_b64},
    )
    assert r_bogus.status_code == 400
    assert "CloudSave" in r_bogus.json()["detail"] or "云存档" in r_bogus.json()["detail"]






