from __future__ import annotations

import copy
from typing import Any

from app.core.clock import format_dotnet_iso


def peek_save_inner(cloud_save: dict[str, Any]) -> dict[str, Any]:
    """Return read-only inner CloudSave dict without mutating or deep-copying `cloud_save`."""
    outer_data = cloud_save.get("data")
    if not isinstance(outer_data, dict):
        return {}
    nested = outer_data.get("data")
    return nested if isinstance(nested, dict) else outer_data


def extract_save_inner(cloud_save: dict[str, Any]) -> dict[str, Any]:
    """Return mutable inner CloudSave data dict (supporting both data.data and data layouts)."""
    outer_data = cloud_save.setdefault("data", {})
    if not isinstance(outer_data, dict):
        outer_data = {}
        cloud_save["data"] = outer_data
    if isinstance(outer_data.get("data"), dict):
        return outer_data["data"]
    if not outer_data:
        inner: dict[str, Any] = {}
        outer_data["data"] = inner
        return inner
    return outer_data


def bump_cloud_save_counter(cloud_save: dict[str, Any], prev_counter: int = 0) -> None:
    cur = int(cloud_save.get("CloudSaveCounter", 0) or 0)
    cloud_save["CloudSaveCounter"] = max(cur, prev_counter) + 1
    cloud_save["UTCLastModified"] = {"__type": "Date", "iso": format_dotnet_iso(utc=True)}


def normalize_char_ids(character_id: str, default_character_id: str = "character_ilot") -> tuple[str, str]:
    clean = character_id.strip() or default_character_id
    if clean.startswith("character_"):
        return clean, clean[len("character_") :]
    return f"character_{clean}", clean


def resolve_display_name(
    user: dict[str, Any] | None,
    cloud_save: dict[str, Any] | None = None,
    default_name: str = "RotaenoPlayer",
) -> str:
    """Resolve player display name using CloudSave as the primary source of truth."""
    if isinstance(cloud_save, dict):
        inner = peek_save_inner(cloud_save)
        save_name = str((inner.get("profile") or {}).get("DisplayName") or "").strip()
        if save_name:
            return save_name
    if isinstance(user, dict):
        u_name = str(user.get("display_name") or "").strip()
        if u_name:
            return u_name
        ud_name = str(
            (((user.get("private_social_data") or {}).get("UserData")) or {}).get("DisplayName") or ""
        ).strip()
        if ud_name:
            return ud_name
    return default_name


def derive_social_user_data_from_save(
    cloud_save: dict[str, Any],
    fallback_user_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Derive RotaenoUserModel privateSocialData.UserData fields directly from CloudSave."""
    inner = peek_save_inner(cloud_save)
    fb = fallback_user_data if isinstance(fallback_user_data, dict) else {}

    profile = inner.get("profile") if isinstance(inner.get("profile"), dict) else {}
    player_level = inner.get("PlayerLevel") if isinstance(inner.get("PlayerLevel"), dict) else {}
    friend = inner.get("friend") if isinstance(inner.get("friend"), dict) else {}
    badges = inner.get("badges") if isinstance(inner.get("badges"), dict) else {}
    bg = inner.get("collectable-background") if isinstance(inner.get("collectable-background"), dict) else {}
    char_sec = inner.get("collectable-character") if isinstance(inner.get("collectable-character"), dict) else {}
    songs_root = inner.get("songs") if isinstance(inner.get("songs"), dict) else {}

    raw_songs = songs_root.get("songs")
    if isinstance(raw_songs, dict):
        song_records: dict[str, Any] = {}
        for song_id, entry in raw_songs.items():
            if not isinstance(entry, dict):
                continue
            levels = entry.get("levels") or entry.get("Levels")
            if isinstance(levels, dict):
                song_records[str(song_id)] = {"Levels": copy.deepcopy(levels)}
    else:
        song_records = copy.deepcopy(fb.get("SongRecords") or {})

    raw_char_id = str(char_sec.get("EquippedCharacterId") or fb.get("CharacterId") or "character_ilot")
    eq_char_full, eq_char_short = normalize_char_ids(raw_char_id)
    chars_dict = char_sec.get("chars") if isinstance(char_sec.get("chars"), dict) else {}
    char_entry = chars_dict.get(eq_char_short)
    if isinstance(char_entry, dict) and "equipForm" in char_entry:
        char_form = char_entry.get("equipForm")
    else:
        char_form = fb.get("CharacterFormId")

    badge_id = badges.get("EquippedBadgeId")
    if badge_id is None:
        badge_id = fb.get("BadgeId", "default")
    if "ReadonlyEquippedBadgeFormId" in badges:
        badge_form_id = badges.get("ReadonlyEquippedBadgeFormId")
    else:
        badge_form_id = fb.get("BadgeFormId")

    out = copy.deepcopy(fb)
    out.update(
        {
            "DisplayName": str(profile.get("DisplayName") or fb.get("DisplayName") or "RotaenoPlayer"),
            "Exp": int(player_level.get("AccumXp", fb.get("Exp", 0)) or 0),
            "Rating": float(friend.get("CachedRating", fb.get("Rating", 0.0)) or 0.0),
            "ShowRating": bool(friend.get("ShowRating", fb.get("ShowRating", True))),
            "CompletionPoint": float(friend.get("CachedCompletionPoint", fb.get("CompletionPoint", 0.0)) or 0.0),
            "ShowCompletion": bool(friend.get("ShowCompletion", fb.get("ShowCompletion", False))),
            "BadgeId": badge_id,
            "BadgeFormId": badge_form_id,
            "BackgroundId": str(bg.get("EquippedBackgroundId") or fb.get("BackgroundId") or "background_default"),
            "CharacterId": eq_char_full,
            "CharacterFormId": char_form,
            "SongRecords": song_records,
        }
    )
    return out


def build_effective_private_social_data(
    user: dict[str, Any],
    cloud_save: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble privateSocialData dynamically, deriving UserData from CloudSave when available."""
    ps = copy.deepcopy(user.get("private_social_data") or {})
    ps["FriendCap"] = int(user.get("friend_cap", ps.get("FriendCap", 10)) or 10)
    fallback_ud = ps.get("UserData") if isinstance(ps.get("UserData"), dict) else None
    if isinstance(cloud_save, dict):
        ps["UserData"] = derive_social_user_data_from_save(cloud_save, fallback_ud)
    else:
        ud = dict(fallback_ud or {})
        if user.get("display_name") and not ud.get("DisplayName"):
            ud["DisplayName"] = user["display_name"]
        ps["UserData"] = ud
    return ps


def strip_redundant_social_user_data(private_social: dict[str, Any] | None) -> dict[str, Any]:
    """Drop save-derived UserData from users.private_social_json, retaining account-level fields."""
    if not isinstance(private_social, dict):
        return {}
    return {k: copy.deepcopy(v) for k, v in private_social.items() if k != "UserData"}


def normalize_season_data_payload(raw_season: Any) -> dict[str, Any]:
    """Normalize season online data (supporting both PascalCase and camelCase)."""
    if not isinstance(raw_season, dict):
        return {"SeasonDataById": {}, "TotalOnlineSpentSeasonToken": 0}

    raw_by_id = raw_season.get("SeasonDataById")
    if not isinstance(raw_by_id, dict):
        raw_by_id = raw_season.get("seasonDataById")
    if not isinstance(raw_by_id, dict):
        raw_by_id = {}

    normalized_by_id: dict[str, dict[str, Any]] = {}
    sum_spent = 0
    for sid_key, raw_entry in raw_by_id.items():
        if not isinstance(raw_entry, dict):
            continue
        sid = str(raw_entry.get("Id") or raw_entry.get("id") or sid_key).strip()
        if not sid:
            continue
        raw_levels = raw_entry.get("Levels") if isinstance(raw_entry.get("Levels"), list) else raw_entry.get("levels")
        levels = list(dict.fromkeys(str(lv).strip() for lv in (raw_levels or []) if str(lv).strip()))
        entry_out: dict[str, Any] = {"Id": sid, "Levels": levels}
        if "OnlineSpentSeasonToken" in raw_entry or "onlineSpentSeasonToken" in raw_entry:
            spent_val = raw_entry.get("OnlineSpentSeasonToken", raw_entry.get("onlineSpentSeasonToken", 0))
            clean_spent = max(0, int(spent_val or 0))
            entry_out["OnlineSpentSeasonToken"] = clean_spent
            sum_spent += clean_spent
        normalized_by_id[sid] = entry_out

    raw_total = raw_season.get("TotalOnlineSpentSeasonToken", raw_season.get("totalOnlineSpentSeasonToken", 0))
    total_spent = max(0, int(raw_total or 0), sum_spent)
    return {
        "SeasonDataById": normalized_by_id,
        "TotalOnlineSpentSeasonToken": total_spent,
    }


def has_nonempty_season_data(season_data: dict[str, Any] | None) -> bool:
    """Return True if season_data records any unlocked levels or spent season tokens."""
    if not isinstance(season_data, dict):
        return False
    if int(season_data.get("TotalOnlineSpentSeasonToken", 0) or 0) > 0:
        return True
    by_id = season_data.get("SeasonDataById")
    if not isinstance(by_id, dict):
        return False
    for entry in by_id.values():
        if not isinstance(entry, dict):
            continue
        if entry.get("Levels") or int(entry.get("OnlineSpentSeasonToken", 0) or 0) > 0:
            return True
    return False


def extract_season_data_from_cloud_save(cloud_save: dict[str, Any]) -> dict[str, Any] | None:
    """Extract normalized online season data from CloudSave's season_events snapshot if present."""
    inner = peek_save_inner(cloud_save)
    se = inner.get("season_events")
    if not isinstance(se, dict):
        return None
    last_known = se.get("LastKnownSeasonData")
    last_total = max(0, int(se.get("LastKnownTotalOnlineSpentSeasonToken", 0) or 0))
    candidate = normalize_season_data_payload(
        {
            "SeasonDataById": last_known if isinstance(last_known, dict) else {},
            "TotalOnlineSpentSeasonToken": last_total,
        }
    )
    if not has_nonempty_season_data(candidate):
        return None
    return candidate
