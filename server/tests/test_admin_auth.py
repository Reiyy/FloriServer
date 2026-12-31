from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.admin_auth import ADMIN_SESSION_COOKIE_NAME, MAX_FAILED_ATTEMPTS
from app.core.config import DEFAULT_ADMIN_PASSWORD, Settings, get_settings, save_listen_config_file
from app.main import create_app
from tests.conftest import DATA_DIR, ICONS_DIR, RESOURCES_DIR, SEEDS_DIR, TABLES_DIR


def test_admin_password_config_precedence_and_listen_save_preservation(tmp_path: Path, monkeypatch) -> None:
    for k in ("FLORI_ADMIN_PASSWORD", "ROTAENO_ADMIN_PASSWORD"):
        monkeypatch.delenv(k, raising=False)

    missing_cfg = tmp_path / "missing.json"
    assert get_settings(missing_cfg).admin_password == DEFAULT_ADMIN_PASSWORD

    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(json.dumps({"host": "127.0.0.1", "port": 8088, "admin_password": ""}), encoding="utf-8")
    assert get_settings(cfg_file).admin_password == DEFAULT_ADMIN_PASSWORD

    cfg_file.write_text(
        json.dumps({"host": "127.0.0.1", "port": 8088, "admin_password": "cfg-password-123"}),
        encoding="utf-8",
    )
    assert get_settings(cfg_file).admin_password == "cfg-password-123"

    # Windows Notepad / PowerShell UTF-8 BOM config files must also parse cleanly
    cfg_file.write_text(
        json.dumps({"host": "127.0.0.1", "port": 8088, "admin_password": "bom-password-456"}),
        encoding="utf-8-sig",
    )
    assert get_settings(cfg_file).admin_password == "bom-password-456"

    # save_listen_config_file must preserve admin_password when changing host/port
    save_listen_config_file(cfg_file, host="0.0.0.0", port=9090)
    saved = get_settings(cfg_file)
    assert saved.host == "0.0.0.0"
    assert saved.port == 9090
    assert saved.admin_password == "bom-password-456"

    monkeypatch.setenv("ROTAENO_ADMIN_PASSWORD", "legacy-env-pw")
    assert get_settings(cfg_file).admin_password == "legacy-env-pw"

    monkeypatch.setenv("FLORI_ADMIN_PASSWORD", "flori-env-pw")
    assert get_settings(cfg_file).admin_password == "flori-env-pw"


def test_admin_auth_protects_admin_api_and_allows_public_routes(tmp_path: Path) -> None:
    cfg = Settings(
        config_path=tmp_path / "config.json",
        tables_dir=TABLES_DIR,
        data_dir=DATA_DIR,
        resources_dir=RESOURCES_DIR,
        icons_dir=ICONS_DIR,
        seeds_dir=SEEDS_DIR,
        db_path=tmp_path / "auth_guard.db",
        admin_password="my-test-password",
    )
    app = create_app(cfg)
    with TestClient(app) as c:
        # Public routes and game protocol routes remain accessible without admin login
        assert c.get("/").status_code == 200
        assert c.get("/admin").status_code == 200
        assert c.get("/admin/api/v1/health").status_code == 200
        assert c.get("/admin/icons/startups/startup_default.webp").status_code == 200
        assert c.get("/api/account/v2/info").status_code == 200

        status_resp = c.get("/admin/api/v1/auth/status")
        assert status_resp.status_code == 200
        assert status_resp.json() == {"authenticated": False, "app_name": "FloriServer"}

        # Unknown admin API paths still return 404 JSON
        r_missing = c.get("/admin/api/v1/does-not-exist")
        assert r_missing.status_code == 404
        assert "text/html" not in r_missing.headers.get("content-type", "")

        # Every protected admin endpoint rejects unauthenticated callers with 401
        protected_checks = [
            ("GET", "/admin/api/v1/system"),
            ("GET", "/admin/api/v1/metadata"),
            ("GET", "/admin/api/v1/saves"),
            ("POST", "/admin/api/v1/saves"),
            ("GET", "/admin/api/v1/active-save/profile"),
            ("PUT", "/admin/api/v1/active-save/profile"),
            ("GET", "/admin/api/v1/users"),
            ("GET", "/admin/api/v1/packs"),
            ("GET", "/admin/api/v1/events/overview"),
            ("GET", "/admin/api/v1/configs"),
            ("GET", "/admin/api/v1/redeem-codes"),
            ("GET", "/admin/api/v1/debug/unmatched"),
            ("GET", "/admin/api/v1/catalog/listings"),
        ]
        for method, path in protected_checks:
            resp = c.request(method, path)
            assert resp.status_code == 401, f"{method} {path} returned {resp.status_code}"


def test_admin_login_logout_token_revocation_and_password_rotation(tmp_path: Path) -> None:
    db_path = tmp_path / "auth_flow.db"
    cfg_v1 = Settings(
        config_path=tmp_path / "config.json",
        tables_dir=TABLES_DIR,
        data_dir=DATA_DIR,
        resources_dir=RESOURCES_DIR,
        icons_dir=ICONS_DIR,
        seeds_dir=SEEDS_DIR,
        db_path=db_path,
        admin_password="alpha-password",
    )
    app_v1 = create_app(cfg_v1)
    with TestClient(app_v1) as c:
        assert c.post("/admin/api/v1/auth/login", json={"password": ""}).status_code == 401
        assert c.post("/admin/api/v1/auth/login", json={"password": "wrong"}).status_code == 401
        assert c.get("/admin/api/v1/auth/status").json()["authenticated"] is False

        r_ok = c.post("/admin/api/v1/auth/login", json={"password": "alpha-password"})
        assert r_ok.status_code == 200
        assert r_ok.json()["authenticated"] is True
        issued_cookie = r_ok.cookies.get(ADMIN_SESSION_COOKIE_NAME)
        assert issued_cookie

        assert c.get("/admin/api/v1/auth/status").json()["authenticated"] is True
        assert c.get("/admin/api/v1/system").status_code == 200

        # Bearer token header also works, and logout revokes the session token
        bearer_token = app_v1.state.container.admin_auth.issue_token()
        assert (
            c.get("/admin/api/v1/saves", headers={"Authorization": f"Bearer {bearer_token}"}).status_code
            == 200
        )

        r_out = c.post("/admin/api/v1/auth/logout")
        assert r_out.status_code == 200
        assert r_out.json()["authenticated"] is False
        assert c.get("/admin/api/v1/auth/status").json()["authenticated"] is False
        assert c.get("/admin/api/v1/system").status_code == 401
        # Replaying revoked cookie manually must also fail
        assert (
            c.get("/admin/api/v1/system", headers={"X-Admin-Token": issued_cookie}).status_code == 401
        )

        # Keep one fresh valid token before password rotation
        re_login = c.post("/admin/api/v1/auth/login", json={"password": "alpha-password"})
        assert re_login.status_code == 200
        pre_rotation_cookie = re_login.cookies.get(ADMIN_SESSION_COOKIE_NAME)
        assert pre_rotation_cookie

    # Simulate restart with the SAME password -> persisted DB secret keeps cookie valid
    app_same_pw = create_app(cfg_v1)
    with TestClient(app_same_pw) as c_same:
        assert (
            c_same.get("/admin/api/v1/system", headers={"X-Admin-Token": pre_rotation_cookie}).status_code
            == 200
        )

    # Simulate restart with a NEW password -> previous sessions are automatically invalidated
    cfg_v2 = Settings(
        config_path=tmp_path / "config.json",
        tables_dir=TABLES_DIR,
        data_dir=DATA_DIR,
        resources_dir=RESOURCES_DIR,
        icons_dir=ICONS_DIR,
        seeds_dir=SEEDS_DIR,
        db_path=db_path,
        admin_password="beta-password",
    )
    app_v2 = create_app(cfg_v2)
    with TestClient(app_v2) as c_v2:
        assert (
            c_v2.get("/admin/api/v1/system", headers={"X-Admin-Token": pre_rotation_cookie}).status_code
            == 401
        )
        assert c_v2.post("/admin/api/v1/auth/login", json={"password": "alpha-password"}).status_code == 401
        assert c_v2.post("/admin/api/v1/auth/login", json={"password": "beta-password"}).status_code == 200
        assert c_v2.get("/admin/api/v1/system").status_code == 200


def test_admin_login_rate_limiting(tmp_path: Path) -> None:
    cfg = Settings(
        config_path=tmp_path / "config.json",
        tables_dir=TABLES_DIR,
        data_dir=DATA_DIR,
        resources_dir=RESOURCES_DIR,
        icons_dir=ICONS_DIR,
        seeds_dir=SEEDS_DIR,
        db_path=tmp_path / "auth_ratelimit.db",
        admin_password="correct-password",
    )
    app = create_app(cfg)
    with TestClient(app) as c:
        for _ in range(MAX_FAILED_ATTEMPTS):
            r = c.post("/admin/api/v1/auth/login", json={"password": "bad"})
            assert r.status_code == 401

        r_locked = c.post("/admin/api/v1/auth/login", json={"password": "correct-password"})
        assert r_locked.status_code == 429
