from __future__ import annotations

import copy
import logging
from typing import Any

from app.core.clock import format_lc_iso
from app.core.crypto import generate_object_id
from app.core.version import compare_version_tuples, parse_version_tuple
from app.repositories.cloudsave_repo import CloudSaveRepository
from app.repositories.liveops_repo import LiveOpsRepository
from app.repositories.user_repo import UserRepository
from app.resources.registry import ResourceRegistry
from app.services.errors import ApiErrorCode, BusinessError
from app.services.save_helpers import (
    bump_cloud_save_counter,
    extract_save_inner,
    strip_redundant_social_user_data,
)


logger = logging.getLogger("floriserver.cloudsave")


class CloudSaveService:
    """Handles CloudSave queries, uploads, version guards, and deriving privateSocialData from save snapshots."""

    def __init__(
        self,
        cloudsave_repo: CloudSaveRepository,
        user_repo: UserRepository,
        liveops_repo: LiveOpsRepository | None = None,
        resources: ResourceRegistry | None = None,
    ) -> None:
        self.cloudsave_repo = cloudsave_repo
        self.user_repo = user_repo
        self.liveops_repo = liveops_repo
        self.resources = resources

    def _validate_save_version(
        self,
        user_id: str,
        cloud_save_payload: dict[str, Any],
        existing: dict[str, Any] | None,
        *,
        allow_downgrade: bool = False,
    ) -> None:
        if allow_downgrade:
            return

        raw_incoming = cloud_save_payload.get("ClientVersion")
        incoming_ver = str(raw_incoming).strip() if raw_incoming is not None else ""
        incoming_tuple = parse_version_tuple(incoming_ver)

        if incoming_ver and incoming_tuple is None:
            raise BusinessError(
                f"Invalid CloudSave ClientVersion: {incoming_ver!r}",
                api_code=ApiErrorCode.INVALID_FUNCTION_PARAMETERS,
                status_code=400,
            )

        if self.liveops_repo is not None and self.resources is not None:
            season_meta = self.liveops_repo.get_season_meta()
            if season_meta.get("enforceMinClientVersion"):
                min_ver_str = str(
                    season_meta.get("supportedClientMinVersion") or self.resources.profile.supported_client_min_version
                ).strip()
                min_tuple = parse_version_tuple(min_ver_str)
                if incoming_tuple is None:
                    raise BusinessError(
                        "CloudSave ClientVersion is required when minimum version enforcement is enabled",
                        api_code=ApiErrorCode.CLIENT_VERSION_OUTDATED,
                        status_code=400,
                    )
                if min_tuple is not None and compare_version_tuples(incoming_tuple, min_tuple) < 0:
                    logger.warning(
                        "Blocked CloudSave upload for user=%s: ClientVersion %s < minimum %s",
                        user_id,
                        incoming_ver,
                        min_ver_str,
                    )
                    raise BusinessError(
                        f"Client version {incoming_ver} is below minimum supported {min_ver_str}",
                        api_code=ApiErrorCode.CLIENT_VERSION_OUTDATED,
                        status_code=400,
                    )

        if existing is None:
            return

        existing_cs = existing.get("cloudSave") if isinstance(existing.get("cloudSave"), dict) else {}
        raw_existing = existing_cs.get("ClientVersion")
        existing_ver = str(raw_existing).strip() if raw_existing is not None else ""
        existing_tuple = parse_version_tuple(existing_ver)
        if existing_tuple is None:
            return

        if incoming_tuple is None:
            logger.warning(
                "Blocked CloudSave upload for user=%s: missing ClientVersion for existing save version %s",
                user_id,
                existing_ver,
            )
            raise BusinessError(
                f"CloudSave ClientVersion is required; cannot overwrite existing save version {existing_ver}",
                api_code=ApiErrorCode.INVALID_FUNCTION_PARAMETERS,
                status_code=400,
            )

        if compare_version_tuples(incoming_tuple, existing_tuple) < 0:
            logger.warning(
                "Blocked CloudSave downgrade for user=%s: incoming ClientVersion %s < existing %s",
                user_id,
                incoming_ver,
                existing_ver,
            )
            raise BusinessError(
                f"CloudSave ClientVersion {incoming_ver} is older than existing save version {existing_ver}; "
                "downgrade overwrite blocked",
                api_code=ApiErrorCode.CLIENT_VERSION_OUTDATED,
                status_code=400,
            )

    def query_by_user(self, user_id: str) -> list[dict[str, Any]]:
        row = self.cloudsave_repo.get_by_user_id(user_id)
        return [row] if row else []

    def create_save(
        self,
        user_id: str,
        cloud_save_payload: dict[str, Any],
        *,
        allow_downgrade: bool = False,
    ) -> dict[str, Any]:
        existing = self.cloudsave_repo.get_by_user_id(user_id)
        self._validate_save_version(user_id, cloud_save_payload, existing, allow_downgrade=allow_downgrade)
        object_id = existing["objectId"] if existing else generate_object_id()
        now = format_lc_iso()
        saved = self.cloudsave_repo.upsert(
            object_id=object_id,
            user_id=user_id,
            cloud_save=cloud_save_payload,
            created_at=existing["createdAt"] if existing else now,
            updated_at=now,
        )
        self._prune_redundant_user_social_cache(user_id)
        return {
            "objectId": saved["objectId"],
            "createdAt": saved["createdAt"],
            "updatedAt": saved["updatedAt"],
        }

    def update_save(
        self,
        object_id: str,
        user_id: str,
        cloud_save_payload: dict[str, Any],
        *,
        allow_downgrade: bool = False,
    ) -> dict[str, Any]:
        existing = self.cloudsave_repo.get_by_object_id(object_id)
        if existing and existing["user"]["objectId"] != user_id:
            raise BusinessError("CloudSave does not belong to current user", lc_code=403, status_code=403)
        existing_for_user = existing or self.cloudsave_repo.get_by_user_id(user_id)
        self._validate_save_version(user_id, cloud_save_payload, existing_for_user, allow_downgrade=allow_downgrade)
        now = format_lc_iso()
        saved = self.cloudsave_repo.upsert(
            object_id=object_id,
            user_id=user_id,
            cloud_save=cloud_save_payload,
            created_at=existing_for_user["createdAt"] if existing_for_user else now,
            updated_at=now,
        )
        self._prune_redundant_user_social_cache(user_id)
        return {
            "objectId": saved["objectId"],
            "updatedAt": saved["updatedAt"],
        }

    def _prune_redundant_user_social_cache(self, user_id: str) -> None:
        """Remove save-derived UserData cache from users.private_social_json once a CloudSave exists."""
        user = self.user_repo.get_by_object_id(user_id)
        if not user:
            return
        ps = user.get("private_social_data")
        if not isinstance(ps, dict) or "UserData" not in ps:
            return
        user["private_social_data"] = strip_redundant_social_user_data(ps)
        user["updated_at"] = format_lc_iso()
        self.user_repo.upsert_user(user)

    def unlock_characters_for_sids(
        self,
        user_id: str,
        item_sids: list[str],
        resources: ResourceRegistry,
    ) -> bool:
        """Unlock character collectables in CloudSave for any granted/purchased character DLC SIDs."""
        short_ids: list[str] = []
        for sid in item_sids:
            short = resources.extract_character_short_id(sid)
            if short and short not in short_ids:
                short_ids.append(short)
        if not short_ids:
            return False

        save_row = self.cloudsave_repo.get_by_user_id(user_id)
        if not save_row or not isinstance(save_row.get("cloudSave"), dict):
            return False

        cloud_save = copy.deepcopy(save_row["cloudSave"])
        inner = extract_save_inner(cloud_save)
        saves_dict = inner.setdefault("collectables", {}).setdefault("Saves", {})
        chars = inner.setdefault("collectable-character", {}).setdefault("chars", {})
        changed = False
        for short in short_ids:
            char_key = f"character_{short}"
            if saves_dict.get(char_key) != {"Amount": 1}:
                saves_dict[char_key] = {"Amount": 1}
                changed = True
            if short not in chars:
                chars[short] = {"equipForm": None}
                changed = True

        if not changed:
            return False
        bump_cloud_save_counter(cloud_save)
        self.update_save(save_row["objectId"], user_id, cloud_save)
        return True
