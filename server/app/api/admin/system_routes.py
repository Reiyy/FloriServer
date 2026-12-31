from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from fastapi import APIRouter, Depends

from app.api.deps import get_container
from app.core.clock import get_virtual_clock_config, resolve_server_utc_now, utc_now
from app.core.database import SCHEMA_VERSION
from app.core.errors import AppError, NotFoundError
from app.core.paths import get_bundle_root, get_runtime_root
from app.core.runtime import (
    BOOT_ID,
    detect_lan_ipv4_addresses,
    format_url_host,
    get_active_listen,
    validate_listen_host_port,
)
from app.protocols.leancloud.registry import cloud_registry
from app.schemas.admin import (
    ProxyPinRewriteGenerateIn,
    RedeemCodeCreateIn,
    RedeemCodeOut,
    ServerConfigUpdateIn,
)
from app.schemas.common import HealthResponse, VirtualClockHealthOut
from app.services.container import ServiceContainer


_PROXYPIN_TEMPLATE_FILENAME = "proxypin-rewrites.config"


def _resolve_proxypin_template_path() -> Path | None:
    candidates = (
        get_runtime_root() / "tools" / _PROXYPIN_TEMPLATE_FILENAME,
        get_bundle_root() / "tools" / _PROXYPIN_TEMPLATE_FILENAME,
    )
    for path in candidates:
        if path.is_file():
            return path
    return None


def _load_proxypin_template(template_path: Path) -> list[dict[str, Any]]:
    try:
        raw = template_path.read_text(encoding="utf-8-sig")
        parsed = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        raise AppError(f"读取 ProxyPin 配置模板失败: {exc}", status_code=500) from exc
    if not isinstance(parsed, list):
        raise AppError("ProxyPin 配置模板格式无效：根节点必须是数组", status_code=500)
    return parsed


def _extract_template_endpoint(rules: list[dict[str, Any]]) -> tuple[str | None, int | None]:
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        items = rule.get("items")
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            values = item.get("values")
            if not isinstance(values, dict):
                continue
            redirect_url = values.get("redirectUrl")
            if isinstance(redirect_url, str) and redirect_url.strip():
                parts = urlsplit(redirect_url.strip())
                if parts.hostname:
                    return parts.hostname, parts.port
    return None, None


def _rewrite_proxypin_rules(
    rules: list[dict[str, Any]],
    *,
    host: str,
    port: int,
) -> tuple[list[dict[str, Any]], int]:
    rewritten = copy.deepcopy(rules)
    formatted_host = format_url_host(host)
    replaced_count = 0
    for rule in rewritten:
        if not isinstance(rule, dict):
            continue
        items = rule.get("items")
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            values = item.get("values")
            if not isinstance(values, dict):
                continue
            redirect_url = values.get("redirectUrl")
            if not isinstance(redirect_url, str) or not redirect_url.strip():
                continue
            parts = urlsplit(redirect_url.strip())
            scheme = parts.scheme or "http"
            new_netloc = f"{formatted_host}:{port}"
            values["redirectUrl"] = urlunsplit((scheme, new_netloc, parts.path, parts.query, parts.fragment))
            replaced_count += 1
    return rewritten, replaced_count


public_router = APIRouter()
router = APIRouter()


def _resolve_version_policy(container: ServiceContainer) -> tuple[str, str, list[str]]:
    profile = container.resources.profile
    season_meta = container.liveops_repo.get_season_meta()
    target_ver = container.settings.client_version or profile.client_version
    min_ver = str(
        season_meta.get("supportedClientMinVersion")
        or profile.supported_client_min_version
        or container.settings.supported_client_min_version
    ).strip()
    raw_compat = season_meta.get("compatibleClientVersions")
    compat_versions = (
        [str(v).strip() for v in raw_compat if str(v).strip()]
        if isinstance(raw_compat, list)
        else [str(v).strip() for v in profile.compatible_client_versions if str(v).strip()]
    )
    return target_ver, min_ver, compat_versions


@public_router.get("/health", response_model=HealthResponse)
def get_health(container: ServiceContainer = Depends(get_container)) -> HealthResponse:
    raw_vc = container.liveops_repo.get_virtual_clock()
    real_now = utc_now()
    server_now = resolve_server_utc_now(raw_vc, real_now=real_now)
    vc = get_virtual_clock_config(raw_vc)
    real_ms = int(round(real_now.timestamp() * 1000))
    server_ms = int(round(server_now.timestamp() * 1000))
    drift_sec = int(round((server_now - real_now).total_seconds()))
    target_ver, min_ver, compat_versions = _resolve_version_policy(container)
    return HealthResponse(
        status="ok",
        app=container.settings.app_name,
        server_version=container.settings.server_version,
        game_version=target_ver,
        supported_client_min_version=min_ver,
        compatible_client_versions=compat_versions,
        schema_version=SCHEMA_VERSION,
        users_count=container.user_repo.count(),
        listings_count=container.catalog_service.count_listings(),
        boot_id=BOOT_ID,
        virtual_clock=VirtualClockHealthOut(
            enabled=vc["mode"] != "realtime",
            mode=vc["mode"],
            advance_realtime=True,
            server_utc_ms=server_ms,
            real_utc_ms=real_ms,
            offset_seconds=drift_sec if vc["mode"] == "loop" else int(vc["offsetSeconds"]),
            drift_seconds=drift_sec,
            anchor_event_id=vc["anchorEventId"],
            loop_start_utc=vc["loopStartUtc"] if vc["mode"] == "loop" else None,
            loop_end_utc=vc["loopEndUtc"] if vc["mode"] == "loop" else None,
        ),
    )


@router.get("/system")
def get_system_overview(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    target_ver, min_ver, compat_versions = _resolve_version_policy(container)
    return {
        "app": container.settings.app_name,
        "server_version": container.settings.server_version,
        "game_version": target_ver,
        "schema_version": SCHEMA_VERSION,
        "db_path": str(container.settings.db_path),
        "data_dir": str(container.settings.data_dir),
        "tables_dir": str(container.settings.tables_dir),
        "resources_dir": str(container.settings.resources_dir),
        "icons_dir": str(container.settings.icons_dir),
        "seeds_dir": str(container.settings.seeds_dir),
        "users_count": container.user_repo.count(),
        "listings_count": container.catalog_service.count_listings(),
        "server_packs_count": container.pack_repo.count(),
        "unmatched_requests_count": len(container.unmatched_tracker.list_entries()),
        "active_save_id": container.save_admin_service.get_active_save_id(),
        "strict_active_save_session": container.save_admin_service.is_strict_active_save_session(),
        "strict_lc_sign": container.settings.strict_lc_sign,
        "supported_client_min_version": min_ver,
        "compatible_client_versions": compat_versions,
        "registered_cloud_functions": cloud_registry.list_names(),
    }


@router.get("/metadata")
def get_admin_metadata(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return container.metadata_service.get_metadata_overview(
        active_save_id=container.save_admin_service.get_active_save_id(),
        strict_active_save_session=container.save_admin_service.is_strict_active_save_session(),
    )


@router.get("/debug/unmatched")
def list_unmatched_requests(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    items = container.unmatched_tracker.list_entries()
    return {"count": len(items), "items": items}


@router.delete("/debug/unmatched")
def clear_unmatched_requests(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return {"cleared": container.unmatched_tracker.clear()}


@router.get("/catalog/listings")
def get_catalog_listings(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    items = container.catalog_service.get_evaluated_listings()
    return {"count": len(items), "items": items}


@router.get("/redeem-codes", response_model=list[RedeemCodeOut])
def list_redeem_codes(container: ServiceContainer = Depends(get_container)) -> list[RedeemCodeOut]:
    return [RedeemCodeOut(**row) for row in container.redeem_repo.list_redeem_codes()]


@router.post("/redeem-codes", response_model=RedeemCodeOut)
def upsert_redeem_code(
    body: RedeemCodeCreateIn,
    container: ServiceContainer = Depends(get_container),
) -> RedeemCodeOut:
    saved = container.redeem_repo.upsert_redeem_code(
        code=body.code,
        rewards=body.rewards,
        max_uses=body.max_uses,
        expires_at=body.expires_at,
        enabled=body.enabled,
    )
    return RedeemCodeOut(**saved)


@router.delete("/redeem-codes/{code}")
def delete_redeem_code(
    code: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    clean_code = code.strip()
    if not container.redeem_repo.delete_redeem_code(clean_code):
        raise NotFoundError(f"Redeem code '{clean_code}' not found")
    return {"deleted": clean_code}


@router.get("/configs")
def list_configs(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return container.liveops_service.list_effective_configs()


@router.put("/configs/{key}")
def update_config(
    key: str,
    body: ServerConfigUpdateIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    updated = container.liveops_service.update_effective_config(key, body.value)
    return {"key": key, "value": updated}


@router.get("/tools/proxypin-rewrite/defaults")
def get_proxypin_rewrite_defaults(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    active_host, active_port = get_active_listen(container.settings.host, container.settings.port)
    lan_ips = detect_lan_ipv4_addresses()
    if active_host not in ("0.0.0.0", "::", ""):
        suggested_host = active_host
    elif lan_ips:
        suggested_host = lan_ips[0]
    else:
        suggested_host = "127.0.0.1"

    template_path = _resolve_proxypin_template_path()
    template_available = template_path is not None
    rules_count = 0
    template_host: str | None = None
    template_port: int | None = None

    if template_path is not None:
        rules = _load_proxypin_template(template_path)
        rules_count = len(rules)
        template_host, template_port = _extract_template_endpoint(rules)

    return {
        "template_available": template_available,
        "filename": _PROXYPIN_TEMPLATE_FILENAME,
        "template_path": str(template_path) if template_path is not None else "",
        "rules_count": rules_count,
        "template_host": template_host,
        "template_port": template_port,
        "suggested_host": suggested_host,
        "lan_ips": lan_ips,
        "active_port": active_port,
    }


@router.post("/tools/proxypin-rewrite/generate")
def generate_proxypin_rewrite(
    body: ProxyPinRewriteGenerateIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    template_path = _resolve_proxypin_template_path()
    if template_path is None:
        raise NotFoundError(f"未找到 ProxyPin 配置模板文件 tools/{_PROXYPIN_TEMPLATE_FILENAME}")

    _, active_port = get_active_listen(container.settings.host, container.settings.port)
    target_port = body.port if body.port is not None else active_port
    clean_host, clean_port = validate_listen_host_port(body.server_ip, target_port)

    rules = _load_proxypin_template(template_path)
    rewritten, replaced_count = _rewrite_proxypin_rules(rules, host=clean_host, port=clean_port)
    content = json.dumps(rewritten, ensure_ascii=False, separators=(",", ":"))

    return {
        "filename": _PROXYPIN_TEMPLATE_FILENAME,
        "server_ip": clean_host,
        "port": clean_port,
        "rules_count": len(rewritten),
        "replaced_count": replaced_count,
        "rules": rewritten,
        "content": content,
    }
