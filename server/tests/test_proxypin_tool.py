from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient


def test_proxypin_rewrite_defaults(client: TestClient) -> None:
    res = client.get("/admin/api/v1/tools/proxypin-rewrite/defaults")
    assert res.status_code == 200
    data = res.json()
    assert data["template_available"] is True
    assert data["filename"] == "proxypin-rewrites.config"
    assert data["rules_count"] == 13
    assert data["template_host"] == "127.0.0.1"
    assert data["template_port"] == 8080
    assert isinstance(data["lan_ips"], list)
    assert data["active_port"] == 8080
    assert data["suggested_host"]


def test_proxypin_rewrite_generate_replaces_ip_and_port(client: TestClient) -> None:
    res = client.post(
        "/admin/api/v1/tools/proxypin-rewrite/generate",
        json={"server_ip": "192.168.1.123", "port": 9090},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["filename"] == "proxypin-rewrites.config"
    assert data["server_ip"] == "192.168.1.123"
    assert data["port"] == 9090
    assert data["rules_count"] == 13
    assert data["replaced_count"] == 13

    parsed = json.loads(data["content"])
    assert len(parsed) == 13
    for rule in parsed:
        assert rule["url"].startswith("https://")
        assert rule["items"][0]["values"]["redirectUrl"] == "http://192.168.1.123:9090/*"


def test_proxypin_rewrite_generate_supports_default_port_and_ipv6(client: TestClient) -> None:
    res = client.post(
        "/admin/api/v1/tools/proxypin-rewrite/generate",
        json={"server_ip": "[::1]"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["server_ip"] == "::1"
    assert data["port"] == 8080
    assert data["replaced_count"] == 13
    parsed = json.loads(data["content"])
    assert parsed[0]["items"][0]["values"]["redirectUrl"] == "http://[::1]:8080/*"


def test_proxypin_rewrite_generate_rejects_invalid_ip(client: TestClient) -> None:
    for bad_ip in ("http://192.168.1.10", "192.168.1.10:8080", "   "):
        res = client.post(
            "/admin/api/v1/tools/proxypin-rewrite/generate",
            json={"server_ip": bad_ip},
        )
        assert res.status_code in (400, 422), f"Expected error for {bad_ip!r}, got {res.status_code}"


def test_proxypin_rewrite_missing_template_returns_404(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr("app.api.admin.system_routes.get_runtime_root", lambda: tmp_path / "empty_rt")
    monkeypatch.setattr("app.api.admin.system_routes.get_bundle_root", lambda: tmp_path / "empty_bundle")

    r_defaults = client.get("/admin/api/v1/tools/proxypin-rewrite/defaults")
    assert r_defaults.status_code == 200
    assert r_defaults.json()["template_available"] is False

    r_gen = client.post(
        "/admin/api/v1/tools/proxypin-rewrite/generate",
        json={"server_ip": "127.0.0.1"},
    )
    assert r_gen.status_code == 404
