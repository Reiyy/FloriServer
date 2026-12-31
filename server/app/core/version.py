from __future__ import annotations

import re

_VERSION_RE = re.compile(r"^[vV]?(\d+(?:\.\d+)*)(?:[-+].+)?$")


def parse_version_tuple(raw: str | None) -> tuple[int, ...] | None:
    """Parse dotted version string (e.g. '3.1.0') into an integer tuple."""
    if raw is None:
        return None
    match = _VERSION_RE.match(str(raw).strip())
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def compare_version_tuples(left: tuple[int, ...], right: tuple[int, ...]) -> int:
    """Compare two version tuples with zero right-padding (-1, 0, or 1)."""
    max_len = max(len(left), len(right))
    padded_left = left + (0,) * (max_len - len(left))
    padded_right = right + (0,) * (max_len - len(right))
    if padded_left < padded_right:
        return -1
    if padded_left > padded_right:
        return 1
    return 0


def compare_versions(left: str | None, right: str | None) -> int | None:
    """Compare two version strings; return None if either cannot be parsed."""
    left_t = parse_version_tuple(left)
    right_t = parse_version_tuple(right)
    if left_t is None or right_t is None:
        return None
    return compare_version_tuples(left_t, right_t)
