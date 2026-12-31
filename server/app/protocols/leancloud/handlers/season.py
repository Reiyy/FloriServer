from __future__ import annotations

from typing import Any

from app.protocols.common import pick_field
from app.protocols.leancloud.registry import CloudFunctionContext, cloud_function


@cloud_function("ReportSeasonLevelGrant")
def handle_report_season_level_grant(ctx: CloudFunctionContext) -> dict[str, Any]:
    user = ctx.require_user()
    season_id = str(pick_field(ctx.payload, "SeasonId", "seasonId", default=""))
    level_grant_id = str(pick_field(ctx.payload, "LevelGrantId", "levelGrantId", default=""))
    cost = int(pick_field(ctx.payload, "SeasonTokenCost", "seasonTokenCost", default=0) or 0)
    return ctx.container.season_service.report_season_level_grant(
        user=user,
        season_id=season_id,
        level_grant_id=level_grant_id,
        season_token_cost=cost,
    )
