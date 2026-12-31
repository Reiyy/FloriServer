from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

_EXPORTS: dict[str, str] = {
    "CatalogItemResource": "app.resources.schemas",
    "CollectablesCatalogResource": "app.resources.schemas",
    "CryptoProfile": "app.resources.schemas",
    "DEFAULT_ICONS_DIR": "app.resources.registry",
    "DEFAULT_RESOURCES_DIR": "app.resources.registry",
    "DEFAULT_SEEDS_DIR": "app.resources.registry",
    "DEFAULT_TABLES_DIR": "app.resources.registry",
    "DefaultsProfile": "app.resources.schemas",
    "EconomyProfile": "app.resources.schemas",
    "EventPresetDef": "app.resources.schemas",
    "GameProfileResource": "app.resources.schemas",
    "LevelCurveProfile": "app.resources.schemas",
    "LiveOpsDefaultsProfile": "app.resources.schemas",
    "PackRulesProfile": "app.resources.schemas",
    "ResourceRegistry": "app.resources.registry",
    "SeasonPresetDef": "app.resources.schemas",
    "ShopListingDef": "app.resources.schemas",
    "ValidationReport": "app.resources.validator",
    "load_default_registry": "app.resources.registry",
    "validate_resources": "app.resources.validator",
}

__all__ = list(_EXPORTS.keys())

if TYPE_CHECKING:
    from app.resources.registry import (
        DEFAULT_ICONS_DIR,
        DEFAULT_RESOURCES_DIR,
        DEFAULT_SEEDS_DIR,
        DEFAULT_TABLES_DIR,
        ResourceRegistry,
        load_default_registry,
    )
    from app.resources.schemas import (
        CatalogItemResource,
        CollectablesCatalogResource,
        CryptoProfile,
        DefaultsProfile,
        EconomyProfile,
        EventPresetDef,
        GameProfileResource,
        LevelCurveProfile,
        LiveOpsDefaultsProfile,
        PackRulesProfile,
        SeasonPresetDef,
        ShopListingDef,
    )
    from app.resources.validator import ValidationReport, validate_resources


def __getattr__(name: str) -> Any:
    mod_name = _EXPORTS.get(name)
    if mod_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    val = getattr(importlib.import_module(mod_name), name)
    globals()[name] = val
    return val
