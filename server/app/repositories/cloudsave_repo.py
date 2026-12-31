from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.core.clock import format_lc_iso
from app.core.database import Database


class CloudSaveRepository:
    """Persistence operations for CloudSave snapshots."""

    def __init__(self, db: Database, default_client_version: str = "2.99.0") -> None:
        self.db = db
        self.default_client_version = default_client_version

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "objectId": row["object_id"],
            "user": {
                "__type": "Pointer",
                "className": "_User",
                "objectId": row["user_id"],
            },
            "cloudSave": json.loads(row["cloud_save_json"]),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def get_by_user_id(self, user_id: str) -> dict[str, Any] | None:
        with self.db.session() as conn:
            row = conn.execute("SELECT * FROM cloud_saves WHERE user_id = ?", (user_id,)).fetchone()
            return self._row_to_dict(row) if row else None

    def get_by_object_id(self, object_id: str) -> dict[str, Any] | None:
        with self.db.session() as conn:
            row = conn.execute("SELECT * FROM cloud_saves WHERE object_id = ?", (object_id,)).fetchone()
            return self._row_to_dict(row) if row else None

    def list_timestamps(self) -> list[tuple[str, str]]:
        """Return lightweight (user_id, updated_at) pairs without loading cloud_save_json blobs."""
        with self.db.session() as conn:
            rows = conn.execute("SELECT user_id, updated_at FROM cloud_saves ORDER BY user_id ASC").fetchall()
            return [(row["user_id"], row["updated_at"]) for row in rows]

    def list_all_by_user(self) -> dict[str, dict[str, Any]]:
        """Load all CloudSave snapshots keyed by user_id in a single query."""
        with self.db.session() as conn:
            rows = conn.execute("SELECT * FROM cloud_saves").fetchall()
            return {row["user_id"]: self._row_to_dict(row) for row in rows}

    def upsert(
        self,
        object_id: str,
        user_id: str,
        cloud_save: dict[str, Any],
        created_at: str | None = None,
        updated_at: str | None = None,
    ) -> dict[str, Any]:
        now = format_lc_iso()
        c_at = created_at or now
        u_at = updated_at or now
        counter = int(cloud_save.get("CloudSaveCounter", 0) or 0)
        client_ver = str(cloud_save.get("ClientVersion") or self.default_client_version)
        device_model = str(cloud_save.get("DeviceModel", "") or "")
        utc_mod = cloud_save.get("UTCLastModified", {})
        utc_mod_iso = utc_mod.get("iso", now) if isinstance(utc_mod, dict) else str(utc_mod or now)

        with self.db.session() as conn:
            conn.execute(
                """
                INSERT INTO cloud_saves (
                    object_id, user_id, cloud_save_json, cloud_save_counter,
                    client_version, device_model, utc_last_modified, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    cloud_save_json = excluded.cloud_save_json,
                    cloud_save_counter = excluded.cloud_save_counter,
                    client_version = excluded.client_version,
                    device_model = excluded.device_model,
                    utc_last_modified = excluded.utc_last_modified,
                    updated_at = excluded.updated_at
                """,
                (
                    object_id,
                    user_id,
                    json.dumps(cloud_save, ensure_ascii=False),
                    counter,
                    client_ver,
                    device_model,
                    utc_mod_iso,
                    c_at,
                    u_at,
                ),
            )
        return self.get_by_user_id(user_id) or {}
