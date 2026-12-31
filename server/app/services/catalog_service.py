from __future__ import annotations

import copy
from datetime import datetime
import logging
from typing import Any

from app.core.clock import (
    calculate_season_pack_ratio_price,
    evaluate_listing_at_time,
    format_dotnet_iso,
    resolve_server_utc_now,
)
from app.core.version import compare_version_tuples, parse_version_tuple
from app.repositories.liveops_repo import LiveOpsRepository
from app.repositories.user_repo import UserRepository
from app.resources.registry import ResourceRegistry, item_to_shop_listing_dict
from app.services.errors import ApiErrorCode, BusinessError


logger = logging.getLogger("floriserver.catalog")
_parse_version_tuple = parse_version_tuple


class CatalogService:
    """Manages store catalog resolution (static items + DB overrides), update checks, and purchased item lookups."""

    def __init__(
        self,
        resources: ResourceRegistry,
        liveops_repo: LiveOpsRepository,
        user_repo: UserRepository,
    ) -> None:
        self.resources = resources
        self.liveops_repo = liveops_repo
        self.user_repo = user_repo

    def get_all_listings(self) -> list[dict[str, Any]]:
        """Merge static shop items from resources with dynamic shop overrides from SQLite."""
        base_items = self.resources.list_shop_items()
        overrides = self.liveops_repo.get_shop_overrides()

        merged: list[dict[str, Any]] = []
        seen_sids: set[str] = set()
        for item in base_items:
            seen_sids.add(item.sid)
            if item.sid in overrides:
                merged.append(copy.deepcopy(overrides[item.sid]))
            else:
                entry = item_to_shop_listing_dict(item)
                if entry is not None:
                    merged.append(entry)

        for sid, ov in overrides.items():
            if sid not in seen_sids:
                merged.append(copy.deepcopy(ov))
        return merged

    def count_listings(self) -> int:
        base_sids = {item.sid for item in self.resources.list_shop_items()}
        custom_sids = set(self.liveops_repo.get_shop_overrides().keys()) - base_sids
        return len(base_sids) + len(custom_sids)

    def get_listing(self, item_sid: str) -> dict[str, Any] | None:
        ov = self.liveops_repo.get_shop_override(item_sid)
        if ov is not None:
            return copy.deepcopy(ov)
        res_item = self.resources.get_item(item_sid)
        if res_item is not None:
            return item_to_shop_listing_dict(res_item)
        return None

    def evaluate_listing_for_user(
        self,
        listing: dict[str, Any],
        user: dict[str, Any] | None,
        now_utc: datetime,
    ) -> dict[str, Any]:
        evaluated = evaluate_listing_at_time(listing, now_utc)
        item_obj = evaluated.setdefault("item", {})
        sid = str(item_obj.get("sid") or "")
        has_season_prefix = bool(item_obj.get("hasSeasonPackSidPrefix", sid.startswith("dlc-pack-season-")))
        season_id = item_obj.get("seasonId")
        if season_id is None and has_season_prefix:
            season_id = sid.removeprefix("dlc-pack-season-")
        total_songs = int(item_obj.get("totalSongCount") or 0)
        if total_songs <= 0 and sid:
            res_item = self.resources.get_item(sid)
            if res_item is not None and res_item.shop is not None:
                total_songs = int(getattr(res_item.shop, "total_song_count", 0) or 0)

        item_obj["hasSeasonPackSidPrefix"] = has_season_prefix
        item_obj["seasonId"] = season_id
        item_obj["totalSongCount"] = total_songs

        if int(item_obj.get("typeEnum", 0)) == 2 and total_songs >= 1 and season_id:
            season_by_id = ((user or {}).get("season_data") or {}).get("SeasonDataById") or {}
            sdata = season_by_id.get(str(season_id)) or {}
            owned = max(0, min(total_songs, len(sdata.get("Levels") or [])))
            schedule_price = int(evaluated.get("currentPrice", evaluated.get("basePrice", 0)))
            evaluated["seasonPackPricingData"] = {
                "totalSongCount": total_songs,
                "ownedSongCount": owned,
                "isFullyOwnedBySeason": owned >= total_songs,
            }
            evaluated["currentPrice"] = calculate_season_pack_ratio_price(
                schedule_price,
                total_songs,
                owned,
            )
        else:
            evaluated.setdefault("seasonPackPricingData", None)
        return evaluated

    def get_evaluated_listings(
        self,
        now_utc: datetime | None = None,
        user: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        resolved_now = now_utc or resolve_server_utc_now(self.liveops_repo.get_virtual_clock())
        return [self.evaluate_listing_for_user(item, user, resolved_now) for item in self.get_all_listings()]

    def check_for_updates_v2(
        self,
        user: dict[str, Any] | None,
        platform_code: str = "googleplay",
        client_version: str | None = None,
    ) -> dict[str, Any]:
        profile = self.resources.profile
        resolved_client_ver = client_version or profile.client_version
        season_meta = self.liveops_repo.get_season_meta()

        client_tuple = _parse_version_tuple(resolved_client_ver)
        min_ver_str = str(season_meta.get("supportedClientMinVersion") or profile.supported_client_min_version)
        min_tuple = _parse_version_tuple(min_ver_str)
        if client_tuple is not None and min_tuple is not None and compare_version_tuples(client_tuple, min_tuple) < 0:
            logger.warning(
                "Client version %s is below supported_client_min_version %s (platform=%s)",
                resolved_client_ver,
                min_ver_str,
                platform_code,
            )
            if season_meta.get("enforceMinClientVersion"):
                raise BusinessError(
                    f"Client version {resolved_client_ver} is below minimum supported {min_ver_str}",
                    api_code=ApiErrorCode.CLIENT_VERSION_OUTDATED,
                )

        now_utc = resolve_server_utc_now(self.liveops_repo.get_virtual_clock())
        listings = self.get_evaluated_listings(now_utc, user=user)

        if user is not None:
            raw_season = user.get("season_data") or {}
            season_by_id = {
                sid: {
                    "id": sdata.get("Id", sid),
                    "levels": sdata.get("Levels", []),
                    "onlineSpentSeasonToken": int(sdata.get("OnlineSpentSeasonToken", 0)),
                }
                for sid, sdata in (raw_season.get("SeasonDataById") or {}).items()
            }
            all_season_online = {
                "seasonDataById": season_by_id,
                "totalOnlineSpentSeasonToken": int(
                    raw_season.get("TotalOnlineSpentSeasonToken", user.get("total_online_spent_season_token", 0))
                ),
            }
            friend_cap = int(user.get("friend_cap", profile.defaults.friend_cap))
            filled_survey_count = int(user.get("filled_survey_count", 0))
        else:
            all_season_online = {"seasonDataById": {}, "totalOnlineSpentSeasonToken": 0}
            friend_cap = int(season_meta.get("defaultFriendCap", profile.defaults.friend_cap))
            filled_survey_count = 0

        has_mult_ov, mult_ov = self.liveops_repo.get_season_multiplier()
        raw_mult = mult_ov if has_mult_ov else profile.liveops_defaults.season_multiplier
        multiplier = None
        if isinstance(raw_mult, dict) and raw_mult.get("enabled", True):
            multiplier = {
                "multiplierRate": raw_mult.get("multiplierRate", 2),
                "endTimeUtc": raw_mult.get("endTimeUtc"),
            }

        return {
            "storeUrl": season_meta.get("storeUrl", profile.default_store_url),
            "latestVersion": season_meta.get("latestVersion", resolved_client_ver),
            "serverTime": format_dotnet_iso(now_utc, utc=False),
            "serverTimeUtc": format_dotnet_iso(now_utc, utc=True),
            "itemListings": listings,
            "friendCap": friend_cap,
            "filledSurveyCount": filled_survey_count,
            "allSeasonOnlineData": all_season_online,
            "activeSeasonTokenMultiplier": multiplier,
        }

    def get_purchased_item_data_v2(self, user_id: str) -> dict[str, Any]:
        return {"data": self.user_repo.get_purchased_items(user_id)}
