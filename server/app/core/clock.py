from __future__ import annotations

import copy
import re
from datetime import datetime, timedelta, timezone
from typing import Any

_FRAC_RE = re.compile(r"\.(\d+)")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_lc_iso(dt: datetime | None = None) -> str:
    """Format UTC timestamp in LeanCloud millisecond ISO-8601 format."""
    target = (dt or utc_now()).astimezone(timezone.utc)
    return target.strftime("%Y-%m-%dT%H:%M:%S.") + f"{target.microsecond // 1000:03d}Z"


def format_dotnet_iso(dt: datetime | None = None, utc: bool = True) -> str:
    """Format timestamp with 7 fractional digits matching .NET DateTime JSON format."""
    target = dt or utc_now()
    if utc:
        target = target.astimezone(timezone.utc)
        return target.strftime("%Y-%m-%dT%H:%M:%S.") + f"{target.microsecond * 10:07d}Z"
    local_dt = target.astimezone()
    return local_dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{local_dt.microsecond * 10:07d}"


def parse_iso_utc(raw: Any) -> datetime | None:
    """Parse ISO-8601 strings (including .NET 7-digit ticks and trailing Z) to UTC datetime."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text or text.startswith(("0001-01-01", "9999-12-31")):
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    text = _FRAC_RE.sub(lambda m: "." + m.group(1)[:6], text, count=1)
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_utc_sec_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def format_local_listing_iso(dt: datetime) -> str:
    return dt.astimezone().isoformat(timespec="seconds")


def get_virtual_clock_config(clock_or_cfg: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize virtual clock configuration dict (accepts either direct clock dict or legacy wrapper)."""
    if isinstance(clock_or_cfg, dict) and "virtualClock" in clock_or_cfg:
        raw = clock_or_cfg.get("virtualClock")
    else:
        raw = clock_or_cfg
    vc = raw if isinstance(raw, dict) else {}
    mode = str(vc.get("mode") or "realtime").lower()
    if mode not in ("realtime", "offset", "loop"):
        mode = "realtime"
    return {
        "mode": mode,
        "offsetSeconds": int(vc.get("offsetSeconds") or 0),
        "anchorEventId": vc.get("anchorEventId"),
        "loopStartUtc": vc.get("loopStartUtc"),
        "loopEndUtc": vc.get("loopEndUtc"),
        "loopAnchorRealUtc": vc.get("loopAnchorRealUtc"),
    }


def compute_loop_window_for_event(start_ts: int, end_ts: int) -> tuple[int, int]:
    """Compute a safe looping window [loop_start_ts, loop_end_ts] inside an event's active period."""
    duration = end_ts - start_ts
    if duration > 3 * 86400:
        return start_ts + 3600, end_ts - 86400
    if duration > 4 * 3600:
        return start_ts + 3600, end_ts - 3600
    return start_ts, max(start_ts + 3600, end_ts)


def get_loop_runtime_state(
    clock_or_cfg: dict[str, Any] | None,
    *,
    real_now: datetime | None = None,
) -> dict[str, Any]:
    """Return active loop metadata (span, cycle index, next reset real UTC) when mode == 'loop'."""
    base = (real_now or utc_now()).astimezone(timezone.utc)
    vc = get_virtual_clock_config(clock_or_cfg)
    if vc["mode"] != "loop":
        return {
            "active": False,
            "span_seconds": 0,
            "cycle_count": 0,
            "next_reset_real_utc": None,
        }
    start_dt = parse_iso_utc(vc.get("loopStartUtc"))
    end_dt = parse_iso_utc(vc.get("loopEndUtc"))
    if start_dt is None or end_dt is None:
        return {
            "active": False,
            "span_seconds": 0,
            "cycle_count": 0,
            "next_reset_real_utc": None,
        }
    span_sec = (end_dt - start_dt).total_seconds()
    if span_sec < 60:
        return {
            "active": False,
            "span_seconds": 0,
            "cycle_count": 0,
            "next_reset_real_utc": None,
        }
    anchor_dt = parse_iso_utc(vc.get("loopAnchorRealUtc")) or base
    elapsed_sec = (base - anchor_dt).total_seconds()
    pos_sec = elapsed_sec % span_sec
    remaining_sec = span_sec - pos_sec
    cycle_index = int(elapsed_sec // span_sec) + 1 if elapsed_sec >= 0 else 1
    next_reset = base + timedelta(seconds=remaining_sec)
    return {
        "active": True,
        "span_seconds": int(round(span_sec)),
        "cycle_count": cycle_index,
        "next_reset_real_utc": format_utc_sec_iso(next_reset),
    }


def resolve_server_utc_now(
    clock_or_cfg: dict[str, Any] | None,
    *,
    real_now: datetime | None = None,
) -> datetime:
    """Resolve effective server UTC time according to virtual clock config."""
    base = (real_now or utc_now()).astimezone(timezone.utc)
    vc = get_virtual_clock_config(clock_or_cfg)
    mode = vc["mode"]
    if mode == "offset":
        return base + timedelta(seconds=int(vc.get("offsetSeconds") or 0))
    if mode == "loop":
        start_dt = parse_iso_utc(vc.get("loopStartUtc"))
        end_dt = parse_iso_utc(vc.get("loopEndUtc"))
        if start_dt is not None and end_dt is not None:
            span_sec = (end_dt - start_dt).total_seconds()
            if span_sec >= 60:
                anchor_dt = parse_iso_utc(vc.get("loopAnchorRealUtc")) or base
                elapsed_sec = (base - anchor_dt).total_seconds()
                pos_sec = elapsed_sec % span_sec
                return start_dt + timedelta(seconds=pos_sec)
        if vc.get("offsetSeconds"):
            return base + timedelta(seconds=int(vc["offsetSeconds"]))
    return base


def calculate_season_pack_ratio_price(
    schedule_price: int,
    total_songs: int,
    owned_songs: int,
) -> int:
    """Compute SeasonPack pro-rata price (ceil to nearest 10) matching client SeasonPackPricingData."""
    if schedule_price < 1 or total_songs < 1:
        return 0
    owned = max(0, min(int(owned_songs), int(total_songs)))
    if owned == 0:
        return int(schedule_price)
    unowned = int(total_songs) - owned
    if unowned < 1:
        return 0
    ratio_ceil10 = ((unowned * int(schedule_price) + int(total_songs) * 10 - 1) // (int(total_songs) * 10)) * 10
    return min(int(schedule_price), ratio_ceil10)


def evaluate_listing_at_time(listing: dict[str, Any], now_utc: datetime) -> dict[str, Any]:
    """Return a copy of an ItemListingData entry with discount status evaluated at `now_utc`."""
    out = copy.deepcopy(listing)
    base_price = int(out.get("basePrice", 0))
    disc_price = int(out.get("discountedPrice", -1))
    disc_end_raw = out.get("discountEndTime")

    if disc_price < 0:
        out["hasDiscount"] = False
        out["isDiscountEnded"] = True
        out["currentPrice"] = base_price
        return out

    if isinstance(disc_end_raw, str) and disc_end_raw.strip().startswith("9999-12-31"):
        ended = False
    elif disc_end_raw:
        end_dt = parse_iso_utc(disc_end_raw)
        ended = (now_utc >= end_dt) if end_dt is not None else False
    else:
        ended = False

    out["hasDiscount"] = not ended
    out["isDiscountEnded"] = ended
    out["currentPrice"] = base_price if ended else disc_price
    return out
