from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.database import SCHEMA_VERSION, Database
from app.resources.registry import load_default_registry
from app.services.container import ServiceContainer
from app.services.level_calculator import get_level_curve_dict


def test_v2_to_v4_database_migration_preserves_data_and_creates_indexes(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_v2.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE users (
            object_id TEXT PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            short_id TEXT NOT NULL UNIQUE,
            session_token TEXT NOT NULL UNIQUE,
            xdg_uid TEXT UNIQUE,
            display_name TEXT NOT NULL DEFAULT 'RotaenoPlayer',
            gem_free INTEGER NOT NULL DEFAULT 0,
            gem_paid INTEGER NOT NULL DEFAULT 0,
            friend_cap INTEGER NOT NULL DEFAULT 10,
            filled_survey_count INTEGER NOT NULL DEFAULT 0,
            total_online_spent_season_token INTEGER NOT NULL DEFAULT 0,
            inventory_sids_json TEXT NOT NULL DEFAULT '[]',
            season_data_json TEXT NOT NULL DEFAULT '{}',
            private_social_json TEXT NOT NULL DEFAULT '{}',
            login_record_json TEXT NOT NULL DEFAULT '{"Devices":{}}',
            auth_data_json TEXT NOT NULL DEFAULT '{}',
            extra_fields_json TEXT NOT NULL DEFAULT '{}',
            ban_reason TEXT,
            ban_until TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE purchased_items (
            user_id TEXT NOT NULL,
            item_sid TEXT NOT NULL,
            item_key TEXT NOT NULL DEFAULT '',
            purchased_at TEXT NOT NULL,
            PRIMARY KEY (user_id, item_sid)
        );
        CREATE TABLE local_spends (
            user_id TEXT NOT NULL,
            local_spend_id TEXT NOT NULL,
            local_spend_type TEXT NOT NULL,
            local_event_id TEXT NOT NULL DEFAULT '',
            gems_spent INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            PRIMARY KEY (user_id, local_spend_id)
        );
        INSERT INTO schema_meta (key, value) VALUES ('schema_version', '2');
        INSERT INTO users (
            object_id, username, short_id, session_token, xdg_uid, display_name, created_at, updated_at
        ) VALUES (
            '6700000000000000000000aa', 'legacy_user', 'leg001', 'tok_legacy', '999', 'LegacyPilot',
            '2026-01-01T00:00:00.000Z', '2026-01-01T00:00:00.000Z'
        );
        INSERT INTO purchased_items VALUES ('6700000000000000000000aa', 'main', 'abc', '2026-01-01T00:00:00.000Z');
        INSERT INTO local_spends VALUES ('6700000000000000000000aa', 'sp-1', 'Event', 'evt-1', 50, '2026-01-01T00:00:00.000Z');
        """
    )
    conn.commit()
    conn.close()

    db = Database(db_path)
    db.init_schema()

    with db.session() as c:
        ver = c.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()[0]
        assert int(ver) == SCHEMA_VERSION == 4
        u = c.execute("SELECT display_name FROM users WHERE object_id = ?", ("6700000000000000000000aa",)).fetchone()
        assert u[0] == "LegacyPilot"
        pi = c.execute("SELECT item_key FROM purchased_items WHERE user_id = ?", ("6700000000000000000000aa",)).fetchone()
        assert pi[0] == "abc"
        indexes = {
            r[0]
            for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index'").fetchall()
        }
        assert "idx_purchased_items_user_id" in indexes
        assert "idx_local_spends_user_event" in indexes
        tables = {
            r[0]
            for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
        assert {"system_state", "shop_overrides", "liveops_state"}.issubset(tables)


def test_v3_to_v4_migration_preserves_clock_promos_and_custom_overrides(tmp_path: Path, settings: Settings) -> None:
    import shutil

    res_copy = tmp_path / "resources"
    shutil.copytree(settings.resources_dir, res_copy, ignore=shutil.ignore_patterns("icons", "seeds"))

    db_path = tmp_path / "legacy_v3.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE users (
            object_id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, short_id TEXT NOT NULL UNIQUE,
            session_token TEXT NOT NULL UNIQUE, xdg_uid TEXT UNIQUE, display_name TEXT NOT NULL DEFAULT 'RotaenoPlayer',
            gem_free INTEGER NOT NULL DEFAULT 0, gem_paid INTEGER NOT NULL DEFAULT 0,
            friend_cap INTEGER NOT NULL DEFAULT 10, filled_survey_count INTEGER NOT NULL DEFAULT 0,
            total_online_spent_season_token INTEGER NOT NULL DEFAULT 0, inventory_sids_json TEXT NOT NULL DEFAULT '[]',
            season_data_json TEXT NOT NULL DEFAULT '{}', private_social_json TEXT NOT NULL DEFAULT '{}',
            login_record_json TEXT NOT NULL DEFAULT '{"Devices":{}}', auth_data_json TEXT NOT NULL DEFAULT '{}',
            extra_fields_json TEXT NOT NULL DEFAULT '{}', ban_reason TEXT, ban_until TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE purchased_items (
            user_id TEXT NOT NULL, item_sid TEXT NOT NULL, item_key TEXT NOT NULL DEFAULT '',
            purchased_at TEXT NOT NULL, PRIMARY KEY (user_id, item_sid)
        );
        CREATE TABLE server_configs (key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE item_listings (sid TEXT PRIMARY KEY, listing_json TEXT NOT NULL, sort_order INTEGER NOT NULL DEFAULT 0);
        """
    )
    conn.execute("INSERT INTO schema_meta VALUES ('schema_version', '3')")
    conn.execute(
        "INSERT INTO users (object_id, username, short_id, session_token, xdg_uid, display_name, created_at, updated_at) "
        "VALUES ('6700000000000000000000bb', 'v3_pilot', 'v3p001', 'tok_v3', '888', 'V3Pilot', '2026-01-01T00:00:00.000Z', '2026-01-01T00:00:00.000Z')"
    )
    conn.execute("INSERT INTO purchased_items VALUES ('6700000000000000000000bb', 'main', '', '2026-01-01T00:00:00.000Z')")
    conn.execute(
        "INSERT INTO server_configs VALUES (?, ?, ?)",
        (
            "season_config",
            json.dumps({
                "storeUrl": "https://custom.example/app",
                "latestVersion": "2.99.5",
                "defaultFriendCap": 30,
                "activeSeasonTokenMultiplier": None,
                "virtualClock": {"mode": "offset", "offsetSeconds": -12345, "anchorEventId": "custom-evt"},
            }),
            "2026-01-01T00:00:00.000Z",
        ),
    )
    conn.execute(
        "INSERT INTO server_configs VALUES (?, ?, ?)",
        ("custom_banner", json.dumps({"enabled": True}), "2026-01-01T00:00:00.000Z"),
    )
    # One unmodified item from catalog and one customized discount item
    items_data = json.loads((res_copy / "catalog" / "items.json").read_text(encoding="utf-8"))
    unmod = next(x for x in items_data["items"] if x["sid"] == "dlc-pack-bms-1")
    from app.resources.registry import item_to_shop_listing_dict
    unmod_listing = item_to_shop_listing_dict(
        next(x for x in load_default_registry().list_shop_items() if x.sid == "dlc-pack-bms-1")
    )
    custom_listing = item_to_shop_listing_dict(
        next(x for x in load_default_registry().list_shop_items() if x.sid == "dlc-pack-bms-2")
    )
    assert unmod_listing is not None and custom_listing is not None
    custom_listing["discountedPrice"] = 111
    custom_listing["currentPrice"] = 111
    conn.execute("INSERT INTO item_listings VALUES ('dlc-pack-bms-1', ?, 0)", (json.dumps(unmod_listing),))
    conn.execute("INSERT INTO item_listings VALUES ('dlc-pack-bms-2', ?, 1)", (json.dumps(custom_listing),))
    conn.commit()
    conn.close()

    cfg = Settings(
        config_path=tmp_path / "cfg.json",
        tables_dir=settings.tables_dir,
        data_dir=settings.data_dir,
        resources_dir=res_copy,
        icons_dir=settings.icons_dir,
        seeds_dir=settings.seeds_dir,
        db_path=db_path,
        auto_seed_on_startup=True,
    )
    container = ServiceContainer.build(cfg)
    assert container.liveops_repo.get_virtual_clock()["offsetSeconds"] == -12345
    assert container.liveops_repo.get_season_multiplier() == (True, None)
    assert container.liveops_repo.get_season_meta()["defaultFriendCap"] == 30
    assert container.liveops_repo.get_config_override("custom_banner") == {"enabled": True}
    # Unmodified bms-1 pruned from shop_overrides; customized bms-2 preserved
    assert container.liveops_repo.get_shop_override("dlc-pack-bms-1") is None
    assert container.liveops_repo.get_shop_override("dlc-pack-bms-2")["discountedPrice"] == 111
    assert container.catalog_service.get_listing("dlc-pack-bms-2")["discountedPrice"] == 111


def test_resource_overlay_hot_update_without_db_reset(tmp_path: Path, settings: Settings) -> None:
    import shutil

    res_copy = tmp_path / "resources"
    shutil.copytree(settings.resources_dir, res_copy, ignore=shutil.ignore_patterns("icons", "seeds"))

    cfg = Settings(
        config_path=tmp_path / "cfg.json",
        tables_dir=settings.tables_dir,
        data_dir=settings.data_dir,
        resources_dir=res_copy,
        icons_dir=settings.icons_dir,
        seeds_dir=settings.seeds_dir,
        db_path=tmp_path / "overlay.db",
        auto_seed_on_startup=True,
    )
    c1 = ServiceContainer.build(cfg)
    u = c1.user_repo.get_first()
    assert u is not None
    u["display_name"] = "PreserveOverlay"
    u["gem_free"] = 999
    c1.user_repo.upsert_user(u)
    c1.liveops_repo.set_virtual_clock({"mode": "offset", "offsetSeconds": -7777, "anchorEventId": "keep-me"})

    items_path = res_copy / "catalog" / "items.json"
    items_json = json.loads(items_path.read_text(encoding="utf-8"))
    items_json["items"].append(
        {
            "sid": "dlc-pack-resource-v4-new",
            "name": "新版本资源包",
            "subtitle": "测试",
            "category": "pack",
            "icon": None,
            "reference_price": 500,
            "is_pack_key_candidate": True,
            "shop": {
                "sort_order": 999,
                "object_id": "699999999999999999999999",
                "type_string": "Single",
                "type_enum": 0,
                "created_at": "2026-12-01T00:00:00Z",
                "updated_at": "2026-12-01T00:00:00Z",
                "acl": None,
                "base_price": 500,
                "discounted_price": -1,
                "discount_end_time": None,
                "discount_local_end_time": "0001-01-01T00:00:00",
                "bundle_items": None,
                "bundle_pricing_data": None,
                "is_retired": False,
                "retire_time_or_null": None,
            },
        }
    )
    items_path.write_text(json.dumps(items_json, ensure_ascii=False, indent=2), encoding="utf-8")

    xdg_path = res_copy / "sdk" / "xdg_presets.json"
    xdg_json = json.loads(xdg_path.read_text(encoding="utf-8"))
    xdg_json["ip_region"]["city"] = "Hangzhou"
    xdg_path.write_text(json.dumps(xdg_json, ensure_ascii=False, indent=2), encoding="utf-8")

    c2 = ServiceContainer.build(cfg)
    u_after = c2.user_repo.get_by_object_id(u["object_id"])
    assert u_after is not None
    assert u_after["display_name"] == "PreserveOverlay"
    assert u_after["gem_free"] == 999
    assert c2.liveops_repo.get_virtual_clock()["offsetSeconds"] == -7777
    assert c2.catalog_service.get_listing("dlc-pack-resource-v4-new") is not None
    assert c2.resources.xdg_presets.ip_region["city"] == "Hangzhou"


def test_unmatched_request_tracker_and_debug_api(client: TestClient) -> None:
    r1 = client.get("/api/future/v3/unknown", params={"ver": "3.0"})
    assert r1.status_code == 404
    r1b = client.get("/api/future/v3/unknown", params={"ver": "3.0"})
    assert r1b.status_code == 404

    r2 = client.get("/https://future-host.xd.cn/v3/check")
    assert r2.status_code == 404

    r3 = client.post("/1.1/call/FutureNewCloudFn", json={"Foo": 1, "Bar": 2})
    assert r3.status_code == 404

    # /admin/api/* 404 must not pollute game unmatched tracker
    assert client.get("/admin/api/v1/not-existing").status_code == 404

    dbg = client.get("/admin/api/v1/debug/unmatched")
    assert dbg.status_code == 200
    items = dbg.json()["items"]
    by_path = {x["path_or_func"]: x for x in items}
    assert "/api/future/v3/unknown" in by_path
    assert by_path["/api/future/v3/unknown"]["hit_count"] == 2
    assert by_path["/v3/check"]["target_host"] == "future-host.xd.cn"
    assert by_path["FutureNewCloudFn"]["kind"] == "cloud_function"
    assert by_path["FutureNewCloudFn"]["query_or_keys"] == "Bar,Foo"

    clr = client.delete("/admin/api/v1/debug/unmatched")
    assert clr.status_code == 200
    assert clr.json()["cleared"] == 3
    assert client.get("/admin/api/v1/debug/unmatched").json()["count"] == 0


def test_metadata_game_version_level_curve_and_multi_season_patch(client: TestClient, auth_headers: dict[str, str]) -> None:
    profile = load_default_registry().profile
    meta = client.get("/admin/api/v1/metadata").json()
    assert meta["game_version"] == profile.client_version
    assert meta["level_curve"] == get_level_curve_dict()

    # Multi-season patch on s1 must keep s0 isolated and update active save SeasonDataById['s1']
    r_s0 = client.patch(
        "/admin/api/v1/events/active-save/seasons/s0",
        json={"online_levels": ["e1"], "online_spent_token": 100},
    )
    assert r_s0.status_code == 200

    r_s1 = client.patch(
        "/admin/api/v1/events/active-save/seasons/s1",
        json={"online_levels": ["s1_lv1", "s1_lv2"], "online_spent_token": 350, "final_boss_highest_cleared": 2},
    )
    assert r_s1.status_code == 200

    upd = client.post("/1.1/call/CheckForUpdatesV2", json={}, headers=auth_headers).json()["result"]
    by_id = upd["allSeasonOnlineData"]["seasonDataById"]
    assert by_id["s0"]["levels"] == ["e1"]
    assert by_id["s1"]["levels"] == ["s1_lv1", "s1_lv2"]
    assert upd["allSeasonOnlineData"]["totalOnlineSpentSeasonToken"] == 350


def test_tables_and_data_directory_separation_and_env_overrides(tmp_path: Path, monkeypatch) -> None:
    from app.core.config import DEFAULT_DATA_DIR, DEFAULT_TABLES_DIR, get_settings

    for key in (
        "FLORI_TABLES_DIR", "ROTAENO_TABLES_DIR",
        "FLORI_DATA_DIR", "ROTAENO_DATA_DIR",
        "FLORI_RESOURCES_DIR", "ROTAENO_RESOURCES_DIR",
        "FLORI_ICONS_DIR", "ROTAENO_ICONS_DIR",
        "FLORI_SEEDS_DIR", "ROTAENO_SEEDS_DIR",
        "FLORI_DB_PATH", "ROTAENO_DB_PATH",
    ):
        monkeypatch.delenv(key, raising=False)

    missing_cfg = tmp_path / "missing_config.json"
    default_cfg = get_settings(missing_cfg)
    assert default_cfg.tables_dir == DEFAULT_TABLES_DIR
    assert default_cfg.tables_dir.name == "Tables"
    assert default_cfg.data_dir == DEFAULT_DATA_DIR
    assert default_cfg.data_dir.name == "data"
    assert default_cfg.resources_dir == DEFAULT_TABLES_DIR
    assert default_cfg.icons_dir == DEFAULT_TABLES_DIR / "icons"
    assert default_cfg.seeds_dir == DEFAULT_TABLES_DIR / "seeds"
    assert default_cfg.db_path == DEFAULT_DATA_DIR / "runtime" / "rotaeno.db"

    custom_tables = tmp_path / "CustomTables"
    custom_data = tmp_path / "CustomData"
    monkeypatch.setenv("FLORI_TABLES_DIR", str(custom_tables))
    monkeypatch.setenv("FLORI_DATA_DIR", str(custom_data))
    overridden = get_settings(missing_cfg)
    assert overridden.tables_dir == custom_tables
    assert overridden.resources_dir == custom_tables
    assert overridden.icons_dir == custom_tables / "icons"
    assert overridden.seeds_dir == custom_tables / "seeds"
    assert overridden.data_dir == custom_data
    assert overridden.db_path == custom_data / "runtime" / "rotaeno.db"

    custom_icons = tmp_path / "ExtraIcons"
    monkeypatch.setenv("FLORI_ICONS_DIR", str(custom_icons))
    assert get_settings(missing_cfg).icons_dir == custom_icons
