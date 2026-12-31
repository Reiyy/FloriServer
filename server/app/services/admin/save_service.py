from __future__ import annotations

import copy
import json
from typing import Any

from app.core.clock import format_dotnet_iso, format_lc_iso
from app.core.config import Settings
from app.core.crypto import generate_object_id, generate_session_token, generate_short_id
from app.core.errors import AppError, ConflictError, NotFoundError
from app.repositories.cloudsave_repo import CloudSaveRepository
from app.repositories.liveops_repo import LiveOpsRepository
from app.repositories.pack_repo import PackRepository
from app.repositories.system_state_repo import SystemStateRepository
from app.repositories.user_repo import UserRepository
from app.resources.registry import ResourceRegistry
from app.services.admin.save_helpers import (
    build_effective_private_social_data,
    bump_cloud_save_counter,
    diagnose_object_id_format,
    encrypt_pack_key_for_user,
    extract_save_inner,
    extract_season_data_from_cloud_save,
    has_nonempty_season_data,
    normalize_season_data_payload,
    parse_settings_json_or_encrypted,
    parse_userdata_json,
    peek_save_inner,
    resolve_display_name,
    strip_redundant_social_user_data,
)
from app.services.auth_service import build_user_bundle_dict
from app.services.cloudsave_service import CloudSaveService
from app.services.level_calculator import accum_xp_to_level_progress
from app.services.save_codec import SaveCodec


class SaveAdminService:
    """Manages active save selection, strict session policy, save/user CRUD, import/export, and objectId rotation."""

    def __init__(
        self,
        settings: Settings,
        resources: ResourceRegistry,
        save_codec: SaveCodec,
        user_repo: UserRepository,
        cloudsave_repo: CloudSaveRepository,
        pack_repo: PackRepository,
        liveops_repo: LiveOpsRepository,
        system_state_repo: SystemStateRepository,
        cloudsave_service: CloudSaveService,
    ) -> None:
        self.settings = settings
        self.resources = resources
        self.save_codec = save_codec
        self.user_repo = user_repo
        self.cloudsave_repo = cloudsave_repo
        self.pack_repo = pack_repo
        self.liveops_repo = liveops_repo
        self.system_state_repo = system_state_repo
        self.cloudsave_service = cloudsave_service

    def is_strict_active_save_session(self) -> bool:
        return self.system_state_repo.is_strict_active_save_session()

    def set_strict_active_save_session(self, enabled: bool) -> bool:
        return self.system_state_repo.set_strict_active_save_session(bool(enabled))

    def get_active_save_id(self) -> str | None:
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

    def get_active_user(self) -> dict[str, Any] | None:
        active_id = self.get_active_save_id()
        if not active_id:
            return None
        return self.user_repo.get_by_object_id(active_id)

    def require_active_user(self) -> dict[str, Any]:
        user = self.get_active_user()
        if user is None:
            raise NotFoundError("No active save found in database")
        return user

    def require_user(self, object_id: str) -> dict[str, Any]:
        user = self.user_repo.get_by_object_id(object_id)
        if user is None:
            raise NotFoundError(f"User '{object_id}' not found")
        return user

    def set_active_save(self, object_id: str) -> dict[str, Any]:
        user = self.user_repo.get_by_object_id(object_id)
        if user is None:
            raise NotFoundError(f"Save '{object_id}' not found")
        self.system_state_repo.set_active_save_id(object_id)
        return self.build_save_summary(user, active_id=object_id)

    def build_default_cloud_save(self, display_name: str | None = None) -> dict[str, Any]:
        profile = self.resources.profile
        return self.resources.render_default_cloud_save(
            display_name=(display_name or profile.defaults.display_name),
            client_version=self.settings.client_version or profile.client_version,
            utc_now_dotnet=format_dotnet_iso(utc=True),
        )

    def get_active_save_pair(self) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        user = self.require_active_user()
        uid = user["object_id"]
        save_row = self.cloudsave_repo.get_by_user_id(uid)
        if save_row and isinstance(save_row.get("cloudSave"), dict):
            cloud_save = copy.deepcopy(save_row["cloudSave"])
        else:
            cloud_save = self.build_default_cloud_save(user["display_name"])
        return user, save_row or {}, cloud_save

    def persist_active_save(
        self,
        user: dict[str, Any],
        save_row: dict[str, Any],
        cloud_save: dict[str, Any],
    ) -> None:
        uid = user["object_id"]
        user["updated_at"] = format_lc_iso()
        self.user_repo.upsert_user(user)
        bump_cloud_save_counter(cloud_save)
        if save_row and save_row.get("objectId"):
            self.cloudsave_service.update_save(save_row["objectId"], uid, cloud_save)
        else:
            self.cloudsave_service.create_save(uid, cloud_save)

    def build_save_summary(
        self,
        user: dict[str, Any],
        active_id: str | None = None,
        *,
        save_row: dict[str, Any] | None = None,
        save_row_loaded: bool = False,
        purchased_counts: tuple[int, int] | None = None,
    ) -> dict[str, Any]:
        uid = user["object_id"]
        resolved_save = save_row if save_row_loaded else self.cloudsave_repo.get_by_user_id(uid)
        cloud_save = (resolved_save or {}).get("cloudSave") or {}
        inner = peek_save_inner(cloud_save) if cloud_save else {}

        accum_xp = int(
            (inner.get("PlayerLevel") or {}).get(
                "AccumXp", ((user.get("private_social_data") or {}).get("UserData") or {}).get("Exp", 0)
            )
            or 0
        )
        lv = accum_xp_to_level_progress(accum_xp, self.resources.profile.level_curve)
        rating = float(
            (inner.get("friend") or {}).get(
                "CachedRating", ((user.get("private_social_data") or {}).get("UserData") or {}).get("Rating", 0.0)
            )
            or 0.0
        )
        if purchased_counts is not None:
            purchased_count, purchased_with_key_count = purchased_counts
        else:
            purchased = self.user_repo.get_purchased_items(uid)
            purchased_count = len(purchased)
            purchased_with_key_count = sum(1 for v in purchased.values() if v.get("key"))
        resolved_active_id = active_id if active_id is not None else self.get_active_save_id()
        gem_free = int(user.get("gem_free", 0))
        gem_paid = int(user.get("gem_paid", 0))
        counter = cloud_save.get("CloudSaveCounter")
        return {
            "object_id": uid,
            "username": user["username"],
            "short_id": user["short_id"],
            "xdg_uid": user.get("xdg_uid"),
            "display_name": resolve_display_name(user, cloud_save),
            "is_active": uid == resolved_active_id,
            "level": lv.level,
            "accum_xp": lv.accum_xp,
            "rating": round(rating, 3),
            "gem_free": gem_free,
            "gem_paid": gem_paid,
            "gem_total": gem_free + gem_paid,
            "inventory_count": len(user.get("inventory_sids") or []),
            "purchased_count": purchased_count,
            "purchased_with_key_count": purchased_with_key_count,
            "cloud_save_counter": int(counter) if counter is not None else None,
            "updated_at": user["updated_at"],
        }

    def list_saves(self) -> list[dict[str, Any]]:
        active_id = self.get_active_save_id()
        users = self.user_repo.list_all()
        saves_by_user = self.cloudsave_repo.list_all_by_user()
        counts_by_user = self.user_repo.get_purchased_counts_by_user()
        return [
            self.build_save_summary(
                u,
                active_id=active_id,
                save_row=saves_by_user.get(u["object_id"]),
                save_row_loaded=True,
                purchased_counts=counts_by_user.get(u["object_id"], (0, 0)),
            )
            for u in users
        ]

    def build_user_summary_dict(self, user: dict[str, Any], save: dict[str, Any] | None = None) -> dict[str, Any]:
        resolved_save = save if save is not None else self.cloudsave_repo.get_by_user_id(user["object_id"])
        save_counter = None
        cloud_save: dict[str, Any] | None = None
        if resolved_save and isinstance(resolved_save.get("cloudSave"), dict):
            cloud_save = resolved_save["cloudSave"]
            raw_counter = cloud_save.get("CloudSaveCounter")
            save_counter = int(raw_counter) if raw_counter is not None else None
        gem_free = int(user["gem_free"])
        gem_paid = int(user["gem_paid"])
        return {
            "object_id": user["object_id"],
            "username": user["username"],
            "short_id": user["short_id"],
            "xdg_uid": user.get("xdg_uid"),
            "display_name": resolve_display_name(user, cloud_save),
            "gem_free": gem_free,
            "gem_paid": gem_paid,
            "gem_total": gem_free + gem_paid,
            "friend_cap": int(user["friend_cap"]),
            "inventory_count": len(user["inventory_sids"]),
            "cloud_save_counter": save_counter,
            "ban_reason": user.get("ban_reason"),
            "ban_until": user.get("ban_until"),
            "updated_at": user["updated_at"],
        }

    def build_user_detail_dict(self, user: dict[str, Any]) -> dict[str, Any]:
        save_row = self.cloudsave_repo.get_by_user_id(user["object_id"])
        cloud_save = (
            save_row.get("cloudSave")
            if isinstance(save_row, dict) and isinstance(save_row.get("cloudSave"), dict)
            else None
        )
        summary = self.build_user_summary_dict(user, save=save_row)
        purchased = self.user_repo.get_purchased_items(user["object_id"])
        return {
            **summary,
            "session_token": user["session_token"],
            "inventory_sids": list(user["inventory_sids"]),
            "purchased_items": purchased,
            "season_data": copy.deepcopy(user["season_data"]),
            "private_social_data": build_effective_private_social_data(user, cloud_save),
            "login_record": copy.deepcopy(user["login_record"]),
            "auth_data": copy.deepcopy(user["auth_data"]),
        }

    def list_user_summaries(self) -> list[dict[str, Any]]:
        saves_by_user = self.cloudsave_repo.list_all_by_user()
        return [
            self.build_user_summary_dict(u, save=saves_by_user.get(u["object_id"]))
            for u in self.user_repo.list_all()
        ]

    def get_user_detail(self, object_id: str) -> dict[str, Any]:
        return self.build_user_detail_dict(self.require_user(object_id))

    def patch_user(self, object_id: str, payload: dict[str, Any], fields_set: set[str]) -> dict[str, Any]:
        user = self.require_user(object_id)

        if "display_name" in fields_set and payload.get("display_name") is not None:
            new_name = str(payload["display_name"]).strip()
            if not new_name:
                raise AppError("display_name 不能为空", status_code=400)
            user["display_name"] = new_name
            save_row = self.cloudsave_repo.get_by_user_id(object_id)
            if save_row and isinstance(save_row.get("cloudSave"), dict):
                cloud_save = copy.deepcopy(save_row["cloudSave"])
                extract_save_inner(cloud_save).setdefault("profile", {})["DisplayName"] = new_name
                bump_cloud_save_counter(cloud_save)
                self.cloudsave_service.update_save(
                    save_row["objectId"],
                    object_id,
                    cloud_save,
                    allow_downgrade=True,
                )
                user["private_social_data"] = strip_redundant_social_user_data(user.get("private_social_data"))
            else:
                private_social = copy.deepcopy(user.get("private_social_data") or {})
                private_social.setdefault("UserData", {})["DisplayName"] = new_name
                user["private_social_data"] = private_social

        for scalar_field in ("gem_free", "gem_paid", "friend_cap", "inventory_sids", "season_data"):
            if scalar_field in fields_set and payload.get(scalar_field) is not None:
                user[scalar_field] = payload[scalar_field]
                if scalar_field == "season_data" and isinstance(payload[scalar_field], dict):
                    user["total_online_spent_season_token"] = int(
                        payload[scalar_field].get("TotalOnlineSpentSeasonToken", 0) or 0
                    )

        if "ban_reason" in fields_set:
            user["ban_reason"] = payload.get("ban_reason")
        if "ban_until" in fields_set:
            user["ban_until"] = payload.get("ban_until")

        user["updated_at"] = format_lc_iso()
        saved = self.user_repo.upsert_user(user)
        return self.build_user_detail_dict(saved)

    def grant_user_inventory(self, object_id: str, item_sid: str, item_key: str = "") -> dict[str, Any]:
        user = self.require_user(object_id)
        now_iso = format_lc_iso()
        inventory = list(user["inventory_sids"])
        if item_sid not in inventory:
            inventory.append(item_sid)
            user["inventory_sids"] = inventory
            user["updated_at"] = now_iso
            user = self.user_repo.upsert_user(user)

        resolved_key = item_key
        if not resolved_key:
            sp = self.pack_repo.get_by_sid(item_sid)
            if sp and sp.get("raw_key_b64"):
                resolved_key = encrypt_pack_key_for_user(sp, object_id, self.save_codec)
        self.user_repo.add_purchased_item(object_id, item_sid, resolved_key, now_iso)
        return self.build_user_detail_dict(user)

    def get_user_cloudsave(self, object_id: str) -> dict[str, Any]:
        self.require_user(object_id)
        save = self.cloudsave_repo.get_by_user_id(object_id)
        if save is None:
            raise NotFoundError(f"CloudSave for user '{object_id}' not found")
        return save

    def put_user_cloudsave(
        self,
        object_id: str,
        cloud_save_raw: dict[str, Any],
        *,
        increment_counter: bool = True,
    ) -> dict[str, Any]:
        self.require_user(object_id)
        cloud_save = copy.deepcopy(cloud_save_raw)
        existing = self.cloudsave_repo.get_by_user_id(object_id)

        if increment_counter:
            base_counter = int(cloud_save.get("CloudSaveCounter", 0) or 0)
            if existing and isinstance(existing.get("cloudSave"), dict):
                base_counter = max(base_counter, int(existing["cloudSave"].get("CloudSaveCounter", 0) or 0))
            cloud_save["CloudSaveCounter"] = base_counter + 1
            cloud_save["UTCLastModified"] = {"__type": "Date", "iso": format_dotnet_iso(utc=True)}

        if existing:
            self.cloudsave_service.update_save(existing["objectId"], object_id, cloud_save, allow_downgrade=True)
        else:
            self.cloudsave_service.create_save(object_id, cloud_save, allow_downgrade=True)
        return self.cloudsave_repo.get_by_user_id(object_id) or {}

    def _generate_unique_short_id(self, preferred: str | None = None) -> str:
        if preferred and preferred.strip():
            candidate = preferred.strip()
            if self.user_repo.get_by_short_id(candidate) is not None:
                raise ConflictError(f"shortId '{candidate}' 已被其他存档占用")
            return candidate
        candidate = generate_short_id()
        while self.user_repo.get_by_short_id(candidate) is not None:
            candidate = generate_short_id()
        return candidate

    def create_blank_save(
        self,
        *,
        display_name: str | None = None,
        short_id: str | None = None,
        grant_main_key: bool = True,
        activate: bool = False,
    ) -> dict[str, Any]:
        defaults = self.resources.profile.defaults
        object_id = generate_object_id()
        resolved_short = self._generate_unique_short_id(short_id)
        now = format_lc_iso()
        clean_name = (display_name or "").strip() or defaults.display_name
        season_meta = self.liveops_repo.get_season_meta()
        default_cap = max(1, int(season_meta.get("defaultFriendCap", defaults.friend_cap) or defaults.friend_cap))
        tpl = self.resources.render_user_init(display_name=clean_name, friend_cap=default_cap)

        user = {
            "object_id": object_id,
            "username": f"local_{resolved_short}_{object_id[-6:]}",
            "short_id": resolved_short,
            "session_token": generate_session_token(),
            "xdg_uid": str(int(object_id[:15], 16)),
            "display_name": clean_name,
            "gem_free": 0,
            "gem_paid": 0,
            "friend_cap": default_cap,
            "filled_survey_count": 0,
            "total_online_spent_season_token": 0,
            "inventory_sids": [],
            "season_data": tpl.get("season_data") or {"SeasonDataById": {}, "TotalOnlineSpentSeasonToken": 0},
            "private_social_data": strip_redundant_social_user_data(
                tpl.get("private_social_data") or {"FriendCap": default_cap}
            ),
            "login_record": tpl.get("login_record") or {"Devices": {}},
            "auth_data": {},
            "extra_fields": {},
            "created_at": now,
            "updated_at": now,
        }
        saved_user = self.user_repo.upsert_user(user)
        cloud_save = self.build_default_cloud_save(clean_name)
        self.cloudsave_service.create_save(object_id, cloud_save)

        if grant_main_key:
            main_sid = self.resources.profile.pack_rules.main_sid
            main_pack = self.pack_repo.get_by_sid(main_sid)
            main_key = encrypt_pack_key_for_user(main_pack, object_id, self.save_codec)
            self.user_repo.add_purchased_item(object_id, main_sid, main_key, "0001-01-01T00:00:00")

        if activate:
            self.system_state_repo.set_active_save_id(object_id)
        return self.build_save_summary(self.user_repo.get_by_object_id(object_id) or saved_user)

    def clone_save(
        self,
        source_object_id: str,
        *,
        display_name: str | None = None,
        short_id: str | None = None,
        activate: bool = False,
    ) -> dict[str, Any]:
        src_user = self.user_repo.get_by_object_id(source_object_id)
        if src_user is None:
            raise NotFoundError(f"Save '{source_object_id}' not found")

        src_cs = self.cloudsave_repo.get_by_user_id(source_object_id)
        src_cloud_save = (
            copy.deepcopy(src_cs["cloudSave"])
            if src_cs and isinstance(src_cs.get("cloudSave"), dict)
            else None
        )
        new_oid = generate_object_id()
        new_short = self._generate_unique_short_id(short_id)
        now = format_lc_iso()
        new_name = (display_name or "").strip() or f"{resolve_display_name(src_user, src_cloud_save)}_副本"

        new_user = copy.deepcopy(src_user)
        new_user["object_id"] = new_oid
        new_user["short_id"] = new_short
        new_user["username"] = f"local_{new_short}_{new_oid[-6:]}"
        new_user["session_token"] = generate_session_token()
        new_user["xdg_uid"] = str(int(new_oid[:15], 16))
        new_user["display_name"] = new_name
        new_user["private_social_data"] = strip_redundant_social_user_data(new_user.get("private_social_data"))
        new_user["created_at"] = now
        new_user["updated_at"] = now
        self.user_repo.upsert_user(new_user)

        src_purchased = self.user_repo.get_purchased_items(source_object_id)
        server_map = self.pack_repo.get_many_by_sids(list(src_purchased.keys()))
        for sid, pdata in src_purchased.items():
            old_key = pdata.get("key", "")
            new_key = ""
            if old_key:
                try:
                    raw = self.save_codec.decrypt_item_key(old_key, source_object_id)
                    new_key = self.save_codec.encrypt_item_key(raw, new_oid)
                except Exception:
                    new_key = encrypt_pack_key_for_user(server_map.get(sid), new_oid, self.save_codec)
            elif sid in server_map:
                new_key = encrypt_pack_key_for_user(server_map[sid], new_oid, self.save_codec)
            self.user_repo.add_purchased_item(
                new_oid,
                sid,
                new_key,
                pdata.get("purchasedDateTimeUtc") or now,
            )

        cloud_save = (
            src_cloud_save
            if src_cloud_save is not None
            else self.build_default_cloud_save(new_name)
        )
        extract_save_inner(cloud_save).setdefault("profile", {})["DisplayName"] = new_name
        self.cloudsave_service.create_save(new_oid, cloud_save)

        if activate:
            self.system_state_repo.set_active_save_id(new_oid)
        return self.build_save_summary(self.user_repo.get_by_object_id(new_oid) or new_user)

    def _normalize_imported_cloud_save(self, parsed: dict[str, Any]) -> dict[str, Any]:
        if "cloudSave" in parsed and isinstance(parsed["cloudSave"], dict):
            parsed = parsed["cloudSave"]
        if "CloudSaveCounter" in parsed or "IsDirty" in parsed:
            cs = copy.deepcopy(parsed)
        else:
            cs = {
                "data": {"data": copy.deepcopy(parsed.get("data", parsed))},
                "IsDirty": False,
                "UTCLastModified": {"__type": "Date", "iso": format_dotnet_iso(utc=True)},
                "DeviceModel": "WebUIImport",
                "ClientVersion": self.settings.client_version,
                "CloudSaveCounter": 1,
            }
        outer = cs.get("data")
        if isinstance(outer, dict) and "data" not in outer:
            cs["data"] = {"data": outer}
        return cs

    def _prepare_import_context(
        self,
        *,
        source_object_id: str = "",
        userdata_bytes: bytes | None = None,
        settings_bytes: bytes | None = None,
    ) -> dict[str, Any]:
        userdata_obj: dict[str, Any] = {}
        userdata_info: dict[str, Any] | None = None
        userdata_oid = ""
        if userdata_bytes:
            userdata_obj = parse_userdata_json(userdata_bytes)
            userdata_oid = str(userdata_obj.get("objectId") or "").strip()
            if not userdata_oid:
                raise AppError(
                    "上传的 .userdata 中未包含 objectId 字段，请确认选择的是 files/RotaenoLC/.userdata",
                    status_code=400,
                )
            oid_err = diagnose_object_id_format(userdata_oid)
            if oid_err:
                raise AppError(
                    f"上传的 .userdata 无效（{oid_err}），你可能误选了根目录 files/.userdata；请改选 files/RotaenoLC/.userdata",
                    status_code=400,
                )
            ud_social = ((userdata_obj.get("privateSocialData") or {}).get("UserData") or {})
            userdata_info = {
                "object_id": userdata_oid,
                "short_id": str(userdata_obj.get("shortId") or ""),
                "display_name": str(ud_social.get("DisplayName") or ""),
                "inventory_count": len(userdata_obj.get("mirrorInventoryItemSids") or []),
                "gem_free": int(userdata_obj.get("mirrorFreeGemAmount") or 0),
                "gem_paid": int(userdata_obj.get("mirrorPaidGemAmount") or 0),
            }

        settings_obj: dict[str, Any] = {}
        settings_format = ""
        cached_oid = ""
        if settings_bytes:
            settings_obj, settings_format = parse_settings_json_or_encrypted(settings_bytes, self.save_codec)
            if "data" not in settings_obj and "objectId" in settings_obj and "sessionToken" in settings_obj:
                raise AppError("Settings 栏上传的文件似乎是 .userdata 账号缓存而非 Settings 文件", status_code=400)
            s_data = settings_obj.get("data")
            if not isinstance(s_data, dict):
                if "CloudSaveCounter" in settings_obj or "IsDirty" in settings_obj:
                    raise AppError("Settings 栏上传的文件似乎是 GameSave 存档而非 Settings 文件", status_code=400)
                raise AppError("Settings 内容格式不正确，缺少 data 字段", status_code=400)
            if any(k in s_data for k in ("profile", "songs", "PlayerLevel")) and "purchasedItemData" not in s_data:
                raise AppError("Settings 栏上传的文件似乎是 GameSave 存档而非 Settings 文件", status_code=400)
            cached_oid = str(
                ((s_data.get("rotaeno_user") or {}).get("offlineableUserCache") or {}).get("ObjectId") or ""
            ).strip()

        manual_oid = source_object_id.strip()
        if manual_oid:
            oid_err = diagnose_object_id_format(manual_oid)
            if oid_err:
                raise AppError(f"手动填写的源账号 ObjectId 格式无效：{oid_err}", status_code=400)
            resolved_src_oid = manual_oid
            oid_source = "manual"
        elif userdata_oid:
            resolved_src_oid = userdata_oid
            oid_source = "userdata"
        elif cached_oid and diagnose_object_id_format(cached_oid) is None:
            resolved_src_oid = cached_oid
            oid_source = "settings_cache"
        else:
            resolved_src_oid = ""
            oid_source = "none"

        expected_gs_filename = (
            self.save_codec.account_save_filename(resolved_src_oid, "GameSave")
            if resolved_src_oid
            else ""
        )
        return {
            "userdata_obj": userdata_obj,
            "userdata_info": userdata_info,
            "settings_obj": settings_obj,
            "settings_format": settings_format,
            "resolved_src_oid": resolved_src_oid,
            "oid_source": oid_source,
            "expected_gamesave_filename": expected_gs_filename,
        }

    def _parse_gamesave_payload(
        self,
        gamesave_bytes: bytes,
        resolved_src_oid: str,
        expected_gs_filename: str,
    ) -> dict[str, Any]:
        bundle_user: dict[str, Any] = {}
        bundle_pi: dict[str, Any] = {}
        parsed_json: Any = None
        json_parse_exc: Exception | None = None
        if gamesave_bytes.lstrip().startswith(b"{"):
            try:
                parsed_json = json.loads(gamesave_bytes.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                # Random AES-CBC IV may start with 0x7b ('{'); fall back to decryption when possible.
                json_parse_exc = exc
                if not resolved_src_oid:
                    try:
                        self.save_codec.decrypt_settings_save(gamesave_bytes)
                    except Exception:
                        raise AppError(f"存档 JSON 解析失败: {exc}", status_code=400) from exc
                    raise AppError(
                        "上传的文件其实是加密的 Settings 文件（a5c8fd3f...），不是 GameSave 存档；请核对 GameSave 文件名后再选择",
                        status_code=400,
                    ) from exc

        if json_parse_exc is None and gamesave_bytes.lstrip().startswith(b"{"):
            if not isinstance(parsed_json, dict):
                raise AppError("存档 JSON 顶层不是对象", status_code=400)
            if "objectId" in parsed_json and "sessionToken" in parsed_json and "cloudSave" not in parsed_json:
                raise AppError("上传的文件似乎是 .userdata 账号缓存而非存档文件，请在第 1 步上传它", status_code=400)
            if "user" in parsed_json and "cloudSave" in parsed_json:
                bundle_user = parsed_json.get("user") or {}
                bundle_pi = parsed_json.get("purchasedItems") or {}
                resolved_src_oid = resolved_src_oid or str(bundle_user.get("objectId") or "").strip()
                cloud_save = self._normalize_imported_cloud_save(parsed_json["cloudSave"])
                kind = "bundle"
            else:
                inner_probe = parsed_json.get("data")
                if (
                    isinstance(inner_probe, dict)
                    and "purchasedItemData" in inner_probe
                    and not any(k in inner_probe for k in ("profile", "songs", "PlayerLevel"))
                ):
                    raise AppError(
                        "上传的文件似乎是 Settings 配置文件而非 GameSave 存档；如需导入曲包密钥请展开高级扩展选项在 Settings 栏上传",
                        status_code=400,
                    )
                if not any(
                    k in parsed_json
                    for k in ("cloudSave", "CloudSaveCounter", "IsDirty", "data", "profile", "songs", "PlayerLevel")
                ):
                    raise AppError("上传的 JSON 文件不包含有效的 Rotaeno 云存档字段", status_code=400)
                cloud_save = self._normalize_imported_cloud_save(parsed_json)
                kind = "cloudsave"
        else:
            if not resolved_src_oid:
                raise AppError(
                    "上传加密版 GameSave 原文件时，请先在第 1 步上传 files/RotaenoLC/.userdata，或在高级扩展选项填写源账号 ObjectId / 附带 Settings 文件",
                    status_code=400,
                )
            try:
                decrypted = self.save_codec.decrypt_game_save(gamesave_bytes, resolved_src_oid)
            except Exception as exc:
                try:
                    self.save_codec.decrypt_settings_save(gamesave_bytes)
                    raise AppError(
                        "上传的文件其实是加密的 Settings 文件（a5c8fd3f...），不是 GameSave 存档；请核对 GameSave 文件名后再选择",
                        status_code=400,
                    ) from exc
                except AppError:
                    raise
                except Exception:
                    pass
                if json_parse_exc is not None:
                    raise AppError(f"存档 JSON 解析失败: {json_parse_exc}", status_code=400) from json_parse_exc
                target_hint = f"（预期文件名：{expected_gs_filename}）" if expected_gs_filename else ""
                raise AppError(
                    f"使用源账号 {resolved_src_oid} 解密 GameSave 失败{target_hint}，请确认选中的是对应账号的 GameSave 文件",
                    status_code=400,
                ) from exc
            cloud_save = self._normalize_imported_cloud_save(decrypted)
            kind = "encrypted"

        return {
            "gamesave_kind": kind,
            "cloud_save": cloud_save,
            "bundle_user": bundle_user,
            "bundle_pi": bundle_pi,
            "resolved_src_oid": resolved_src_oid,
        }

    def preview_import_save(
        self,
        *,
        gamesave_bytes: bytes | None = None,
        source_object_id: str = "",
        userdata_bytes: bytes | None = None,
        settings_bytes: bytes | None = None,
    ) -> dict[str, Any]:
        ctx = self._prepare_import_context(
            source_object_id=source_object_id,
            userdata_bytes=userdata_bytes,
            settings_bytes=settings_bytes,
        )
        resolved_src_oid = str(ctx["resolved_src_oid"])
        expected_gs_filename = str(ctx["expected_gamesave_filename"])
        settings_obj = ctx["settings_obj"]

        settings_preview: dict[str, Any] | None = None
        if settings_obj:
            s_keys = ((settings_obj.get("data") or {}).get("purchasedItemData") or {}).get("Keys") or {}
            non_empty_s_keys = {str(k): str(v) for k, v in s_keys.items() if k and v}
            decryptable_keys = 0
            if resolved_src_oid:
                for enc in non_empty_s_keys.values():
                    try:
                        if len(self.save_codec.decrypt_item_key(enc, resolved_src_oid)) == 32:
                            decryptable_keys += 1
                    except Exception:
                        pass
            settings_preview = {
                "file_format": ctx["settings_format"],
                "total_keys": len(non_empty_s_keys),
                "decryptable_keys": decryptable_keys,
                "skipped_keys": max(0, len(non_empty_s_keys) - decryptable_keys),
            }

        save_preview: dict[str, Any] | None = None
        gamesave_error = ""
        needs_source_identity = False
        if gamesave_bytes:
            try:
                parsed_gs = self._parse_gamesave_payload(
                    gamesave_bytes,
                    resolved_src_oid,
                    expected_gs_filename,
                )
                resolved_src_oid = str(parsed_gs["resolved_src_oid"])
                if resolved_src_oid and not expected_gs_filename:
                    expected_gs_filename = self.save_codec.account_save_filename(resolved_src_oid, "GameSave")
                cloud_save = parsed_gs["cloud_save"]
                inner = peek_save_inner(cloud_save)
                accum_xp = int((inner.get("PlayerLevel") or {}).get("AccumXp") or 0)
                lv = accum_xp_to_level_progress(accum_xp, self.resources.profile.level_curve)
                rating = float((inner.get("friend") or {}).get("CachedRating") or 0.0)
                songs_map = (inner.get("songs") or {}).get("songs") or {}
                utc_mod = (cloud_save.get("UTCLastModified") or {}).get("iso") if isinstance(cloud_save.get("UTCLastModified"), dict) else None
                save_preview = {
                    "gamesave_kind": parsed_gs["gamesave_kind"],
                    "display_name": str((inner.get("profile") or {}).get("DisplayName") or "").strip() or "导入存档",
                    "level": lv.level,
                    "accum_xp": lv.accum_xp,
                    "rating": round(rating, 3),
                    "song_count": len(songs_map) if isinstance(songs_map, dict) else 0,
                    "cloud_save_counter": cloud_save.get("CloudSaveCounter"),
                    "client_version": cloud_save.get("ClientVersion"),
                    "utc_last_modified": utc_mod,
                    "bundle_purchased_count": len(parsed_gs["bundle_pi"]),
                    "bundle_object_id": str(parsed_gs["bundle_user"].get("objectId") or ""),
                }
            except AppError as exc:
                gamesave_error = exc.message
                needs_source_identity = not gamesave_bytes.lstrip().startswith(b"{")

        return {
            "has_gamesave": bool(gamesave_bytes),
            "can_import": bool(save_preview is not None and not gamesave_error),
            "resolved_source_object_id": resolved_src_oid,
            "object_id_source": ctx["oid_source"],
            "expected_gamesave_filename": expected_gs_filename,
            "expected_gamesave_backup_filename": f"{expected_gs_filename}_backup" if expected_gs_filename else "",
            "settings_filename": self.save_codec.shared_save_filename("Settings"),
            "userdata_info": ctx["userdata_info"],
            "settings_preview": settings_preview,
            "save_preview": save_preview,
            "gamesave_error": gamesave_error,
            "needs_source_identity": needs_source_identity,
        }

    def import_save(
        self,
        *,
        gamesave_bytes: bytes,
        source_object_id: str = "",
        userdata_bytes: bytes | None = None,
        settings_bytes: bytes | None = None,
        display_name: str = "",
        mode: str = "new",
        target_object_id: str = "",
        activate: bool = True,
    ) -> dict[str, Any]:
        ctx = self._prepare_import_context(
            source_object_id=source_object_id,
            userdata_bytes=userdata_bytes,
            settings_bytes=settings_bytes,
        )
        userdata_obj = ctx["userdata_obj"]
        settings_obj = ctx["settings_obj"]
        parsed_gs = self._parse_gamesave_payload(
            gamesave_bytes,
            str(ctx["resolved_src_oid"]),
            str(ctx["expected_gamesave_filename"]),
        )
        resolved_src_oid = str(parsed_gs["resolved_src_oid"])
        bundle_user = parsed_gs["bundle_user"]
        bundle_pi = parsed_gs["bundle_pi"]
        cloud_save = parsed_gs["cloud_save"]

        inner = extract_save_inner(cloud_save)
        inferred_name = (
            display_name.strip()
            or str((inner.get("profile") or {}).get("DisplayName") or "").strip()
            or "导入存档"
        )
        inner.setdefault("profile", {})["DisplayName"] = inferred_name
        resolved_season_data: dict[str, Any] | None = None
        if isinstance(bundle_user.get("allSeasonOnlineData"), dict):
            candidate = normalize_season_data_payload(bundle_user["allSeasonOnlineData"])
            if has_nonempty_season_data(candidate):
                resolved_season_data = candidate
        if resolved_season_data is None and isinstance(userdata_obj.get("allSeasonOnlineData"), dict):
            candidate = normalize_season_data_payload(userdata_obj["allSeasonOnlineData"])
            if has_nonempty_season_data(candidate):
                resolved_season_data = candidate
        if resolved_season_data is None:
            resolved_season_data = extract_season_data_from_cloud_save(cloud_save)
        if resolved_season_data is None:
            resolved_season_data = {"SeasonDataById": {}, "TotalOnlineSpentSeasonToken": 0}

        social_source = (
            bundle_user.get("privateSocialData")
            if isinstance(bundle_user.get("privateSocialData"), dict)
            else userdata_obj.get("privateSocialData")
        )
        now = format_lc_iso()
        main_sid = self.resources.profile.pack_rules.main_sid

        if mode == "overwrite":
            if not target_object_id:
                raise AppError("覆盖模式必须指定 target_object_id", status_code=400)
            target_user = self.user_repo.get_by_object_id(target_object_id)
            if target_user is None:
                raise NotFoundError(f"Target save '{target_object_id}' not found")
            dst_oid = target_user["object_id"]
            target_user["display_name"] = inferred_name
            target_user["season_data"] = resolved_season_data
            target_user["total_online_spent_season_token"] = int(
                resolved_season_data.get("TotalOnlineSpentSeasonToken", 0)
            )
            if isinstance(social_source, dict):
                merged_ps = strip_redundant_social_user_data(target_user.get("private_social_data"))
                merged_ps.update(strip_redundant_social_user_data(social_source))
                if "FriendCap" in merged_ps:
                    target_user["friend_cap"] = max(1, int(merged_ps["FriendCap"]))
                if isinstance(merged_ps.get("FilledSurveyIds"), list):
                    target_user["filled_survey_count"] = len(merged_ps["FilledSurveyIds"])
                target_user["private_social_data"] = merged_ps
            else:
                target_user["private_social_data"] = strip_redundant_social_user_data(
                    target_user.get("private_social_data")
                )
            if bundle_user:
                target_user["gem_free"] = int(bundle_user.get("mirrorFreeGemAmount", target_user["gem_free"]))
                target_user["gem_paid"] = int(bundle_user.get("mirrorPaidGemAmount", target_user["gem_paid"]))
                if bundle_user.get("mirrorInventoryItemSids"):
                    target_user["inventory_sids"] = list(bundle_user["mirrorInventoryItemSids"])
            existing_cs = self.cloudsave_repo.get_by_user_id(dst_oid)
            prev_counter = int(existing_cs["cloudSave"].get("CloudSaveCounter", 0)) if existing_cs else 0
            bump_cloud_save_counter(cloud_save, prev_counter=prev_counter)
            self.user_repo.upsert_user(target_user)
            if existing_cs:
                self.cloudsave_service.update_save(existing_cs["objectId"], dst_oid, cloud_save, allow_downgrade=True)
            else:
                self.cloudsave_service.create_save(dst_oid, cloud_save, allow_downgrade=True)
        else:
            created_summary = self.create_blank_save(
                display_name=inferred_name,
                short_id=None,
                grant_main_key=False,
                activate=False,
            )
            dst_oid = created_summary["object_id"]
            target_user = self.user_repo.get_by_object_id(dst_oid)
            assert target_user is not None
            if bundle_user:
                target_user["gem_free"] = int(bundle_user.get("mirrorFreeGemAmount", 0))
                target_user["gem_paid"] = int(bundle_user.get("mirrorPaidGemAmount", 0))
                target_user["inventory_sids"] = list(bundle_user.get("mirrorInventoryItemSids") or [])
            elif userdata_obj.get("mirrorInventoryItemSids"):
                target_user["inventory_sids"] = list(userdata_obj["mirrorInventoryItemSids"])
            target_user["display_name"] = inferred_name
            target_user["season_data"] = resolved_season_data
            target_user["total_online_spent_season_token"] = int(
                resolved_season_data.get("TotalOnlineSpentSeasonToken", 0)
            )
            if isinstance(social_source, dict):
                merged_ps = strip_redundant_social_user_data(target_user.get("private_social_data"))
                merged_ps.update(strip_redundant_social_user_data(social_source))
                if "FriendCap" in merged_ps:
                    target_user["friend_cap"] = max(1, int(merged_ps["FriendCap"]))
                if isinstance(merged_ps.get("FilledSurveyIds"), list):
                    target_user["filled_survey_count"] = len(merged_ps["FilledSurveyIds"])
                target_user["private_social_data"] = merged_ps
            self.user_repo.upsert_user(target_user)
            existing_cs = self.cloudsave_repo.get_by_user_id(dst_oid)
            if existing_cs:
                self.cloudsave_service.update_save(existing_cs["objectId"], dst_oid, cloud_save, allow_downgrade=True)
            else:
                self.cloudsave_service.create_save(dst_oid, cloud_save, allow_downgrade=True)

        src_oid_for_keys = resolved_src_oid or dst_oid
        if bundle_pi:
            reencrypted_pi: dict[str, dict[str, str]] = {}
            for sid, pdata in bundle_pi.items():
                enc = (pdata or {}).get("key", "")
                new_enc = ""
                if enc and src_oid_for_keys:
                    try:
                        raw = self.save_codec.decrypt_item_key(enc, src_oid_for_keys)
                        new_enc = self.save_codec.encrypt_item_key(raw, dst_oid)
                    except Exception:
                        new_enc = encrypt_pack_key_for_user(
                            self.pack_repo.get_by_sid(sid), dst_oid, self.save_codec
                        )
                reencrypted_pi[sid] = {
                    "key": new_enc,
                    "purchasedDateTimeUtc": (pdata or {}).get("purchasedDateTimeUtc") or now,
                }
            if mode == "overwrite":
                self.user_repo.replace_purchased_items(dst_oid, reencrypted_pi)
            else:
                for sid, entry in reencrypted_pi.items():
                    self.user_repo.add_purchased_item(
                        dst_oid, sid, entry["key"], entry["purchasedDateTimeUtc"]
                    )
        if settings_obj:
            s_keys = ((settings_obj.get("data") or {}).get("purchasedItemData") or {}).get("Keys") or {}
            inv = list((self.user_repo.get_by_object_id(dst_oid) or {}).get("inventory_sids") or [])
            for sid, enc in s_keys.items():
                if not enc:
                    continue
                try:
                    raw = self.save_codec.decrypt_item_key(str(enc), src_oid_for_keys)
                except Exception:
                    continue
                new_enc = self.save_codec.encrypt_item_key(raw, dst_oid)
                if sid != main_sid and sid not in inv:
                    inv.append(sid)
                self.user_repo.add_purchased_item(dst_oid, sid, new_enc, now)
            u_refresh = self.user_repo.get_by_object_id(dst_oid)
            if u_refresh:
                u_refresh["inventory_sids"] = inv
                self.user_repo.upsert_user(u_refresh)
        elif not bundle_pi and mode == "new":
            main_pack = self.pack_repo.get_by_sid(main_sid)
            if main_pack:
                self.user_repo.add_purchased_item(
                    dst_oid,
                    main_sid,
                    encrypt_pack_key_for_user(main_pack, dst_oid, self.save_codec),
                    "0001-01-01T00:00:00",
                )

        if activate:
            self.system_state_repo.set_active_save_id(dst_oid)
        final_user = self.user_repo.get_by_object_id(dst_oid)
        assert final_user is not None
        return self.build_save_summary(final_user)

    def export_save_bundle(self, object_id: str) -> dict[str, Any]:
        user = self.user_repo.get_by_object_id(object_id)
        if user is None:
            raise NotFoundError(f"Save '{object_id}' not found")
        purchased = self.user_repo.get_purchased_items(object_id)
        cloud_save_row = self.cloudsave_repo.get_by_user_id(object_id)
        cloud_save_dict = (
            cloud_save_row.get("cloudSave")
            if isinstance(cloud_save_row, dict) and isinstance(cloud_save_row.get("cloudSave"), dict)
            else None
        )
        return {
            "user": build_user_bundle_dict(user, cloud_save=cloud_save_dict),
            "purchasedItems": purchased,
            "cloudSave": cloud_save_row,
        }

    def delete_save(self, object_id: str) -> dict[str, Any]:
        if self.user_repo.get_by_object_id(object_id) is None:
            raise NotFoundError(f"Save '{object_id}' not found")
        if self.user_repo.count() <= 1:
            raise AppError("至少需要保留 1 个存档，不能删除最后一个存档", status_code=400)

        was_active = self.get_active_save_id() == object_id
        self.user_repo.delete_user(object_id)
        if was_active:
            first = self.user_repo.get_first()
            if first is not None:
                self.system_state_repo.set_active_save_id(first["object_id"])
        return {"deleted": object_id, "active_save_id": self.get_active_save_id()}

    def rotate_active_save_object_id(self, new_object_id: str | None = None) -> dict[str, Any]:
        user = self.require_active_user()
        old_oid = user["object_id"]
        target_oid = (new_object_id or "").strip() or generate_object_id()
        if target_oid != old_oid:
            if self.user_repo.get_by_object_id(target_oid) is not None:
                raise ConflictError(f"objectId '{target_oid}' 已存在")

            purchased = self.user_repo.get_purchased_items(old_oid)
            server_map = self.pack_repo.get_many_by_sids(list(purchased.keys()))
            reencrypted: dict[str, dict[str, str]] = {}
            for sid, pdata in purchased.items():
                old_key = pdata.get("key", "")
                new_key = ""
                if old_key:
                    try:
                        raw = self.save_codec.decrypt_item_key(old_key, old_oid)
                        new_key = self.save_codec.encrypt_item_key(raw, target_oid)
                    except Exception:
                        new_key = encrypt_pack_key_for_user(server_map.get(sid), target_oid, self.save_codec)
                elif sid in server_map:
                    new_key = encrypt_pack_key_for_user(server_map[sid], target_oid, self.save_codec)
                reencrypted[sid] = {
                    "key": new_key,
                    "purchasedDateTimeUtc": pdata.get("purchasedDateTimeUtc") or format_lc_iso(),
                }

            rotated = self.user_repo.rotate_user_object_id(old_oid, target_oid, reencrypted)
            if rotated is None:
                raise NotFoundError(f"Save '{old_oid}' not found")
            self.system_state_repo.set_active_save_id(target_oid)
        return {"object_id": target_oid}
