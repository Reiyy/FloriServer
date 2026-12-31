from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

from app.core.clock import resolve_server_utc_now
from app.schemas.common import pick_field

if TYPE_CHECKING:
    from app.services.container import ServiceContainer


__all__ = [
    "deep_merge_dicts",
    "pick_field",
    "resolve_protocol_domain",
    "resolve_sdk_section",
    "virtual_now_ts",
]


def resolve_protocol_domain(target_host: str | None) -> str:
    """Classify an incoming Host / ProxyPin target host into a protocol domain."""
    host = (target_host or "").split(":", 1)[0].strip().lower()
    if not host or host in ("127.0.0.1", "localhost", "testserver"):
        return "local"
    if "leancloud" in host or "lncldapi" in host:
        return "leancloud"
    if "billboard" in host:
        return "billboard"
    if "tapsdk" in host or "tapapis" in host or "dreamengine" in host:
        return "tapsdk"
    if "tapdb" in host or "aliyuncs" in host or "sentry" in host:
        return "telemetry"
    if "xd.cn" in host or "xd.com" in host or "xindong.com" in host:
        return "xdg"
    return "unknown"


def deep_merge_dicts(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in overlay.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge_dicts(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def virtual_now_ts(container: ServiceContainer) -> int:
    return int(resolve_server_utc_now(container.liveops_repo.get_virtual_clock()).timestamp())


def resolve_sdk_section(
    container: ServiceContainer,
    presets_dict: dict[str, Any],
    override_config_key: str,
    section_key: str,
    *,
    refresh_now: bool = False,
) -> dict[str, Any]:
    """Resolve an SDK static section from ResourceRegistry overlaid with optional DB config overrides."""
    base_sec = presets_dict.get(section_key)
    res: dict[str, Any] = copy.deepcopy(base_sec) if isinstance(base_sec, dict) else {}

    ov_root = container.liveops_repo.get_config_override(override_config_key)
    if isinstance(ov_root, dict):
        ov_sec = ov_root.get(section_key)
        if isinstance(ov_sec, dict):
            res = deep_merge_dicts(res, ov_sec) if res else copy.deepcopy(ov_sec)

    if refresh_now:
        res["now"] = virtual_now_ts(container)
    return res
