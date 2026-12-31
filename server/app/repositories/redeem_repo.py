from __future__ import annotations

import json
from typing import Any

from app.core.clock import format_lc_iso
from app.core.database import Database


class RedeemRepository:
    """Persistence for redeem codes and per-user redemption claim history."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get_redeem_code(self, code: str) -> dict[str, Any] | None:
        with self.db.session() as conn:
            row = conn.execute("SELECT * FROM redeem_codes WHERE code = ?", (code,)).fetchone()
            if not row:
                return None
            return {
                "code": row["code"],
                "rewards": json.loads(row["rewards_json"]),
                "max_uses": row["max_uses"],
                "used_count": row["used_count"],
                "expires_at": row["expires_at"],
                "enabled": bool(row["enabled"]),
            }

    def list_redeem_codes(self) -> list[dict[str, Any]]:
        with self.db.session() as conn:
            rows = conn.execute("SELECT * FROM redeem_codes ORDER BY code ASC").fetchall()
            return [
                {
                    "code": r["code"],
                    "rewards": json.loads(r["rewards_json"]),
                    "max_uses": r["max_uses"],
                    "used_count": r["used_count"],
                    "expires_at": r["expires_at"],
                    "enabled": bool(r["enabled"]),
                }
                for r in rows
            ]

    def upsert_redeem_code(
        self,
        code: str,
        rewards: list[dict[str, Any]],
        max_uses: int = 1,
        expires_at: str | None = None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        with self.db.session() as conn:
            conn.execute(
                """
                INSERT INTO redeem_codes (code, rewards_json, max_uses, expires_at, enabled)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(code) DO UPDATE SET
                    rewards_json = excluded.rewards_json,
                    max_uses = excluded.max_uses,
                    expires_at = excluded.expires_at,
                    enabled = excluded.enabled
                """,
                (code, json.dumps(rewards, ensure_ascii=False), max_uses, expires_at, int(enabled)),
            )
        return self.get_redeem_code(code) or {}

    def delete_redeem_code(self, code: str) -> bool:
        with self.db.session() as conn:
            cur = conn.execute("DELETE FROM redeem_codes WHERE code = ?", (code,))
            return cur.rowcount > 0

    def has_user_claimed_code(self, user_id: str, code: str) -> bool:
        with self.db.session() as conn:
            row = conn.execute(
                "SELECT 1 FROM redeem_claims WHERE user_id = ? AND code = ?",
                (user_id, code),
            ).fetchone()
            return row is not None

    def mark_code_claimed(self, user_id: str, code: str) -> None:
        with self.db.session() as conn:
            conn.execute(
                "INSERT INTO redeem_claims (user_id, code, claimed_at) VALUES (?, ?, ?)",
                (user_id, code, format_lc_iso()),
            )
            conn.execute(
                "UPDATE redeem_codes SET used_count = used_count + 1 WHERE code = ?",
                (code,),
            )
