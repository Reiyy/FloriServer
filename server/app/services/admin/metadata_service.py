from __future__ import annotations

import threading
from typing import Any

from app.core.config import SERVER_VERSION
from app.repositories.cloudsave_repo import CloudSaveRepository
from app.resources.registry import ResourceRegistry
from app.services.admin.save_helpers import normalize_char_ids, peek_save_inner
from app.services.level_calculator import get_level_curve_dict


class MetadataService:
    """Serves collectable presets, event/season presets, level curve, and WebP icon URLs via ResourceRegistry."""

    def __init__(self, resources: ResourceRegistry, cloudsave_repo: CloudSaveRepository) -> None:
        self.resources = resources
        self.cloudsave_repo = cloudsave_repo
        self._cache_lock = threading.Lock()
        self._collectables_cache_key: tuple[Any, ...] | None = None
        self._collectables_cache_val: dict[str, list[dict[str, Any]]] | None = None

    def invalidate_caches(self) -> None:
        self.resources.invalidate_caches()
        with self._cache_lock:
            self._collectables_cache_key = None
            self._collectables_cache_val = None

    def load_seasons_map(self) -> dict[str, dict[str, Any]]:
        return {sid: season.model_dump() for sid, season in self.resources.seasons.items()}

    def _enrich_collectable_maps(
        self,
        chars_map: dict[str, dict[str, Any]],
        bgs_map: dict[str, dict[str, Any]],
        startups_map: dict[str, dict[str, Any]],
        badges_map: dict[str, dict[str, Any]],
        *,
        icon_set: frozenset[str] | None = None,
    ) -> None:
        resolved_icons = icon_set if icon_set is not None else self.resources.get_icon_rel_set()[0]
        collectables = self.resources.collectables

        char_presets = {item.id: item for item in collectables.characters}
        for cid, entry in chars_map.items():
            p = char_presets.get(cid)
            icon_url = self.resources.resolve_icon_url(p.icon if p else None, icon_set=resolved_icons)
            entry["icon_url"] = icon_url
            entry["base_name"] = (p.base_name if p and p.base_name else None) or entry.get("name") or cid
            if p and p.subtitle:
                entry["subtitle"] = p.subtitle
            preset_forms = {f.id: f for f in (p.form_items if p else [])}
            form_items: list[dict[str, Any]] = []
            for fid in entry.get("forms") or []:
                pf = preset_forms.get(str(fid))
                f_url = self.resources.resolve_icon_url(pf.icon if pf else None, icon_set=resolved_icons) or icon_url
                form_items.append(
                    {
                        "id": str(fid),
                        "name": (pf.name if pf and pf.name else None) or ("默认" if fid == "default" else str(fid)),
                        "icon_url": f_url,
                    }
                )
            entry["form_items"] = form_items

        for preset_list, target_map in (
            (collectables.backgrounds, bgs_map),
            (collectables.startups, startups_map),
            (collectables.badges, badges_map),
        ):
            p_index = {item.id: item for item in preset_list}
            for item_id, entry in target_map.items():
                p = p_index.get(item_id)
                entry["icon_url"] = self.resources.resolve_icon_url(p.icon if p else None, icon_set=resolved_icons)
                if p and p.description:
                    entry["description"] = p.description

    def get_metadata_overview(
        self,
        *,
        active_save_id: str | None,
        strict_active_save_session: bool,
    ) -> dict[str, Any]:
        collectables_fp = self.resources.collectables_fp()
        icon_set, icon_ver = self.resources.get_icon_rel_set()
        saves_sig = tuple(self.cloudsave_repo.list_timestamps())
        cache_key = (collectables_fp, icon_ver, saves_sig)

        with self._cache_lock:
            cached = self._collectables_cache_val if self._collectables_cache_key == cache_key else None

        if cached is None:
            collectables = self.resources.collectables
            default_char = self.resources.profile.defaults.character_id

            chars_map: dict[str, dict[str, Any]] = {}
            for item in collectables.characters:
                short = item.short_id or item.id.removeprefix("character_")
                chars_map[item.id] = {
                    "id": item.id,
                    "short_id": short,
                    "name": item.name or short.replace("_", " ").replace("-", " ").title(),
                    "forms": list(item.forms),
                }

            bgs_map: dict[str, dict[str, Any]] = {
                item.id: {"id": item.id, "name": item.name or item.id, "category": item.category}
                for item in collectables.backgrounds
            }
            startups_map: dict[str, dict[str, Any]] = {
                item.id: {"id": item.id, "name": item.name or item.id, "category": item.category}
                for item in collectables.startups
            }
            badges_map: dict[str, dict[str, Any]] = {
                item.id: {
                    "id": item.id,
                    "name": item.name or item.id,
                    "category": item.category,
                    "mission_backed": bool(item.mission_backed),
                }
                for item in collectables.badges
            }

            for save_row in self.cloudsave_repo.list_all_by_user().values():
                inner = peek_save_inner(save_row["cloudSave"])
                saves_dict = (inner.get("collectables") or {}).get("Saves") or {}
                for key in saves_dict:
                    if key.startswith("background_") and key not in bgs_map:
                        bgs_map[key] = {"id": key, "name": key.removeprefix("background_"), "category": "other"}
                    elif key.startswith("startup_") and key not in startups_map:
                        startups_map[key] = {"id": key, "name": key.removeprefix("startup_"), "category": "other"}
                    elif key.startswith("character_"):
                        short = key.removeprefix("character_")
                        chars_map.setdefault(
                            key,
                            {
                                "id": key,
                                "short_id": short,
                                "name": short.replace("_", " ").replace("-", " ").title(),
                                "forms": [],
                            },
                        )
                cc = inner.get("collectable-character") or {}
                eq_char = cc.get("EquippedCharacterId")
                if eq_char:
                    full, short = normalize_char_ids(str(eq_char), default_char)
                    chars_map.setdefault(
                        full,
                        {
                            "id": full,
                            "short_id": short,
                            "name": short.replace("_", " ").replace("-", " ").title(),
                            "forms": [],
                        },
                    )
                for short, cdata in (cc.get("chars") or {}).items():
                    full = f"character_{short}"
                    entry = chars_map.setdefault(
                        full,
                        {
                            "id": full,
                            "short_id": short,
                            "name": short.replace("_", " ").replace("-", " ").title(),
                            "forms": [],
                        },
                    )
                    form = (cdata or {}).get("equipForm")
                    if form and form not in entry["forms"]:
                        entry["forms"].append(form)
                eq_bg = (inner.get("collectable-background") or {}).get("EquippedBackgroundId")
                if eq_bg and str(eq_bg) not in bgs_map:
                    bg_str = str(eq_bg)
                    bgs_map[bg_str] = {"id": bg_str, "name": bg_str, "category": "other"}
                eq_su = (inner.get("collectable-startup") or {}).get("EquippedStartupId")
                if eq_su and str(eq_su) not in startups_map:
                    su_str = str(eq_su)
                    startups_map[su_str] = {"id": su_str, "name": su_str, "category": "other"}
                eq_badge = (inner.get("badges") or {}).get("EquippedBadgeId")
                if eq_badge and str(eq_badge) not in badges_map:
                    b_str = str(eq_badge)
                    badges_map[b_str] = {"id": b_str, "name": b_str, "category": "other", "mission_backed": False}
                missions_data = ((inner.get("missions") or {}).get("missions") or {}).get("data") or {}
                for mkey in missions_data:
                    if mkey.startswith("badge_"):
                        bid = mkey.removeprefix("badge_").split(":", 1)[0]
                        if bid not in badges_map:
                            badges_map[bid] = {"id": bid, "name": bid, "category": "other", "mission_backed": True}

            self._enrich_collectable_maps(
                chars_map, bgs_map, startups_map, badges_map, icon_set=icon_set
            )
            cached = {
                "characters": [chars_map[k] for k in sorted(chars_map)],
                "backgrounds": [bgs_map[k] for k in sorted(bgs_map)],
                "startups": [startups_map[k] for k in sorted(startups_map)],
                "badges": [badges_map[k] for k in sorted(badges_map)],
            }
            with self._cache_lock:
                self._collectables_cache_key = cache_key
                self._collectables_cache_val = cached

        profile = self.resources.profile
        return {
            **cached,
            "strict_active_save_session": strict_active_save_session,
            "active_save_id": active_save_id,
            "server_version": SERVER_VERSION,
            "game_version": profile.client_version,
            "level_curve": get_level_curve_dict(self.resources),
        }
