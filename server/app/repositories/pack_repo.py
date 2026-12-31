from __future__ import annotations

import sqlite3
from typing import Any

from app.core.database import Database
from app.core.clock import format_lc_iso


class PackRepository:
    """Persistence for server-wide pack catalog and decrypted 32-byte raw source keys."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "item_sid": row["item_sid"],
            "name": row["name"],
            "category": row["category"],
            "raw_key_b64": row["raw_key_b64"],
            "key_sha256": row["key_sha256"],
            "price": int(row["price"]),
            "sort_order": int(row["sort_order"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def count(self) -> int:
        with self.db.session() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM server_packs").fetchone()[0])

    def list_all(self) -> list[dict[str, Any]]:
        with self.db.session() as conn:
            rows = conn.execute(
                "SELECT * FROM server_packs ORDER BY sort_order ASC, item_sid ASC"
            ).fetchall()
            return [self._row_to_dict(r) for r in rows]

    def get_by_sid(self, item_sid: str) -> dict[str, Any] | None:
        with self.db.session() as conn:
            row = conn.execute("SELECT * FROM server_packs WHERE item_sid = ?", (item_sid,)).fetchone()
            return self._row_to_dict(row) if row else None

    def get_many_by_sids(self, item_sids: list[str]) -> dict[str, dict[str, Any]]:
        if not item_sids:
            return {}
        placeholders = ",".join("?" for _ in item_sids)
        with self.db.session() as conn:
            rows = conn.execute(
                f"SELECT * FROM server_packs WHERE item_sid IN ({placeholders})",
                tuple(item_sids),
            ).fetchall()
            return {r["item_sid"]: self._row_to_dict(r) for r in rows}

    def upsert_pack(self, pack: dict[str, Any]) -> dict[str, Any]:
        now = format_lc_iso()
        with self.db.session() as conn:
            existing = conn.execute(
                "SELECT sort_order, created_at FROM server_packs WHERE item_sid = ?",
                (pack["item_sid"],),
            ).fetchone()
            if existing is not None:
                sort_order = int(pack.get("sort_order", existing["sort_order"]))
                created_at = str(pack.get("created_at") or existing["created_at"])
            else:
                if "sort_order" in pack and pack["sort_order"] is not None:
                    sort_order = int(pack["sort_order"])
                else:
                    max_row = conn.execute("SELECT COALESCE(MAX(sort_order), -1) FROM server_packs").fetchone()
                    sort_order = int(max_row[0]) + 1
                created_at = str(pack.get("created_at") or now)

            updated_at = str(pack.get("updated_at") or now)
            conn.execute(
                """
                INSERT INTO server_packs (
                    item_sid, name, category, raw_key_b64, key_sha256,
                    source_object_id, price, sort_order, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, '', ?, ?, ?, ?)
                ON CONFLICT(item_sid) DO UPDATE SET
                    name = excluded.name,
                    category = excluded.category,
                    raw_key_b64 = CASE WHEN excluded.raw_key_b64 != '' THEN excluded.raw_key_b64 ELSE server_packs.raw_key_b64 END,
                    key_sha256 = CASE WHEN excluded.key_sha256 != '' THEN excluded.key_sha256 ELSE server_packs.key_sha256 END,
                    source_object_id = '',
                    price = excluded.price,
                    sort_order = excluded.sort_order,
                    updated_at = excluded.updated_at
                """,
                (
                    pack["item_sid"],
                    str(pack.get("name") or pack["item_sid"]),
                    str(pack.get("category") or "pack"),
                    str(pack.get("raw_key_b64") or ""),
                    str(pack.get("key_sha256") or ""),
                    int(pack.get("price") or 0),
                    sort_order,
                    created_at,
                    updated_at,
                ),
            )
        return self.get_by_sid(pack["item_sid"]) or pack

    def replace_raw_key(
        self, item_sid: str, raw_key_b64: str, key_sha256: str
    ) -> dict[str, Any] | None:
        now = format_lc_iso()
        with self.db.session() as conn:
            cur = conn.execute(
                """
                UPDATE server_packs
                SET raw_key_b64 = ?, key_sha256 = ?, source_object_id = '', updated_at = ?
                WHERE item_sid = ?
                """,
                (raw_key_b64, key_sha256, now, item_sid),
            )
            if cur.rowcount == 0:
                return None
        return self.get_by_sid(item_sid)

    def delete_pack(self, item_sid: str) -> bool:
        with self.db.session() as conn:
            cur = conn.execute("DELETE FROM server_packs WHERE item_sid = ?", (item_sid,))
            return cur.rowcount > 0
