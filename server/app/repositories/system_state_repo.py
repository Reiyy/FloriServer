from __future__ import annotations

import json
import secrets
from typing import Any

from app.core.clock import format_lc_iso
from app.core.database import Database


class SystemStateRepository:
    """Persistence for server system runtime state (active save selection, strict session policy)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get_value(self, key: str, default: Any = None) -> Any:
        with self.db.session() as conn:
            row = conn.execute("SELECT value_json FROM system_state WHERE key = ?", (key,)).fetchone()
            return json.loads(row["value_json"]) if row else default

    def set_value(self, key: str, value: Any) -> None:
        with self.db.session() as conn:
            conn.execute(
                """
                INSERT INTO system_state (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, json.dumps(value, ensure_ascii=False), format_lc_iso()),
            )

    @staticmethod
    def _parse_valid_secret(row: Any) -> str | None:
        if row is None:
            return None
        try:
            existing = json.loads(row["value_json"])
            if isinstance(existing, str) and len(existing) == 64:
                bytes.fromhex(existing)
                return existing
        except (ValueError, TypeError):
            return None
        return None

    def get_or_create_admin_session_secret(self) -> str:
        with self.db.session() as conn:
            row = conn.execute(
                "SELECT value_json FROM system_state WHERE key = 'admin_session_secret'"
            ).fetchone()
            existing = self._parse_valid_secret(row)
            if existing is not None:
                return existing

        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT value_json FROM system_state WHERE key = 'admin_session_secret'"
            ).fetchone()
            existing = self._parse_valid_secret(row)
            if existing is not None:
                return existing

            fresh = secrets.token_hex(32)
            conn.execute(
                """
                INSERT INTO system_state (key, value_json, updated_at)
                VALUES ('admin_session_secret', ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (json.dumps(fresh), format_lc_iso()),
            )
            return fresh

    def get_active_save_id(self) -> str | None:
        val = self.get_value("active_save_id")
        return str(val) if isinstance(val, str) and val else None

    def set_active_save_id(self, object_id: str) -> None:
        self.set_value("active_save_id", object_id)

    def is_strict_active_save_session(self) -> bool:
        return bool(self.get_value("strict_active_save_session", False))

    def set_strict_active_save_session(self, enabled: bool) -> bool:
        self.set_value("strict_active_save_session", bool(enabled))
        return self.is_strict_active_save_session()
