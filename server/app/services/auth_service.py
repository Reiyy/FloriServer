from __future__ import annotations

import copy
from typing import Any

from app.core.clock import format_lc_iso
from app.core.crypto import generate_object_id, generate_session_token, generate_short_id
from app.repositories.cloudsave_repo import CloudSaveRepository
from app.repositories.liveops_repo import LiveOpsRepository
from app.repositories.system_state_repo import SystemStateRepository
from app.repositories.user_repo import UserRepository
from app.resources.registry import ResourceRegistry
from app.services.errors import ApiErrorCode, BusinessError
from app.services.save_helpers import build_effective_private_social_data, strip_redundant_social_user_data


def build_user_bundle_dict(
    user: dict[str, Any],
    cloud_save: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Serialize internal user row into the canonical RotaenoUserModel payload."""
    gem_total = int(user["gem_free"]) + int(user["gem_paid"])
    payload: dict[str, Any] = {
        "__type": "Pointer",
        "className": "_User",
        "objectId": user["object_id"],
        "createdAt": user["created_at"],
        "updatedAt": user["updated_at"],
        "sessionToken": user["session_token"],
        "username": user["username"],
        "shortId": user["short_id"],
        "emailVerified": False,
        "mobilePhoneVerified": False,
        "mirrorGemAmount": gem_total,
        "mirrorFreeGemAmount": int(user["gem_free"]),
        "mirrorPaidGemAmount": int(user["gem_paid"]),
        "mirrorInventoryItemSids": list(user["inventory_sids"]),
        "allSeasonOnlineData": copy.deepcopy(user["season_data"]),
        "privateSocialData": build_effective_private_social_data(user, cloud_save),
        "loginRecord": copy.deepcopy(user["login_record"]),
        "authData": copy.deepcopy(user["auth_data"]),
    }
    if user.get("ban_reason"):
        payload["banReason"] = user["ban_reason"]
    if user.get("ban_until"):
        payload["banUntilTime"] = {"__type": "Date", "iso": user["ban_until"]}
    extra = user.get("extra_fields") or {}
    for k, v in extra.items():
        if k not in payload:
            payload[k] = v
    return payload


class AuthService:
    """Handles XDG/TapSDK/LeanCloud authentication, unified user resolution, and user profile updates."""

    def __init__(
        self,
        user_repo: UserRepository,
        system_state_repo: SystemStateRepository,
        liveops_repo: LiveOpsRepository,
        resources: ResourceRegistry,
        cloudsave_repo: CloudSaveRepository | None = None,
    ) -> None:
        self.user_repo = user_repo
        self.system_state_repo = system_state_repo
        self.liveops_repo = liveops_repo
        self.resources = resources
        self.cloudsave_repo = cloudsave_repo

    def _get_cloud_save_dict(self, user_id: str) -> dict[str, Any] | None:
        if self.cloudsave_repo is None:
            return None
        row = self.cloudsave_repo.get_by_user_id(user_id)
        if row and isinstance(row.get("cloudSave"), dict):
            return row["cloudSave"]
        return None

    def serialize_leancloud_user(self, user: dict[str, Any]) -> dict[str, Any]:
        """Serialize user along with save-derived privateSocialData for LeanCloud responses."""
        return build_user_bundle_dict(user, cloud_save=self._get_cloud_save_dict(user["object_id"]))

    def is_strict_active_mode(self) -> bool:
        return self.system_state_repo.is_strict_active_save_session()

    def get_active_fallback_user(self) -> dict[str, Any] | None:
        active_id = self.system_state_repo.get_active_save_id()
        if active_id:
            active_user = self.user_repo.get_by_object_id(active_id)
            if active_user is not None:
                return active_user
        return self.user_repo.get_first()

    def resolve_active_or_bound_user(
        self,
        *,
        session_token: str | None = None,
        xdg_uid: str | None = None,
        short_id: str | None = None,
        fallback_xdg_uid: str | None = None,
    ) -> dict[str, Any] | None:
        """Unified user lookup shared across XDG, TapSDK, and LeanCloud endpoints."""
        if self.is_strict_active_mode():
            return self.get_active_fallback_user()

        user: dict[str, Any] | None = None
        clean_token = (session_token or "").strip()
        if clean_token:
            user = self.user_repo.get_by_session_token(clean_token)

        clean_uid = (xdg_uid or "").strip()
        if user is None and clean_uid and clean_uid != "should_be_replaced_after_validation":
            user = self.user_repo.get_by_xdg_uid(clean_uid)

        clean_short = (short_id or "").strip()
        if user is None and clean_short:
            user = self.user_repo.get_by_short_id(clean_short)

        if user is None:
            user = self.get_active_fallback_user()

        clean_fb = (fallback_xdg_uid or "").strip()
        if user is None and clean_fb:
            user = self.user_repo.get_by_xdg_uid(clean_fb)
        return user

    def get_by_session_token(self, session_token: str | None) -> dict[str, Any]:
        if not session_token:
            raise BusinessError(
                "Session token required",
                api_code=ApiErrorCode.UNAUTHORIZED,
                lc_code=211,
                status_code=401,
            )
        user = self.user_repo.get_by_session_token(session_token)
        if not user:
            raise BusinessError(
                "Invalid session token",
                api_code=ApiErrorCode.UNAUTHORIZED,
                lc_code=211,
                status_code=401,
            )
        if self.is_strict_active_mode():
            active = self.get_active_fallback_user()
            if active is not None and active["object_id"] != user["object_id"]:
                raise BusinessError(
                    "Session invalidated by active save switch",
                    api_code=ApiErrorCode.UNAUTHORIZED,
                    lc_code=211,
                    status_code=401,
                )
        return user

    def login_with_auth_data(self, auth_data: dict[str, Any], incoming_session: str | None = None) -> dict[str, Any]:
        """Handle user login or signup with authData (xdg / taptap / anonymous)."""
        xdg_data = auth_data.get("xdg") if isinstance(auth_data.get("xdg"), dict) else {}
        raw_uid = str(xdg_data.get("uid") or "").strip()
        device_id = str(xdg_data.get("device_id") or "").strip()
        access_token = str(xdg_data.get("access_token") or "").strip()

        user = self.resolve_active_or_bound_user(
            session_token=incoming_session,
            xdg_uid=raw_uid,
        )

        now = format_lc_iso()
        if user is None:
            return self._create_fresh_user(xdg_uid=raw_uid or None, auth_data=auth_data)

        login_record = copy.deepcopy(user.get("login_record") or {"Devices": {}})
        devices = login_record.setdefault("Devices", {})
        if device_id:
            devices[device_id] = {"LastLoginTime": {"__type": "Date", "iso": now}}
        merged_auth = copy.deepcopy(user.get("auth_data") or {})
        if xdg_data:
            xdg_entry = dict(merged_auth.get("xdg") or {})
            if access_token:
                xdg_entry["access_token"] = access_token
            if device_id:
                xdg_entry["device_id"] = device_id
            if user.get("xdg_uid"):
                xdg_entry["uid"] = user["xdg_uid"]
            merged_auth["xdg"] = xdg_entry
        user["login_record"] = login_record
        user["auth_data"] = merged_auth
        user["updated_at"] = now
        return self.user_repo.upsert_user(user)

    def update_user_fields(self, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """Update client-writable user fields (privateSocialData, loginRecord, extra_fields)."""
        has_cloud_save = self._get_cloud_save_dict(user["object_id"]) is not None
        if isinstance(body.get("privateSocialData"), dict):
            ps = copy.deepcopy(user.get("private_social_data") or {})
            ps.update(body["privateSocialData"])
            if "FriendCap" in ps:
                user["friend_cap"] = max(1, int(ps["FriendCap"]))
            if "FilledSurveyIds" in ps and isinstance(ps["FilledSurveyIds"], list):
                user["filled_survey_count"] = len(ps["FilledSurveyIds"])
            if has_cloud_save:
                user["private_social_data"] = strip_redundant_social_user_data(ps)
            else:
                user["private_social_data"] = ps
                ud = ps.get("UserData")
                if isinstance(ud, dict) and ud.get("DisplayName"):
                    user["display_name"] = str(ud["DisplayName"])

        if isinstance(body.get("loginRecord"), dict):
            user["login_record"] = body["loginRecord"]

        extra = dict(user.get("extra_fields") or {})
        for k, v in body.items():
            if k not in ("objectId", "sessionToken", "createdAt", "updatedAt", "privateSocialData", "loginRecord"):
                extra[k] = v
        user["extra_fields"] = extra
        user["updated_at"] = format_lc_iso()
        return self.user_repo.upsert_user(user)

    def _create_fresh_user(self, xdg_uid: str | None, auth_data: dict[str, Any]) -> dict[str, Any]:
        object_id = generate_object_id()
        short_id = generate_short_id()
        while self.user_repo.get_by_short_id(short_id) is not None:
            short_id = generate_short_id()

        now = format_lc_iso()
        clean_uid = xdg_uid if xdg_uid and xdg_uid != "should_be_replaced_after_validation" else object_id
        defaults = self.resources.profile.defaults
        season_meta = self.liveops_repo.get_season_meta()
        default_cap = max(1, int(season_meta.get("defaultFriendCap", defaults.friend_cap) or defaults.friend_cap))
        tpl = self.resources.render_user_init(display_name=defaults.display_name, friend_cap=default_cap)

        main_sid = self.resources.profile.pack_rules.main_sid
        user = {
            "object_id": object_id,
            "username": f"local_{short_id}",
            "short_id": short_id,
            "session_token": generate_session_token(),
            "xdg_uid": clean_uid,
            "display_name": defaults.display_name,
            "gem_free": 0,
            "gem_paid": 0,
            "friend_cap": default_cap,
            "filled_survey_count": 0,
            "total_online_spent_season_token": 0,
            "inventory_sids": list(tpl.get("inventory_sids") or [main_sid]),
            "season_data": tpl.get("season_data") or {"SeasonDataById": {}, "TotalOnlineSpentSeasonToken": 0},
            "private_social_data": tpl.get("private_social_data") or {"FriendCap": default_cap, "UserData": {}},
            "login_record": tpl.get("login_record") or {"Devices": {}},
            "auth_data": auth_data,
            "extra_fields": {},
            "created_at": now,
            "updated_at": now,
        }
        saved = self.user_repo.upsert_user(user)
        self.user_repo.add_purchased_item(saved["object_id"], main_sid, "", now)
        return saved
