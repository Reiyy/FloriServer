from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.runtime import clear_runtime_server
from app.main import create_app


SERVER_ROOT = Path(__file__).resolve().parents[1]
TABLES_DIR = SERVER_ROOT / "Tables"
DATA_DIR = SERVER_ROOT / "data"
RESOURCES_DIR = TABLES_DIR
ICONS_DIR = TABLES_DIR / "icons"
SEEDS_DIR = TABLES_DIR / "seeds"


def make_test_settings(tmp_path: Path, *, strict_lc_sign: bool = False) -> Settings:
    return Settings(
        config_path=tmp_path / "config.json",
        tables_dir=TABLES_DIR,
        data_dir=DATA_DIR,
        resources_dir=RESOURCES_DIR,
        icons_dir=ICONS_DIR,
        db_path=tmp_path / "test_rotaeno.db",
        seeds_dir=SEEDS_DIR,
        strict_lc_sign=strict_lc_sign,
        auto_seed_on_startup=True,
        log_unmatched_requests=True,
    )


def build_lc_sign_headers(settings: Settings, session_token: str | None = None) -> dict[str, str]:
    ts = str(int(time.time() * 1000))
    digest = hashlib.md5(f"{ts}{settings.lc_app_key}".encode("utf-8")).hexdigest()
    headers = {
        "X-LC-Id": settings.lc_app_id,
        "X-LC-Sign": f"{digest},{ts}",
    }
    if session_token:
        headers["X-LC-Session"] = session_token
    return headers


@pytest.fixture(scope="session")
def expected_listings_count() -> int:
    data = json.loads((RESOURCES_DIR / "catalog" / "items.json").read_text(encoding="utf-8"))
    return sum(1 for item in data.get("items", []) if item.get("shop") is not None)


@pytest.fixture(scope="session")
def event_presets_summary() -> dict[str, Any]:
    events_data = json.loads((RESOURCES_DIR / "catalog" / "events.json").read_text(encoding="utf-8"))
    seasons_data = json.loads((RESOURCES_DIR / "catalog" / "seasons.json").read_text(encoding="utf-8"))
    events = events_data.get("events") or []
    s0 = (seasons_data.get("seasons") or {}).get("s0") or {}
    return {
        "total_events": len(events),
        "available_events": sum(1 for e in events if e.get("has_client_assets")),
        "season_level_sources_count": len(s0.get("level_sources") or []),
        "season_shop_items_count": len(s0.get("shop_items") or []),
    }


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return make_test_settings(tmp_path, strict_lc_sign=False)


@pytest.fixture()
def client(settings: Settings) -> Iterator[TestClient]:
    clear_runtime_server()
    app = create_app(settings)
    with TestClient(app) as test_client:
        login_resp = test_client.post(
            "/admin/api/v1/auth/login",
            json={"password": settings.admin_password},
        )
        assert login_resp.status_code == 200
        yield test_client
    clear_runtime_server()


@pytest.fixture()
def strict_settings(tmp_path: Path) -> Settings:
    return make_test_settings(tmp_path, strict_lc_sign=True)


@pytest.fixture()
def strict_client(strict_settings: Settings) -> Iterator[TestClient]:
    app = create_app(strict_settings)
    with TestClient(app) as test_client:
        login_resp = test_client.post(
            "/admin/api/v1/auth/login",
            json={"password": strict_settings.admin_password},
        )
        assert login_resp.status_code == 200
        yield test_client


@pytest.fixture()
def primary_user(client: TestClient) -> dict[str, object]:
    resp = client.get("/admin/api/v1/users")
    assert resp.status_code == 200
    users = resp.json()
    assert len(users) >= 1
    detail = client.get(f"/admin/api/v1/users/{users[0]['object_id']}")
    assert detail.status_code == 200
    return detail.json()


@pytest.fixture()
def auth_headers(settings: Settings, primary_user: dict[str, object]) -> dict[str, str]:
    return build_lc_sign_headers(settings, session_token=str(primary_user["session_token"]))
