from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.core.database import Database
from app.core.clock import format_lc_iso


class UserRepository:
    """Persistence operations for users and their purchased item records."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "object_id": row["object_id"],
            "username": row["username"],
            "short_id": row["short_id"],
            "session_token": row["session_token"],
            "xdg_uid": row["xdg_uid"],
            "display_name": row["display_name"],
            "gem_free": row["gem_free"],
            "gem_paid": row["gem_paid"],
            "friend_cap": row["friend_cap"],
            "filled_survey_count": row["filled_survey_count"],
            "total_online_spent_season_token": row["total_online_spent_season_token"],
            "inventory_sids": json.loads(row["inventory_sids_json"]),
            "season_data": json.loads(row["season_data_json"]),
            "private_social_data": json.loads(row["private_social_json"]),
            "login_record": json.loads(row["login_record_json"]),
            "auth_data": json.loads(row["auth_data_json"]),
            "extra_fields": json.loads(row["extra_fields_json"]),
            "ban_reason": row["ban_reason"],
            "ban_until": row["ban_until"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def count(self) -> int:
        with self.db.session() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])

    def list_all(self) -> list[dict[str, Any]]:
        with self.db.session() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY created_at ASC").fetchall()
            return [self._row_to_dict(r) for r in rows]

    def get_by_object_id(self, object_id: str) -> dict[str, Any] | None:
        with self.db.session() as conn:
            row = conn.execute("SELECT * FROM users WHERE object_id = ?", (object_id,)).fetchone()
            return self._row_to_dict(row) if row else None

    def get_by_session_token(self, session_token: str) -> dict[str, Any] | None:
        with self.db.session() as conn:
            row = conn.execute("SELECT * FROM users WHERE session_token = ?", (session_token,)).fetchone()
            return self._row_to_dict(row) if row else None

    def get_by_short_id(self, short_id: str) -> dict[str, Any] | None:
        with self.db.session() as conn:
            row = conn.execute("SELECT * FROM users WHERE short_id = ?", (short_id,)).fetchone()
            return self._row_to_dict(row) if row else None

    def get_by_xdg_uid(self, xdg_uid: str) -> dict[str, Any] | None:
        with self.db.session() as conn:
            row = conn.execute("SELECT * FROM users WHERE xdg_uid = ?", (xdg_uid,)).fetchone()
            return self._row_to_dict(row) if row else None

    def get_first(self) -> dict[str, Any] | None:
        with self.db.session() as conn:
            row = conn.execute("SELECT * FROM users ORDER BY created_at ASC LIMIT 1").fetchone()
            return self._row_to_dict(row) if row else None

    def upsert_user(self, user: dict[str, Any]) -> dict[str, Any]:
        now = format_lc_iso()
        created_at = user.get("created_at") or now
        updated_at = user.get("updated_at") or now
        with self.db.session() as conn:
            conn.execute(
                """
                INSERT INTO users (
                    object_id, username, short_id, session_token, xdg_uid, display_name,
                    gem_free, gem_paid, friend_cap, filled_survey_count, total_online_spent_season_token,
                    inventory_sids_json, season_data_json, private_social_json, login_record_json,
                    auth_data_json, extra_fields_json, ban_reason, ban_until, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(object_id) DO UPDATE SET
                    username = excluded.username,
                    short_id = excluded.short_id,
                    session_token = excluded.session_token,
                    xdg_uid = excluded.xdg_uid,
                    display_name = excluded.display_name,
                    gem_free = excluded.gem_free,
                    gem_paid = excluded.gem_paid,
                    friend_cap = excluded.friend_cap,
                    filled_survey_count = excluded.filled_survey_count,
                    total_online_spent_season_token = excluded.total_online_spent_season_token,
                    inventory_sids_json = excluded.inventory_sids_json,
                    season_data_json = excluded.season_data_json,
                    private_social_json = excluded.private_social_json,
                    login_record_json = excluded.login_record_json,
                    auth_data_json = excluded.auth_data_json,
                    extra_fields_json = excluded.extra_fields_json,
                    ban_reason = excluded.ban_reason,
                    ban_until = excluded.ban_until,
                    updated_at = excluded.updated_at
                """,
                (
                    user["object_id"],
                    user["username"],
                    user["short_id"],
                    user["session_token"],
                    user.get("xdg_uid"),
                    user.get("display_name", "RotaenoPlayer"),
                    int(user.get("gem_free", 0)),
                    int(user.get("gem_paid", 0)),
                    int(user.get("friend_cap", 10)),
                    int(user.get("filled_survey_count", 0)),
                    int(user.get("total_online_spent_season_token", 0)),
                    json.dumps(user.get("inventory_sids", []), ensure_ascii=False),
                    json.dumps(user.get("season_data", {}), ensure_ascii=False),
                    json.dumps(user.get("private_social_data", {}), ensure_ascii=False),
                    json.dumps(user.get("login_record", {"Devices": {}}), ensure_ascii=False),
                    json.dumps(user.get("auth_data", {}), ensure_ascii=False),
                    json.dumps(user.get("extra_fields", {}), ensure_ascii=False),
                    user.get("ban_reason"),
                    user.get("ban_until"),
                    created_at,
                    updated_at,
                ),
            )
        return self.get_by_object_id(user["object_id"]) or user

    def get_purchased_items(self, user_id: str) -> dict[str, dict[str, str]]:
        with self.db.session() as conn:
            rows = conn.execute(
                "SELECT item_sid, item_key, purchased_at FROM purchased_items WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            return {
                row["item_sid"]: {
                    "key": row["item_key"],
                    "purchasedDateTimeUtc": row["purchased_at"],
                }
                for row in rows
            }

    def get_purchased_counts_by_user(self) -> dict[str, tuple[int, int]]:
        """Return {user_id: (total_count, with_key_count)} across all users in a single query."""
        with self.db.session() as conn:
            rows = conn.execute(
                """
                SELECT
                    user_id,
                    COUNT(*) AS total_cnt,
                    SUM(CASE WHEN item_key != '' THEN 1 ELSE 0 END) AS with_key_cnt
                FROM purchased_items
                GROUP BY user_id
                """
            ).fetchall()
            return {
                row["user_id"]: (int(row["total_cnt"] or 0), int(row["with_key_cnt"] or 0))
                for row in rows
            }

    def add_purchased_item(self, user_id: str, item_sid: str, item_key: str, purchased_at: str) -> None:
        with self.db.session() as conn:
            conn.execute(
                """
                INSERT INTO purchased_items (user_id, item_sid, item_key, purchased_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id, item_sid) DO UPDATE SET
                    item_key = CASE WHEN excluded.item_key != '' THEN excluded.item_key ELSE purchased_items.item_key END,
                    purchased_at = excluded.purchased_at
                """,
                (user_id, item_sid, item_key, purchased_at),
            )

    def remove_purchased_items(self, user_id: str, item_sids: list[str]) -> int:
        if not item_sids:
            return 0
        placeholders = ",".join("?" for _ in item_sids)
        with self.db.session() as conn:
            cur = conn.execute(
                f"DELETE FROM purchased_items WHERE user_id = ? AND item_sid IN ({placeholders})",
                (user_id, *item_sids),
            )
            return int(cur.rowcount)

    def replace_purchased_items(self, user_id: str, items: dict[str, dict[str, str]]) -> None:
        now = format_lc_iso()
        with self.db.session() as conn:
            conn.execute("DELETE FROM purchased_items WHERE user_id = ?", (user_id,))
            for sid, entry in items.items():
                conn.execute(
                    """
                    INSERT INTO purchased_items (user_id, item_sid, item_key, purchased_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        sid,
                        str(entry.get("key") or ""),
                        str(entry.get("purchasedDateTimeUtc") or now),
                    ),
                )

    def delete_user(self, object_id: str) -> bool:
        with self.db.session() as conn:
            cur = conn.execute("DELETE FROM users WHERE object_id = ?", (object_id,))
            return cur.rowcount > 0

    def rotate_user_object_id(
        self,
        old_object_id: str,
        new_object_id: str,
        reencrypted_items: dict[str, dict[str, str]],
    ) -> dict[str, Any] | None:
        now = format_lc_iso()
        with self.db.session() as conn:
            old_row = conn.execute("SELECT * FROM users WHERE object_id = ?", (old_object_id,)).fetchone()
            if old_row is None:
                return None
            if conn.execute("SELECT 1 FROM users WHERE object_id = ?", (new_object_id,)).fetchone() is not None:
                raise ValueError(f"Target objectId '{new_object_id}' already exists")

            cs_row = conn.execute("SELECT * FROM cloud_saves WHERE user_id = ?", (old_object_id,)).fetchone()
            ls_rows = conn.execute("SELECT * FROM local_spends WHERE user_id = ?", (old_object_id,)).fetchall()
            rc_rows = conn.execute("SELECT * FROM redeem_claims WHERE user_id = ?", (old_object_id,)).fetchall()
            po_rows = conn.execute("SELECT * FROM payment_orders WHERE user_id = ?", (old_object_id,)).fetchall()
            fr_out = conn.execute("SELECT * FROM friendships WHERE follower_id = ?", (old_object_id,)).fetchall()
            fr_in = conn.execute("SELECT * FROM friendships WHERE followee_id = ?", (old_object_id,)).fetchall()

            conn.execute("DELETE FROM users WHERE object_id = ?", (old_object_id,))

            conn.execute(
                """
                INSERT INTO users (
                    object_id, username, short_id, session_token, xdg_uid, display_name,
                    gem_free, gem_paid, friend_cap, filled_survey_count, total_online_spent_season_token,
                    inventory_sids_json, season_data_json, private_social_json, login_record_json,
                    auth_data_json, extra_fields_json, ban_reason, ban_until, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_object_id,
                    old_row["username"],
                    old_row["short_id"],
                    old_row["session_token"],
                    old_row["xdg_uid"],
                    old_row["display_name"],
                    old_row["gem_free"],
                    old_row["gem_paid"],
                    old_row["friend_cap"],
                    old_row["filled_survey_count"],
                    old_row["total_online_spent_season_token"],
                    old_row["inventory_sids_json"],
                    old_row["season_data_json"],
                    old_row["private_social_json"],
                    old_row["login_record_json"],
                    old_row["auth_data_json"],
                    old_row["extra_fields_json"],
                    old_row["ban_reason"],
                    old_row["ban_until"],
                    old_row["created_at"],
                    now,
                ),
            )

            for sid, entry in reencrypted_items.items():
                conn.execute(
                    "INSERT INTO purchased_items (user_id, item_sid, item_key, purchased_at) VALUES (?, ?, ?, ?)",
                    (new_object_id, sid, str(entry.get("key") or ""), str(entry.get("purchasedDateTimeUtc") or now)),
                )

            if cs_row is not None:
                conn.execute(
                    """
                    INSERT INTO cloud_saves (
                        object_id, user_id, cloud_save_json, cloud_save_counter,
                        client_version, device_model, utc_last_modified, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cs_row["object_id"],
                        new_object_id,
                        cs_row["cloud_save_json"],
                        cs_row["cloud_save_counter"],
                        cs_row["client_version"],
                        cs_row["device_model"],
                        cs_row["utc_last_modified"],
                        cs_row["created_at"],
                        now,
                    ),
                )

            for r in ls_rows:
                conn.execute(
                    "INSERT INTO local_spends (user_id, local_spend_id, local_spend_type, local_event_id, gems_spent, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (new_object_id, r["local_spend_id"], r["local_spend_type"], r["local_event_id"], r["gems_spent"], r["created_at"]),
                )
            for r in rc_rows:
                conn.execute(
                    "INSERT INTO redeem_claims (user_id, code, claimed_at) VALUES (?, ?, ?)",
                    (new_object_id, r["code"], r["claimed_at"]),
                )
            for r in po_rows:
                conn.execute(
                    """
                    INSERT INTO payment_orders (
                        trade_no, out_trade_no, user_id, xdg_uid, product_id, gems_amount,
                        price_cents, currency, channel_type, status, created_at, paid_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        r["trade_no"], r["out_trade_no"], new_object_id, r["xdg_uid"], r["product_id"],
                        r["gems_amount"], r["price_cents"], r["currency"], r["channel_type"],
                        r["status"], r["created_at"], r["paid_at"],
                    ),
                )
            for r in fr_out:
                conn.execute(
                    "INSERT OR IGNORE INTO friendships (follower_id, followee_id, created_at) VALUES (?, ?, ?)",
                    (new_object_id, r["followee_id"], r["created_at"]),
                )
            for r in fr_in:
                conn.execute(
                    "INSERT OR IGNORE INTO friendships (follower_id, followee_id, created_at) VALUES (?, ?, ?)",
                    (r["follower_id"], new_object_id, r["created_at"]),
                )
        return self.get_by_object_id(new_object_id)

    def has_local_spend(self, user_id: str, local_spend_id: str) -> bool:
        with self.db.session() as conn:
            row = conn.execute(
                "SELECT 1 FROM local_spends WHERE user_id = ? AND local_spend_id = ?",
                (user_id, local_spend_id),
            ).fetchone()
            return row is not None

    def record_local_spend(
        self, user_id: str, local_spend_id: str, local_spend_type: str, local_event_id: str, gems_spent: int
    ) -> None:
        with self.db.session() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO local_spends (
                    user_id, local_spend_id, local_spend_type, local_event_id, gems_spent, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, local_spend_id, local_spend_type, local_event_id, gems_spent, format_lc_iso()),
            )

    def list_local_spends(self, user_id: str, local_event_id: str | None = None) -> list[dict[str, Any]]:
        with self.db.session() as conn:
            if local_event_id:
                rows = conn.execute(
                    """
                    SELECT local_spend_id, local_spend_type, local_event_id, gems_spent, created_at
                    FROM local_spends
                    WHERE user_id = ? AND local_event_id = ?
                    ORDER BY created_at DESC
                    """,
                    (user_id, local_event_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT local_spend_id, local_spend_type, local_event_id, gems_spent, created_at
                    FROM local_spends
                    WHERE user_id = ?
                    ORDER BY created_at DESC
                    """,
                    (user_id,),
                ).fetchall()
            return [dict(r) for r in rows]

    def delete_local_spends(self, user_id: str, local_event_id: str | None = None) -> int:
        with self.db.session() as conn:
            if local_event_id:
                cur = conn.execute(
                    "DELETE FROM local_spends WHERE user_id = ? AND local_event_id = ?",
                    (user_id, local_event_id),
                )
            else:
                cur = conn.execute("DELETE FROM local_spends WHERE user_id = ?", (user_id,))
            return int(cur.rowcount)
