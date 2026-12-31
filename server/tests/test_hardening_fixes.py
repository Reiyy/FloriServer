from __future__ import annotations

import base64
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.resources.validator import validate_resources
from app.services.container import ServiceContainer
from app.services.errors import ApiErrorCode
from tests.conftest import build_lc_sign_headers


def _extract_inner_error(resp_json: dict) -> dict:
    return json.loads(resp_json["error"])


def test_database_transaction_rollback_preserves_atomicity(tmp_path: Path, settings: Settings) -> None:
    cfg = Settings(
        config_path=tmp_path / "cfg.json",
        tables_dir=settings.tables_dir,
        data_dir=settings.data_dir,
        resources_dir=settings.resources_dir,
        icons_dir=settings.icons_dir,
        seeds_dir=settings.seeds_dir,
        db_path=tmp_path / "tx_test.db",
        auto_seed_on_startup=True,
    )
    container = ServiceContainer.build(cfg)
    user = container.user_repo.get_first()
    assert user is not None
    uid = user["object_id"]
    orig_free = int(user["gem_free"])

    with pytest.raises(RuntimeError, match="boom"):
        with container.db.transaction():
            u = container.user_repo.get_by_object_id(uid)
            assert u is not None
            u["gem_free"] = orig_free + 9999
            container.user_repo.upsert_user(u)
            container.user_repo.add_purchased_item(uid, "tx-temp-pack", "", "2026-01-01T00:00:00.000Z")
            raise RuntimeError("boom")

    after = container.user_repo.get_by_object_id(uid)
    assert after is not None
    assert int(after["gem_free"]) == orig_free
    assert "tx-temp-pack" not in container.user_repo.get_purchased_items(uid)


def test_incremental_pack_sync_on_existing_db_upgrade(tmp_path: Path, settings: Settings) -> None:
    res_copy = tmp_path / "resources"
    shutil.copytree(settings.resources_dir, res_copy, ignore=shutil.ignore_patterns("icons", "seeds"))
    db_path = tmp_path / "upgrade.db"

    for auto_seed in (True, False):
        cfg = Settings(
            config_path=tmp_path / "cfg.json",
            tables_dir=settings.tables_dir,
            data_dir=settings.data_dir,
            resources_dir=res_copy,
            icons_dir=settings.icons_dir,
            seeds_dir=settings.seeds_dir,
            db_path=db_path,
            auto_seed_on_startup=True if auto_seed else False,
        )
        c1 = ServiceContainer.build(cfg)
        if not auto_seed:
            assert c1.pack_repo.count() >= 94
        existing_main = c1.pack_repo.get_by_sid("main")
        assert existing_main is not None
        main_key_before = existing_main["raw_key_b64"]

        new_sid = f"dlc-pack-future-sync-{int(auto_seed)}"
        items_path = res_copy / "catalog" / "items.json"
        items_json = json.loads(items_path.read_text(encoding="utf-8"))
        items_json["items"].append(
            {
                "sid": new_sid,
                "name": "增量同步测试曲包",
                "subtitle": "",
                "category": "pack",
                "icon": None,
                "reference_price": 600,
                "is_pack_key_candidate": True,
                "shop": None,
            }
        )
        items_path.write_text(json.dumps(items_json, ensure_ascii=False, indent=2), encoding="utf-8")

        c2 = ServiceContainer.build(cfg)
        synced = c2.pack_repo.get_by_sid(new_sid)
        assert synced is not None
        assert synced["name"] == "增量同步测试曲包"
        assert synced["raw_key_b64"] == ""
        assert c2.pack_repo.get_by_sid("main")["raw_key_b64"] == main_key_before


def test_unmatched_capture_covers_classes_bodies_and_redacts_secrets(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    r_http = client.post(
        "/api/future/v4/probe",
        json={"clientFeature": "chart-sync", "version": 4},
        headers={"X-LC-Session": "secret-token-should-not-leak", "User-Agent": "RotaenoProbe/4.0"},
    )
    assert r_http.status_code == 404

    r_cls_get = client.get("/1.1/classes/FutureLeaderboard", params={"where": '{"song":"x"}'}, headers=auth_headers)
    assert r_cls_get.status_code == 200
    assert r_cls_get.json() == {"results": []}

    r_cls_post = client.post(
        "/1.1/classes/FutureLeaderboard",
        json={"score": 1009999},
        headers=auth_headers,
    )
    assert r_cls_post.status_code == 403

    r_fn = client.post(
        "/1.1/call/FutureEventClaim",
        json={"EventId": "evt-future", "Amount": 5},
        headers=auth_headers,
    )
    assert r_fn.status_code == 404

    dbg = client.get("/admin/api/v1/debug/unmatched")
    assert dbg.status_code == 200
    items = dbg.json()["items"]
    by_key = {(x["kind"], x["method"], x["path_or_func"]): x for x in items}

    http_entry = by_key[("http", "POST", "/api/future/v4/probe")]
    assert "chart-sync" in http_entry["sample_body"]
    assert "RotaenoProbe/4.0" in http_entry["sample_headers"]
    assert "secret-token-should-not-leak" not in http_entry["sample_headers"]

    cls_get_entry = by_key[("leancloud_class", "GET", "/1.1/classes/FutureLeaderboard")]
    assert "where=" in cls_get_entry["query_or_keys"]

    cls_post_entry = by_key[("leancloud_class", "POST", "/1.1/classes/FutureLeaderboard")]
    assert "1009999" in cls_post_entry["sample_body"]
    # Must not be double-recorded as kind="http"
    assert ("http", "POST", "/1.1/classes/FutureLeaderboard") not in by_key

    fn_entry = by_key[("cloud_function", "POST", "FutureEventClaim")]
    assert "evt-future" in fn_entry["sample_body"]


def test_redeem_code_respects_virtual_clock_and_mock_pay_page(
    client: TestClient, auth_headers: dict[str, str], primary_user: dict[str, object]
) -> None:
    rc_create = client.post(
        "/admin/api/v1/redeem-codes",
        json={
            "code": "TIMED_GIFT_2025",
            "rewards": [{"Type": "Gems", "Amount": 300}],
            "max_uses": 5,
            "expires_at": "2025-06-01T00:00:00Z",
            "enabled": True,
        },
    )
    assert rc_create.status_code == 200

    # Shift virtual clock to 2025-06-15 -> expired
    from datetime import datetime, timezone

    offset_after = int(
        (datetime(2025, 6, 15, 0, 0, 0, tzinfo=timezone.utc) - datetime.now(timezone.utc)).total_seconds()
    )
    client.put("/admin/api/v1/events/clock", json={"mode": "offset", "offset_seconds": offset_after})
    r_exp = client.post("/1.1/call/UseRedeemCode", json={"Code": "TIMED_GIFT_2025"}, headers=auth_headers)
    assert r_exp.status_code == 400
    assert _extract_inner_error(r_exp.json())["code"] == int(ApiErrorCode.REDEEM_CODE_EXPIRED)

    # Shift virtual clock back to 2025-05-15 -> valid
    offset_before = int(
        (datetime(2025, 5, 15, 0, 0, 0, tzinfo=timezone.utc) - datetime.now(timezone.utc)).total_seconds()
    )
    client.put("/admin/api/v1/events/clock", json={"mode": "offset", "offset_seconds": offset_before})
    r_ok = client.post("/1.1/call/UseRedeemCode", json={"Code": "TIMED_GIFT_2025"}, headers=auth_headers)
    assert r_ok.status_code == 200
    assert r_ok.json()["result"]["redeemedRewards"][0]["Amount"] == 300

    client.put("/admin/api/v1/events/clock", json={"mode": "realtime"})

    # Mock pay HTML route completes order when ?complete=1
    before_paid = int(client.get("/1.1/users/me", headers=auth_headers).json()["mirrorPaidGemAmount"])
    r_ord = client.post(
        "/trade/v1/client/createOrder",
        json={"userId": primary_user["xdg_uid"], "productId": "rotaeno.cn.credits.60"},
    )
    assert r_ord.status_code == 200
    trade_no = r_ord.json()["data"]["tradeNo"]

    r_page = client.get(f"/pay/mock/{trade_no}")
    assert r_page.status_code == 200
    assert "pending" in r_page.text

    r_complete = client.get(f"/pay/mock/{trade_no}", params={"complete": "true"})
    assert r_complete.status_code == 200
    assert "paid" in r_complete.text

    after_paid = int(client.get("/1.1/users/me", headers=auth_headers).json()["mirrorPaidGemAmount"])
    assert after_paid == before_paid + 60
    assert client.get("/pay/mock/nonexistent_trade").status_code == 404


def test_store_character_purchase_unlocks_cloudsave_and_overwrite_replaces_packs(
    client: TestClient, auth_headers: dict[str, str], primary_user: dict[str, object]
) -> None:
    uid = str(primary_user["object_id"])
    listings = client.get("/admin/api/v1/catalog/listings").json()["items"]
    char_listing = next(x for x in listings if x["item"]["sid"] == "dlc-character-bolt_rabbit")
    price = int(char_listing.get("currentPrice", char_listing.get("basePrice", 0)))

    client.patch(f"/admin/api/v1/users/{uid}", json={"gem_free": price + 500})
    r_buy = client.post(
        "/1.1/call/PurchaseItem",
        json={"ItemSid": "dlc-character-bolt_rabbit", "TryPurchasePrice": price},
        headers=auth_headers,
    )
    assert r_buy.status_code == 200

    prof = client.get("/admin/api/v1/active-save/profile").json()
    assert "character_bolt_rabbit" in prof["unlocked_collectables"]["characters"]

    clean_bundle = client.get(f"/admin/api/v1/saves/{uid}/export").json()
    client.post(
        f"/admin/api/v1/users/{uid}/inventory",
        json={"item_sid": "stale-pack-to-be-replaced", "item_key": ""},
    )
    assert "stale-pack-to-be-replaced" in client.get(f"/admin/api/v1/users/{uid}").json()["purchased_items"]

    r_ov = client.post(
        "/admin/api/v1/saves/import",
        json={
            "gamesave_b64": base64.b64encode(json.dumps(clean_bundle).encode("utf-8")).decode("ascii"),
            "mode": "overwrite",
            "target_object_id": uid,
            "activate": True,
        },
    )
    assert r_ov.status_code == 200
    assert "stale-pack-to-be-replaced" not in client.get(f"/admin/api/v1/users/{uid}").json()["purchased_items"]


def test_empty_seasons_overview_safe_and_validator_catches_bad_season_refs(
    tmp_path: Path, settings: Settings
) -> None:
    res_copy = tmp_path / "resources"
    shutil.copytree(settings.resources_dir, res_copy, ignore=shutil.ignore_patterns("icons", "seeds"))

    # 1. Validator catches broken season references cleanly
    seasons_path = res_copy / "catalog" / "seasons.json"
    seasons_data = json.loads(seasons_path.read_text(encoding="utf-8"))
    seasons_data["seasons"]["s0"]["level_sources"][1]["source_event_id"] = "missing-event-xyz"
    seasons_data["seasons"]["s0"]["shop_items"][0]["badge_id"] = "missing-badge-xyz"
    seasons_path.write_text(json.dumps(seasons_data, ensure_ascii=False, indent=2), encoding="utf-8")

    bad_report = validate_resources(res_copy, icons_dirs=[settings.icons_dir])
    assert not bad_report.ok
    assert any("missing-event-xyz" in e for e in bad_report.errors)
    assert any("missing-badge-xyz" in e for e in bad_report.errors)

    # 2. Empty seasons.json does not crash /events/overview
    seasons_path.write_text(json.dumps({"seasons": {}}, ensure_ascii=False), encoding="utf-8")
    from app.main import create_app

    cfg = Settings(
        config_path=tmp_path / "cfg.json",
        tables_dir=settings.tables_dir,
        data_dir=settings.data_dir,
        resources_dir=res_copy,
        icons_dir=settings.icons_dir,
        seeds_dir=settings.seeds_dir,
        db_path=tmp_path / "empty_seasons.db",
        auto_seed_on_startup=True,
    )
    app = create_app(cfg)
    with TestClient(app) as c:
        assert c.post("/admin/api/v1/auth/login", json={"password": cfg.admin_password}).status_code == 200
        r_ov = c.get("/admin/api/v1/events/overview")
        assert r_ov.status_code == 200
        assert r_ov.json()["seasons"] == {}
        assert r_ov.json()["season_s0"] is None

        # Optional enforceMinClientVersion triggers CLIENT_VERSION_OUTDATED
        cfgs = c.get("/admin/api/v1/configs").json()
        sc = dict(cfgs["season_config"])
        sc["enforceMinClientVersion"] = True
        c.put("/admin/api/v1/configs/season_config", json={"value": sc})
        u = c.get("/admin/api/v1/users").json()[0]
        detail = c.get(f"/admin/api/v1/users/{u['object_id']}").json()
        headers = build_lc_sign_headers(cfg, session_token=detail["session_token"])
        r_old = c.post(
            "/1.1/call/CheckForUpdatesV2",
            json={"PlatformCode": "taptap", "ClientVersion": "1.0.0"},
            headers=headers,
        )
        assert r_old.status_code == 400
        assert _extract_inner_error(r_old.json())["code"] == int(ApiErrorCode.CLIENT_VERSION_OUTDATED)


def test_validator_catches_invalid_compatible_client_versions(
    tmp_path: Path, settings: Settings
) -> None:
    res_copy = tmp_path / "resources"
    shutil.copytree(settings.resources_dir, res_copy, ignore=shutil.ignore_patterns("icons", "seeds"))
    profile_path = res_copy / "game_profile.json"
    prof = json.loads(profile_path.read_text(encoding="utf-8"))
    prof["client_version"] = "3.1.0"
    prof["supported_client_min_version"] = "2.99.0"
    prof["compatible_client_versions"] = ["2.99.0", "3.2.0", "2.26.0", "bad-ver"]
    profile_path.write_text(json.dumps(prof, ensure_ascii=False, indent=2), encoding="utf-8")

    bad_report = validate_resources(res_copy, icons_dirs=[settings.icons_dir])
    assert not bad_report.ok
    assert any("3.2.0" in err for err in bad_report.errors)
    assert any("2.26.0" in err for err in bad_report.errors)
    assert any("bad-ver" in err for err in bad_report.errors)


def test_profile_unlocked_characters_uses_pack_rules_and_catalog_category(
    tmp_path: Path, settings: Settings
) -> None:
    res_copy = tmp_path / "resources"
    shutil.copytree(settings.resources_dir, res_copy, ignore=shutil.ignore_patterns("icons", "seeds"))

    profile_path = res_copy / "game_profile.json"
    prof = json.loads(profile_path.read_text(encoding="utf-8"))
    prof["pack_rules"]["prefix_categories"].append({"prefix": "dlc-char-", "category": "character"})
    prof["pack_rules"]["slug_strip_prefixes"].append("dlc-char-")
    profile_path.write_text(json.dumps(prof, ensure_ascii=False, indent=2), encoding="utf-8")

    items_path = res_copy / "catalog" / "items.json"
    items_data = json.loads(items_path.read_text(encoding="utf-8"))
    items_data["items"].append(
        {
            "sid": "custom-pilot-pack",
            "name": "Custom Pilot",
            "subtitle": "",
            "category": "character",
            "icon": None,
            "reference_price": 100,
            "is_pack_key_candidate": False,
            "shop": None,
        }
    )
    items_path.write_text(json.dumps(items_data, ensure_ascii=False, indent=2), encoding="utf-8")

    from app.main import create_app

    cfg = Settings(
        config_path=tmp_path / "cfg.json",
        tables_dir=settings.tables_dir,
        data_dir=settings.data_dir,
        resources_dir=res_copy,
        icons_dir=settings.icons_dir,
        seeds_dir=settings.seeds_dir,
        db_path=tmp_path / "char_rules.db",
        auto_seed_on_startup=True,
    )
    with TestClient(create_app(cfg)) as c:
        assert c.post("/admin/api/v1/auth/login", json={"password": cfg.admin_password}).status_code == 200
        uid = c.get("/admin/api/v1/users").json()[0]["object_id"]
        assert c.post(f"/admin/api/v1/users/{uid}/inventory", json={"item_sid": "dlc-char-nova", "item_key": ""}).status_code == 200
        assert c.post(f"/admin/api/v1/users/{uid}/inventory", json={"item_sid": "custom-pilot-pack", "item_key": ""}).status_code == 200
        assert c.post(f"/admin/api/v1/users/{uid}/inventory", json={"item_sid": "dlc-pack-bms-1", "item_key": ""}).status_code == 200

        unlocked = c.get("/admin/api/v1/active-save/profile").json()["unlocked_collectables"]["characters"]
        assert "character_nova" in unlocked
        assert "character_custom-pilot-pack" in unlocked
        assert "character_dlc-pack-bms-1" not in unlocked
        assert "character_bms-1" not in unlocked
