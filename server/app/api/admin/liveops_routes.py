"""Admin API endpoints for LiveOps (clock, multiplier, shop promos, billboard, multi-season, events)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_container
from app.schemas.admin import (
    ActiveSaveEventPatchIn,
    ActiveSaveSeasonPatchIn,
    BillboardConfigUpdateIn,
    SeasonMultiplierUpdateIn,
    ShopPromoBatchIn,
    VirtualClockUpdateIn,
)
from app.services.container import ServiceContainer


router = APIRouter(prefix="/events", tags=["Admin Events"])


@router.get("/overview")
def get_events_overview(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return container.liveops_service.get_overview()


@router.put("/clock")
def update_virtual_clock(
    body: VirtualClockUpdateIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.liveops_service.update_clock(
        mode=body.mode,
        offset_seconds=body.offset_seconds,
        anchor_event_id=body.anchor_event_id,
        align_event_id=body.align_event_id,
        loop_start_utc=body.loop_start_utc,
        loop_end_utc=body.loop_end_utc,
        loop_initial_utc=body.loop_initial_utc,
        sync_promo_end_time=body.sync_promo_end_time,
    )


@router.put("/multiplier")
def update_season_multiplier(
    body: SeasonMultiplierUpdateIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.liveops_service.update_multiplier(
        enabled=body.enabled,
        multiplier_rate=body.multiplier_rate,
        end_time_utc=body.end_time_utc,
        duration_days=body.duration_days,
    )


@router.post("/promos/batch")
def batch_update_shop_promos(
    body: ShopPromoBatchIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.liveops_service.batch_update_promos(
        item_sids=body.item_sids,
        action=body.action,
        discounted_price=body.discounted_price,
        discount_percent=body.discount_percent,
        end_time_utc=body.end_time_utc,
        duration_days=body.duration_days,
        permanent=body.permanent,
        is_retired=body.is_retired,
    )


@router.put("/billboard")
def update_billboard_notices(
    body: BillboardConfigUpdateIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    container.billboard_service.update_billboard(
        show_red_dot=body.show_red_dot,
        activity_notices=[n.model_dump() for n in body.activity_notices],
        game_notices=[n.model_dump() for n in body.game_notices],
    )
    return container.liveops_service.get_overview()


@router.patch("/active-save/season")
def patch_active_save_season(
    body: ActiveSaveSeasonPatchIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.liveops_service.patch_active_save_season(
        body.model_dump(),
        body.model_fields_set,
        season_id=body.season_id,
    )


@router.patch("/active-save/seasons/{season_id}")
def patch_active_save_season_by_id(
    season_id: str,
    body: ActiveSaveSeasonPatchIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.liveops_service.patch_active_save_season(
        body.model_dump(),
        body.model_fields_set,
        season_id=season_id,
    )


@router.post("/active-save/seasons/{season_id}/restore-from-cloud")
def restore_active_save_season_from_cloud(
    season_id: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.liveops_service.restore_season_from_cloud(season_id=season_id)


@router.patch("/active-save/entries/{event_id}")
def patch_active_save_event(
    event_id: str,
    body: ActiveSaveEventPatchIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.liveops_service.patch_active_save_event(
        event_id,
        body.model_dump(),
        body.model_fields_set,
    )


@router.delete("/active-save/entries/{event_id}")
def reset_active_save_event(
    event_id: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.liveops_service.reset_active_save_event(event_id)


@router.delete("/active-save/local-spends")
def clear_active_save_local_spends(
    event_id: str | None = Query(default=None),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.liveops_service.clear_local_spends(event_id)
