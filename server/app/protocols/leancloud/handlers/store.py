from __future__ import annotations

from typing import Any

from app.protocols.common import pick_field
from app.protocols.leancloud.errors import LeanCloudError
from app.protocols.leancloud.registry import CloudFunctionContext, cloud_function
from app.services.errors import ApiErrorCode


@cloud_function("GetPurchasedItemDataV2")
def handle_get_purchased_item_data_v2(ctx: CloudFunctionContext) -> dict[str, Any]:
    user = ctx.require_user()
    return ctx.container.catalog_service.get_purchased_item_data_v2(user["object_id"])


@cloud_function("PurchaseItem")
def handle_purchase_item(ctx: CloudFunctionContext) -> dict[str, Any]:
    user = ctx.require_user()
    item_sid = str(pick_field(ctx.payload, "ItemSid", "itemSid", default="")).strip()
    try_price = int(pick_field(ctx.payload, "TryPurchasePrice", "tryPurchasePrice", default=0) or 0)
    if not item_sid:
        raise LeanCloudError("ItemSid is required", api_code=ApiErrorCode.INVALID_FUNCTION_PARAMETERS)
    return ctx.container.economy_service.purchase_item(user, item_sid, try_price)


@cloud_function("SpendGemsOnLocalContent")
def handle_spend_gems_on_local_content(ctx: CloudFunctionContext) -> dict[str, str]:
    user = ctx.require_user()
    gems_to_spend = int(pick_field(ctx.payload, "GemsToSpend", "gemsToSpend", default=0) or 0)
    spend_type = str(pick_field(ctx.payload, "LocalSpendType", "localSpendType", default="None"))
    spend_id = str(pick_field(ctx.payload, "LocalSpendId", "localSpendId", default=""))
    event_id = str(pick_field(ctx.payload, "LocalEventId", "localEventId", default=""))
    return ctx.container.economy_service.spend_gems_on_local_content(
        user=user,
        gems_to_spend=gems_to_spend,
        local_spend_type=spend_type,
        local_spend_id=spend_id,
        local_event_id=event_id,
    )


@cloud_function("CheckLocalSpendHasBeenMade")
def handle_check_local_spend_has_been_made(ctx: CloudFunctionContext) -> dict[str, bool]:
    user = ctx.require_user()
    spend_id = str(pick_field(ctx.payload, "LocalSpendId", "localSpendId", default=""))
    return ctx.container.economy_service.check_local_spend_has_been_made(user["object_id"], spend_id)
