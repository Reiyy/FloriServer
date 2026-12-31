from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from app.core.version import compare_version_tuples, parse_version_tuple
from app.resources.registry import DEFAULT_ICONS_DIR, DEFAULT_RESOURCES_DIR, ResourceRegistry


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0


def validate_resources(
    resources_dir: Path | None = None,
    *,
    icons_dirs: list[Path] | None = None,
) -> ValidationReport:
    """Validate all static game resources: Pydantic schemas, cross-references, timestamps, and icon assets."""
    res_dir = (resources_dir or DEFAULT_RESOURCES_DIR).resolve()
    if icons_dirs is not None:
        resolved_icons = icons_dirs
    elif (res_dir / "icons").is_dir():
        resolved_icons = [(res_dir / "icons").resolve()]
    else:
        resolved_icons = [DEFAULT_ICONS_DIR.resolve()]
    reg = ResourceRegistry(res_dir, icons_dirs=resolved_icons)
    report = ValidationReport()

    try:
        profile = reg.profile
        report.counts["credit_tiers"] = len(profile.credit_price_cents)
    except Exception as exc:
        report.errors.append(f"game_profile.json validation failed: {exc}")
        return report

    target_tuple = parse_version_tuple(profile.client_version)
    min_tuple = parse_version_tuple(profile.supported_client_min_version)
    if target_tuple is None:
        report.errors.append(f"Invalid game_profile client_version: {profile.client_version!r}")
    if min_tuple is None:
        report.errors.append(
            f"Invalid game_profile supported_client_min_version: {profile.supported_client_min_version!r}"
        )
    if target_tuple is not None and min_tuple is not None and compare_version_tuples(min_tuple, target_tuple) > 0:
        report.errors.append(
            f"supported_client_min_version ({profile.supported_client_min_version}) exceeds client_version ({profile.client_version})"
        )
    for ver in profile.compatible_client_versions:
        ver_tuple = parse_version_tuple(ver)
        if ver_tuple is None:
            report.errors.append(f"Invalid compatible_client_versions entry: {ver!r}")
            continue
        if target_tuple is not None and compare_version_tuples(ver_tuple, target_tuple) > 0:
            report.errors.append(
                f"compatible_client_versions entry {ver!r} exceeds client_version ({profile.client_version})"
            )
        if min_tuple is not None and compare_version_tuples(ver_tuple, min_tuple) < 0:
            report.errors.append(
                f"compatible_client_versions entry {ver!r} is below supported_client_min_version ({profile.supported_client_min_version})"
            )

    try:
        items = reg.list_items()
        collectables = reg.collectables
        events = reg.list_events()
        seasons = reg.seasons
        _ = reg.xdg_presets
        _ = reg.tapsdk_presets
        _ = reg.billboard_presets
        _ = reg.render_user_init(display_name=profile.defaults.display_name, friend_cap=profile.defaults.friend_cap)
        _ = reg.render_default_cloud_save(
            display_name=profile.defaults.display_name,
            client_version=profile.client_version,
            utc_now_dotnet="2026-01-01T00:00:00.0000000Z",
        )
        _ = reg.render_default_event_save("bounty", server_now_dotnet="2026-01-01T00:00:00.0000000Z")
        _ = reg.render_default_season_save(utc_now_dotnet="2026-01-01T00:00:00.0000000Z")
        _ = reg.render_billboard_html(safe_client_id="validation", payload_json="{}")
    except Exception as exc:
        report.errors.append(f"Resource schema or template load failed: {exc}")
        return report

    icon_set, _ = reg.get_icon_rel_set()
    report.counts.update(
        {
            "items": len(items),
            "shop_items": len(reg.list_shop_items()),
            "pack_candidates": len(reg.list_pack_candidates()),
            "characters": len(collectables.characters),
            "backgrounds": len(collectables.backgrounds),
            "startups": len(collectables.startups),
            "badges": len(collectables.badges),
            "events": len(events),
            "seasons": len(seasons),
            "icons": len(icon_set),
        }
    )

    seen_sids: set[str] = set()
    seen_shop_oids: set[str] = set()
    for it in items:
        if it.sid in seen_sids:
            report.errors.append(f"Duplicate item sid in catalog/items.json: {it.sid}")
        seen_sids.add(it.sid)
        if it.icon and it.icon not in icon_set:
            report.errors.append(f"Missing icon for item '{it.sid}': {it.icon}")
        if it.shop is not None and it.shop.object_id:
            if it.shop.object_id in seen_shop_oids:
                report.errors.append(f"Duplicate shop object_id: {it.shop.object_id}")
            seen_shop_oids.add(it.shop.object_id)

    for it in items:
        if it.shop and it.shop.bundle_items:
            for b in it.shop.bundle_items:
                if b.bundleItemSid not in seen_sids:
                    report.errors.append(
                        f"Bundle '{it.sid}' references unknown bundleItemSid '{b.bundleItemSid}'"
                    )

    seen_badges: set[str] = set()
    for group_name, entries in (
        ("characters", collectables.characters),
        ("backgrounds", collectables.backgrounds),
        ("startups", collectables.startups),
        ("badges", collectables.badges),
    ):
        seen_ids: set[str] = set()
        for entry in entries:
            if entry.id in seen_ids:
                report.errors.append(f"Duplicate id in collectables.{group_name}: {entry.id}")
            seen_ids.add(entry.id)
            if group_name == "badges":
                seen_badges.add(entry.id)
            if entry.icon and entry.icon not in icon_set:
                report.errors.append(f"Missing icon in collectables.{group_name} '{entry.id}': {entry.icon}")
            if group_name == "characters":
                for fi in getattr(entry, "form_items", []):
                    if fi.icon and fi.icon not in icon_set:
                        report.errors.append(
                            f"Missing form icon in character '{entry.id}' form '{fi.id}': {fi.icon}"
                        )

    season_internal_packs = {s.season_pack_sid for s in seasons.values() if s.season_pack_sid}
    seen_events: set[str] = set()
    for ev in events:
        if ev.id in seen_events:
            report.errors.append(f"Duplicate event id in catalog/events.json: {ev.id}")
        seen_events.add(ev.id)
        if ev.start_ts > ev.end_ts:
            report.errors.append(f"Invalid event window (start_ts > end_ts) for '{ev.id}'")
        if ev.icon and ev.icon not in icon_set:
            report.errors.append(f"Missing icon for event '{ev.id}': {ev.icon}")
        if (
            ev.linked_pack_sid
            and ev.linked_pack_sid not in seen_sids
            and not (ev.event_type == "season" and ev.linked_pack_sid in season_internal_packs)
        ):
            report.warnings.append(
                f"Event '{ev.id}' links pack '{ev.linked_pack_sid}' which is not in catalog/items.json"
            )

    for sid, season in seasons.items():
        if season.end_ts and season.start_ts > season.end_ts:
            report.errors.append(f"Invalid season window (start_ts > end_ts) for '{sid}'")
        for src in season.level_sources:
            if src.source_event_id and src.source_event_id not in seen_events:
                report.errors.append(
                    f"Season '{sid}' level_source '{src.source_id}' references unknown event '{src.source_event_id}'"
                )
        for s_item in season.shop_items:
            if s_item.badge_id and s_item.badge_id not in seen_badges:
                report.errors.append(
                    f"Season '{sid}' shop_item '{s_item.item_id}' references unknown badge '{s_item.badge_id}'"
                )

    return report
