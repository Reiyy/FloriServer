from __future__ import annotations

from typing import Any

from app.core.clock import format_lc_iso
from app.repositories.cloudsave_repo import CloudSaveRepository
from app.repositories.social_repo import SocialRepository
from app.repositories.user_repo import UserRepository
from app.resources.registry import ResourceRegistry
from app.services.errors import ApiErrorCode, BusinessError
from app.services.save_helpers import build_effective_private_social_data, resolve_display_name


class SocialService:
    """Handles friend following, unfollowing, cap expansion, and leaderboard social data."""

    def __init__(
        self,
        user_repo: UserRepository,
        social_repo: SocialRepository,
        resources: ResourceRegistry,
        cloudsave_repo: CloudSaveRepository | None = None,
    ) -> None:
        self.user_repo = user_repo
        self.social_repo = social_repo
        self.resources = resources
        self.cloudsave_repo = cloudsave_repo

    @staticmethod
    def _empty_diff_stats() -> dict[str, int]:
        return {"clearCount": 0, "fcCount": 0, "apCount": 0}

    def _build_play_stats_and_scores(self, song_records: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        diff_key_map = self.resources.profile.difficulty_stat_map
        stats = {k: self._empty_diff_stats() for k in diff_key_map.values()}
        scores: dict[str, dict[str, int]] = {}

        for song_id, entry in song_records.items():
            levels = (entry or {}).get("Levels") or (entry or {}).get("levels") or {}
            song_scores: dict[str, int] = {}
            for lv_name, lv_data in levels.items():
                if not isinstance(lv_data, dict):
                    continue
                score = int(lv_data.get("Score", 0) or 0)
                if score > 0:
                    song_scores[lv_name] = score
                stat_bucket = diff_key_map.get(lv_name)
                if stat_bucket:
                    if lv_data.get("IsCleared"):
                        stats[stat_bucket]["clearCount"] += 1
                    flag = str(lv_data.get("Flag", "NONE")).upper()
                    if flag == "FC":
                        stats[stat_bucket]["fcCount"] += 1
                    elif flag in ("AP", "APP"):
                        stats[stat_bucket]["apCount"] += 1
            if song_scores:
                scores[song_id] = song_scores
        return stats, scores

    def to_public_social_data(
        self,
        target_user: dict[str, Any],
        is_two_way: bool,
        *,
        cloud_save: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        defaults = self.resources.profile.defaults
        resolved_save = cloud_save
        if resolved_save is None and self.cloudsave_repo is not None:
            row = self.cloudsave_repo.get_by_user_id(target_user["object_id"])
            resolved_save = row.get("cloudSave") if isinstance(row, dict) else None
        ps = build_effective_private_social_data(target_user, resolved_save)
        ud = ps.get("UserData") or {}
        song_records = ud.get("SongRecords") or {}
        play_stats, scores = self._build_play_stats_and_scores(song_records)
        show_rating = ud.get("ShowRating", True)
        show_completion = ud.get("ShowCompletion", False)
        return {
            "shortId": target_user["short_id"],
            "rating": ud.get("Rating") if show_rating else None,
            "completionPoint": ud.get("CompletionPoint") if show_completion else None,
            "exp": int(ud.get("Exp", 0) or 0),
            "displayName": resolve_display_name(target_user, resolved_save, default_name=defaults.display_name),
            "playStats": play_stats,
            "isTwoWayFriend": is_two_way,
            "badgeId": ud.get("BadgeId") or defaults.badge_id,
            "badgeFormId": ud.get("BadgeFormId"),
            "characterId": ud.get("CharacterId") or defaults.character_id,
            "characterFormId": ud.get("CharacterFormId"),
            "backgroundId": ud.get("BackgroundId") or defaults.background_id,
            "scores": scores,
        }

    def follow_player(self, current_user: dict[str, Any], short_id: str) -> dict[str, Any]:
        target = self.user_repo.get_by_short_id(short_id.strip())
        if not target:
            raise BusinessError("ShortId not found", api_code=ApiErrorCode.FRIEND_SHORT_ID_NOT_FOUND)
        if target["object_id"] == current_user["object_id"]:
            raise BusinessError("Cannot follow self", api_code=ApiErrorCode.INVALID_FUNCTION_PARAMETERS)
        if self.social_repo.is_following(current_user["object_id"], target["object_id"]):
            raise BusinessError("Friend already added", api_code=ApiErrorCode.FRIEND_ALREADY_ADDED)

        current_followees = self.social_repo.list_followee_ids(current_user["object_id"])
        default_cap = self.resources.profile.defaults.friend_cap
        if len(current_followees) >= int(current_user.get("friend_cap", default_cap)):
            raise BusinessError("Friend cap reached", api_code=ApiErrorCode.FRIEND_MAX_LIMIT_REACHED)

        self.social_repo.follow(current_user["object_id"], target["object_id"])
        is_two_way = self.social_repo.is_following(target["object_id"], current_user["object_id"])
        return self.to_public_social_data(target, is_two_way)

    def unfollow_player(self, current_user: dict[str, Any], short_id: str) -> dict[str, str]:
        target = self.user_repo.get_by_short_id(short_id.strip())
        if not target:
            raise BusinessError("ShortId not found", api_code=ApiErrorCode.FRIEND_SHORT_ID_NOT_FOUND)
        removed = self.social_repo.unfollow(current_user["object_id"], target["object_id"])
        if not removed:
            raise BusinessError("Already unfollowed", api_code=ApiErrorCode.FRIEND_ALREADY_UNFOLLOWED)
        return {"message": "Unfollowed"}

    def get_all_followee_social_data(self, current_user: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
        followee_ids = self.social_repo.list_followee_ids(current_user["object_id"])
        items: list[dict[str, Any]] = []
        for fid in followee_ids:
            target = self.user_repo.get_by_object_id(fid)
            if target:
                is_two_way = self.social_repo.is_following(fid, current_user["object_id"])
                items.append(self.to_public_social_data(target, is_two_way))
        return {"socialDatas": items}

    def increase_friend_cap(
        self,
        current_user: dict[str, Any],
        step: int | None = None,
        max_cap: int | None = None,
    ) -> dict[str, int]:
        econ = self.resources.profile.economy
        defaults = self.resources.profile.defaults
        resolved_step = step if step is not None else econ.friend_cap_step
        resolved_max = max_cap if max_cap is not None else econ.friend_cap_max

        cur_cap = int(current_user.get("friend_cap", defaults.friend_cap))
        new_cap = min(resolved_max, cur_cap + resolved_step)
        current_user["friend_cap"] = new_cap
        ps = dict(current_user.get("private_social_data") or {})
        ps["FriendCap"] = new_cap
        current_user["private_social_data"] = ps
        current_user["updated_at"] = format_lc_iso()
        self.user_repo.upsert_user(current_user)
        return {"newFriendCap": new_cap}
