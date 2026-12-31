from __future__ import annotations

import base64
import copy
import json
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from app.core.clock import get_loop_runtime_state, resolve_server_utc_now
from app.services.save_codec import encrypt_game_save, encrypt_item_key, encrypt_settings_save
from tests.conftest import build_lc_sign_headers


def test_events_overview_presets_and_multiplier_control(
    client: TestClient,
    auth_headers: dict[str, str],
    expected_listings_count: int,
    event_presets_summary: dict[str, int],
) -> None:
    ov = client.get("/admin/api/v1/events/overview")
    assert ov.status_code == 200
    body = ov.json()
    assert body["summary"]["total_presets"] == event_presets_summary["total_events"]
    assert body["summary"]["available_events"] == event_presets_summary["available_events"]
    assert (
        body["summary"]["unavailable_events"]
        == body["summary"]["total_presets"] - event_presets_summary["available_events"]
    )
    by_id = {e["id"]: e for e in body["events"]}
    for ok_id in (
        "s0",
        "april-fools-2026",
        "20261126_rerun-bounty-sc3",
        "20261112_rerun-bounty-sc2",
        "20261028_rerun-bounty-sc1",
        "20251205-bounty-sc3",
        "20250530-bounty-sc2",
        "20241205-bounty-sc1",
    ):
        assert by_id[ok_id]["has_client_assets"] is True
    for missing_id in ("20250530-bounty-musedash", "20250424-risk-deemo2", "20240718-bounty-arcaea"):
        assert missing_id in by_id
        assert by_id[missing_id]["has_client_assets"] is False
        assert by_id[missing_id]["client_assets_status"] in ("partial", "none")
    assert len(body["promos"]) == expected_listings_count
    assert body["active_save"] is not None
    assert "season_s0" in body
    assert "seasons" in body and "s0" in body["seasons"]
    assert len(body["season_s0"]["preset"]["level_sources"]) == event_presets_summary["season_level_sources_count"]
    assert len(body["season_s0"]["preset"]["shop_items"]) == event_presets_summary["season_shop_items_count"]

    r_off = client.put(
        "/admin/api/v1/events/multiplier",
        json={"enabled": False, "multiplier_rate": 2},
    )
    assert r_off.status_code == 200
    assert r_off.json()["multiplier"]["enabled"] is False
    upd_off = client.post("/1.1/call/CheckForUpdatesV2", json={}, headers=auth_headers)
    assert upd_off.status_code == 200
    assert upd_off.json()["result"]["activeSeasonTokenMultiplier"] is None

    r_on = client.put(
        "/admin/api/v1/events/multiplier",
        json={"enabled": True, "multiplier_rate": 3, "duration_days": 10},
    )
    assert r_on.status_code == 200
    assert r_on.json()["multiplier"]["multiplier_rate"] == 3
    upd_on = client.post("/1.1/call/CheckForUpdatesV2", json={}, headers=auth_headers)
    assert upd_on.json()["result"]["activeSeasonTokenMultiplier"]["multiplierRate"] == 3


def test_virtual_clock_alignment_and_promo_sync(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    # Align to historical event 20240718-bounty-arcaea (2024-08-15 ~ 2024-09-25)
    r_align = client.put(
        "/admin/api/v1/events/clock",
        json={"align_event_id": "20240718-bounty-arcaea", "sync_promo_end_time": True},
    )
    assert r_align.status_code == 200
    data = r_align.json()
    assert data["clock"]["mode"] == "offset"
    assert data["clock"]["anchor_event_id"] == "20240718-bounty-arcaea"
    assert data["clock"]["server_now_utc"].startswith("2024-08-")
    arcaea = next(e for e in data["events"] if e["id"] == "20240718-bounty-arcaea")
    assert arcaea["server_status"] == "active"
    assert arcaea["is_visible_in_lobby"] is True

    upd = client.post("/1.1/call/CheckForUpdatesV2", json={}, headers=auth_headers)
    assert upd.status_code == 200
    assert upd.json()["result"]["serverTimeUtc"].startswith("2024-08-")

    # Billboard 'now' also follows virtual clock
    bb_dot = client.post("/billboard/rest-api/v1/dot/read", json={})
    assert bb_dot.status_code == 200
    dot_now = int(bb_dot.json()["now"])
    assert datetime(2024, 8, 1, tzinfo=timezone.utc).timestamp() <= dot_now <= datetime(2024, 9, 1, tzinfo=timezone.utc).timestamp()

    # Fast-forward past 2026-12-10 with sync_promo_end_time=True -> timed promos & multiplier auto-extended
    offset_to_2027 = int((datetime(2027, 2, 1, 12, 0, 0, tzinfo=timezone.utc) - datetime.now(timezone.utc)).total_seconds())
    r_fwd = client.put(
        "/admin/api/v1/events/clock",
        json={
            "mode": "offset",
            "offset_seconds": offset_to_2027,
            "sync_promo_end_time": True,
        },
    )
    assert r_fwd.status_code == 200
    fwd_data = r_fwd.json()
    assert fwd_data["clock"]["server_now_utc"].startswith("2027-02-01T")
    assert fwd_data["multiplier"]["is_active_at_server_time"] is True

    # Reject deprecated 'fixed' mode at API boundary
    r_fixed = client.put("/admin/api/v1/events/clock", json={"mode": "fixed"})
    assert r_fixed.status_code == 422

    r_rt = client.put("/admin/api/v1/events/clock", json={"mode": "realtime", "sync_promo_end_time": True})
    assert r_rt.status_code == 200
    assert r_rt.json()["clock"]["mode"] == "realtime"


def test_virtual_clock_loop_mode_wrapping_and_api(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    # 1. Pure wrap-around math verification
    cfg = {
        "virtualClock": {
            "mode": "loop",
            "loopStartUtc": "2026-10-28T04:00:00Z",
            "loopEndUtc": "2026-11-10T04:00:00Z",  # exactly 13 days
            "loopAnchorRealUtc": "2026-11-25T00:00:00Z",
            "anchorEventId": "20261028_rerun-bounty-sc1",
        }
    }
    t0 = datetime(2026, 11, 25, 0, 0, 0, tzinfo=timezone.utc)
    assert resolve_server_utc_now(cfg, real_now=t0) == datetime(2026, 10, 28, 4, 0, 0, tzinfo=timezone.utc)
    # 3 days + 5 hours later -> advances 1:1
    t1 = t0 + timedelta(days=3, hours=5)
    assert resolve_server_utc_now(cfg, real_now=t1) == datetime(2026, 10, 31, 9, 0, 0, tzinfo=timezone.utc)
    # Exactly 13 days + 2 hours later -> wraps back to loopStart + 2h (cycle 2)
    t2 = t0 + timedelta(days=13, hours=2)
    assert resolve_server_utc_now(cfg, real_now=t2) == datetime(2026, 10, 28, 6, 0, 0, tzinfo=timezone.utc)
    st2 = get_loop_runtime_state(cfg, real_now=t2)
    assert st2["active"] is True
    assert st2["cycle_count"] == 2
    assert st2["span_seconds"] == 13 * 86400

    # 2. One-click event loop alignment via API
    r_loop = client.put(
        "/admin/api/v1/events/clock",
        json={
            "mode": "loop",
            "align_event_id": "20261028_rerun-bounty-sc1",
            "sync_promo_end_time": True,
        },
    )
    assert r_loop.status_code == 200
    body = r_loop.json()
    clk = body["clock"]
    assert clk["mode"] == "loop"
    assert clk["anchor_event_id"] == "20261028_rerun-bounty-sc1"
    assert clk["loop_start_utc"] == "2026-10-28T04:00:00Z"
    assert clk["loop_end_utc"] == "2026-11-10T15:59:59Z"
    assert clk["loop_span_seconds"] > 12 * 86400
    assert clk["loop_cycle_count"] == 1
    assert clk["loop_next_reset_real_utc"] is not None
    sc1 = next(e for e in body["events"] if e["id"] == "20261028_rerun-bounty-sc1")
    assert sc1["server_status"] == "active"
    assert sc1["is_visible_in_lobby"] is True

    # Health exposes loop mode with advance_realtime=True for TimeHookBridge
    health = client.get("/admin/api/v1/health")
    assert health.status_code == 200
    vc = health.json()["virtual_clock"]
    assert vc["enabled"] is True
    assert vc["mode"] == "loop"
    assert vc["advance_realtime"] is True
    assert vc["loop_start_utc"] == "2026-10-28T04:00:00Z"
    assert vc["loop_end_utc"] == "2026-11-10T15:59:59Z"

    upd = client.post("/1.1/call/CheckForUpdatesV2", json={}, headers=auth_headers)
    assert upd.status_code == 200
    assert upd.json()["result"]["serverTimeUtc"].startswith("2026-10-28T04:")

    # 3. Custom loop window & validation
    r_bad = client.put(
        "/admin/api/v1/events/clock",
        json={
            "mode": "loop",
            "loop_start_utc": "2026-11-10T00:00:00Z",
            "loop_end_utc": "2026-11-09T00:00:00Z",
        },
    )
    assert r_bad.status_code == 400

    r_custom = client.put(
        "/admin/api/v1/events/clock",
        json={
            "mode": "loop",
            "loop_start_utc": "2025-05-20T00:00:00Z",
            "loop_end_utc": "2025-06-20T00:00:00Z",
            "loop_initial_utc": "2025-05-25T12:00:00Z",
            "anchor_event_id": "20250530-bounty-sc2",
        },
    )
    assert r_custom.status_code == 200
    assert r_custom.json()["clock"]["server_now_utc"].startswith("2025-05-25T12:")

    # 4. Switching back to realtime clears loop fields
    r_rt = client.put("/admin/api/v1/events/clock", json={"mode": "realtime"})
    assert r_rt.status_code == 200
    assert r_rt.json()["clock"]["mode"] == "realtime"
    assert r_rt.json()["clock"]["loop_start_utc"] is None
    assert r_rt.json()["clock"]["loop_span_seconds"] == 0


def test_shop_promo_batch_and_billboard_and_purchase_consistency(
    client: TestClient, settings
) -> None:
    # Blank 0-gem save for free-purchase test
    r_new = client.post(
        "/admin/api/v1/saves",
        json={"display_name": "活动测试小号", "short_id": "evt001", "grant_main_key": True, "activate": True},
    )
    assert r_new.status_code == 200
    new_oid = r_new.json()["object_id"]
    detail = client.get(f"/admin/api/v1/users/{new_oid}").json()
    alt_headers = build_lc_sign_headers(settings, session_token=detail["session_token"])

    r_free = client.post(
        "/admin/api/v1/events/promos/batch",
        json={"item_sids": ["dlc-single-doppelganger"], "action": "set_free", "duration_days": 7},
    )
    assert r_free.status_code == 200
    doppel = next(p for p in r_free.json()["promos"] if p["item_sid"] == "dlc-single-doppelganger")
    assert doppel["current_price"] == 0
    assert doppel["has_discount"] is True

    buy = client.post(
        "/1.1/call/PurchaseItem",
        json={"ItemSid": "dlc-single-doppelganger", "TryPurchasePrice": 0},
        headers=alt_headers,
    )
    assert buy.status_code == 200

    # Set an already-expired discount end time on dlc-pack-side-sc3 -> evaluated price must fall back to basePrice
    client.post(
        "/admin/api/v1/events/promos/batch",
        json={
            "item_sids": ["dlc-pack-side-sc3"],
            "action": "set_discount",
            "discounted_price": 123,
            "end_time_utc": "2023-01-01T00:00:00Z",
        },
    )
    upd = client.post("/1.1/call/CheckForUpdatesV2", json={}, headers=alt_headers).json()["result"]
    sc3_listing = next(x for x in upd["itemListings"] if x["item"]["sid"] == "dlc-pack-side-sc3")
    assert sc3_listing["hasDiscount"] is False
    assert sc3_listing["currentPrice"] == sc3_listing["basePrice"]

    # Multi-notice billboard update (2 activity + 2 game notices preserve full contents)
    r_bb = client.put(
        "/admin/api/v1/events/billboard",
        json={
            "show_red_dot": False,
            "activity_notices": [
                {
                    "id": 99001,
                    "type": "activity",
                    "short_title": "本地复刻公告",
                    "long_title": "复刻测试开启",
                    "content_text": "第一行\n第二行",
                    "image_url": "",
                    "jump_location": "content",
                    "jump_link": "",
                    "publish_time": 1795000000,
                    "expire_time": 0,
                },
                {
                    "id": 99002,
                    "type": "activity",
                    "short_title": "第二条活动",
                    "long_title": "第二条副标题",
                    "content_text": "次条活动正文",
                    "image_url": "https://example.com/act2.png",
                    "jump_location": "content",
                    "jump_link": "",
                    "publish_time": 1794990000,
                    "expire_time": 0,
                },
            ],
            "game_notices": [
                {
                    "id": 99101,
                    "type": "update",
                    "short_title": "版本公告一",
                    "long_title": "主标题一",
                    "content_text": "游戏正文一",
                    "image_url": "",
                    "jump_location": "content",
                    "jump_link": "",
                    "publish_time": 1795000000,
                    "expire_time": 0,
                },
                {
                    "id": 99102,
                    "type": "update",
                    "short_title": "版本公告二",
                    "long_title": "主标题二",
                    "content_text": "游戏正文二",
                    "image_url": "https://example.com/game2.png",
                    "jump_location": "content",
                    "jump_link": "",
                    "publish_time": 1794990000,
                    "expire_time": 0,
                },
            ],
        },
    )
    assert r_bb.status_code == 200
    bb_ov = r_bb.json()["billboard"]
    assert bb_ov["show_red_dot"] is False
    assert bb_ov["activity_notices"][1]["long_title"] == "第二条副标题"
    assert bb_ov["activity_notices"][1]["content_text"] == "次条活动正文"
    assert bb_ov["activity_notices"][1]["image_url"] == "https://example.com/act2.png"
    assert bb_ov["game_notices"][1]["long_title"] == "主标题二"
    assert bb_ov["game_notices"][1]["content_text"] == "游戏正文二"

    bb_list = client.post("/billboard/rest-api/v1/announcement/list", json={"type": "activity"}).json()
    assert bb_list["data"]["list"][0]["short_title"] == "本地复刻公告"
    assert bb_list["data"]["lastest"]["long_title"] == "复刻测试开启"
    assert "_content_raw" not in bb_list["data"]["list"][1]

    det2 = client.get("/billboard/rest-api/v1/announcement/detail", params={"id": 99002}).json()
    assert det2["success"] is True
    assert det2["data"]["long_title"] == "第二条副标题"
    assert "次条活动正文" in det2["data"]["content"]


def test_active_save_season_s0_and_event_entry_editing(
    client: TestClient, auth_headers: dict[str, str], primary_user: dict[str, object]
) -> None:
    r_s0 = client.patch(
        "/admin/api/v1/events/active-save/season",
        json={
            "online_levels": ["e1", "s0", "d2", "e3", "d4", "e5"],
            "online_spent_token": 1200,
            "sync_cloud_with_online": True,
            "final_boss_highest_cleared": 4,
            "final_boss_free_attempts": 5,
            "shop_purchases": {"b1": 1, "ts4": 1},
            "total_earned_season_token": 15000,
        },
    )
    assert r_s0.status_code == 200
    s0 = r_s0.json()["season_s0"]
    assert s0["online_spent_token"] == 1200
    assert s0["in_sync"] is True
    assert s0["final_boss"]["HighestClearedLevelId"] == 4
    assert s0["shop_purchases"]["ts4"] == 1

    upd = client.post("/1.1/call/CheckForUpdatesV2", json={}, headers=auth_headers).json()["result"]
    assert upd["allSeasonOnlineData"]["totalOnlineSpentSeasonToken"] == 1200
    assert upd["allSeasonOnlineData"]["seasonDataById"]["s0"]["levels"] == ["e1", "s0", "d2", "e3", "d4", "e5"]

    r_ev = client.patch(
        "/admin/api/v1/events/active-save/entries/20261112_rerun-bounty-sc2",
        json={
            "event_point": 150000,
            "total_played_count": 12,
            "free_attempt_left": 3,
            "unlock_linked_songs": True,
        },
    )
    assert r_ev.status_code == 200
    sc2 = next(e for e in r_ev.json()["events"] if e["id"] == "20261112_rerun-bounty-sc2")
    assert sc2["event_point"] == 150000
    assert "harmonic-evasion-101" in sc2["unlocked_song_ids"]

    client.patch(f"/admin/api/v1/users/{primary_user['object_id']}", json={"gem_free": 500})
    sp = client.post(
        "/1.1/call/SpendGemsOnLocalContent",
        json={
            "GemsToSpend": 50,
            "LocalSpendType": "EventAttempt",
            "LocalSpendId": "sc2-boost-1",
            "LocalEventId": "20261112_rerun-bounty-sc2",
        },
        headers=auth_headers,
    )
    assert sp.status_code == 200

    ov2 = client.get("/admin/api/v1/events/overview").json()
    sc2_after = next(e for e in ov2["events"] if e["id"] == "20261112_rerun-bounty-sc2")
    assert len(sc2_after["local_spends"]) == 1

    clr = client.delete("/admin/api/v1/events/active-save/local-spends?event_id=20261112_rerun-bounty-sc2")
    assert clr.status_code == 200
    assert clr.json()["deleted_local_spends"] == 1

    rst = client.delete("/admin/api/v1/events/active-save/entries/20261112_rerun-bounty-sc2")
    assert rst.status_code == 200
    sc2_rst = next(e for e in rst.json()["events"] if e["id"] == "20261112_rerun-bounty-sc2")
    assert sc2_rst["has_save_data"] is False


def test_import_save_backfills_season_data_and_restore_from_cloud_endpoint(
    client: TestClient, primary_user: dict[str, object], settings
) -> None:
    uid = str(primary_user["object_id"])
    exp_bundle = client.get(f"/admin/api/v1/saves/{uid}/export").json()

    # 1. Encrypted raw GameSave containing season_events.LastKnownSeasonData must populate user.season_data on import
    foreign_oid = "65797c78a5a5f27381eeb299"
    raw_gs = copy.deepcopy(exp_bundle["cloudSave"]["cloudSave"])
    raw_gs["data"]["data"]["profile"]["DisplayName"] = "官服带赛季档"
    raw_gs["data"]["data"]["season_events"] = {
        "LastKnownSeasonData": {
            "s0": {"Id": "s0", "Levels": ["e1", "s0", "d2"]},
            "s1": {"Id": "s1", "Levels": ["s1"], "OnlineSpentSeasonToken": 600},
        },
        "LastKnownTotalOnlineSpentSeasonToken": 1800,
        "PendingReports": [],
    }
    enc_gs = encrypt_game_save(raw_gs, foreign_oid)
    r_imp_enc = client.post(
        "/admin/api/v1/saves/import",
        json={
            "gamesave_b64": base64.b64encode(enc_gs).decode("ascii"),
            "source_object_id": foreign_oid,
            "mode": "new",
            "activate": True,
        },
    )
    assert r_imp_enc.status_code == 200
    imp_uid = r_imp_enc.json()["object_id"]
    assert r_imp_enc.json()["display_name"] == "官服带赛季档"

    ov = client.get("/admin/api/v1/events/overview").json()
    s0_view = ov["seasons"]["s0"]
    s1_view = ov["seasons"]["s1"]
    assert s0_view["online_levels"] == ["e1", "s0", "d2"]
    assert s0_view["online_spent_token"] == 1800
    assert s0_view["in_sync"] is True
    assert s1_view["online_levels"] == ["s1"]
    assert s1_view["online_spent_token"] == 600
    assert s1_view["in_sync"] is True

    imp_detail = client.get(f"/admin/api/v1/users/{imp_uid}").json()
    imp_headers = build_lc_sign_headers(settings, session_token=str(imp_detail["session_token"]))
    upd = client.post("/1.1/call/CheckForUpdatesV2", json={}, headers=imp_headers).json()["result"]
    assert upd["allSeasonOnlineData"]["seasonDataById"]["s0"]["levels"] == ["e1", "s0", "d2"]
    assert upd["allSeasonOnlineData"]["seasonDataById"]["s1"]["levels"] == ["s1"]
    assert upd["allSeasonOnlineData"]["totalOnlineSpentSeasonToken"] == 1800

    # 2. Bundle export/import overwrite preserves and updates season_data + display_name
    exp_imp = client.get(f"/admin/api/v1/saves/{imp_uid}/export").json()
    r_ovw = client.post(
        "/admin/api/v1/saves/import",
        json={
            "gamesave_b64": base64.b64encode(json.dumps(exp_imp).encode("utf-8")).decode("ascii"),
            "mode": "overwrite",
            "target_object_id": uid,
            "activate": True,
        },
    )
    assert r_ovw.status_code == 200
    assert r_ovw.json()["display_name"] == "官服带赛季档"

    # 3. Level order differences still count as in_sync; explicit mismatch can be restored from CloudSave snapshot
    r_order = client.patch(
        "/admin/api/v1/events/active-save/seasons/s0",
        json={
            "online_levels": ["d2", "s0", "e1"],
            "online_spent_token": 1800,
            "total_online_spent_token": 2400,
            "sync_cloud_with_online": False,
        },
    )
    assert r_order.status_code == 200
    assert r_order.json()["seasons"]["s0"]["in_sync"] is True

    r_drift = client.patch(
        "/admin/api/v1/events/active-save/seasons/s0",
        json={
            "online_levels": [],
            "online_spent_token": 0,
            "total_online_spent_token": 600,
            "sync_cloud_with_online": False,
        },
    )
    assert r_drift.status_code == 200
    assert r_drift.json()["seasons"]["s0"]["in_sync"] is False
    assert r_drift.json()["seasons"]["s0"]["cloud_levels"] == ["e1", "s0", "d2"]

    r_rest = client.post("/admin/api/v1/events/active-save/seasons/s0/restore-from-cloud")
    assert r_rest.status_code == 200
    rest_s0 = r_rest.json()["seasons"]["s0"]
    assert rest_s0["online_levels"] == ["e1", "s0", "d2"]
    assert rest_s0["online_spent_token"] == 1800
    assert rest_s0["in_sync"] is True

    assert client.delete(f"/admin/api/v1/saves/{imp_uid}").status_code == 200


def test_encrypted_gamesave_and_settings_with_brace_iv_import(
    client: TestClient, primary_user: dict[str, object]
) -> None:
    uid = str(primary_user["object_id"])
    exp_bundle = client.get(f"/admin/api/v1/saves/{uid}/export").json()
    raw_gs = copy.deepcopy(exp_bundle["cloudSave"]["cloudSave"])
    raw_gs["data"]["data"]["profile"]["DisplayName"] = "IV撞大括号测试"
    brace_iv = b"\x7b" + b"\x00" * 15

    # Encrypted GameSave whose random IV starts with '{' (0x7b) must still decrypt cleanly
    foreign_oid = "65797c78a5a5f27381eeb299"
    enc_gs = encrypt_game_save(raw_gs, foreign_oid, iv=brace_iv)
    r_gs = client.post(
        "/admin/api/v1/saves/import",
        json={
            "gamesave_b64": base64.b64encode(enc_gs).decode("ascii"),
            "source_object_id": foreign_oid,
            "mode": "new",
            "activate": False,
        },
    )
    assert r_gs.status_code == 200
    assert r_gs.json()["display_name"] == "IV撞大括号测试"

    # Encrypted Settings whose random IV starts with '{' (0x7b) must still decrypt cleanly
    dummy_key_b64 = encrypt_item_key(b"\x01" * 32, foreign_oid)
    enc_settings = encrypt_settings_save(
        {"data": {"purchasedItemData": {"Keys": {"main": dummy_key_b64}}}},
        iv=brace_iv,
    )
    r_st = client.post(
        "/admin/api/v1/packs/server/import-settings/preview",
        json={
            "settings_b64": base64.b64encode(enc_settings).decode("ascii"),
            "source_object_id": foreign_oid,
        },
    )
    assert r_st.status_code == 200
    assert r_st.json()["file_format"] == "encrypted"

    # Genuine malformed JSON with source_object_id must still report JSON parse error
    r_bad = client.post(
        "/admin/api/v1/saves/import",
        json={
            "gamesave_b64": base64.b64encode(b"{not-valid-json").decode("ascii"),
            "source_object_id": foreign_oid,
            "mode": "new",
            "activate": False,
        },
    )
    assert r_bad.status_code == 400
    assert "存档 JSON 解析失败" in r_bad.json()["detail"]

    assert client.delete(f"/admin/api/v1/saves/{r_gs.json()['object_id']}").status_code == 200

