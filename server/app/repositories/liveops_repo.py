from __future__ import annotations

import json
from typing import Any

from app.core.clock import format_lc_iso
from app.core.database import Database


class LiveOpsRepository:
    """Persistence for dynamic shop overrides, virtual clock, season multiplier, notices, and config overrides."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def has_state(self, key: str) -> bool:
        with self.db.session() as conn:
            row = conn.execute("SELECT 1 FROM liveops_state WHERE key = ?", (key,)).fetchone()
            return row is not None

    def get_state(self, key: str, default: Any = None) -> Any:
        with self.db.session() as conn:
            row = conn.execute("SELECT value_json FROM liveops_state WHERE key = ?", (key,)).fetchone()
            return json.loads(row["value_json"]) if row else default

    def get_state_entry(self, key: str) -> tuple[bool, Any]:
        with self.db.session() as conn:
            row = conn.execute("SELECT value_json FROM liveops_state WHERE key = ?", (key,)).fetchone()
            if row is None:
                return False, None
            return True, json.loads(row["value_json"])

    def set_state(self, key: str, value: Any) -> None:
        with self.db.session() as conn:
            conn.execute(
                """
                INSERT INTO liveops_state (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, json.dumps(value, ensure_ascii=False), format_lc_iso()),
            )

    def delete_state(self, key: str) -> bool:
        with self.db.session() as conn:
            cur = conn.execute("DELETE FROM liveops_state WHERE key = ?", (key,))
            return cur.rowcount > 0

    def get_virtual_clock(self) -> dict[str, Any]:
        val = self.get_state("virtual_clock")
        return val if isinstance(val, dict) else {"mode": "realtime", "offsetSeconds": 0}

    def set_virtual_clock(self, clock: dict[str, Any]) -> None:
        self.set_state("virtual_clock", clock)

    def get_season_multiplier(self) -> tuple[bool, dict[str, Any] | None]:
        exists, val = self.get_state_entry("season_multiplier")
        if not exists:
            return False, None
        return True, (val if isinstance(val, dict) else None)

    def set_season_multiplier(self, multiplier: dict[str, Any] | None) -> None:
        self.set_state("season_multiplier", multiplier)

    def get_season_meta(self) -> dict[str, Any]:
        val = self.get_state("season_meta")
        return val if isinstance(val, dict) else {}

    def set_season_meta(self, meta: dict[str, Any]) -> None:
        self.set_state("season_meta", meta)

    def get_billboard_notices(self) -> dict[str, Any] | None:
        val = self.get_state("billboard_notices")
        return val if isinstance(val, dict) else None

    def set_billboard_notices(self, payload: dict[str, Any]) -> None:
        self.set_state("billboard_notices", payload)

    def get_config_overrides(self) -> dict[str, Any]:
        val = self.get_state("config_overrides")
        return val if isinstance(val, dict) else {}

    def get_config_override(self, key: str, default: Any = None) -> Any:
        return self.get_config_overrides().get(key, default)

    def set_config_override(self, key: str, value: Any) -> None:
        overrides = self.get_config_overrides()
        overrides[key] = value
        self.set_state("config_overrides", overrides)

    def delete_config_override(self, key: str) -> bool:
        overrides = self.get_config_overrides()
        if key not in overrides:
            return False
        overrides.pop(key, None)
        self.set_state("config_overrides", overrides)
        return True

    def set_config_overrides_map(self, overrides: dict[str, Any]) -> None:
        self.set_state("config_overrides", dict(overrides))

    def count_shop_overrides(self) -> int:
        with self.db.session() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM shop_overrides").fetchone()[0])

    def get_shop_overrides(self) -> dict[str, dict[str, Any]]:
        with self.db.session() as conn:
            rows = conn.execute(
                "SELECT sid, override_json FROM shop_overrides ORDER BY sort_order ASC, sid ASC"
            ).fetchall()
            return {str(r["sid"]): json.loads(r["override_json"]) for r in rows}

    def get_shop_override(self, sid: str) -> dict[str, Any] | None:
        with self.db.session() as conn:
            row = conn.execute("SELECT override_json FROM shop_overrides WHERE sid = ?", (sid,)).fetchone()
            return json.loads(row["override_json"]) if row else None

    def upsert_shop_override(
        self, sid: str, listing_override: dict[str, Any], *, sort_order: int | None = None
    ) -> None:
        now = format_lc_iso()
        with self.db.session() as conn:
            existing = conn.execute(
                "SELECT sort_order FROM shop_overrides WHERE sid = ?",
                (sid,),
            ).fetchone()
            if sort_order is not None:
                resolved_order = int(sort_order)
            elif existing is not None:
                resolved_order = int(existing["sort_order"])
            else:
                max_row = conn.execute("SELECT COALESCE(MAX(sort_order), 999) FROM shop_overrides").fetchone()
                resolved_order = int(max_row[0]) + 1
            conn.execute(
                """
                INSERT INTO shop_overrides (sid, override_json, sort_order, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(sid) DO UPDATE SET
                    override_json = excluded.override_json,
                    sort_order = excluded.sort_order,
                    updated_at = excluded.updated_at
                """,
                (sid, json.dumps(listing_override, ensure_ascii=False), resolved_order, now),
            )

    def delete_shop_override(self, sid: str) -> bool:
        with self.db.session() as conn:
            cur = conn.execute("DELETE FROM shop_overrides WHERE sid = ?", (sid,))
            return cur.rowcount > 0
