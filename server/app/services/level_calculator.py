from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.resources.registry import ResourceRegistry, load_default_registry
from app.resources.schemas import LevelCurveProfile


@dataclass(frozen=True)
class LevelProgress:
    """Computed player level breakdown matching GW.PlayerLevel.LevelData."""

    level: int
    accum_xp: int
    local_xp: int
    total_xp_to_next_level: int
    remaining_xp_to_next_level: int


def get_level_curve_dict(resources: ResourceRegistry | None = None) -> dict[str, Any]:
    """Return the active level XP curve from game_profile.json for frontend consumption."""
    curve = (resources or load_default_registry()).profile.level_curve
    return {
        "xp_to_next_defined": list(curve.xp_to_next_defined),
        "xp_after_defined": int(curve.xp_after_defined),
    }


def xp_to_next_level(level: int, curve: LevelCurveProfile | None = None) -> int:
    active_curve = curve or load_default_registry().profile.level_curve
    defined = active_curve.xp_to_next_defined
    if level <= 0:
        return defined[1]
    if level < len(defined):
        return defined[level]
    return active_curve.xp_after_defined


def accum_xp_to_level_progress(accum_xp: int, curve: LevelCurveProfile | None = None) -> LevelProgress:
    active_curve = curve or load_default_registry().profile.level_curve
    safe_xp = max(0, int(accum_xp))
    remaining = safe_xp
    level = 1
    while True:
        needed = xp_to_next_level(level, active_curve)
        if remaining < needed:
            return LevelProgress(
                level=level,
                accum_xp=safe_xp,
                local_xp=remaining,
                total_xp_to_next_level=needed,
                remaining_xp_to_next_level=needed - remaining,
            )
        remaining -= needed
        level += 1


def accum_xp_to_level(accum_xp: int, curve: LevelCurveProfile | None = None) -> int:
    return accum_xp_to_level_progress(accum_xp, curve).level


def level_to_accum_xp(level: int, local_xp: int = 0, curve: LevelCurveProfile | None = None) -> int:
    active_curve = curve or load_default_registry().profile.level_curve
    safe_level = max(1, int(level))
    total = 0
    for cur in range(1, safe_level):
        total += xp_to_next_level(cur, active_curve)
    if local_xp > 0:
        cap = max(0, xp_to_next_level(safe_level, active_curve) - 1)
        total += min(int(local_xp), cap)
    return total
