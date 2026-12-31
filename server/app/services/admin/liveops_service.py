from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.clock import (
    compute_loop_window_for_event,
    evaluate_listing_at_time,
    format_dotnet_iso,
    format_lc_iso,
    format_local_listing_iso,
    format_utc_sec_iso,
    get_loop_runtime_state,
    get_virtual_clock_config,
    parse_iso_utc,
    resolve_server_utc_now,
    utc_now,
)
from app.core.errors import AppError, NotFoundError
from app.repositories.cloudsave_repo import CloudSaveRepository
from app.repositories.liveops_repo import LiveOpsRepository
from app.repositories.system_state_repo import SystemStateRepository
from app.repositories.user_repo import UserRepository
from app.resources.registry import ResourceRegistry
from app.services.admin.billboard_service import BillboardService
from app.services.admin.metadata_service import MetadataService
from app.services.admin.save_helpers import extract_save_inner, peek_save_inner, resolve_display_name
from app.services.admin.save_service import SaveAdminService
from app.services.catalog_service import CatalogService


def _classify_window(
    start_ts: int,
    end_ts: int,
    hide_immediately: bool,
    ref_ts: int,
) -> str:
    if start_ts <= ref_ts <= end_ts:
        return "active"
    if start_ts - 2 * 86400 <= ref_ts < start_ts:
        return "coming_soon"
    if not hide_immediately and end_ts < ref_ts <= end_ts + 2 * 86400:
        return "ended_recently"
    if ref_ts < start_ts - 2 * 86400:
        return "upcoming"
    return "expired"


def _deep_merge_dicts(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in overlay.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge_dicts(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


class LiveOpsService:
    """Controls server virtual clock, season multiplier, timed shop promos, multi-season progress, events, and config overlays."""

    def __init__(
        self,
        save_admin: SaveAdminService,
        metadata_service: MetadataService,
        billboard_service: BillboardService,
        catalog_service: CatalogService,
        resources: ResourceRegistry,
        user_repo: UserRepository,
        cloudsave_repo: CloudSaveRepository,
        liveops_repo: LiveOpsRepository,
        system_state_repo: SystemStateRepository,
    ) -> None:
        self.save_admin = save_admin
        self.metadata_service = metadata_service
        self.billboard_service = billboard_service
        self.catalog_service = catalog_service
        self.resources = resources
        self.user_repo = user_repo
        self.cloudsave_repo = cloudsave_repo
        self.liveops_repo = liveops_repo
        self.system_state_repo = system_state_repo

    def _get_effective_multiplier(self) -> dict[str, Any] | None:
        exists, val = self.liveops_repo.get_season_multiplier()
        if exists:
            return copy.deepcopy(val)
        default_mult = self.resources.profile.liveops_defaults.season_multiplier
        return copy.deepcopy(default_mult) if default_mult else None

    def _build_promos_list(self, server_now: datetime) -> list[dict[str, Any]]:
        profile = self.resources.profile
        icon_set, _ = self.resources.get_icon_rel_set()
        items: list[dict[str, Any]] = []
        for raw in self.catalog_service.get_all_listings():
            ev = evaluate_listing_at_time(raw, server_now)
            item_obj = ev.get("item") or {}
            sid = str(item_obj.get("sid") or "")
            item_res = self.resources.get_item(sid)
            items.append(
                {
                    "item_sid": sid,
                    "name": (item_res.name if item_res and item_res.name else sid),
                    "subtitle": item_res.subtitle if item_res else "",
                    "category": (item_res.category if item_res else "") or profile.classify_pack_sid(sid),
                    "icon_url": self.resources.resolve_icon_url(
                        item_res.icon if item_res else None, icon_set=icon_set
                    ),
                    "type_string": str(item_obj.get("typeString") or "Single"),
                    "base_price": int(ev.get("basePrice", 0)),
                    "discounted_price": int(ev.get("discountedPrice", -1)),
                    "current_price": int(ev.get("currentPrice", ev.get("basePrice", 0))),
                    "has_discount": bool(ev.get("hasDiscount", False)),
                    "is_discount_ended": bool(ev.get("isDiscountEnded", True)),
                    "discount_end_time": ev.get("discountEndTime"),
                    "is_retired": bool(ev.get("isRetired", False)),
                    "retire_time_or_null": ev.get("retireTimeOrNull"),
                    "is_bundle": bool(ev.get("bundlePricingData") or item_obj.get("bundleItems")),
                }
            )
        return items

    @staticmethod
    def _build_season_view(
        season_id: str,
        preset: dict[str, Any],
        user_season_data: dict[str, Any],
        cloud_season_events: dict[str, Any],
        event_saves_map: dict[str, Any],
        currency_info: dict[str, Any],
        server_now: datetime | None = None,
    ) -> dict[str, Any]:
        online_entry = ((user_season_data.get("SeasonDataById") or {}).get(season_id)) or {
            "Id": season_id,
            "Levels": [],
        }
        online_levels = list(online_entry.get("Levels") or [])
        total_online_spent = int(user_season_data.get("TotalOnlineSpentSeasonToken", 0))
        if "OnlineSpentSeasonToken" in online_entry:
            online_spent = int(online_entry.get("OnlineSpentSeasonToken", 0))
        elif season_id == "s0":
            online_spent = total_online_spent
        else:
            online_spent = 0

        cloud_entry = ((cloud_season_events.get("LastKnownSeasonData") or {}).get(season_id)) or {}
        cloud_levels = list(cloud_entry.get("Levels") or [])
        total_cloud_spent = int(cloud_season_events.get("LastKnownTotalOnlineSpentSeasonToken", 0))
        if "OnlineSpentSeasonToken" in cloud_entry:
            cloud_spent = int(cloud_entry.get("OnlineSpentSeasonToken", 0))
        elif season_id == "s0":
            cloud_spent = total_cloud_spent
        else:
            cloud_spent = 0

        save_entry = event_saves_map.get(season_id) if isinstance(event_saves_map.get(season_id), dict) else {}
        cycle_days = max(1, int(preset.get("cycle_days", 14) or 14))
        start_ts = int(preset.get("start_ts", 0) or 0)
        end_ts = int(preset.get("end_ts", 0) or 0)
        now_ts = int((server_now or utc_now()).timestamp())
        elapsed_days = max(0.0, (now_ts - start_ts) / 86400.0) if start_ts > 0 else 0.0
        cycle_index = int(elapsed_days // cycle_days) if start_ts > 0 else 0
        cycle_start_ts = start_ts + cycle_index * cycle_days * 86400 if start_ts > 0 else 0
        cycle_end_ts = (
            min(end_ts, start_ts + (cycle_index + 1) * cycle_days * 86400)
            if start_ts > 0 and end_ts > 0
            else 0
        )

        levels_in_sync = len(online_levels) == len(cloud_levels) and set(online_levels) == set(cloud_levels)
        return {
            "preset": preset,
            "online_levels": online_levels,
            "online_spent_token": online_spent,
            "total_online_spent_token": total_online_spent,
            "cloud_levels": cloud_levels,
            "cloud_spent_token": cloud_spent,
            "total_cloud_spent_token": total_cloud_spent,
            "pending_reports": list(cloud_season_events.get("PendingReports") or []),
            "in_sync": (levels_in_sync and online_spent == cloud_spent),
            "shop_purchases": copy.deepcopy((save_entry.get("ShopSave") or {}).get("PurchaseCountByItemId") or {}),
            "final_boss": copy.deepcopy(save_entry.get("FinalBossChallenge") or {}),
            "mission_save": copy.deepcopy(save_entry.get("MissionSave") or {}),
            "cycle_days": cycle_days,
            "current_cycle_index": cycle_index,
            "current_cycle_start_ts": cycle_start_ts,
            "current_cycle_end_ts": cycle_end_ts,
            "total_earned_season_token": int(currency_info.get("TotalEarnedSeasonToken", 0)),
            "total_local_spent_season_token": int(currency_info.get("TotalLocalSpentSeasonToken", 0)),
            "total_overflowed_season_token": int(currency_info.get("TotalOverflowedSeasonToken", 0)),
        }

    def get_overview(self) -> dict[str, Any]:
        raw_vc = self.liveops_repo.get_virtual_clock()
        real_now = utc_now()
        server_now = resolve_server_utc_now(raw_vc, real_now=real_now)
        real_ts = int(real_now.timestamp())
        server_ts = int(server_now.timestamp())

        vc = get_virtual_clock_config(raw_vc)
        loop_state = get_loop_runtime_state(raw_vc, real_now=real_now)
        clock_info = {
            "mode": vc["mode"],
            "offset_seconds": (server_ts - real_ts) if vc["mode"] == "loop" else vc["offsetSeconds"],
            "anchor_event_id": vc["anchorEventId"],
            "loop_start_utc": vc["loopStartUtc"],
            "loop_end_utc": vc["loopEndUtc"],
            "loop_anchor_real_utc": vc["loopAnchorRealUtc"],
            "loop_span_seconds": loop_state["span_seconds"],
            "loop_cycle_count": loop_state["cycle_count"],
            "loop_next_reset_real_utc": loop_state["next_reset_real_utc"],
            "real_now_utc": format_utc_sec_iso(real_now),
            "server_now_utc": format_utc_sec_iso(server_now),
            "server_now_local": format_local_listing_iso(server_now),
            "drift_seconds": server_ts - real_ts,
        }

        raw_mult = self._get_effective_multiplier()
        mult_enabled = isinstance(raw_mult, dict) and raw_mult.get("enabled", True) and raw_mult.get("endTimeUtc")
        mult_end_dt = parse_iso_utc(raw_mult.get("endTimeUtc")) if isinstance(raw_mult, dict) else None
        multiplier_info = {
            "enabled": bool(mult_enabled),
            "multiplier_rate": float(raw_mult.get("multiplierRate", 2)) if isinstance(raw_mult, dict) else 2.0,
            "end_time_utc": raw_mult.get("endTimeUtc") if isinstance(raw_mult, dict) else None,
            "is_active_at_server_time": bool(mult_enabled and (mult_end_dt is None or mult_end_dt > server_now)),
        }

        user = self.save_admin.get_active_user()
        active_save_info = None
        event_saves_map: dict[str, Any] = {}
        unlocked_items: set[str] = set()
        cloud_season_events: dict[str, Any] = {}
        currency_info: dict[str, Any] = {}
        user_season_data: dict[str, Any] = {"SeasonDataById": {}, "TotalOnlineSpentSeasonToken": 0}
        spends_by_event: dict[str, list[dict[str, Any]]] = {}
        all_spends: list[dict[str, Any]] = []

        if user is not None:
            uid = user["object_id"]
            user_season_data = copy.deepcopy(
                user.get("season_data") or {"SeasonDataById": {}, "TotalOnlineSpentSeasonToken": 0}
            )
            save_row = self.cloudsave_repo.get_by_user_id(uid)
            cloud_save_dict = (
                save_row["cloudSave"]
                if save_row and isinstance(save_row.get("cloudSave"), dict)
                else None
            )
            active_save_info = {
                "object_id": uid,
                "short_id": user["short_id"],
                "display_name": resolve_display_name(user, cloud_save_dict),
            }
            if cloud_save_dict is not None:
                inner = peek_save_inner(cloud_save_dict)
                events_root = inner.get("events") or {}
                event_saves_map = copy.deepcopy(((events_root.get("EventSaves") or {}).get("data")) or {})
                unlocked_items = set(events_root.get("EventUnlockedItemIds") or [])
                cloud_season_events = copy.deepcopy(inner.get("season_events") or {})
                currency_info = copy.deepcopy(inner.get("currency") or {})
            all_spends = self.user_repo.list_local_spends(uid)
            for sp in all_spends:
                ev_key = str(sp.get("local_event_id") or "")
                spends_by_event.setdefault(ev_key, []).append(sp)

        preset_events = self.resources.list_events()
        icon_set, _ = self.resources.get_icon_rel_set()
        seen_ids: set[str] = set()
        merged_events: list[dict[str, Any]] = []

        for pe_obj in preset_events:
            pe = pe_obj.model_dump(exclude_none=False)
            if pe.get("web_urls") is None:
                pe.pop("web_urls", None)
            eid = str(pe.get("id") or "")
            if not eid:
                continue
            seen_ids.add(eid)
            start_ts = int(pe.get("start_ts") or 0)
            end_ts = int(pe.get("end_ts") or 0)
            hide_imm = bool(pe.get("hide_immediately", False))
            srv_status = _classify_window(start_ts, end_ts, hide_imm, server_ts)
            real_status = _classify_window(start_ts, end_ts, hide_imm, real_ts)
            save_entry = event_saves_map.get(eid)
            linked_songs = list(pe.get("linked_song_ids") or [])
            unlocked_song_ids = [s for s in linked_songs if f"song_{s}" in unlocked_items or s in unlocked_items]
            is_visible = srv_status in ("active", "coming_soon", "ended_recently")
            client_assets_status = str(
                pe.get("client_assets_status") or ("hardcoded" if pe.get("is_hardcoded_client") else "full")
            )
            has_client_assets = bool(pe.get("has_client_assets", client_assets_status in ("full", "hardcoded")))
            merged_events.append(
                {
                    **pe,
                    "icon_url": self.resources.resolve_icon_url(pe.get("icon"), icon_set=icon_set),
                    "has_client_assets": has_client_assets,
                    "client_assets_status": client_assets_status,
                    "client_assets_resolved": int(pe.get("client_assets_resolved") or 0),
                    "client_assets_total": int(pe.get("client_assets_total") or 0),
                    "server_status": srv_status,
                    "real_status": real_status,
                    "is_visible_in_lobby": is_visible,
                    "is_visible_at_server_clock": is_visible,
                    "save_data": save_entry,
                    "has_save_data": isinstance(save_entry, dict),
                    "event_point": int(save_entry.get("EventPoint", 0)) if isinstance(save_entry, dict) else 0,
                    "total_played_count": int(save_entry.get("TotalPlayedCount", 0)) if isinstance(save_entry, dict) else 0,
                    "free_attempt_left": save_entry.get("FreeAttemptLeft") if isinstance(save_entry, dict) else None,
                    "paid_attempt_left": save_entry.get("PaidAttemptLeft") if isinstance(save_entry, dict) else None,
                    "unlocked_song_ids": unlocked_song_ids,
                    "local_spends": spends_by_event.get(eid, []),
                }
            )

        for eid, save_entry in sorted(event_saves_map.items()):
            if eid in seen_ids:
                continue
            merged_events.append(
                {
                    "id": eid,
                    "class_name": "Unknown",
                    "event_type": "other",
                    "event_type_label": "存档记录",
                    "title": eid,
                    "title_en": eid,
                    "start_ts": 0,
                    "end_ts": 0,
                    "start_iso": "",
                    "end_iso": "",
                    "hide_immediately": False,
                    "is_rerun": "rerun" in eid.lower(),
                    "is_hardcoded_client": False,
                    "has_client_assets": False,
                    "client_assets_status": "none",
                    "client_assets_resolved": 0,
                    "client_assets_total": 0,
                    "linked_pack_sid": None,
                    "linked_pack_name": None,
                    "linked_song_ids": [],
                    "linked_songs": [],
                    "icon": None,
                    "icon_url": None,
                    "server_status": "expired",
                    "real_status": "expired",
                    "is_visible_in_lobby": False,
                    "is_visible_at_server_clock": False,
                    "save_data": save_entry,
                    "has_save_data": isinstance(save_entry, dict),
                    "event_point": int(save_entry.get("EventPoint", 0)) if isinstance(save_entry, dict) else 0,
                    "total_played_count": int(save_entry.get("TotalPlayedCount", 0)) if isinstance(save_entry, dict) else 0,
                    "free_attempt_left": save_entry.get("FreeAttemptLeft") if isinstance(save_entry, dict) else None,
                    "paid_attempt_left": save_entry.get("PaidAttemptLeft") if isinstance(save_entry, dict) else None,
                    "unlocked_song_ids": [],
                    "local_spends": spends_by_event.get(eid, []),
                }
            )

        seasons_presets = self.metadata_service.load_seasons_map()
        seasons_view: dict[str, dict[str, Any]] = {}
        for sid, spreset in seasons_presets.items():
            seasons_view[sid] = self._build_season_view(
                sid,
                spreset,
                user_season_data,
                cloud_season_events,
                event_saves_map,
                currency_info,
                server_now=server_now,
            )
        active_season_id = (
            max(seasons_presets.keys(), key=lambda k: int((seasons_presets[k] or {}).get("start_ts") or 0))
            if seasons_presets
            else self.resources.profile.liveops_defaults.default_season_id
        )
        season_s0 = seasons_view.get("s0") or (next(iter(seasons_view.values())) if seasons_view else None)

        promos = self._build_promos_list(server_now)
        billboard = self.billboard_service.get_billboard_view()

        summary = {
            "total_presets": len(merged_events),
            "available_events": sum(1 for e in merged_events if e["has_client_assets"]),
            "unavailable_events": sum(1 for e in merged_events if not e["has_client_assets"]),
            "visible_events": sum(1 for e in merged_events if e["is_visible_in_lobby"]),
            "visible_available_events": sum(
                1 for e in merged_events if e["is_visible_in_lobby"] and e["has_client_assets"]
            ),
            "active_events": sum(1 for e in merged_events if e["server_status"] == "active"),
            "active_available_events": sum(
                1 for e in merged_events if e["server_status"] == "active" and e["has_client_assets"]
            ),
            "promos_total": len(promos),
            "promos_discounted": sum(1 for p in promos if p["has_discount"] and p["current_price"] > 0),
            "promos_free": sum(1 for p in promos if p["has_discount"] and p["current_price"] == 0),
            "promos_retired": sum(1 for p in promos if p["is_retired"]),
            "activity_notices": len(billboard["activity_notices"]),
            "game_notices": len(billboard["game_notices"]),
            "local_spends_count": len(all_spends),
        }

        return {
            "active_save": active_save_info,
            "summary": summary,
            "clock": clock_info,
            "multiplier": multiplier_info,
            "events": merged_events,
            "active_season_id": active_season_id,
            "seasons": seasons_view,
            "season_s0": season_s0,
            "promos": promos,
            "billboard": billboard,
            "local_spends": all_spends,
        }

    def update_clock(
        self,
        *,
        mode: str = "realtime",
        offset_seconds: int | None = None,
        anchor_event_id: str | None = None,
        align_event_id: str | None = None,
        loop_start_utc: str | None = None,
        loop_end_utc: str | None = None,
        loop_initial_utc: str | None = None,
        sync_promo_end_time: bool = True,
    ) -> dict[str, Any]:
        real_now = utc_now()
        real_ts = int(real_now.timestamp())
        promo_anchor_end: datetime | None = None

        if align_event_id:
            target_ev = self.resources.get_event(align_event_id)
            if target_ev is None:
                raise NotFoundError(f"Event preset '{align_event_id}' not found")
            st = int(target_ev.start_ts)
            et = int(target_ev.end_ts)
            if mode == "loop":
                l_start_ts, l_end_ts = compute_loop_window_for_event(st, et)
                l_start_dt = datetime.fromtimestamp(l_start_ts, tz=timezone.utc)
                l_end_dt = datetime.fromtimestamp(l_end_ts, tz=timezone.utc)
                vc_payload = {
                    "mode": "loop",
                    "offsetSeconds": int(l_start_ts - real_ts),
                    "anchorEventId": align_event_id,
                    "loopStartUtc": format_utc_sec_iso(l_start_dt),
                    "loopEndUtc": format_utc_sec_iso(l_end_dt),
                    "loopAnchorRealUtc": format_utc_sec_iso(real_now),
                }
                promo_anchor_end = l_end_dt
            else:
                target_ts = min(et - 3600, st + 3600) if (et - st) > 7200 else st
                vc_payload = {
                    "mode": "offset",
                    "offsetSeconds": int(target_ts - real_ts),
                    "anchorEventId": align_event_id,
                    "loopStartUtc": None,
                    "loopEndUtc": None,
                    "loopAnchorRealUtc": None,
                }
        elif mode == "realtime":
            vc_payload = {
                "mode": "realtime",
                "offsetSeconds": 0,
                "anchorEventId": None,
                "loopStartUtc": None,
                "loopEndUtc": None,
                "loopAnchorRealUtc": None,
            }
        elif mode == "offset":
            vc_payload = {
                "mode": "offset",
                "offsetSeconds": int(offset_seconds or 0),
                "anchorEventId": anchor_event_id,
                "loopStartUtc": None,
                "loopEndUtc": None,
                "loopAnchorRealUtc": None,
            }
        elif mode == "loop":
            start_dt = parse_iso_utc(loop_start_utc) if loop_start_utc else None
            end_dt = parse_iso_utc(loop_end_utc) if loop_end_utc else None
            resolved_anchor_id = anchor_event_id
            if (start_dt is None or end_dt is None) and resolved_anchor_id:
                target_ev = self.resources.get_event(resolved_anchor_id)
                if target_ev is None:
                    raise NotFoundError(f"Event preset '{resolved_anchor_id}' not found")
                l_start_ts, l_end_ts = compute_loop_window_for_event(
                    int(target_ev.start_ts), int(target_ev.end_ts)
                )
                if start_dt is None:
                    start_dt = datetime.fromtimestamp(l_start_ts, tz=timezone.utc)
                if end_dt is None:
                    end_dt = datetime.fromtimestamp(l_end_ts, tz=timezone.utc)
            if start_dt is None or end_dt is None:
                raise AppError("循环模式需要指定有效的 loop_start_utc 与 loop_end_utc（或指定锚定活动）", status_code=400)
            if (end_dt - start_dt).total_seconds() < 60:
                raise AppError("循环终点必须至少晚于循环起点 60 秒", status_code=400)
            anchor_real = real_now
            initial_dt = parse_iso_utc(loop_initial_utc) if loop_initial_utc else None
            if initial_dt is not None and start_dt <= initial_dt < end_dt:
                anchor_real = real_now - (initial_dt - start_dt)
            vc_payload = {
                "mode": "loop",
                "offsetSeconds": int(
                    round(
                        (
                            (initial_dt if (initial_dt and start_dt <= initial_dt < end_dt) else start_dt) - real_now
                        ).total_seconds()
                    )
                ),
                "anchorEventId": resolved_anchor_id,
                "loopStartUtc": format_utc_sec_iso(start_dt),
                "loopEndUtc": format_utc_sec_iso(end_dt),
                "loopAnchorRealUtc": format_utc_sec_iso(anchor_real),
            }
            promo_anchor_end = end_dt
        else:
            raise AppError(f"不支持的时钟模式: {mode}", status_code=400)

        self.liveops_repo.set_virtual_clock(vc_payload)
        target_now = resolve_server_utc_now(vc_payload, real_now=real_now)

        if sync_promo_end_time:
            sync_ref = max(target_now, promo_anchor_end) if promo_anchor_end is not None else target_now
            self._sync_promos_to_target_clock(sync_ref)

        return self.get_overview()

    def _sync_promos_to_target_clock(self, target_now: datetime) -> None:
        default_end = target_now + timedelta(days=14)
        threshold = target_now + timedelta(hours=1)

        mult = self._get_effective_multiplier()
        if isinstance(mult, dict) and mult.get("enabled", True):
            end_dt = parse_iso_utc(mult.get("endTimeUtc"))
            if end_dt is None or end_dt <= threshold:
                mult["endTimeUtc"] = format_utc_sec_iso(default_end)
                self.liveops_repo.set_season_multiplier(mult)

        for listing in self.catalog_service.get_all_listings():
            disc_price = int(listing.get("discountedPrice", -1))
            end_raw = listing.get("discountEndTime")
            if disc_price < 0 or not end_raw or str(end_raw).strip().startswith("9999-12-31"):
                continue
            end_dt = parse_iso_utc(end_raw)
            if end_dt is None or end_dt <= threshold:
                listing["discountEndTime"] = format_local_listing_iso(default_end)
                listing["discountLocalEndTime"] = format_local_listing_iso(default_end)
                listing["hasDiscount"] = True
                listing["isDiscountEnded"] = False
                listing["currentPrice"] = disc_price
                sid = str((listing.get("item") or {}).get("sid") or "")
                if sid:
                    self.liveops_repo.upsert_shop_override(sid, listing)

    def update_multiplier(
        self,
        *,
        enabled: bool,
        multiplier_rate: float = 2.0,
        end_time_utc: str | None = None,
        duration_days: int | None = None,
    ) -> dict[str, Any]:
        if not enabled:
            self.liveops_repo.set_season_multiplier(None)
        else:
            server_now = resolve_server_utc_now(self.liveops_repo.get_virtual_clock())
            end_dt = parse_iso_utc(end_time_utc) if end_time_utc else None
            if end_dt is None:
                days = max(1, int(duration_days or 14))
                end_dt = server_now + timedelta(days=days)
            rate_val: int | float = (
                int(multiplier_rate) if float(multiplier_rate).is_integer() else round(float(multiplier_rate), 2)
            )
            self.liveops_repo.set_season_multiplier(
                {
                    "multiplierRate": rate_val,
                    "endTimeUtc": format_utc_sec_iso(end_dt),
                }
            )
        return self.get_overview()

    def batch_update_promos(
        self,
        *,
        item_sids: list[str],
        action: str,
        discounted_price: int | None = None,
        discount_percent: int | None = None,
        end_time_utc: str | None = None,
        duration_days: int | None = None,
        permanent: bool = False,
        is_retired: bool | None = None,
    ) -> dict[str, Any]:
        clean_sids = [s.strip() for s in item_sids if s and s.strip()]
        if not clean_sids:
            raise AppError("请至少选择一个商店商品", status_code=400)

        server_now = resolve_server_utc_now(self.liveops_repo.get_virtual_clock())

        def resolve_end_strs() -> tuple[str, str]:
            if permanent:
                return "9999-12-31T23:59:59.9999999", "9999-12-31T23:59:59.9999999"
            parsed = parse_iso_utc(end_time_utc) if end_time_utc else None
            target = parsed if parsed is not None else (server_now + timedelta(days=max(1, int(duration_days or 14))))
            iso = format_local_listing_iso(target)
            return iso, iso

        for sid in clean_sids:
            listing = self.catalog_service.get_listing(sid)
            if listing is None:
                raise NotFoundError(f"Catalog listing '{sid}' not found")
            base_price = int(listing.get("basePrice", 0))

            if action == "set_free":
                end_iso, local_end_iso = resolve_end_strs()
                listing["discountedPrice"] = 0
                listing["discountEndTime"] = end_iso
                listing["discountLocalEndTime"] = local_end_iso
                listing["hasDiscount"] = True
                listing["isDiscountEnded"] = False
                listing["currentPrice"] = 0
            elif action == "set_discount":
                if discounted_price is not None:
                    target_price = max(0, int(discounted_price))
                elif discount_percent is not None:
                    pct = max(0, min(100, int(discount_percent)))
                    target_price = max(0, int(round(base_price * pct / 100.0)))
                else:
                    target_price = max(0, base_price // 2)
                end_iso, local_end_iso = resolve_end_strs()
                listing["discountedPrice"] = target_price
                listing["discountEndTime"] = end_iso
                listing["discountLocalEndTime"] = local_end_iso
                listing["hasDiscount"] = True
                listing["isDiscountEnded"] = False
                listing["currentPrice"] = target_price
            elif action == "clear_discount":
                listing["discountedPrice"] = -1
                listing["discountEndTime"] = None
                listing["discountLocalEndTime"] = "0001-01-01T00:00:00"
                listing["hasDiscount"] = False
                listing["isDiscountEnded"] = True
                listing["currentPrice"] = base_price
            elif action == "extend_time":
                if int(listing.get("discountedPrice", -1)) < 0:
                    continue
                end_iso, local_end_iso = resolve_end_strs()
                listing["discountEndTime"] = end_iso
                listing["discountLocalEndTime"] = local_end_iso
                listing["hasDiscount"] = True
                listing["isDiscountEnded"] = False
                listing["currentPrice"] = int(listing["discountedPrice"])
            elif action == "set_retired":
                ret = True if is_retired is None else bool(is_retired)
                listing["isRetired"] = ret
                if not ret:
                    listing["retireTimeOrNull"] = None
                else:
                    listing["retireTimeOrNull"] = format_utc_sec_iso(server_now)
            else:
                raise AppError(f"不支持的促销操作: {action}", status_code=400)

            self.liveops_repo.upsert_shop_override(sid, listing)

        return self.get_overview()

    def patch_active_save_season(
        self,
        payload: dict[str, Any],
        fields_set: set[str],
        season_id: str | None = None,
    ) -> dict[str, Any]:
        default_sid = self.resources.profile.liveops_defaults.default_season_id
        target_sid = (season_id or payload.get("season_id") or default_sid).strip() or default_sid
        user, save_row, cloud_save = self.save_admin.get_active_save_pair()
        inner = extract_save_inner(cloud_save)

        season_data = copy.deepcopy(user.get("season_data") or {"SeasonDataById": {}, "TotalOnlineSpentSeasonToken": 0})
        by_id = season_data.setdefault("SeasonDataById", {})
        season_online = by_id.setdefault(target_sid, {"Id": target_sid, "Levels": []})

        if "online_levels" in fields_set and payload.get("online_levels") is not None:
            clean_levels = list(dict.fromkeys(str(lv).strip() for lv in payload["online_levels"] if str(lv).strip()))
            season_online["Levels"] = clean_levels
        if "online_spent_token" in fields_set and payload.get("online_spent_token") is not None:
            spent = max(0, int(payload["online_spent_token"]))
            season_online["OnlineSpentSeasonToken"] = spent
            if "total_online_spent_token" not in fields_set or payload.get("total_online_spent_token") is None:
                season_data["TotalOnlineSpentSeasonToken"] = spent
                user["total_online_spent_token"] = spent
        if "total_online_spent_token" in fields_set and payload.get("total_online_spent_token") is not None:
            total_spent = max(0, int(payload["total_online_spent_token"]))
            season_data["TotalOnlineSpentSeasonToken"] = total_spent
            user["total_online_spent_token"] = total_spent

        user["season_data"] = season_data

        sync_cloud = bool(payload.get("sync_cloud_with_online", True))
        if sync_cloud:
            se_sec = inner.setdefault("season_events", {})
            se_sec.setdefault("LastKnownSeasonData", {})[target_sid] = {
                "Id": target_sid,
                "Levels": list(season_online.get("Levels") or []),
                "OnlineSpentSeasonToken": int(season_online.get("OnlineSpentSeasonToken", 0)),
            }
            se_sec["LastKnownTotalOnlineSpentSeasonToken"] = int(season_data.get("TotalOnlineSpentSeasonToken", 0))
            if payload.get("clear_pending_reports", True):
                se_sec["PendingReports"] = []

        events_data = inner.setdefault("events", {}).setdefault("EventSaves", {}).setdefault("data", {})
        default_season_save = self.resources.render_default_season_save(utc_now_dotnet=format_dotnet_iso(utc=True))
        season_save = events_data.setdefault(target_sid, default_season_save)
        fb = season_save.setdefault("FinalBossChallenge", {})
        if "final_boss_highest_cleared" in fields_set and payload.get("final_boss_highest_cleared") is not None:
            lv_clr = max(0, min(4, int(payload["final_boss_highest_cleared"])))
            fb["HighestClearedLevelId"] = lv_clr
            fb["HasClearedAnyDifficulty"] = lv_clr > 0
        if "final_boss_free_attempts" in fields_set and payload.get("final_boss_free_attempts") is not None:
            fb["FreeAttemptLeft"] = max(0, int(payload["final_boss_free_attempts"]))
        if "final_boss_paid_attempts" in fields_set and payload.get("final_boss_paid_attempts") is not None:
            fb["PaidAttemptLeft"] = max(0, int(payload["final_boss_paid_attempts"]))
        if "final_boss_total_played" in fields_set and payload.get("final_boss_total_played") is not None:
            fb["TotalPlayedCount"] = max(0, int(payload["final_boss_total_played"]))
        if "shop_purchases" in fields_set and isinstance(payload.get("shop_purchases"), dict):
            season_save.setdefault("ShopSave", {})["PurchaseCountByItemId"] = {
                str(k): max(0, int(v)) for k, v in payload["shop_purchases"].items()
            }

        cur_sec = inner.setdefault("currency", {})
        if "total_earned_season_token" in fields_set and payload.get("total_earned_season_token") is not None:
            cur_sec["TotalEarnedSeasonToken"] = max(0, int(payload["total_earned_season_token"]))
        if "total_local_spent_season_token" in fields_set and payload.get("total_local_spent_season_token") is not None:
            cur_sec["TotalLocalSpentSeasonToken"] = max(0, int(payload["total_local_spent_season_token"]))
        if "total_overflowed_season_token" in fields_set and payload.get("total_overflowed_season_token") is not None:
            cur_sec["TotalOverflowedSeasonToken"] = max(0, int(payload["total_overflowed_season_token"]))

        self.save_admin.persist_active_save(user, save_row, cloud_save)
        return self.get_overview()

    def restore_season_from_cloud(self, season_id: str | None = None) -> dict[str, Any]:
        """Restore user.season_data for the target season from CloudSave's season_events snapshot."""
        default_sid = self.resources.profile.liveops_defaults.default_season_id
        target_sid = (season_id or default_sid).strip() or default_sid
        user, _, cloud_save = self.save_admin.get_active_save_pair()
        inner = peek_save_inner(cloud_save)
        cloud_season_events = inner.get("season_events") if isinstance(inner.get("season_events"), dict) else {}
        last_known = (
            cloud_season_events.get("LastKnownSeasonData")
            if isinstance(cloud_season_events.get("LastKnownSeasonData"), dict)
            else {}
        )
        cloud_entry = last_known.get(target_sid) if isinstance(last_known.get(target_sid), dict) else {}
        cloud_levels = list(
            dict.fromkeys(str(lv).strip() for lv in (cloud_entry.get("Levels") or []) if str(lv).strip())
        )
        total_cloud_spent = max(0, int(cloud_season_events.get("LastKnownTotalOnlineSpentSeasonToken", 0) or 0))
        if "OnlineSpentSeasonToken" in cloud_entry:
            cloud_spent = max(0, int(cloud_entry.get("OnlineSpentSeasonToken", 0) or 0))
        elif target_sid == "s0":
            cloud_spent = total_cloud_spent
        else:
            cloud_spent = 0

        season_data = copy.deepcopy(user.get("season_data") or {"SeasonDataById": {}, "TotalOnlineSpentSeasonToken": 0})
        by_id = season_data.setdefault("SeasonDataById", {})
        by_id[target_sid] = {
            "Id": str(cloud_entry.get("Id") or target_sid),
            "Levels": cloud_levels,
            "OnlineSpentSeasonToken": cloud_spent,
        }
        sum_by_id = sum(
            max(0, int((entry or {}).get("OnlineSpentSeasonToken", 0) or 0))
            for entry in by_id.values()
            if isinstance(entry, dict)
        )
        new_total = max(total_cloud_spent, sum_by_id) if (total_cloud_spent > 0 or len(by_id) > 1) else cloud_spent
        season_data["TotalOnlineSpentSeasonToken"] = new_total
        user["season_data"] = season_data
        user["total_online_spent_season_token"] = new_total
        user["updated_at"] = format_lc_iso()
        self.user_repo.upsert_user(user)
        return self.get_overview()

    def patch_active_save_event(self, event_id: str, payload: dict[str, Any], fields_set: set[str]) -> dict[str, Any]:
        preset = self.resources.get_event(event_id)
        etype = preset.event_type if preset is not None else "bounty"

        user, save_row, cloud_save = self.save_admin.get_active_save_pair()
        inner = extract_save_inner(cloud_save)
        events_root = inner.setdefault("events", {})
        saves_data = events_root.setdefault("EventSaves", {}).setdefault("data", {})

        server_now = resolve_server_utc_now(self.liveops_repo.get_virtual_clock())
        server_iso = format_dotnet_iso(server_now, utc=True)

        existing = saves_data.get(event_id)
        entry = (
            copy.deepcopy(existing)
            if isinstance(existing, dict)
            else self.resources.render_default_event_save(etype, server_now_dotnet=server_iso)
        )

        for field_key, json_key in (
            ("event_point", "EventPoint"),
            ("total_played_count", "TotalPlayedCount"),
            ("free_attempt_left", "FreeAttemptLeft"),
            ("paid_attempt_left", "PaidAttemptLeft"),
            ("unspent_gem_boost_count", "UnspentGemBoostCount"),
            ("unspent_km_boost_count", "UnspentKmBoostCount"),
            ("event_miles", "EventMiles"),
            ("total_risk_level_exp", "TotalRiskLevelExp"),
            ("risk_level_best", "RiskLevelBest"),
        ):
            if field_key in fields_set and payload.get(field_key) is not None:
                entry[json_key] = max(0, int(payload[field_key]))

        if "is_previous_pack_bonus_granted" in fields_set and payload.get("is_previous_pack_bonus_granted") is not None:
            entry["IsPreviousPackBonusRewardGranted"] = bool(payload["is_previous_pack_bonus_granted"])

        if "boss_attempt_count" in fields_set or "boss_pending_points" in fields_set:
            boss = entry.setdefault("BossChallengeSave", {"AttemptCount": 0, "PendingEventPoints": 0})
            if "boss_attempt_count" in fields_set and payload.get("boss_attempt_count") is not None:
                boss["AttemptCount"] = max(0, int(payload["boss_attempt_count"]))
            if "boss_pending_points" in fields_set and payload.get("boss_pending_points") is not None:
                boss["PendingEventPoints"] = max(0, int(payload["boss_pending_points"]))

        saves_data[event_id] = entry

        if "unlock_linked_songs" in fields_set and payload.get("unlock_linked_songs") is not None and preset is not None:
            unlocked_list = list(events_root.get("EventUnlockedItemIds") or [])
            linked_ids = [f"song_{sid}" for sid in preset.linked_song_ids]
            if payload["unlock_linked_songs"]:
                for item_id in linked_ids:
                    if item_id not in unlocked_list:
                        unlocked_list.append(item_id)
            else:
                remove_set = set(linked_ids) | set(preset.linked_song_ids)
                unlocked_list = [x for x in unlocked_list if x not in remove_set]
            events_root["EventUnlockedItemIds"] = unlocked_list

        self.save_admin.persist_active_save(user, save_row, cloud_save)
        return self.get_overview()

    def reset_active_save_event(self, event_id: str) -> dict[str, Any]:
        user, save_row, cloud_save = self.save_admin.get_active_save_pair()
        inner = extract_save_inner(cloud_save)
        saves_data = ((inner.get("events") or {}).get("EventSaves") or {}).get("data")
        if isinstance(saves_data, dict):
            saves_data.pop(event_id, None)
        self.user_repo.delete_local_spends(user["object_id"], event_id)
        self.save_admin.persist_active_save(user, save_row, cloud_save)
        return self.get_overview()

    def clear_local_spends(self, event_id: str | None = None) -> dict[str, Any]:
        user = self.save_admin.require_active_user()
        deleted = self.user_repo.delete_local_spends(user["object_id"], event_id or None)
        overview = self.get_overview()
        overview["deleted_local_spends"] = deleted
        return overview

    def _synthesize_season_config(self) -> dict[str, Any]:
        profile = self.resources.profile
        season_meta = self.liveops_repo.get_season_meta()
        sc: dict[str, Any] = {
            "storeUrl": season_meta.get("storeUrl", profile.default_store_url),
            "latestVersion": season_meta.get("latestVersion", profile.client_version),
            "defaultFriendCap": int(season_meta.get("defaultFriendCap", profile.defaults.friend_cap)),
        }
        for k, v in season_meta.items():
            if k not in sc:
                sc[k] = copy.deepcopy(v)
        sc["activeSeasonTokenMultiplier"] = self._get_effective_multiplier()
        if self.liveops_repo.has_state("virtual_clock"):
            sc["virtualClock"] = self.liveops_repo.get_virtual_clock()
        return sc

    def list_effective_configs(self) -> dict[str, Any]:
        """Synthesize the combined config view expected by /admin/api/v1/configs."""
        overrides = self.liveops_repo.get_config_overrides()
        xdg_base = self.resources.xdg_presets.model_dump()
        xdg_ov = overrides.get("xdg_config")
        xdg_merged = _deep_merge_dicts(xdg_base, xdg_ov) if isinstance(xdg_ov, dict) else xdg_base

        tap_base = self.resources.tapsdk_presets.model_dump()
        tap_ov = overrides.get("tapsdk_config")
        tap_merged = _deep_merge_dicts(tap_base, tap_ov) if isinstance(tap_ov, dict) else tap_base

        result: dict[str, Any] = {
            "active_save_id": self.system_state_repo.get_active_save_id(),
            "strict_active_save_session": self.system_state_repo.is_strict_active_save_session(),
            "billboard": self.billboard_service.to_legacy_billboard_dict(),
            "season_config": self._synthesize_season_config(),
            "tapsdk_config": tap_merged,
            "xdg_config": xdg_merged,
        }
        for k, v in overrides.items():
            if k not in ("xdg_config", "tapsdk_config", "billboard_pattern"):
                result[k] = copy.deepcopy(v)
        return result

    def update_effective_config(self, key: str, value: Any) -> Any:
        if key == "active_save_id":
            self.system_state_repo.set_active_save_id(str(value or ""))
            return self.system_state_repo.get_active_save_id()
        if key == "strict_active_save_session":
            return self.system_state_repo.set_strict_active_save_session(bool(value))
        if key == "season_config" and isinstance(value, dict):
            val_copy = copy.deepcopy(value)
            if isinstance(val_copy.get("virtualClock"), dict):
                self.liveops_repo.set_virtual_clock(val_copy["virtualClock"])
            if "activeSeasonTokenMultiplier" in val_copy:
                self.liveops_repo.set_season_multiplier(val_copy["activeSeasonTokenMultiplier"])
            meta = {
                k: v
                for k, v in val_copy.items()
                if k not in ("virtualClock", "activeSeasonTokenMultiplier", "clientHookConfig")
            }
            self.liveops_repo.set_season_meta(meta)
            return self._synthesize_season_config()
        if key == "billboard" and isinstance(value, dict):
            self.billboard_service.apply_legacy_billboard_dict(value)
            return self.billboard_service.to_legacy_billboard_dict()
        self.liveops_repo.set_config_override(key, value)
        return self.liveops_repo.get_config_override(key)
