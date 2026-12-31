from __future__ import annotations

from typing import Any

from app.protocols.common import pick_field
from app.protocols.leancloud.errors import LeanCloudError
from app.protocols.leancloud.registry import CloudFunctionContext, cloud_function
from app.services.errors import ApiErrorCode


@cloud_function("FollowPlayer")
def handle_follow_player(ctx: CloudFunctionContext) -> dict[str, Any]:
    user = ctx.require_user()
    short_id = str(pick_field(ctx.payload, "ShortId", "shortId", default="")).strip()
    if not short_id:
        raise LeanCloudError("ShortId required", api_code=ApiErrorCode.INVALID_FUNCTION_PARAMETERS)
    return ctx.container.social_service.follow_player(user, short_id)


@cloud_function("UnfollowPlayer")
def handle_unfollow_player(ctx: CloudFunctionContext) -> dict[str, str]:
    user = ctx.require_user()
    short_id = str(pick_field(ctx.payload, "ShortId", "shortId", default="")).strip()
    if not short_id:
        raise LeanCloudError("ShortId required", api_code=ApiErrorCode.INVALID_FUNCTION_PARAMETERS)
    return ctx.container.social_service.unfollow_player(user, short_id)


@cloud_function("GetAllFolloweeSocialData")
def handle_get_all_followee_social_data(ctx: CloudFunctionContext) -> dict[str, Any]:
    user = ctx.require_user()
    return ctx.container.social_service.get_all_followee_social_data(user)


@cloud_function("IncreaseFriendCap")
def handle_increase_friend_cap(ctx: CloudFunctionContext) -> dict[str, int]:
    user = ctx.require_user()
    return ctx.container.social_service.increase_friend_cap(user)
