from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass
import threading
from typing import Any, Iterable

from app.core.clock import format_lc_iso

_DIAGNOSTIC_HEADERS = frozenset(
    {
        "host",
        "content-type",
        "user-agent",
        "x-lc-id",
        "x-xdg-app-id",
        "referer",
    }
)


def summarize_diagnostic_headers(raw_headers: Iterable[tuple[bytes | str, bytes | str]]) -> str:
    """Extract non-sensitive request headers useful for protocol identification."""
    parts: list[str] = []
    for k, v in raw_headers:
        key = (k.decode("latin-1") if isinstance(k, bytes) else str(k)).lower().strip()
        if key not in _DIAGNOSTIC_HEADERS:
            continue
        val = (v.decode("latin-1") if isinstance(v, bytes) else str(v)).strip()
        if val:
            parts.append(f"{key}: {val}")
    return "; ".join(parts)[:512]


def preview_body_bytes(raw: bytes, limit: int = 1024) -> str:
    """Format a bounded UTF-8 preview or binary summary of an HTTP body."""
    if not raw:
        return ""
    sample = raw[:limit]
    if b"\x00" in sample:
        return f"<binary {len(raw)} bytes>"
    text = sample.decode("utf-8", errors="replace").strip()
    if len(raw) > limit:
        return text + "…"
    return text


@dataclass
class UnmatchedEntry:
    kind: str  # "http" | "cloud_function" | "leancloud_class"
    method: str
    target_host: str
    path_or_func: str
    query_or_keys: str
    hit_count: int
    first_seen: str
    last_seen: str
    sample_body: str = ""
    sample_headers: str = ""


class UnmatchedRequestTracker:
    """Bounded in-memory ring buffer capturing unimplemented endpoints/RPCs for future version discovery."""

    def __init__(self, maxlen: int = 100) -> None:
        self._lock = threading.Lock()
        self._entries: deque[UnmatchedEntry] = deque(maxlen=maxlen)

    def record(
        self,
        *,
        kind: str,
        method: str,
        target_host: str,
        path_or_func: str,
        query_or_keys: str = "",
        sample_body: str = "",
        sample_headers: str = "",
    ) -> None:
        now = format_lc_iso()
        clean_host = (target_host or "-").strip() or "-"
        clean_method = (method or "GET").upper()
        clean_path = (path_or_func or "/").strip() or "/"
        clean_q = (query_or_keys or "").strip()[:300]
        clean_body = (sample_body or "").strip()[:1024]
        clean_headers = (sample_headers or "").strip()[:512]

        with self._lock:
            for idx, item in enumerate(self._entries):
                if (
                    item.kind == kind
                    and item.method == clean_method
                    and item.target_host == clean_host
                    and item.path_or_func == clean_path
                ):
                    item.hit_count += 1
                    item.last_seen = now
                    if clean_q:
                        item.query_or_keys = clean_q
                    if clean_body:
                        item.sample_body = clean_body
                    if clean_headers:
                        item.sample_headers = clean_headers
                    del self._entries[idx]
                    self._entries.appendleft(item)
                    return

            self._entries.appendleft(
                UnmatchedEntry(
                    kind=kind,
                    method=clean_method,
                    target_host=clean_host,
                    path_or_func=clean_path,
                    query_or_keys=clean_q,
                    hit_count=1,
                    first_seen=now,
                    last_seen=now,
                    sample_body=clean_body,
                    sample_headers=clean_headers,
                )
            )

    def list_entries(self) -> list[dict[str, Any]]:
        with self._lock:
            return [asdict(item) for item in self._entries]

    def clear(self) -> int:
        with self._lock:
            count = len(self._entries)
            self._entries.clear()
            return count
