from __future__ import annotations

from typing import Any

from app.protocols.common import pick_field
from app.protocols.leancloud.registry import CloudFunctionContext, cloud_function


@cloud_function("CheckForUpdatesV2")
def handle_check_for_updates_v2(ctx: CloudFunctionContext) -> dict[str, Any]:
    platform_code = str(pick_field(ctx.payload, "PlatformCode", "platformCode", default="googleplay"))
    default_ver = ctx.container.resources.profile.client_version
    client_version = str(
        pick_field(ctx.payload, "ClientVersion", "clientVersion", default=default_ver) or default_ver
    )
    return ctx.container.catalog_service.check_for_updates_v2(
        user=ctx.user,
        platform_code=platform_code,
        client_version=client_version,
    )


@cloud_function("CheckForUpdates")
def handle_check_for_updates_legacy(ctx: CloudFunctionContext) -> dict[str, Any]:
    data = handle_check_for_updates_v2(ctx)
    return {
        "storeUrl": data["storeUrl"],
        "latestVersion": data["latestVersion"],
        "serverTime": data["serverTime"],
        "serverTimeUtc": data["serverTimeUtc"],
        "itemListings": data["itemListings"],
        "friendCap": data["friendCap"],
    }
