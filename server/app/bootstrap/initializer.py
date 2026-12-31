from __future__ import annotations

import base64
import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from app.core.clock import format_lc_iso
from app.repositories.cloudsave_repo import CloudSaveRepository
from app.repositories.liveops_repo import LiveOpsRepository
from app.repositories.pack_repo import PackRepository
from app.repositories.system_state_repo import SystemStateRepository
from app.repositories.user_repo import UserRepository
from app.resources.registry import DEFAULT_SEEDS_DIR, ResourceRegistry, item_to_shop_listing_dict


def _strip_now(val: Any) -> Any:
    if isinstance(val, dict):
        return {k: v for k, v in val.items() if k != "now"}
    return val


class DatabaseInitializer:
    """Handles initial seed population, legacy v4 override pruning, and pack catalog bootstrapping."""

    def __init__(
        self,
        *,
        resources: ResourceRegistry,
        user_repo: UserRepository,
        cloudsave_repo: CloudSaveRepository,
        pack_repo: PackRepository,
        liveops_repo: LiveOpsRepository,
        system_state_repo: SystemStateRepository,
        decrypt_item_key_fn: Any,
    ) -> None:
        self.resources = resources
        self.user_repo = user_repo
        self.cloudsave_repo = cloudsave_repo
        self.pack_repo = pack_repo
        self.liveops_repo = liveops_repo
        self.system_state_repo = system_state_repo
        self._decrypt_item_key = decrypt_item_key_fn

    @staticmethod
    def _resolve_seed_file(seeds_dir: Path, filename: str) -> Path | None:
        primary = seeds_dir / filename
        if primary.is_file():
            return primary
        fallback = DEFAULT_SEEDS_DIR / filename
        if fallback.is_file():
            return fallback
        return None

    def initialize(self, seeds_dir: Path, *, force: bool = False) -> dict[str, int]:
        """Ensure initial user, liveops defaults, active save pointer, and pack pool exist."""
        stats = {"users": 0, "notices": 0, "packs": 0, "pruned_shop": 0, "pruned_configs": 0}

        if not force:
            p_shop, p_cfg = self.reconcile_legacy_overrides()
            stats["pruned_shop"] = p_shop
            stats["pruned_configs"] = p_cfg

        if force or self.user_repo.count() == 0:
            stats["users"] = self._seed_default_user(seeds_dir)

        if force or not self.liveops_repo.has_state("season_multiplier"):
            default_mult = self.resources.profile.liveops_defaults.season_multiplier
            if isinstance(default_mult, dict) and default_mult:
                self.liveops_repo.set_season_multiplier(copy.deepcopy(default_mult))

        if force or self.liveops_repo.get_billboard_notices() is None:
            stats["notices"] = self._seed_default_notices(seeds_dir)

        active_id = self.ensure_active_save_id()
        if force or self.pack_repo.count() == 0:
            stats["packs"] = self.bootstrap_server_packs(active_user_id=active_id)
        else:
            stats["packs"] = self.sync_catalog_pack_candidates()

        return stats

    def _seed_default_user(self, seeds_dir: Path) -> int:
        default_user_path = self._resolve_seed_file(seeds_dir, "default_user.json")
        if default_user_path is None:
            return 0
        bundle = json.loads(default_user_path.read_text(encoding="utf-8"))
        u = bundle.get("user") or {}
        if not u:
            return 0

        auth_xdg = (u.get("authData") or {}).get("xdg") or {}
        private_social = u.get("privateSocialData") or {}
        display_name = (
            (private_social.get("UserData") or {}).get("DisplayName")
            or auth_xdg.get("username")
            or self.resources.profile.defaults.display_name
        )
        season_data = u.get("allSeasonOnlineData") or {
            "SeasonDataById": {},
            "TotalOnlineSpentSeasonToken": 0,
        }
        known_keys = {
            "__type", "className", "objectId", "createdAt", "updatedAt", "sessionToken",
            "username", "shortId", "emailVerified", "mobilePhoneVerified",
            "mirrorGemAmount", "mirrorFreeGemAmount", "mirrorPaidGemAmount",
            "mirrorInventoryItemSids", "allSeasonOnlineData", "privateSocialData",
            "loginRecord", "authData", "banReason", "banUntilTime",
        }
        extra = {k: v for k, v in u.items() if k not in known_keys}
        cs = bundle.get("cloudSave")
        has_cloud_save = isinstance(cs, dict) and "cloudSave" in cs
        persisted_social = (
            {k: v for k, v in private_social.items() if k != "UserData"}
            if has_cloud_save
            else private_social
        )
        user_record = {
            "object_id": u["objectId"],
            "username": u["username"],
            "short_id": u["shortId"],
            "session_token": u["sessionToken"],
            "xdg_uid": auth_xdg.get("uid"),
            "display_name": display_name,
            "gem_free": int(u.get("mirrorFreeGemAmount", 0)),
            "gem_paid": int(u.get("mirrorPaidGemAmount", 0)),
            "friend_cap": int(private_social.get("FriendCap", self.resources.profile.defaults.friend_cap)),
            "filled_survey_count": len(private_social.get("FilledSurveyIds") or []),
            "total_online_spent_season_token": int(season_data.get("TotalOnlineSpentSeasonToken", 0)),
            "inventory_sids": list(u.get("mirrorInventoryItemSids") or []),
            "season_data": season_data,
            "private_social_data": persisted_social,
            "login_record": u.get("loginRecord") or {"Devices": {}},
            "auth_data": u.get("authData") or {},
            "extra_fields": extra,
            "created_at": u.get("createdAt") or format_lc_iso(),
            "updated_at": u.get("updatedAt") or format_lc_iso(),
        }
        self.user_repo.upsert_user(user_record)

        for sid, pdata in (bundle.get("purchasedItems") or {}).items():
            self.user_repo.add_purchased_item(
                u["objectId"],
                sid,
                pdata.get("key", ""),
                pdata.get("purchasedDateTimeUtc", format_lc_iso()),
            )

        if has_cloud_save:
            self.cloudsave_repo.upsert(
                object_id=cs["objectId"],
                user_id=u["objectId"],
                cloud_save=cs["cloudSave"],
                created_at=cs.get("createdAt"),
                updated_at=cs.get("updatedAt"),
            )
        return 1

    def _seed_default_notices(self, seeds_dir: Path) -> int:
        notices_path = self._resolve_seed_file(seeds_dir, "default_notices.json")
        if notices_path is not None:
            payload = json.loads(notices_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                self.liveops_repo.set_billboard_notices(payload)
                return 1
        bb_presets = self.resources.billboard_presets
        dot_defaults = bb_presets.dot_read_defaults.get("data") or {}
        self.liveops_repo.set_billboard_notices(
            {
                "show_red_dot": int(dot_defaults.get("show_red_dot", 0)),
                "close_button_img": str(dot_defaults.get("close_button_img") or ""),
                "announcement_activity": {"success": True, "data": {"list": []}},
                "announcement_game": {"success": True, "data": {"list": []}},
                "details": {},
            }
        )
        return 1

    def ensure_active_save_id(self) -> str | None:
        configured = self.system_state_repo.get_active_save_id()
        if configured and self.user_repo.get_by_object_id(configured) is not None:
            return configured
        users = self.user_repo.list_all()
        if not users:
            return None
        best = max(
            users,
            key=lambda u: (
                len(self.user_repo.get_purchased_items(u["object_id"])),
                len(u.get("inventory_sids") or []),
            ),
        )
        self.system_state_repo.set_active_save_id(best["object_id"])
        return best["object_id"]

    def bootstrap_server_packs(self, active_user_id: str | None = None) -> int:
        total = 0
        uid = active_user_id or self.ensure_active_save_id()
        if uid:
            user = self.user_repo.get_by_object_id(uid)
            if user is not None:
                purchased = self.user_repo.get_purchased_items(uid)
                all_sids = list(dict.fromkeys([*purchased.keys(), *(user.get("inventory_sids") or [])]))
                profile = self.resources.profile
                for sid in all_sids:
                    enc_key = (purchased.get(sid) or {}).get("key", "")
                    raw_key_b64 = ""
                    key_sha256 = ""
                    if enc_key:
                        try:
                            raw_key = self._decrypt_item_key(enc_key, uid)
                            if len(raw_key) == 32:
                                raw_key_b64 = base64.b64encode(raw_key).decode("ascii")
                                key_sha256 = hashlib.sha256(raw_key).hexdigest()
                        except Exception:
                            raw_key_b64 = ""
                    item_res = self.resources.get_item(sid)
                    self.pack_repo.upsert_pack(
                        {
                            "item_sid": sid,
                            "name": (item_res.name if item_res and item_res.name else "")
                            or profile.format_pack_display_name(sid),
                            "category": (item_res.category if item_res else "")
                            or profile.classify_pack_sid(sid),
                            "raw_key_b64": raw_key_b64,
                            "key_sha256": key_sha256,
                            "price": int(item_res.reference_price) if item_res else 0,
                        }
                    )
                    total += 1

        total += self.sync_catalog_pack_candidates()
        return total

    def sync_catalog_pack_candidates(self) -> int:
        """Non-destructively insert newly added pack candidates from items.json into server_packs."""
        existing_sids = {sp["item_sid"] for sp in self.pack_repo.list_all()}
        added = 0
        profile = self.resources.profile
        for item_res in self.resources.list_pack_candidates():
            if item_res.sid in existing_sids:
                continue
            self.pack_repo.upsert_pack(
                {
                    "item_sid": item_res.sid,
                    "name": item_res.name or profile.format_pack_display_name(item_res.sid),
                    "category": item_res.category or profile.classify_pack_sid(item_res.sid),
                    "raw_key_b64": "",
                    "key_sha256": "",
                    "price": int(item_res.reference_price),
                }
            )
            existing_sids.add(item_res.sid)
            added += 1
        return added

    def reconcile_legacy_overrides(self) -> tuple[int, int]:
        """Remove migrated v3 rows that match static resources identically, preserving real user edits."""
        pruned_shop = 0
        pruned_cfg = 0

        overrides = self.liveops_repo.get_shop_overrides()
        if overrides:
            for sid, ov in overrides.items():
                res_item = self.resources.get_item(sid)
                base_dict = item_to_shop_listing_dict(res_item) if res_item else None
                if base_dict is not None and ov == base_dict:
                    if self.liveops_repo.delete_shop_override(sid):
                        pruned_shop += 1

        cfg_overrides = self.liveops_repo.get_config_overrides()
        if cfg_overrides:
            changed = False
            next_cfg = copy.deepcopy(cfg_overrides)

            tap_ov = next_cfg.get("tapsdk_config")
            if isinstance(tap_ov, dict):
                tap_presets = self.resources.tapsdk_presets.model_dump()
                kept_tap = {}
                for sk, sv in tap_ov.items():
                    base_sec = tap_presets.get(sk)
                    if base_sec is None or _strip_now(sv) != _strip_now(base_sec):
                        kept_tap[sk] = sv
                if not kept_tap:
                    next_cfg.pop("tapsdk_config", None)
                    pruned_cfg += 1
                    changed = True
                elif len(kept_tap) != len(tap_ov):
                    next_cfg["tapsdk_config"] = kept_tap
                    changed = True

            xdg_ov = next_cfg.get("xdg_config")
            if isinstance(xdg_ov, dict):
                xdg_presets = self.resources.xdg_presets.model_dump()
                kept_xdg = {}
                for sk, sv in xdg_ov.items():
                    base_sec = xdg_presets.get(sk)
                    if base_sec is None or sv != base_sec:
                        kept_xdg[sk] = sv
                if not kept_xdg:
                    next_cfg.pop("xdg_config", None)
                    pruned_cfg += 1
                    changed = True
                elif len(kept_xdg) != len(xdg_ov):
                    next_cfg["xdg_config"] = kept_xdg
                    changed = True

            if changed:
                if next_cfg:
                    self.liveops_repo.set_config_overrides_map(next_cfg)
                else:
                    self.liveops_repo.delete_state("config_overrides")

        return pruned_shop, pruned_cfg
