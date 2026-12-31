from __future__ import annotations

import copy
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, TypeVar

from app.core.paths import get_runtime_root
from app.resources.schemas import (
    BillboardPresetsResource,
    CatalogItemResource,
    CloudSaveInitTemplate,
    CollectablesCatalogResource,
    EventPresetDef,
    EventsCatalogResource,
    EventSavesTemplate,
    GameProfileResource,
    ItemsCatalogResource,
    SeasonPresetDef,
    SeasonsCatalogResource,
    TapSdkPresetsResource,
    UserInitTemplate,
    XdgPresetsResource,
)

SERVER_ROOT = get_runtime_root()
DEFAULT_TABLES_DIR = SERVER_ROOT / "Tables"
DEFAULT_DATA_DIR = SERVER_ROOT / "data"
DEFAULT_RESOURCES_DIR = DEFAULT_TABLES_DIR
DEFAULT_ICONS_DIR = DEFAULT_TABLES_DIR / "icons"
DEFAULT_SEEDS_DIR = DEFAULT_TABLES_DIR / "seeds"

T = TypeVar("T")


def _replace_placeholders(obj: Any, mapping: dict[str, str]) -> Any:
    if isinstance(obj, str):
        return mapping.get(obj, obj)
    if isinstance(obj, list):
        return [_replace_placeholders(v, mapping) for v in obj]
    if isinstance(obj, dict):
        return {k: _replace_placeholders(v, mapping) for k, v in obj.items()}
    return obj


def item_to_shop_listing_dict(item: CatalogItemResource) -> dict[str, Any] | None:
    """Convert a CatalogItemResource with shop metadata into the canonical ItemListingData JSON structure."""
    if item.shop is None:
        return None
    s = item.shop
    bundle_items = (
        [b.model_dump() for b in s.bundle_items]
        if s.bundle_items is not None
        else None
    )
    bundle_pricing = (
        s.bundle_pricing_data.model_dump()
        if s.bundle_pricing_data is not None
        else None
    )
    disc_price = int(s.discounted_price)
    has_season_prefix = item.sid.startswith("dlc-pack-season-")
    season_id = item.sid.removeprefix("dlc-pack-season-") if has_season_prefix else None
    total_song_count = int(getattr(s, "total_song_count", 0) or 0)
    return {
        "item": {
            "sid": item.sid,
            "typeString": s.type_string,
            "typeEnum": int(s.type_enum),
            "hasSeasonPackSidPrefix": has_season_prefix,
            "seasonId": season_id,
            "totalSongCount": total_song_count,
            "bundleItems": bundle_items,
            "className": "Item",
            "objectId": s.object_id,
            "createdAt": s.created_at,
            "updatedAt": s.updated_at,
            "acl": s.acl,
        },
        "basePrice": int(s.base_price),
        "discountedPrice": disc_price,
        "discountEndTime": s.discount_end_time,
        "bundlePricingData": bundle_pricing,
        "seasonPackPricingData": None,
        "isRetired": bool(s.is_retired),
        "retireTimeOrNull": s.retire_time_or_null,
        "hasDiscount": disc_price >= 0,
        "currentPrice": disc_price if disc_price >= 0 else int(s.base_price),
        "isDiscountEnded": disc_price < 0,
        "discountLocalEndTime": s.discount_local_end_time,
    }


class ResourceRegistry:
    """Read-only resource registry with mtime-based hot caching and O(1) lookup indexes."""

    def __init__(
        self,
        resources_dir: Path | None = None,
        *,
        icons_dirs: list[Path] | None = None,
    ) -> None:
        self.resources_dir = (resources_dir or DEFAULT_RESOURCES_DIR).resolve()
        default_icons = DEFAULT_ICONS_DIR.resolve()
        if icons_dirs is not None:
            self.icon_roots = list(dict.fromkeys([*(p.resolve() for p in icons_dirs), default_icons]))
        else:
            self.icon_roots = [default_icons]

        self._lock = threading.Lock()
        self._file_cache: dict[str, tuple[tuple[str, int, int], Any]] = {}
        self._items_index_fp: tuple[str, int, int] | None = None
        self._items_by_sid: dict[str, CatalogItemResource] = {}
        self._shop_items: list[CatalogItemResource] = []
        self._pack_candidates: list[CatalogItemResource] = []
        self._events_index_fp: tuple[str, int, int] | None = None
        self._events_by_id: dict[str, EventPresetDef] = {}
        self._icon_index_ttl_sec = 60.0
        self._icon_index: frozenset[str] | None = None
        self._icon_index_ts = 0.0
        self._icon_index_version = 0

    def resolve_resource_path(self, rel_path: str) -> Path:
        primary = (self.resources_dir / rel_path).resolve()
        if primary.is_file():
            return primary
        fallback = (DEFAULT_RESOURCES_DIR / rel_path).resolve()
        if fallback.is_file():
            return fallback
        raise FileNotFoundError(f"Resource file not found: {rel_path} (searched {self.resources_dir})")

    @staticmethod
    def _stat_fp(path: Path) -> tuple[str, int, int]:
        st = path.stat()
        return (str(path), st.st_mtime_ns, st.st_size)

    def _load_cached(self, rel_path: str, loader: Callable[[Path], T]) -> tuple[tuple[str, int, int], T]:
        path = self.resolve_resource_path(rel_path)
        fp = self._stat_fp(path)
        with self._lock:
            cached = self._file_cache.get(rel_path)
            if cached is not None and cached[0] == fp:
                return fp, cached[1]
        loaded = loader(path)
        with self._lock:
            self._file_cache[rel_path] = (fp, loaded)
        return fp, loaded

    def _load_json_model(self, rel_path: str, model_cls: type[T]) -> tuple[tuple[str, int, int], T]:
        return self._load_cached(
            rel_path,
            lambda p: model_cls.model_validate(json.loads(p.read_text(encoding="utf-8"))),  # type: ignore[attr-defined]
        )

    def invalidate_caches(self) -> None:
        with self._lock:
            self._file_cache.clear()
            self._items_index_fp = None
            self._items_by_sid = {}
            self._shop_items = []
            self._pack_candidates = []
            self._events_index_fp = None
            self._events_by_id = {}
            self._icon_index = None
            self._icon_index_ts = 0.0

    @property
    def profile(self) -> GameProfileResource:
        return self._load_json_model("game_profile.json", GameProfileResource)[1]

    def _ensure_items_loaded(self) -> ItemsCatalogResource:
        fp, catalog = self._load_json_model("catalog/items.json", ItemsCatalogResource)
        with self._lock:
            if self._items_index_fp == fp:
                return catalog
            by_sid: dict[str, CatalogItemResource] = {}
            shop_items: list[CatalogItemResource] = []
            pack_candidates: list[CatalogItemResource] = []
            for item in catalog.items:
                by_sid[item.sid] = item
                if item.shop is not None:
                    shop_items.append(item)
                if item.is_pack_key_candidate:
                    pack_candidates.append(item)
            shop_items.sort(key=lambda x: int(x.shop.sort_order if x.shop else 0))
            self._items_by_sid = by_sid
            self._shop_items = shop_items
            self._pack_candidates = pack_candidates
            self._items_index_fp = fp
            return catalog

    def list_items(self) -> list[CatalogItemResource]:
        return list(self._ensure_items_loaded().items)

    def get_item(self, sid: str) -> CatalogItemResource | None:
        self._ensure_items_loaded()
        with self._lock:
            return self._items_by_sid.get(sid)

    def list_shop_items(self) -> list[CatalogItemResource]:
        self._ensure_items_loaded()
        with self._lock:
            return list(self._shop_items)

    def list_shop_listings(self) -> list[dict[str, Any]]:
        listings: list[dict[str, Any]] = []
        for item in self.list_shop_items():
            entry = item_to_shop_listing_dict(item)
            if entry is not None:
                listings.append(entry)
        return listings

    def list_pack_candidates(self) -> list[CatalogItemResource]:
        self._ensure_items_loaded()
        with self._lock:
            return list(self._pack_candidates)

    def extract_character_short_id(self, item_sid: str) -> str | None:
        """Return character short_id if `item_sid` is a character pack/item, otherwise None."""
        item = self.get_item(item_sid)
        is_char = (item is not None and item.category == "character") or (
            self.profile.classify_pack_sid(item_sid) == "character"
        )
        if not is_char:
            return None
        for rule in self.profile.pack_rules.prefix_categories:
            if rule.category == "character" and item_sid.startswith(rule.prefix):
                return item_sid[len(rule.prefix) :]
        for prefix in self.profile.pack_rules.slug_strip_prefixes:
            if item_sid.startswith(prefix):
                return item_sid[len(prefix) :]
        return item_sid.removeprefix("character_")

    @property
    def collectables(self) -> CollectablesCatalogResource:
        return self._load_json_model("catalog/collectables.json", CollectablesCatalogResource)[1]

    def collectables_fp(self) -> tuple[str, int, int]:
        return self._load_json_model("catalog/collectables.json", CollectablesCatalogResource)[0]

    def _ensure_events_loaded(self) -> EventsCatalogResource:
        fp, catalog = self._load_json_model("catalog/events.json", EventsCatalogResource)
        with self._lock:
            if self._events_index_fp == fp:
                return catalog
            self._events_by_id = {ev.id: ev for ev in catalog.events}
            self._events_index_fp = fp
            return catalog

    def list_events(self) -> list[EventPresetDef]:
        return list(self._ensure_events_loaded().events)

    def get_event(self, event_id: str) -> EventPresetDef | None:
        self._ensure_events_loaded()
        with self._lock:
            return self._events_by_id.get(event_id)

    @property
    def seasons(self) -> dict[str, SeasonPresetDef]:
        return dict(self._load_json_model("catalog/seasons.json", SeasonsCatalogResource)[1].seasons)

    @property
    def xdg_presets(self) -> XdgPresetsResource:
        return self._load_json_model("sdk/xdg_presets.json", XdgPresetsResource)[1]

    @property
    def tapsdk_presets(self) -> TapSdkPresetsResource:
        return self._load_json_model("sdk/tapsdk_presets.json", TapSdkPresetsResource)[1]

    @property
    def billboard_presets(self) -> BillboardPresetsResource:
        return self._load_json_model("sdk/billboard_presets.json", BillboardPresetsResource)[1]

    def render_user_init(self, *, display_name: str, friend_cap: int) -> dict[str, Any]:
        tpl = self._load_json_model("templates/user_init.json", UserInitTemplate)[1]
        data = tpl.model_dump()
        ps = copy.deepcopy(data.get("private_social_data") or {})
        ps["FriendCap"] = max(1, int(friend_cap))
        ud = ps.setdefault("UserData", {})
        ud["DisplayName"] = display_name
        data["private_social_data"] = ps
        return data

    def render_default_cloud_save(
        self,
        *,
        display_name: str,
        client_version: str,
        utc_now_dotnet: str,
    ) -> dict[str, Any]:
        tpl = self._load_json_model("templates/cloud_save_init.json", CloudSaveInitTemplate)[1]
        raw = _replace_placeholders(
            tpl.model_dump(),
            {
                "__UTC_NOW_DOTNET__": utc_now_dotnet,
                "__CLIENT_VERSION__": client_version,
            },
        )
        inner = ((raw.get("data") or {}).get("data")) or {}
        if isinstance(inner, dict):
            inner.setdefault("profile", {})["DisplayName"] = display_name
        return raw

    def render_default_event_save(self, event_type: str, *, server_now_dotnet: str) -> dict[str, Any]:
        tpl = self._load_json_model("templates/event_saves.json", EventSavesTemplate)[1]
        raw_map = tpl.event_types
        selected = raw_map.get(event_type) or raw_map.get("default") or {}
        return _replace_placeholders(copy.deepcopy(selected), {"__SERVER_NOW_DOTNET__": server_now_dotnet})

    def render_default_season_save(self, *, utc_now_dotnet: str) -> dict[str, Any]:
        tpl = self._load_json_model("templates/event_saves.json", EventSavesTemplate)[1]
        return _replace_placeholders(copy.deepcopy(tpl.season_save), {"__UTC_NOW_DOTNET__": utc_now_dotnet})

    def render_billboard_html(self, *, safe_client_id: str, payload_json: str) -> str:
        _, html_tpl = self._load_cached(
            "templates/billboard_webapp.html",
            lambda p: p.read_text(encoding="utf-8"),
        )
        return (
            html_tpl
            .replace("__SAFE_CLIENT_ID__", safe_client_id)
            .replace("__PAYLOAD_JSON__", payload_json)
        )

    def get_icon_rel_set(self) -> tuple[frozenset[str], int]:
        now = time.monotonic()
        with self._lock:
            if self._icon_index is not None and (now - self._icon_index_ts) < self._icon_index_ttl_sec:
                return self._icon_index, self._icon_index_version

        found: set[str] = set()
        for root in self.icon_roots:
            if not root.is_dir():
                continue
            root_str = str(root)
            for dirpath, _, filenames in os.walk(root_str):
                rel_dir = os.path.relpath(dirpath, root_str).replace("\\", "/")
                if rel_dir == ".":
                    for fn in filenames:
                        found.add(fn)
                else:
                    prefix = f"{rel_dir}/"
                    for fn in filenames:
                        found.add(prefix + fn)

        frozen = frozenset(found)
        with self._lock:
            if self._icon_index != frozen:
                self._icon_index_version += 1
            self._icon_index = frozen
            self._icon_index_ts = time.monotonic()
            return self._icon_index, self._icon_index_version

    def resolve_icon_url(
        self,
        rel_icon: Any,
        *,
        icon_set: frozenset[str] | None = None,
    ) -> str | None:
        if not isinstance(rel_icon, str):
            return None
        clean = rel_icon.strip().lstrip("/").replace("\\", "/")
        if not clean:
            return None
        resolved_set = icon_set if icon_set is not None else self.get_icon_rel_set()[0]
        if clean in resolved_set:
            return f"/admin/icons/{clean}"
        return None


_default_lock = threading.Lock()
_default_registry: ResourceRegistry | None = None


def load_default_registry() -> ResourceRegistry:
    global _default_registry
    with _default_lock:
        if _default_registry is None:
            _default_registry = ResourceRegistry()
        return _default_registry
