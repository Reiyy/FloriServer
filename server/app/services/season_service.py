from __future__ import annotations

import copy
from typing import Any

from app.core.clock import format_lc_iso
from app.repositories.user_repo import UserRepository
from app.services.errors import ApiErrorCode, BusinessError


class SeasonService:
    """Manages online season level grants and spent season token totals."""

    def __init__(self, user_repo: UserRepository) -> None:
        self.user_repo = user_repo

    def report_season_level_grant(
        self, user: dict[str, Any], season_id: str, level_grant_id: str, season_token_cost: int
    ) -> dict[str, Any]:
        if not season_id or not level_grant_id:
            raise BusinessError(
                "SeasonId and LevelGrantId required",
                api_code=ApiErrorCode.INVALID_FUNCTION_PARAMETERS,
            )

        season_data = copy.deepcopy(user.get("season_data") or {"SeasonDataById": {}, "TotalOnlineSpentSeasonToken": 0})
        by_id = season_data.setdefault("SeasonDataById", {})
        season_entry = by_id.setdefault(
            season_id,
            {"Id": season_id, "Levels": [], "OnlineSpentSeasonToken": 0},
        )
        levels = season_entry.setdefault("Levels", [])

        already_granted = level_grant_id in levels
        if not already_granted:
            cost = max(0, int(season_token_cost))
            levels.append(level_grant_id)
            season_entry["OnlineSpentSeasonToken"] = int(season_entry.get("OnlineSpentSeasonToken", 0)) + cost
            spent = int(season_data.get("TotalOnlineSpentSeasonToken", 0)) + cost
            season_data["TotalOnlineSpentSeasonToken"] = spent
            user["total_online_spent_season_token"] = spent
            user["season_data"] = season_data
            user["updated_at"] = format_lc_iso()
            self.user_repo.upsert_user(user)

        return {
            "allSeasonOnlineData": {
                "seasonDataById": {
                    sid: {
                        "id": s.get("Id", sid),
                        "levels": s.get("Levels", []),
                        "onlineSpentSeasonToken": int(s.get("OnlineSpentSeasonToken", 0)),
                    }
                    for sid, s in by_id.items()
                },
                "totalOnlineSpentSeasonToken": int(season_data.get("TotalOnlineSpentSeasonToken", 0)),
            },
            "alreadyGranted": already_granted,
            "message": "Already granted" if already_granted else "Granted",
        }
