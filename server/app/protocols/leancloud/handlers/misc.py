from __future__ import annotations

from typing import Any

from app.protocols.common import pick_field
from app.protocols.leancloud.registry import CloudFunctionContext, cloud_function


@cloud_function("UseRedeemCode")
def handle_use_redeem_code(ctx: CloudFunctionContext) -> dict[str, Any]:
    user = ctx.require_user()
    code = str(pick_field(ctx.payload, "Code", "code", default=""))
    return ctx.container.economy_service.use_redeem_code(user, code)


@cloud_function("CheckSafeText")
def handle_check_safe_text(ctx: CloudFunctionContext) -> dict[str, Any]:
    text = str(pick_field(ctx.payload, "Text", "text", default=""))
    return {"filteredText": text, "isSafe": True}


@cloud_function("TEST_ReturnComplexObject")
def handle_test_complex_object(ctx: CloudFunctionContext) -> dict[str, Any]:
    return {"hello": "world", "array": ["rotaeno", "local"]}


@cloud_function("TEST_ResetCurrentUserAllData")
def handle_test_reset_current_user(ctx: CloudFunctionContext) -> dict[str, Any]:
    ctx.require_user()
    return {}
