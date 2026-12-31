from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_container
from app.api.helpers import decode_b64_payload
from app.schemas.admin import (
    ActiveProfileUpdateIn,
    CloudSaveUpdateIn,
    GrantInventoryIn,
    RotateObjectIdIn,
    SaveCloneIn,
    SaveCreateIn,
    SaveImportIn,
    SaveImportPreviewIn,
    SaveSettingsIn,
    UnlockCollectablesIn,
    UserDetailOut,
    UserSummaryOut,
    UserUpdateIn,
)
from app.services.container import ServiceContainer


router = APIRouter()


@router.get("/saves")
def list_saves(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    saves = container.save_admin_service.list_saves()
    return {
        "active_save_id": container.save_admin_service.get_active_save_id(),
        "strict_active_save_session": container.save_admin_service.is_strict_active_save_session(),
        "items": saves,
    }


@router.post("/saves")
def create_save(
    body: SaveCreateIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.save_admin_service.create_blank_save(
        display_name=body.display_name,
        short_id=body.short_id,
        grant_main_key=body.grant_main_key,
        activate=body.activate,
    )


@router.put("/saves/settings")
def update_save_settings(
    body: SaveSettingsIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    strict = container.save_admin_service.set_strict_active_save_session(body.strict_active_save_session)
    return {"strict_active_save_session": strict}


@router.post("/saves/import/preview")
def preview_import_save(
    body: SaveImportPreviewIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    gamesave_bytes = decode_b64_payload(body.gamesave_b64, "gamesave_b64") if body.gamesave_b64.strip() else None
    userdata_bytes = decode_b64_payload(body.userdata_b64, "userdata_b64") if body.userdata_b64.strip() else None
    settings_bytes = decode_b64_payload(body.settings_b64, "settings_b64") if body.settings_b64.strip() else None
    return container.save_admin_service.preview_import_save(
        gamesave_bytes=gamesave_bytes,
        source_object_id=body.source_object_id,
        userdata_bytes=userdata_bytes,
        settings_bytes=settings_bytes,
    )


@router.post("/saves/import")
def import_save(
    body: SaveImportIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    gamesave_bytes = decode_b64_payload(body.gamesave_b64, "gamesave_b64")
    userdata_bytes = decode_b64_payload(body.userdata_b64, "userdata_b64") if body.userdata_b64.strip() else None
    settings_bytes = decode_b64_payload(body.settings_b64, "settings_b64") if body.settings_b64.strip() else None
    return container.save_admin_service.import_save(
        gamesave_bytes=gamesave_bytes,
        source_object_id=body.source_object_id,
        userdata_bytes=userdata_bytes,
        settings_bytes=settings_bytes,
        display_name=body.display_name,
        mode=body.mode,
        target_object_id=body.target_object_id,
        activate=body.activate,
    )


@router.post("/saves/{object_id}/activate")
def activate_save(
    object_id: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.save_admin_service.set_active_save(object_id)


@router.post("/saves/{object_id}/clone")
def clone_save(
    object_id: str,
    body: SaveCloneIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.save_admin_service.clone_save(
        object_id,
        display_name=body.display_name,
        short_id=body.short_id,
        activate=body.activate,
    )


@router.get("/saves/{object_id}/export")
def export_save(
    object_id: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.save_admin_service.export_save_bundle(object_id)


@router.delete("/saves/{object_id}")
def delete_save(
    object_id: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.save_admin_service.delete_save(object_id)


@router.get("/active-save/profile")
def get_active_profile(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return container.profile_admin_service.get_active_player_profile()


@router.put("/active-save/profile")
def update_active_profile(
    body: ActiveProfileUpdateIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.profile_admin_service.update_active_player_profile(
        body.model_dump(),
        body.model_fields_set,
    )


@router.post("/active-save/unlock-collectables")
def unlock_active_collectables(
    body: UnlockCollectablesIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.profile_admin_service.unlock_all_preset_collectables(body.categories)


@router.post("/active-save/rotate-object-id")
def rotate_active_object_id(
    body: RotateObjectIdIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    container.save_admin_service.rotate_active_save_object_id(body.new_object_id)
    return container.profile_admin_service.get_active_player_profile()


@router.get("/users", response_model=list[UserSummaryOut])
def list_users(container: ServiceContainer = Depends(get_container)) -> list[UserSummaryOut]:
    return [UserSummaryOut(**row) for row in container.save_admin_service.list_user_summaries()]


@router.get("/users/{object_id}", response_model=UserDetailOut)
def get_user_detail(
    object_id: str,
    container: ServiceContainer = Depends(get_container),
) -> UserDetailOut:
    return UserDetailOut(**container.save_admin_service.get_user_detail(object_id))


@router.patch("/users/{object_id}", response_model=UserDetailOut)
def update_user(
    object_id: str,
    body: UserUpdateIn,
    container: ServiceContainer = Depends(get_container),
) -> UserDetailOut:
    detail = container.save_admin_service.patch_user(
        object_id,
        body.model_dump(),
        body.model_fields_set,
    )
    return UserDetailOut(**detail)


@router.post("/users/{object_id}/inventory", response_model=UserDetailOut)
def grant_inventory_item(
    object_id: str,
    body: GrantInventoryIn,
    container: ServiceContainer = Depends(get_container),
) -> UserDetailOut:
    detail = container.save_admin_service.grant_user_inventory(
        object_id,
        body.item_sid,
        body.item_key,
    )
    return UserDetailOut(**detail)


@router.get("/users/{object_id}/cloudsave")
def get_user_cloudsave(
    object_id: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.save_admin_service.get_user_cloudsave(object_id)


@router.put("/users/{object_id}/cloudsave")
def put_user_cloudsave(
    object_id: str,
    body: CloudSaveUpdateIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.save_admin_service.put_user_cloudsave(
        object_id,
        body.cloud_save,
        increment_counter=body.increment_counter,
    )
