from __future__ import annotations

import copy
from pathlib import Path

from fastapi.testclient import TestClient


def test_admin_health_and_system(client: TestClient, expected_listings_count: int) -> None:
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert r_root.json()["name"] == "FloriServer"
    assert r_root.json()["server_version"] == "1.0.0"

    r_health = client.get("/admin/api/v1/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["status"] == "ok"
    assert body["app"] == "FloriServer"
    assert body["server_version"] == "1.0.0"
    assert "compat_app" not in body
    assert body["game_version"] == "3.1.0"
    assert body["supported_client_min_version"] == "2.99.0"
    assert body["compatible_client_versions"] == ["2.99.0", "3.1.0"]
    assert body["users_count"] == 1
    assert body["listings_count"] == expected_listings_count
    assert body["virtual_clock"]["mode"] == "realtime"
    assert body["virtual_clock"]["enabled"] is False
    assert body["virtual_clock"]["advance_realtime"] is True

    r_align = client.put("/admin/api/v1/events/clock", json={"align_event_id": "20261028_rerun-bounty-sc1"})
    assert r_align.status_code == 200
    r_health2 = client.get("/admin/api/v1/health")
    assert r_health2.status_code == 200
    vc2 = r_health2.json()["virtual_clock"]
    assert vc2["enabled"] is True
    assert vc2["mode"] == "offset"
    assert vc2["anchor_event_id"] == "20261028_rerun-bounty-sc1"
    assert client.put("/admin/api/v1/events/clock", json={"mode": "realtime"}).status_code == 200

    r_sys = client.get("/admin/api/v1/system")
    assert r_sys.status_code == 200
    assert r_sys.json()["server_version"] == "1.0.0"
    assert r_sys.json()["supported_client_min_version"] == "2.99.0"
    assert r_sys.json()["compatible_client_versions"] == ["2.99.0", "3.1.0"]
    assert Path(r_sys.json()["tables_dir"]).name == "Tables"
    assert Path(r_sys.json()["data_dir"]).name == "data"
    assert Path(r_sys.json()["icons_dir"]).name == "icons"
    assert Path(r_sys.json()["seeds_dir"]).name == "seeds"
    fns = r_sys.json()["registered_cloud_functions"]
    assert "CheckForUpdatesV2" in fns
    assert "UseRedeemCode" in fns
    assert len(fns) == 15

    # season_config overrides for version policy reflect dynamically in /health and /system
    cfgs = client.get("/admin/api/v1/configs").json()
    sc = dict(cfgs["season_config"])
    sc["supportedClientMinVersion"] = "3.1.0"
    sc["compatibleClientVersions"] = ["3.1.0"]
    assert client.put("/admin/api/v1/configs/season_config", json={"value": sc}).status_code == 200

    r_health_ov = client.get("/admin/api/v1/health").json()
    assert r_health_ov["supported_client_min_version"] == "3.1.0"
    assert r_health_ov["compatible_client_versions"] == ["3.1.0"]
    r_sys_ov = client.get("/admin/api/v1/system").json()
    assert r_sys_ov["supported_client_min_version"] == "3.1.0"
    assert r_sys_ov["compatible_client_versions"] == ["3.1.0"]


def test_admin_user_management_and_cloudsave(client: TestClient, primary_user: dict[str, object]) -> None:
    uid = str(primary_user["object_id"])

    # Update profile + ban fields, then unban with explicit nulls
    patch = client.patch(
        f"/admin/api/v1/users/{uid}",
        json={"display_name": "AdminEditedName", "gem_free": 1234, "ban_reason": "test-ban"},
    )
    assert patch.status_code == 200
    assert patch.json()["display_name"] == "AdminEditedName"
    assert patch.json()["gem_free"] == 1234
    assert patch.json()["ban_reason"] == "test-ban"
    assert patch.json()["private_social_data"]["UserData"]["DisplayName"] == "AdminEditedName"

    unban = client.patch(f"/admin/api/v1/users/{uid}", json={"ban_reason": None, "ban_until": None})
    assert unban.status_code == 200
    assert unban.json()["ban_reason"] is None

    grant = client.post(
        f"/admin/api/v1/users/{uid}/inventory",
        json={"item_sid": "test-admin-granted-song", "item_key": ""},
    )
    assert grant.status_code == 200
    assert "test-admin-granted-song" in grant.json()["inventory_sids"]
    assert "test-admin-granted-song" in grant.json()["purchased_items"]

    r_cs = client.get(f"/admin/api/v1/users/{uid}/cloudsave")
    assert r_cs.status_code == 200
    old_counter = int(r_cs.json()["cloudSave"]["CloudSaveCounter"])
    new_save = copy.deepcopy(r_cs.json()["cloudSave"])

    r_put = client.put(
        f"/admin/api/v1/users/{uid}/cloudsave",
        json={"cloud_save": new_save, "increment_counter": True},
    )
    assert r_put.status_code == 200
    assert int(r_put.json()["cloudSave"]["CloudSaveCounter"]) == old_counter + 1


def test_admin_configs_and_not_found(client: TestClient) -> None:
    r_cfgs = client.get("/admin/api/v1/configs")
    assert r_cfgs.status_code == 200
    assert "season_config" in r_cfgs.json()

    r_set = client.put("/admin/api/v1/configs/custom_banner", json={"value": {"enabled": True, "text": "Local"}})
    assert r_set.status_code == 200
    assert r_set.json()["value"]["text"] == "Local"

    r_missing = client.get("/admin/api/v1/users/doesnotexist")
    assert r_missing.status_code == 404


def test_listen_config_priority_and_removed_webui_endpoints(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    from app.core.config import get_settings, save_listen_config_file
    from app.core.runtime import (
        clear_runtime_server,
        register_runtime_server,
        validate_listen_host_port,
    )

    # 1. Settings resolution precedence: CLI > ENV > config.json > defaults (FLORI_* & legacy ROTAENO_*)
    cfg_file = tmp_path / "custom_config.json"
    save_listen_config_file(cfg_file, host="127.0.0.1", port=9001)
    for k in (
        "FLORI_HOST", "FLORI_PORT", "FLORI_CLI_HOST", "FLORI_CLI_PORT",
        "ROTAENO_HOST", "ROTAENO_PORT", "ROTAENO_CLI_HOST", "ROTAENO_CLI_PORT",
    ):
        monkeypatch.delenv(k, raising=False)

    s_file = get_settings(cfg_file)
    assert s_file.host == "127.0.0.1"
    assert s_file.port == 9001

    monkeypatch.setenv("ROTAENO_PORT", "9002")
    assert get_settings(cfg_file).port == 9002

    monkeypatch.setenv("FLORI_PORT", "9004")
    assert get_settings(cfg_file).port == 9004

    monkeypatch.setenv("FLORI_CLI_PORT", "9005")
    assert get_settings(cfg_file).port == 9005
    assert get_settings(cfg_file, ignore_cli=True).port == 9004
    for k in ("ROTAENO_PORT", "FLORI_PORT", "FLORI_CLI_PORT"):
        monkeypatch.delenv(k, raising=False)

    assert validate_listen_host_port("[::1]", 8090) == ("::1", 8090)

    # 2. WebUI listen-config editing & restart endpoints have been removed
    r_sys = client.get("/admin/api/v1/system")
    assert r_sys.status_code == 200
    assert "listen" not in r_sys.json()
    assert client.put("/admin/api/v1/system/listen", json={"host": "127.0.0.1", "port": 9090}).status_code in (404, 405)
    assert client.post("/admin/api/v1/system/restart").status_code in (404, 405)

    # 3. Active runtime port still drives payUrl rather than hardcoded 8080
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]

    register_runtime_server(
        "127.0.0.1",
        free_port,
        debug=False,
        supervised=True,
    )
    try:
        r_order = client.post(
            "/trade/v1/client/createOrder",
            json={"productId": "rotaeno.cn.credits.60"},
        )
        assert r_order.status_code == 200
        assert f":{free_port}/pay/mock/" in r_order.json()["data"]["payUrl"]
    finally:
        clear_runtime_server()


def test_unified_release_version_1_0_0(client: TestClient) -> None:
    import json
    import re
    import tomllib

    import app as app_pkg
    from app.core.config import SERVER_VERSION, Settings

    expected = "1.0.0"
    server_root = Path(__file__).resolve().parents[1]

    assert app_pkg.__version__ == expected
    assert SERVER_VERSION == expected
    assert Settings().server_version == expected
    assert client.app.version == expected
    assert client.get("/openapi.json").json()["info"]["version"] == expected
    assert client.get("/admin/api/v1/metadata").json()["server_version"] == expected

    pyproject = tomllib.loads((server_root / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == expected

    pkg_json = json.loads((server_root / "webui" / "package.json").read_text(encoding="utf-8"))
    assert pkg_json["version"] == expected

    hook_dir = server_root.parent / "hook"
    if hook_dir.is_dir():
        gradle_text = (hook_dir / "app" / "build.gradle.kts").read_text(encoding="utf-8")
        assert re.search(r"versionCode\s*=\s*1\b", gradle_text)
        assert re.search(r'versionName\s*=\s*"1\.0\.0"', gradle_text)

        build_ps1 = (hook_dir / "build_apk.ps1").read_text(encoding="utf-8")
        assert re.search(r"--version-code\s+1\b", build_ps1)
        assert re.search(r'--version-name\s+"1\.0\.0"', build_ps1)
        assert "FloriServerHelper-v1.0.0.apk" in build_ps1
