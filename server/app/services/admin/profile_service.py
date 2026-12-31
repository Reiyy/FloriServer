from __future__ import annotations

import copy
from typing import Any

from app.core.clock import format_lc_iso
from app.core.errors import AppError, ConflictError
from app.repositories.cloudsave_repo import CloudSaveRepository
from app.repositories.user_repo import UserRepository
from app.resources.registry import ResourceRegistry
from app.services.admin.save_helpers import (
    bump_cloud_save_counter,
    extract_save_inner,
    normalize_char_ids,
    peek_save_inner,
    resolve_display_name,
    strip_redundant_social_user_data,
)
from app.services.admin.save_service import SaveAdminService
from app.services.cloudsave_service import CloudSaveService
from app.services.level_calculator import accum_xp_to_level_progress, level_to_accum_xp


class ProfileAdminService:
    """Handles active player profile reading, editing, and preset collectable unlocking."""

    def __init__(
        self,
        save_admin: SaveAdminService,
        resources: ResourceRegistry,
        user_repo: UserRepository,
        cloudsave_repo: CloudSaveRepository,
        cloudsave_service: CloudSaveService,
    ) -> None:
        self.save_admin = save_admin
        self.resources = resources
        self.user_repo = user_repo
        self.cloudsave_repo = cloudsave_repo
        self.cloudsave_service = cloudsave_service

    def get_active_player_profile(self) -> dict[str, Any]:
        defaults = self.resources.profile.defaults
        curve = self.resources.profile.level_curve
        user = self.save_admin.require_active_user()
        uid = user["object_id"]
        save_row = self.cloudsave_repo.get_by_user_id(uid)
        cloud_save = (
            save_row["cloudSave"]
            if save_row
            else self.save_admin.build_default_cloud_save(user["display_name"])
        )
        inner = peek_save_inner(cloud_save)
        ud = (user.get("private_social_data") or {}).get("UserData") or {}

        accum_xp = int((inner.get("PlayerLevel") or {}).get("AccumXp", ud.get("Exp", 0)) or 0)
        lv = accum_xp_to_level_progress(accum_xp, curve)
        friend_sec = inner.get("friend") or {}
        badges_sec = inner.get("badges") or {}
        char_sec = inner.get("collectable-character") or {}
        bg_sec = inner.get("collectable-background") or {}
        su_sec = inner.get("collectable-startup") or {}
        jt_sec = inner.get("journeyToken") or {}
        jm_sec = inner.get("journeyMiles") or {}
        currency_map = (inner.get("currency") or {}).get("AmountMap") or {}
        saves_dict = (inner.get("collectables") or {}).get("Saves") or {}

        eq_char_full, eq_char_short = normalize_char_ids(
            str(char_sec.get("EquippedCharacterId") or ud.get("CharacterId") or defaults.character_id),
            defaults.character_id,
        )
        chars_dict = char_sec.get("chars") or {}
        char_form = (chars_dict.get(eq_char_short) or {}).get("equipForm")
        if char_form is None:
            char_form = ud.get("CharacterFormId")

        gem_free = int(user.get("gem_free", 0))
        gem_paid = int(user.get("gem_paid", 0))

        purchased = self.user_repo.get_purchased_items(uid)
        unlocked_chars_set = {
            k
            for k, v in saves_dict.items()
            if k.startswith("character_") and int((v or {}).get("Amount", 0) or 0) > 0
        }
        for sid in set(user.get("inventory_sids") or []) | set(purchased.keys()):
            short = self.resources.extract_character_short_id(sid)
            if short:
                unlocked_chars_set.add(f"character_{short}")
        unlocked_chars = sorted(unlocked_chars_set)
        unlocked_bgs = sorted(
            {
                k
                for k, v in saves_dict.items()
                if k.startswith("background_") and int((v or {}).get("Amount", 0) or 0) > 0
            }
        )
        unlocked_startups = sorted(
            {
                k
                for k, v in saves_dict.items()
                if k.startswith("startup_") and int((v or {}).get("Amount", 0) or 0) > 0
            }
        )
        missions_data = ((inner.get("missions") or {}).get("missions") or {}).get("data") or {}
        unlocked_badges_set: set[str] = set(defaults.always_unlocked_badges)
        for mkey, mval in missions_data.items():
            if mkey.startswith("badge_") and isinstance(mval, dict) and mval.get("completed"):
                unlocked_badges_set.add(mkey.removeprefix("badge_").split(":", 1)[0])
        for cid in unlocked_chars:
            unlocked_badges_set.add(f"char-{cid.removeprefix('character_')}")
        unlocked_badges = sorted(unlocked_badges_set)

        return {
            "object_id": uid,
            "username": user["username"],
            "short_id": user["short_id"],
            "xdg_uid": user.get("xdg_uid"),
            "display_name": resolve_display_name(user, cloud_save, default_name=defaults.display_name),
            "level": lv.level,
            "accum_xp": lv.accum_xp,
            "local_xp": lv.local_xp,
            "total_xp_to_next_level": lv.total_xp_to_next_level,
            "rating": float(friend_sec.get("CachedRating", ud.get("Rating", 0.0)) or 0.0),
            "show_rating": bool(friend_sec.get("ShowRating", ud.get("ShowRating", True))),
            "completion_point": float(friend_sec.get("CachedCompletionPoint", ud.get("CompletionPoint", 0.0)) or 0.0),
            "show_completion": bool(friend_sec.get("ShowCompletion", ud.get("ShowCompletion", False))),
            "equipped_badge_id": str(badges_sec.get("EquippedBadgeId") or ud.get("BadgeId") or defaults.badge_id),
            "equipped_badge_form_id": badges_sec.get("ReadonlyEquippedBadgeFormId", ud.get("BadgeFormId")),
            "equipped_character_id": eq_char_full,
            "equipped_character_form_id": char_form,
            "character_forms": {
                k: (v or {}).get("equipForm") for k, v in chars_dict.items() if isinstance(v, dict)
            },
            "equipped_background_id": str(
                bg_sec.get("EquippedBackgroundId") or ud.get("BackgroundId") or defaults.background_id
            ),
            "equipped_startup_id": str(su_sec.get("EquippedStartupId") or defaults.startup_id),
            "traveler_badges": int(jt_sec.get("AvailableAmount", 0) or 0),
            "traveler_redeemed_count": len(jt_sec.get("PurchasedItemIds") or []),
            "mileage": int(jm_sec.get("milesAvalible", 0) or 0),
            "gem_free": gem_free,
            "gem_paid": gem_paid,
            "gem_total": gem_free + gem_paid,
            "stardust": int(currency_map.get("Stardust", 0) or 0),
            "time_shard": int(currency_map.get("TimeShard", 0) or 0),
            "friend_cap": int(user.get("friend_cap", defaults.friend_cap)),
            "ban_reason": user.get("ban_reason"),
            "ban_until": user.get("ban_until"),
            "cloud_save_counter": int(cloud_save.get("CloudSaveCounter", 0) or 0),
            "unlocked_collectables": {
                "characters": unlocked_chars,
                "backgrounds": unlocked_bgs,
                "startups": unlocked_startups,
                "badges": unlocked_badges,
            },
            "updated_at": user["updated_at"],
        }

    def update_active_player_profile(self, payload: dict[str, Any], fields_set: set[str]) -> dict[str, Any]:
        defaults = self.resources.profile.defaults
        curve = self.resources.profile.level_curve
        user, save_row, cloud_save = self.save_admin.get_active_save_pair()
        uid = user["object_id"]
        inner = extract_save_inner(cloud_save)
        ps = copy.deepcopy(user.get("private_social_data") or {})

        if "short_id" in fields_set and payload.get("short_id") is not None:
            new_short = str(payload["short_id"]).strip()
            if not new_short:
                raise AppError("玩家 ID (shortId) 不能为空", status_code=400)
            existing_other = self.user_repo.get_by_short_id(new_short)
            if existing_other is not None and existing_other["object_id"] != uid:
                raise ConflictError(f"玩家 ID '{new_short}' 已被其他存档占用")
            user["short_id"] = new_short

        if "display_name" in fields_set and payload.get("display_name") is not None:
            new_name = str(payload["display_name"]).strip()
            if not new_name:
                raise AppError("用户名不能为空", status_code=400)
            inner.setdefault("profile", {})["DisplayName"] = new_name

        xp_mode = str(payload.get("xp_mode") or "").strip().lower()
        if xp_mode == "level" and payload.get("level") is not None:
            target_lv = max(1, int(payload["level"]))
            target_local_xp = int(payload.get("local_xp") or 0)
            new_xp = level_to_accum_xp(target_lv, target_local_xp, curve)
            inner.setdefault("PlayerLevel", {})["AccumXp"] = new_xp
        elif xp_mode == "accum_xp" and payload.get("accum_xp") is not None:
            new_xp = max(0, int(payload["accum_xp"]))
            inner.setdefault("PlayerLevel", {})["AccumXp"] = new_xp
        elif "accum_xp" in fields_set and payload.get("accum_xp") is not None and "level" not in fields_set:
            new_xp = max(0, int(payload["accum_xp"]))
            inner.setdefault("PlayerLevel", {})["AccumXp"] = new_xp
        elif "level" in fields_set and payload.get("level") is not None:
            target_lv = max(1, int(payload["level"]))
            target_local_xp = int(payload.get("local_xp") or 0)
            new_xp = level_to_accum_xp(target_lv, target_local_xp, curve)
            inner.setdefault("PlayerLevel", {})["AccumXp"] = new_xp

        friend_sec = inner.setdefault("friend", {})
        if "rating" in fields_set and payload.get("rating") is not None:
            friend_sec["CachedRating"] = round(float(payload["rating"]), 4)
        if "show_rating" in fields_set and payload.get("show_rating") is not None:
            friend_sec["ShowRating"] = bool(payload["show_rating"])
        if "completion_point" in fields_set and payload.get("completion_point") is not None:
            friend_sec["CachedCompletionPoint"] = round(float(payload["completion_point"]), 4)
        if "show_completion" in fields_set and payload.get("show_completion") is not None:
            friend_sec["ShowCompletion"] = bool(payload["show_completion"])

        badges_sec = inner.setdefault("badges", {})
        if "equipped_badge_id" in fields_set and payload.get("equipped_badge_id") is not None:
            b_id = str(payload["equipped_badge_id"]).strip() or defaults.badge_id
            badges_sec["EquippedBadgeId"] = b_id
            if b_id.startswith("char-"):
                c_short = b_id.removeprefix("char-")
                inner.setdefault("collectables", {}).setdefault("Saves", {})[f"character_{c_short}"] = {"Amount": 1}
                inner.setdefault("collectable-character", {}).setdefault("chars", {}).setdefault(
                    c_short, {"equipForm": None}
                )
            elif b_id not in set(defaults.non_mission_badges):
                missions_data = inner.setdefault("missions", {}).setdefault("missions", {}).setdefault("data", {})
                mission_key = f"badge_{b_id}"
                preset_badges = {b.id: bool(b.mission_backed) for b in self.resources.collectables.badges}
                if mission_key in missions_data or preset_badges.get(b_id, False) or b_id not in preset_badges:
                    entry = missions_data.get(mission_key)
                    if isinstance(entry, dict):
                        entry["completed"] = True
                    else:
                        missions_data[mission_key] = {"completed": True}
        if "equipped_badge_form_id" in fields_set:
            b_form = payload.get("equipped_badge_form_id")
            clean_b_form = str(b_form).strip() if b_form is not None and str(b_form).strip() else None
            badges_sec["ReadonlyEquippedBadgeFormId"] = clean_b_form

        if "equipped_character_id" in fields_set and payload.get("equipped_character_id") is not None:
            full_cid, short_cid = normalize_char_ids(str(payload["equipped_character_id"]), defaults.character_id)
            char_sec = inner.setdefault("collectable-character", {})
            char_sec["EquippedCharacterId"] = full_cid
            chars_dict = char_sec.setdefault("chars", {})
            char_entry = chars_dict.setdefault(short_cid, {"equipForm": None})
            if "equipped_character_form_id" in fields_set:
                raw_form = payload.get("equipped_character_form_id")
                char_entry["equipForm"] = str(raw_form).strip() if raw_form is not None and str(raw_form).strip() else None
            inner.setdefault("collectables", {}).setdefault("Saves", {})[full_cid] = {"Amount": 1}
        elif "equipped_character_form_id" in fields_set:
            _, cur_short = normalize_char_ids(
                str((inner.get("collectable-character") or {}).get("EquippedCharacterId") or defaults.character_id),
                defaults.character_id,
            )
            char_sec = inner.setdefault("collectable-character", {})
            chars_dict = char_sec.setdefault("chars", {})
            char_entry = chars_dict.setdefault(cur_short, {"equipForm": None})
            raw_form = payload.get("equipped_character_form_id")
            char_entry["equipForm"] = str(raw_form).strip() if raw_form is not None and str(raw_form).strip() else None

        if "equipped_background_id" in fields_set and payload.get("equipped_background_id") is not None:
            bg_id = str(payload["equipped_background_id"]).strip() or defaults.background_id
            inner.setdefault("collectable-background", {})["EquippedBackgroundId"] = bg_id
            inner.setdefault("collectables", {}).setdefault("Saves", {})[bg_id] = {"Amount": 1}

        if "equipped_startup_id" in fields_set and payload.get("equipped_startup_id") is not None:
            su_id = str(payload["equipped_startup_id"]).strip() or defaults.startup_id
            inner.setdefault("collectable-startup", {})["EquippedStartupId"] = su_id
            inner.setdefault("collectables", {}).setdefault("Saves", {})[su_id] = {"Amount": 1}

        if "traveler_badges" in fields_set and payload.get("traveler_badges") is not None:
            jt_sec = inner.setdefault("journeyToken", {"PurchasedItemIds": [], "AvailableAmount": 0})
            jt_sec["AvailableAmount"] = max(0, int(payload["traveler_badges"]))

        if "mileage" in fields_set and payload.get("mileage") is not None:
            inner.setdefault("journeyMiles", {})["milesAvalible"] = max(0, int(payload["mileage"]))

        if "gem_free" in fields_set and payload.get("gem_free") is not None:
            user["gem_free"] = max(0, int(payload["gem_free"]))
        if "gem_paid" in fields_set and payload.get("gem_paid") is not None:
            user["gem_paid"] = max(0, int(payload["gem_paid"]))
        if "stardust" in fields_set and payload.get("stardust") is not None:
            inner.setdefault("currency", {}).setdefault("AmountMap", {})["Stardust"] = max(0, int(payload["stardust"]))
        if "time_shard" in fields_set and payload.get("time_shard") is not None:
            inner.setdefault("currency", {}).setdefault("AmountMap", {})["TimeShard"] = max(0, int(payload["time_shard"]))
        if "friend_cap" in fields_set and payload.get("friend_cap") is not None:
            cap = max(1, int(payload["friend_cap"]))
            user["friend_cap"] = cap
            ps["FriendCap"] = cap
        if "ban_reason" in fields_set:
            user["ban_reason"] = payload.get("ban_reason")
        if "ban_until" in fields_set:
            user["ban_until"] = payload.get("ban_until")

        user["private_social_data"] = strip_redundant_social_user_data(ps)
        user["updated_at"] = format_lc_iso()
        self.user_repo.upsert_user(user)

        bump_cloud_save_counter(cloud_save)
        if save_row and save_row.get("objectId"):
            self.cloudsave_service.update_save(save_row["objectId"], uid, cloud_save)
        else:
            self.cloudsave_service.create_save(uid, cloud_save)

        return self.get_active_player_profile()

    def unlock_all_preset_collectables(self, categories: list[str]) -> dict[str, Any]:
        user, save_row, cloud_save = self.save_admin.get_active_save_pair()
        uid = user["object_id"]
        inner = extract_save_inner(cloud_save)
        saves_dict = inner.setdefault("collectables", {}).setdefault("Saves", {})
        collectables = self.resources.collectables
        wanted = set(categories)

        if "characters" in wanted:
            chars = inner.setdefault("collectable-character", {}).setdefault("chars", {})
            for entry in collectables.characters:
                short_id = entry.short_id or entry.id.removeprefix("character_")
                saves_dict[entry.id] = {"Amount": 1}
                chars.setdefault(short_id, {"equipForm": None})
        if "backgrounds" in wanted:
            for item in collectables.backgrounds:
                saves_dict[item.id] = {"Amount": 1}
        if "startups" in wanted:
            for item in collectables.startups:
                saves_dict[item.id] = {"Amount": 1}
        if "badges" in wanted:
            missions_data = inner.setdefault("missions", {}).setdefault("missions", {}).setdefault("data", {})
            for item in collectables.badges:
                if item.mission_backed:
                    mkey = f"badge_{item.id}"
                    entry = missions_data.get(mkey)
                    if isinstance(entry, dict):
                        entry["completed"] = True
                    else:
                        missions_data[mkey] = {"completed": True}

        bump_cloud_save_counter(cloud_save)
        if save_row and save_row.get("objectId"):
            self.cloudsave_service.update_save(save_row["objectId"], uid, cloud_save)
        else:
            self.cloudsave_service.create_save(uid, cloud_save)
        return self.get_active_player_profile()
