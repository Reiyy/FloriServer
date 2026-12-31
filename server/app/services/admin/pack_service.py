from __future__ import annotations

import base64
import copy
import hashlib
from typing import Any

from app.core.clock import format_lc_iso
from app.core.crypto import generate_object_id
from app.core.errors import AppError, NotFoundError
from app.repositories.cloudsave_repo import CloudSaveRepository
from app.repositories.liveops_repo import LiveOpsRepository
from app.repositories.pack_repo import PackRepository
from app.repositories.user_repo import UserRepository
from app.resources.registry import ResourceRegistry
from app.services.admin.save_helpers import (
    decode_raw_key_input,
    diagnose_object_id_format,
    encrypt_pack_key_for_user,
    parse_settings_json_or_encrypted,
    parse_userdata_json,
    resolve_display_name,
)
from app.services.admin.save_service import SaveAdminService
from app.services.catalog_service import CatalogService
from app.services.cloudsave_service import CloudSaveService
from app.services.save_codec import SaveCodec


class PackAdminService:
    """Manages server-wide 32-byte pack source keys, Settings batch import, and save pack grants."""

    def __init__(
        self,
        save_admin: SaveAdminService,
        resources: ResourceRegistry,
        save_codec: SaveCodec,
        catalog_service: CatalogService,
        user_repo: UserRepository,
        cloudsave_repo: CloudSaveRepository,
        liveops_repo: LiveOpsRepository,
        pack_repo: PackRepository,
        cloudsave_service: CloudSaveService,
    ) -> None:
        self.save_admin = save_admin
        self.resources = resources
        self.save_codec = save_codec
        self.catalog_service = catalog_service
        self.user_repo = user_repo
        self.cloudsave_repo = cloudsave_repo
        self.liveops_repo = liveops_repo
        self.pack_repo = pack_repo
        self.cloudsave_service = cloudsave_service

    def sync_server_packs_from_user(self, object_id: str | None = None) -> dict[str, Any]:
        user = self.user_repo.get_by_object_id(object_id) if object_id else self.save_admin.require_active_user()
        if user is None:
            raise NotFoundError(f"Save '{object_id}' not found")

        uid = user["object_id"]
        purchased = self.user_repo.get_purchased_items(uid)
        profile = self.resources.profile
        listings_map = {
            e["item"]["sid"]: int(e.get("currentPrice", e.get("basePrice", 0)))
            for e in self.catalog_service.get_all_listings()
            if isinstance(e, dict) and isinstance(e.get("item"), dict) and e["item"].get("sid")
        }

        all_sids = list(dict.fromkeys([*purchased.keys(), *(user.get("inventory_sids") or [])]))
        added: list[str] = []
        updated: list[str] = []

        for sid in all_sids:
            enc_key = (purchased.get(sid) or {}).get("key", "")
            raw_key_b64 = ""
            key_sha256 = ""
            if enc_key:
                try:
                    raw_key = self.save_codec.decrypt_item_key(enc_key, uid)
                    if len(raw_key) == 32:
                        raw_key_b64 = base64.b64encode(raw_key).decode("ascii")
                        key_sha256 = hashlib.sha256(raw_key).hexdigest()
                except Exception:
                    raw_key_b64 = ""

            existing = self.pack_repo.get_by_sid(sid)
            if existing is not None and (not raw_key_b64 or existing.get("raw_key_b64") == raw_key_b64):
                continue

            item_res = self.resources.get_item(sid)
            price = int((item_res.reference_price if item_res else 0) or listings_map.get(sid, 0))
            resolved_name = self._resolve_pack_display_name(sid, existing)
            self.pack_repo.upsert_pack(
                {
                    "item_sid": sid,
                    "name": resolved_name,
                    "category": (existing or {}).get("category")
                    or (item_res.category if item_res else "")
                    or profile.classify_pack_sid(sid),
                    "raw_key_b64": raw_key_b64,
                    "key_sha256": key_sha256,
                    "price": price,
                }
            )
            if existing is None:
                added.append(sid)
            else:
                updated.append(sid)

        return {
            "added": added,
            "updated": updated,
            "total_processed": len(all_sids),
        }

    def list_packs_overview(self) -> dict[str, Any]:
        active = self.save_admin.require_active_user()
        purchased = self.user_repo.get_purchased_items(active["object_id"])
        owned_inv = set(active.get("inventory_sids") or [])
        server_packs = self.pack_repo.list_all()
        profile = self.resources.profile
        main_sid = profile.pack_rules.main_sid
        listings_map = {
            str(e["item"]["sid"]): int(e.get("basePrice", 0))
            for e in self.catalog_service.get_all_listings()
            if isinstance(e, dict) and isinstance(e.get("item"), dict) and e["item"].get("sid")
        }
        icon_set, _ = self.resources.get_icon_rel_set()

        seen_sids: set[str] = set()
        items: list[dict[str, Any]] = []
        for sp in server_packs:
            sid = sp["item_sid"]
            seen_sids.add(sid)
            in_purchased = sid in purchased
            in_inv = sid in owned_inv
            owned = in_inv or (sid == main_sid and in_purchased)
            save_enc_key = (purchased.get(sid) or {}).get("key", "")
            item_res = self.resources.get_item(sid)
            sp_name = str(sp["name"] or "")
            display_name = (
                item_res.name
                if sp_name in {"", sid, profile.format_pack_display_name(sid)} and item_res and item_res.name
                else (sp_name or profile.format_pack_display_name(sid))
            )
            items.append(
                {
                    "item_sid": sid,
                    "name": display_name,
                    "subtitle": item_res.subtitle if item_res else "",
                    "icon_url": self.resources.resolve_icon_url(
                        item_res.icon if item_res else None, icon_set=icon_set
                    ),
                    "category": sp["category"],
                    "has_raw_key": bool(sp["raw_key_b64"]),
                    "raw_key_b64": str(sp["raw_key_b64"] or ""),
                    "key_sha256": sp["key_sha256"],
                    "price": listings_map.get(sid, sp["price"]),
                    "owned_by_active": owned,
                    "active_has_key": bool(save_enc_key),
                    "purchased_at": (purchased.get(sid) or {}).get("purchasedDateTimeUtc"),
                    "in_server_catalog": True,
                    "updated_at": sp["updated_at"],
                }
            )

        for sid in sorted(owned_inv | set(purchased.keys())):
            if sid in seen_sids:
                continue
            save_enc_key = (purchased.get(sid) or {}).get("key", "")
            item_res = self.resources.get_item(sid)
            items.append(
                {
                    "item_sid": sid,
                    "name": (item_res.name if item_res and item_res.name else "")
                    or profile.format_pack_display_name(sid),
                    "subtitle": item_res.subtitle if item_res else "",
                    "icon_url": self.resources.resolve_icon_url(
                        item_res.icon if item_res else None, icon_set=icon_set
                    ),
                    "category": (item_res.category if item_res else "") or profile.classify_pack_sid(sid),
                    "has_raw_key": False,
                    "raw_key_b64": "",
                    "key_sha256": "",
                    "price": 0,
                    "owned_by_active": True,
                    "active_has_key": bool(save_enc_key),
                    "purchased_at": (purchased.get(sid) or {}).get("purchasedDateTimeUtc"),
                    "in_server_catalog": False,
                    "updated_at": active["updated_at"],
                }
            )

        save_row = self.cloudsave_repo.get_by_user_id(active["object_id"])
        active_cloud_save = (
            save_row.get("cloudSave")
            if isinstance(save_row, dict) and isinstance(save_row.get("cloudSave"), dict)
            else None
        )
        owned_count = sum(1 for x in items if x["owned_by_active"])
        return {
            "active_save": {
                "object_id": active["object_id"],
                "short_id": active["short_id"],
                "display_name": resolve_display_name(active, active_cloud_save),
            },
            "summary": {
                "server_total": len(server_packs),
                "server_with_key": sum(1 for sp in server_packs if sp["raw_key_b64"]),
                "active_owned": owned_count,
                "active_with_key": sum(1 for x in items if x["owned_by_active"] and x["active_has_key"]),
            },
            "items": items,
        }

    def upsert_server_pack(
        self,
        *,
        item_sid: str,
        name: str = "",
        category: str = "",
        raw_key_input: str = "",
        encrypted_key_b64: str = "",
        source_object_id: str = "",
        price: int = 0,
        clear_raw_key: bool = False,
        sync_to_listing: bool = False,
    ) -> dict[str, Any]:
        sid = item_sid.strip()
        if not sid:
            raise AppError("item_sid 不能为空", status_code=400)

        profile = self.resources.profile
        existing = self.pack_repo.get_by_sid(sid)
        raw_key_b64 = ""
        key_sha256 = ""
        resolved_source_oid = source_object_id.strip()

        if raw_key_input.strip():
            raw_bytes = decode_raw_key_input(raw_key_input)
            raw_key_b64 = base64.b64encode(raw_bytes).decode("ascii")
            key_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        elif encrypted_key_b64.strip():
            if not resolved_source_oid:
                raise AppError("使用密文解析源密钥时必须提供 source_object_id", status_code=400)
            oid_err = diagnose_object_id_format(resolved_source_oid)
            if oid_err:
                raise AppError(f"源账号 ObjectId 格式无效：{oid_err}", status_code=400)
            try:
                raw_bytes = self.save_codec.decrypt_item_key(encrypted_key_b64.strip(), resolved_source_oid)
            except Exception as exc:
                raise AppError(f"使用源 objectId 解密曲包密钥失败: {exc}", status_code=400) from exc
            if len(raw_bytes) != 32:
                raise AppError(f"解密后曲包密钥长度异常 ({len(raw_bytes)} 字节，预期 32 字节)", status_code=400)
            raw_key_b64 = base64.b64encode(raw_bytes).decode("ascii")
            key_sha256 = hashlib.sha256(raw_bytes).hexdigest()

        saved = self.pack_repo.upsert_pack(
            {
                "item_sid": sid,
                "name": name.strip() or (existing or {}).get("name") or profile.format_pack_display_name(sid),
                "category": category.strip() or (existing or {}).get("category") or profile.classify_pack_sid(sid),
                "raw_key_b64": raw_key_b64,
                "key_sha256": key_sha256,
                "price": max(0, int(price)),
            }
        )
        if clear_raw_key and not raw_key_b64:
            saved = self.pack_repo.replace_raw_key(sid, "", "") or saved

        if sync_to_listing and sid != profile.pack_rules.main_sid:
            now_iso = format_lc_iso()
            existing_listing = self.catalog_service.get_listing(sid)
            if existing_listing is None:
                listing = {
                    "item": {
                        "sid": sid,
                        "typeString": "Single",
                        "typeEnum": 0,
                        "bundleItems": None,
                        "className": "Item",
                        "objectId": generate_object_id(),
                        "createdAt": now_iso,
                        "updatedAt": now_iso,
                        "acl": None,
                    },
                    "basePrice": max(0, int(price)),
                    "discountedPrice": -1,
                    "discountEndTime": None,
                    "bundlePricingData": None,
                    "isRetired": False,
                    "retireTimeOrNull": None,
                    "hasDiscount": False,
                    "currentPrice": max(0, int(price)),
                    "isDiscountEnded": True,
                    "discountLocalEndTime": "0001-01-01T00:00:00",
                }
            else:
                listing = copy.deepcopy(existing_listing)
                listing["basePrice"] = max(0, int(price))
                if int(listing.get("discountedPrice", -1)) < 0:
                    listing["currentPrice"] = max(0, int(price))
                listing["item"]["updatedAt"] = now_iso
            self.liveops_repo.upsert_shop_override(sid, listing)

        return saved

    def delete_server_pack(self, item_sid: str) -> bool:
        return self.pack_repo.delete_pack(item_sid)

    def _parse_settings_payload(self, settings_bytes: bytes) -> tuple[dict[str, Any], dict[str, Any], str]:
        settings_obj, file_format = parse_settings_json_or_encrypted(settings_bytes, self.save_codec)

        if "data" not in settings_obj and "objectId" in settings_obj and "sessionToken" in settings_obj:
            raise AppError("上传的文件似乎是 .userdata 账号缓存而非 Settings 文件，请在 Settings 栏上传正确的 Settings 文件", status_code=400)

        settings_data = settings_obj.get("data")
        if not isinstance(settings_data, dict):
            if "CloudSaveCounter" in settings_obj or "IsDirty" in settings_obj:
                raise AppError("上传的文件似乎是 GameSave 存档而非 Settings 文件", status_code=400)
            raise AppError("Settings 内容格式不正确，缺少 data 字段", status_code=400)

        raw_keys = (settings_data.get("purchasedItemData") or {}).get("Keys") or {}
        if not isinstance(raw_keys, dict):
            raise AppError("Settings 中 purchasedItemData.Keys 格式不正确", status_code=400)
        non_empty_keys = {str(k): str(v) for k, v in raw_keys.items() if k and v}
        if not non_empty_keys:
            if any(k in settings_data for k in ("profile", "songs", "PlayerLevel")):
                raise AppError("上传的文件似乎是 GameSave 存档而非 Settings 文件", status_code=400)
            raise AppError("Settings 中未找到 purchasedItemData.Keys 曲包密钥", status_code=400)
        return settings_data, non_empty_keys, file_format

    def _resolve_settings_source_oid(
        self,
        settings_data: dict[str, Any],
        *,
        source_object_id: str = "",
        userdata_bytes: bytes | None = None,
    ) -> dict[str, Any]:
        manual_oid = source_object_id.strip()
        cached_oid = str(
            ((settings_data.get("rotaeno_user") or {}).get("offlineableUserCache") or {}).get("ObjectId") or ""
        ).strip()

        userdata_oid = ""
        userdata_parse_error = ""
        if userdata_bytes:
            try:
                ud = parse_userdata_json(userdata_bytes)
                userdata_oid = str(ud.get("objectId") or "").strip()
            except AppError as exc:
                userdata_parse_error = exc.message

        warnings: list[str] = []
        resolved_oid = ""
        oid_source = "none"
        error_message = ""
        userdata_invalid = False

        if manual_oid:
            fmt_err = diagnose_object_id_format(manual_oid)
            if fmt_err:
                error_message = f"手动填写的源 ObjectId 格式无效：{fmt_err}"
            else:
                resolved_oid = manual_oid
                oid_source = "manual"
                if userdata_bytes and (userdata_parse_error or (userdata_oid and diagnose_object_id_format(userdata_oid))):
                    warnings.append("已上传的 .userdata 无法作为 LeanCloud ObjectId 使用，当前已优先采用手动填写的源 ObjectId。")
        elif userdata_bytes:
            if userdata_parse_error:
                error_message = userdata_parse_error
                userdata_invalid = True
            elif not userdata_oid:
                error_message = "上传的 .userdata 中未包含 objectId 字段；请改传 files/RotaenoLC/.userdata 或直接移除它"
                userdata_invalid = True
            else:
                fmt_err = diagnose_object_id_format(userdata_oid)
                if fmt_err:
                    userdata_invalid = True
                    cached_valid = bool(cached_oid and diagnose_object_id_format(cached_oid) is None)
                    extra_hint = (
                        "；当前 Settings 内已自带缓存 ObjectId，移除该 .userdata 即可自动识别"
                        if cached_valid
                        else "；请改传 files/RotaenoLC/.userdata 或手动填写 24 位源 ObjectId"
                    )
                    error_message = (
                        f"上传的 .userdata 中 objectId 无效（{fmt_err}），你可能误选了根目录 files/.userdata{extra_hint}"
                    )
                else:
                    resolved_oid = userdata_oid
                    oid_source = "userdata"
        elif cached_oid:
            fmt_err = diagnose_object_id_format(cached_oid)
            if fmt_err:
                error_message = (
                    f"Settings 内离线缓存的 ObjectId 格式异常（{fmt_err}），"
                    "请展开高级选项手动填写 24 位源 ObjectId 或上传 files/RotaenoLC/.userdata"
                )
            else:
                resolved_oid = cached_oid
                oid_source = "settings_cache"
        else:
            error_message = (
                "未能从 Settings 自动识别源账号 ObjectId（缺少离线缓存），"
                "请展开高级选项上传 files/RotaenoLC/.userdata 或手动填写 24 位源 ObjectId"
            )

        return {
            "resolved_oid": resolved_oid,
            "oid_source": oid_source,
            "settings_cached_object_id": cached_oid,
            "userdata_object_id": userdata_oid,
            "userdata_invalid": userdata_invalid,
            "error_message": error_message,
            "warnings": warnings,
        }

    def _resolve_pack_display_name(self, sid: str, existing: dict[str, Any] | None) -> str:
        profile = self.resources.profile
        item_res = self.resources.get_item(sid)
        existing_name = str((existing or {}).get("name") or "")
        auto_names = {"", sid, profile.format_pack_display_name(sid)}
        if existing_name in auto_names and item_res and item_res.name:
            return item_res.name
        return existing_name or (item_res.name if item_res else "") or profile.format_pack_display_name(sid)

    def _decrypt_settings_entries(
        self,
        src_keys: dict[str, str],
        resolved_oid: str,
        server_map: dict[str, dict[str, Any]],
    ) -> list[tuple[str, str, str, str, dict[str, Any] | None]]:
        entries: list[tuple[str, str, str, str, dict[str, Any] | None]] = []
        for sid, enc_b64 in src_keys.items():
            try:
                raw_bytes = self.save_codec.decrypt_item_key(enc_b64, resolved_oid)
            except Exception as exc:
                raise AppError(
                    f"使用源账号 {resolved_oid} 解密曲包 '{sid}' 失败（密钥可能由另一账号加密，或源 ObjectId 不匹配: {exc}）",
                    status_code=400,
                ) from exc
            if len(raw_bytes) != 32:
                raise AppError(f"曲包 '{sid}' 解密后长度异常 ({len(raw_bytes)} 字节，预期 32 字节)", status_code=400)

            raw_key_b64 = base64.b64encode(raw_bytes).decode("ascii")
            key_sha256 = hashlib.sha256(raw_bytes).hexdigest()
            existing = server_map.get(sid)
            if existing is None:
                status = "added"
            elif existing.get("raw_key_b64") != raw_key_b64:
                status = "updated"
            else:
                status = "unchanged"
            entries.append((sid, raw_key_b64, key_sha256, status, existing))
        return entries

    def _build_settings_item_preview(
        self,
        sid: str,
        *,
        status: str,
        existing: dict[str, Any] | None,
        icon_set: set[str],
        active_purchased: dict[str, dict[str, str]],
        active_owned_inv: set[str],
        main_sid: str,
    ) -> dict[str, Any]:
        profile = self.resources.profile
        item_res = self.resources.get_item(sid)
        display_name = self._resolve_pack_display_name(sid, existing)
        category = (existing or {}).get("category") or (item_res.category if item_res else "") or profile.classify_pack_sid(sid)
        owned_by_active = sid in active_owned_inv or (sid == main_sid and sid in active_purchased)
        active_has_key = bool((active_purchased.get(sid) or {}).get("key"))
        return {
            "item_sid": sid,
            "name": display_name,
            "subtitle": item_res.subtitle if item_res else "",
            "category": category,
            "icon_url": self.resources.resolve_icon_url(item_res.icon if item_res else None, icon_set=icon_set),
            "status": status,
            "in_server_catalog": existing is not None,
            "had_existing_key": bool(existing and existing.get("raw_key_b64")),
            "owned_by_active": owned_by_active,
            "active_has_key": active_has_key,
        }

    def preview_server_packs_from_settings(
        self,
        *,
        settings_bytes: bytes,
        source_object_id: str = "",
        userdata_bytes: bytes | None = None,
    ) -> dict[str, Any]:
        settings_data, src_keys, file_format = self._parse_settings_payload(settings_bytes)
        oid_info = self._resolve_settings_source_oid(
            settings_data,
            source_object_id=source_object_id,
            userdata_bytes=userdata_bytes,
        )
        resolved_oid = oid_info["resolved_oid"]
        server_map = self.pack_repo.get_many_by_sids(list(src_keys.keys()))
        icon_set, _ = self.resources.get_icon_rel_set()
        active_user = self.save_admin.get_active_user()
        active_purchased = self.user_repo.get_purchased_items(active_user["object_id"]) if active_user else {}
        active_owned_inv = set(active_user.get("inventory_sids") or []) if active_user else set()
        main_sid = self.resources.profile.pack_rules.main_sid

        error_message = str(oid_info["error_message"])
        decrypted_entries: list[tuple[str, str, str, str, dict[str, Any] | None]] = []
        if resolved_oid and not error_message:
            try:
                decrypted_entries = self._decrypt_settings_entries(src_keys, resolved_oid, server_map)
            except AppError as exc:
                error_message = exc.message

        can_import = bool(resolved_oid and not error_message and len(decrypted_entries) == len(src_keys))
        status_by_sid = (
            {sid: status for sid, _, _, status, _ in decrypted_entries}
            if can_import
            else {sid: "pending" for sid in src_keys}
        )

        items = [
            self._build_settings_item_preview(
                sid,
                status=status_by_sid[sid],
                existing=server_map.get(sid),
                icon_set=icon_set,
                active_purchased=active_purchased,
                active_owned_inv=active_owned_inv,
                main_sid=main_sid,
            )
            for sid in src_keys
        ]

        added_count = sum(1 for x in items if x["status"] == "added")
        updated_count = sum(1 for x in items if x["status"] == "updated")
        unchanged_count = sum(1 for x in items if x["status"] == "unchanged")
        missing_key_updates = sum(
            1 for x in items if x["status"] == "updated" and not x["had_existing_key"]
        )
        new_for_active = sum(
            1 for x in items if not x["owned_by_active"] or not x["active_has_key"]
        )

        return {
            "can_import": can_import,
            "file_format": file_format,
            "total_keys": len(src_keys),
            "resolved_source_object_id": resolved_oid,
            "object_id_source": oid_info["oid_source"],
            "settings_cached_object_id": oid_info["settings_cached_object_id"],
            "userdata_object_id": oid_info["userdata_object_id"],
            "userdata_invalid": oid_info["userdata_invalid"],
            "needs_object_id": not can_import,
            "error_message": error_message,
            "warnings": oid_info["warnings"],
            "summary": {
                "added": added_count,
                "updated": updated_count,
                "missing_key_filled": missing_key_updates,
                "unchanged": unchanged_count,
                "new_for_active": new_for_active,
            },
            "items": items,
        }

    def import_server_packs_from_settings(
        self,
        *,
        settings_bytes: bytes,
        source_object_id: str = "",
        userdata_bytes: bytes | None = None,
        also_grant_to_active: bool = False,
    ) -> dict[str, Any]:
        settings_data, src_keys, _ = self._parse_settings_payload(settings_bytes)
        oid_info = self._resolve_settings_source_oid(
            settings_data,
            source_object_id=source_object_id,
            userdata_bytes=userdata_bytes,
        )
        if oid_info["error_message"]:
            raise AppError(oid_info["error_message"], status_code=400)

        resolved_oid = oid_info["resolved_oid"]
        server_map = self.pack_repo.get_many_by_sids(list(src_keys.keys()))
        prepared = self._decrypt_settings_entries(src_keys, resolved_oid, server_map)

        profile = self.resources.profile
        added: list[str] = []
        updated: list[str] = []
        unchanged: list[str] = []
        imported_sids: list[str] = []

        for sid, raw_key_b64, key_sha256, status, existing in prepared:
            imported_sids.append(sid)
            if status == "unchanged":
                unchanged.append(sid)
                continue
            item_res = self.resources.get_item(sid)
            self.pack_repo.upsert_pack(
                {
                    "item_sid": sid,
                    "name": self._resolve_pack_display_name(sid, existing),
                    "category": (existing or {}).get("category")
                    or (item_res.category if item_res else "")
                    or profile.classify_pack_sid(sid),
                    "raw_key_b64": raw_key_b64,
                    "key_sha256": key_sha256,
                    "price": (existing or {}).get("price", item_res.reference_price if item_res else 0),
                }
            )
            if status == "added":
                added.append(sid)
            else:
                updated.append(sid)

        granted_to_active: list[str] = []
        if also_grant_to_active and imported_sids:
            active_user = self.save_admin.require_active_user()
            active_oid = active_user["object_id"]
            active_purchased = self.user_repo.get_purchased_items(active_oid)
            active_inv = set(active_user.get("inventory_sids") or [])
            main_sid = profile.pack_rules.main_sid
            sids_to_grant = [
                sid
                for sid, _, _, status, _ in prepared
                if status != "unchanged"
                or (sid != main_sid and sid not in active_inv)
                or not (active_purchased.get(sid) or {}).get("key")
            ]
            if sids_to_grant:
                self.grant_packs_to_active_save(sids_to_grant)
                granted_to_active = sids_to_grant

        return {
            "source_object_id": resolved_oid,
            "object_id_source": oid_info["oid_source"],
            "added": added,
            "updated": updated,
            "unchanged": unchanged,
            "written_count": len(added) + len(updated),
            "granted_to_active": granted_to_active,
            "total_processed": len(imported_sids),
        }

    def grant_packs_to_active_save(
        self,
        item_sids: list[str],
        *,
        sync_collectables: bool = True,
    ) -> dict[str, Any]:
        user = self.save_admin.require_active_user()
        dst_oid = user["object_id"]
        clean_sids = [s.strip() for s in item_sids if s and s.strip()]
        if not clean_sids:
            return self.list_packs_overview()

        main_sid = self.resources.profile.pack_rules.main_sid
        server_map = self.pack_repo.get_many_by_sids(clean_sids)
        now_iso = format_lc_iso()
        inventory = list(user.get("inventory_sids") or [])

        for sid in clean_sids:
            sp = server_map.get(sid)
            if sp is None and self.catalog_service.get_listing(sid) is None and self.resources.get_item(sid) is None:
                raise NotFoundError(f"服务端曲包列表中不存在 '{sid}'")
            enc_key = encrypt_pack_key_for_user(sp, dst_oid, self.save_codec)
            if sid != main_sid and sid not in inventory:
                inventory.append(sid)
            ts = "0001-01-01T00:00:00" if sid == main_sid else now_iso
            self.user_repo.add_purchased_item(dst_oid, sid, enc_key, ts)

        user["inventory_sids"] = inventory
        user["updated_at"] = now_iso
        self.user_repo.upsert_user(user)

        if sync_collectables:
            self.cloudsave_service.unlock_characters_for_sids(dst_oid, clean_sids, self.resources)

        return self.list_packs_overview()

    def revoke_packs_from_active_save(self, item_sids: list[str]) -> dict[str, Any]:
        user = self.save_admin.require_active_user()
        dst_oid = user["object_id"]
        clean_set = {s.strip() for s in item_sids if s and s.strip()}
        if not clean_set:
            return self.list_packs_overview()

        user["inventory_sids"] = [sid for sid in (user.get("inventory_sids") or []) if sid not in clean_set]
        user["updated_at"] = format_lc_iso()
        self.user_repo.upsert_user(user)
        self.user_repo.remove_purchased_items(dst_oid, list(clean_set))
        return self.list_packs_overview()
