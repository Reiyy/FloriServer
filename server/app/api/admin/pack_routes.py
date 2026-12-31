from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_container
from app.api.helpers import decode_b64_payload
from app.core.errors import NotFoundError
from app.schemas.admin import (
    ActiveSavePackBatchIn,
    ImportSettingsPacksIn,
    PreviewSettingsPacksIn,
    ServerPackUpsertIn,
)
from app.services.container import ServiceContainer


router = APIRouter()


@router.get("/packs")
def list_packs(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return container.pack_admin_service.list_packs_overview()


@router.post("/packs/server")
def upsert_server_pack(
    body: ServerPackUpsertIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.pack_admin_service.upsert_server_pack(
        item_sid=body.item_sid,
        name=body.name,
        category=body.category,
        raw_key_input=body.raw_key_input,
        encrypted_key_b64=body.encrypted_key_b64,
        source_object_id=body.source_object_id,
        price=body.price,
        clear_raw_key=body.clear_raw_key,
        sync_to_listing=body.sync_to_listing,
    )


@router.put("/packs/server/{item_sid}")
def update_server_pack(
    item_sid: str,
    body: ServerPackUpsertIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.pack_admin_service.upsert_server_pack(
        item_sid=item_sid,
        name=body.name,
        category=body.category,
        raw_key_input=body.raw_key_input,
        encrypted_key_b64=body.encrypted_key_b64,
        source_object_id=body.source_object_id,
        price=body.price,
        clear_raw_key=body.clear_raw_key,
        sync_to_listing=body.sync_to_listing,
    )


@router.delete("/packs/server/{item_sid}")
def delete_server_pack(
    item_sid: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    deleted = container.pack_admin_service.delete_server_pack(item_sid)
    if not deleted:
        raise NotFoundError(f"Server pack '{item_sid}' not found")
    return {"deleted": item_sid}


@router.post("/packs/server/import-settings/preview")
def preview_server_packs_from_settings(
    body: PreviewSettingsPacksIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    settings_bytes = decode_b64_payload(body.settings_b64, "settings_b64")
    userdata_bytes = decode_b64_payload(body.userdata_b64, "userdata_b64") if body.userdata_b64.strip() else None
    return container.pack_admin_service.preview_server_packs_from_settings(
        settings_bytes=settings_bytes,
        source_object_id=body.source_object_id,
        userdata_bytes=userdata_bytes,
    )


@router.post("/packs/server/import-settings")
def import_server_packs_from_settings(
    body: ImportSettingsPacksIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    settings_bytes = decode_b64_payload(body.settings_b64, "settings_b64")
    userdata_bytes = decode_b64_payload(body.userdata_b64, "userdata_b64") if body.userdata_b64.strip() else None
    return container.pack_admin_service.import_server_packs_from_settings(
        settings_bytes=settings_bytes,
        source_object_id=body.source_object_id,
        userdata_bytes=userdata_bytes,
        also_grant_to_active=body.also_grant_to_active,
    )


@router.post("/packs/server/sync-from-active")
def sync_server_packs_from_active(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return container.pack_admin_service.sync_server_packs_from_user(None)


@router.post("/active-save/packs/grant")
def grant_packs_to_active(
    body: ActiveSavePackBatchIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.pack_admin_service.grant_packs_to_active_save(
        body.item_sids,
        sync_collectables=body.sync_collectables,
    )


@router.post("/active-save/packs/revoke")
def revoke_packs_from_active(
    body: ActiveSavePackBatchIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.pack_admin_service.revoke_packs_from_active_save(body.item_sids)
