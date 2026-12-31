from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Callable, Iterator

from app.core.clock import format_lc_iso


SCHEMA_VERSION = 4

_REQUIRED_TABLES = frozenset(
    {
        "schema_meta",
        "users",
        "purchased_items",
        "cloud_saves",
        "friendships",
        "local_spends",
        "redeem_codes",
        "redeem_claims",
        "server_packs",
        "payment_orders",
        "system_state",
        "shop_overrides",
        "liveops_state",
    }
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    object_id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    short_id TEXT NOT NULL UNIQUE,
    session_token TEXT NOT NULL UNIQUE,
    xdg_uid TEXT UNIQUE,
    display_name TEXT NOT NULL DEFAULT 'RotaenoPlayer',
    gem_free INTEGER NOT NULL DEFAULT 0,
    gem_paid INTEGER NOT NULL DEFAULT 0,
    friend_cap INTEGER NOT NULL DEFAULT 10,
    filled_survey_count INTEGER NOT NULL DEFAULT 0,
    total_online_spent_season_token INTEGER NOT NULL DEFAULT 0,
    inventory_sids_json TEXT NOT NULL DEFAULT '[]',
    season_data_json TEXT NOT NULL DEFAULT '{"SeasonDataById":{},"TotalOnlineSpentSeasonToken":0}',
    private_social_json TEXT NOT NULL DEFAULT '{}',
    login_record_json TEXT NOT NULL DEFAULT '{"Devices":{}}',
    auth_data_json TEXT NOT NULL DEFAULT '{}',
    extra_fields_json TEXT NOT NULL DEFAULT '{}',
    ban_reason TEXT,
    ban_until TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS purchased_items (
    user_id TEXT NOT NULL,
    item_sid TEXT NOT NULL,
    item_key TEXT NOT NULL DEFAULT '',
    purchased_at TEXT NOT NULL,
    PRIMARY KEY (user_id, item_sid),
    FOREIGN KEY (user_id) REFERENCES users(object_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS cloud_saves (
    object_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE,
    cloud_save_json TEXT NOT NULL,
    cloud_save_counter INTEGER NOT NULL DEFAULT 0,
    client_version TEXT NOT NULL DEFAULT '2.99.0',
    device_model TEXT NOT NULL DEFAULT '',
    utc_last_modified TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(object_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS friendships (
    follower_id TEXT NOT NULL,
    followee_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (follower_id, followee_id),
    FOREIGN KEY (follower_id) REFERENCES users(object_id) ON DELETE CASCADE,
    FOREIGN KEY (followee_id) REFERENCES users(object_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS local_spends (
    user_id TEXT NOT NULL,
    local_spend_id TEXT NOT NULL,
    local_spend_type TEXT NOT NULL,
    local_event_id TEXT NOT NULL DEFAULT '',
    gems_spent INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, local_spend_id),
    FOREIGN KEY (user_id) REFERENCES users(object_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS redeem_codes (
    code TEXT PRIMARY KEY,
    rewards_json TEXT NOT NULL,
    max_uses INTEGER NOT NULL DEFAULT 1,
    used_count INTEGER NOT NULL DEFAULT 0,
    expires_at TEXT,
    enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS redeem_claims (
    user_id TEXT NOT NULL,
    code TEXT NOT NULL,
    claimed_at TEXT NOT NULL,
    PRIMARY KEY (user_id, code),
    FOREIGN KEY (user_id) REFERENCES users(object_id) ON DELETE CASCADE,
    FOREIGN KEY (code) REFERENCES redeem_codes(code) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS server_packs (
    item_sid TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'pack',
    raw_key_b64 TEXT NOT NULL DEFAULT '',
    key_sha256 TEXT NOT NULL DEFAULT '',
    source_object_id TEXT NOT NULL DEFAULT '',
    price INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payment_orders (
    trade_no TEXT PRIMARY KEY,
    out_trade_no TEXT NOT NULL DEFAULT '',
    user_id TEXT NOT NULL,
    xdg_uid TEXT NOT NULL DEFAULT '',
    product_id TEXT NOT NULL,
    gems_amount INTEGER NOT NULL DEFAULT 0,
    price_cents INTEGER NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'CNY',
    channel_type INTEGER NOT NULL DEFAULT 21,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    paid_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users(object_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS system_state (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shop_overrides (
    sid TEXT PRIMARY KEY,
    override_json TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS liveops_state (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_users_session_token ON users(session_token);
CREATE INDEX IF NOT EXISTS idx_users_short_id ON users(short_id);
CREATE INDEX IF NOT EXISTS idx_users_xdg_uid ON users(xdg_uid);
CREATE INDEX IF NOT EXISTS idx_payment_orders_user_id ON payment_orders(user_id);
"""


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _migrate_to_v3(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE INDEX IF NOT EXISTS idx_purchased_items_user_id ON purchased_items(user_id);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_local_spends_user_event ON local_spends(user_id, local_event_id);")


def _migrate_to_v4(conn: sqlite3.Connection) -> None:
    """Split legacy server_configs and item_listings into system_state, liveops_state, and shop_overrides."""
    now = format_lc_iso()

    if _table_exists(conn, "server_configs"):
        rows = conn.execute("SELECT key, value_json, updated_at FROM server_configs").fetchall()
        config_overrides: dict[str, Any] = {}

        for row in rows:
            key = str(row["key"])
            updated_at = str(row["updated_at"] or now)
            try:
                val = json.loads(row["value_json"])
            except (TypeError, ValueError):
                continue

            if key in ("active_save_id", "strict_active_save_session"):
                conn.execute(
                    "INSERT OR IGNORE INTO system_state (key, value_json, updated_at) VALUES (?, ?, ?)",
                    (key, json.dumps(val, ensure_ascii=False), updated_at),
                )
            elif key == "season_config" and isinstance(val, dict):
                if isinstance(val.get("virtualClock"), dict):
                    conn.execute(
                        "INSERT OR IGNORE INTO liveops_state (key, value_json, updated_at) VALUES (?, ?, ?)",
                        ("virtual_clock", json.dumps(val["virtualClock"], ensure_ascii=False), updated_at),
                    )
                if "activeSeasonTokenMultiplier" in val:
                    conn.execute(
                        "INSERT OR IGNORE INTO liveops_state (key, value_json, updated_at) VALUES (?, ?, ?)",
                        (
                            "season_multiplier",
                            json.dumps(val["activeSeasonTokenMultiplier"], ensure_ascii=False),
                            updated_at,
                        ),
                    )
                meta = {
                    k: v
                    for k, v in val.items()
                    if k not in ("virtualClock", "activeSeasonTokenMultiplier", "clientHookConfig")
                }
                if meta:
                    conn.execute(
                        "INSERT OR IGNORE INTO liveops_state (key, value_json, updated_at) VALUES (?, ?, ?)",
                        ("season_meta", json.dumps(meta, ensure_ascii=False), updated_at),
                    )
            elif key == "billboard" and isinstance(val, dict):
                dot_data = ((val.get("dot_read") or {}).get("data")) or {}
                notices_payload = {
                    "show_red_dot": 1 if int(dot_data.get("show_red_dot", 0)) == 1 else 0,
                    "close_button_img": str(dot_data.get("close_button_img") or ""),
                    "announcement_activity": val.get("announcement_activity") or {"success": True, "data": {"list": []}},
                    "announcement_game": val.get("announcement_game") or {"success": True, "data": {"list": []}},
                    "details": val.get("details") if isinstance(val.get("details"), dict) else {},
                }
                conn.execute(
                    "INSERT OR IGNORE INTO liveops_state (key, value_json, updated_at) VALUES (?, ?, ?)",
                    ("billboard_notices", json.dumps(notices_payload, ensure_ascii=False), updated_at),
                )
            else:
                config_overrides[key] = val

        if config_overrides:
            conn.execute(
                "INSERT OR IGNORE INTO liveops_state (key, value_json, updated_at) VALUES (?, ?, ?)",
                ("config_overrides", json.dumps(config_overrides, ensure_ascii=False), now),
            )
        conn.execute("DROP TABLE IF EXISTS server_configs;")

    if _table_exists(conn, "item_listings"):
        listing_rows = conn.execute("SELECT sid, listing_json, sort_order FROM item_listings").fetchall()
        for row in listing_rows:
            conn.execute(
                """
                INSERT OR IGNORE INTO shop_overrides (sid, override_json, sort_order, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (str(row["sid"]), str(row["listing_json"]), int(row["sort_order"]), now),
            )
        conn.execute("DROP TABLE IF EXISTS item_listings;")


MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]] = {
    3: _migrate_to_v3,
    4: _migrate_to_v4,
}


class Database:
    """Thread-safe lightweight SQLite wrapper with nested transaction reuse and ordered migrations."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._tx_conn: ContextVar[sqlite3.Connection | None] = ContextVar(f"flori_db_tx_{id(self)}", default=None)
        self._journal_lock = threading.Lock()
        self._journal_initialized = False

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        if not self._journal_initialized:
            with self._journal_lock:
                if not self._journal_initialized:
                    # DELETE journal avoids lingering -wal/-shm files on network SMB shares
                    conn.execute("PRAGMA journal_mode = DELETE;")
                    self._journal_initialized = True
        return conn

    @contextmanager
    def session(self, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        existing = self._tx_conn.get()
        if existing is not None:
            if immediate and not existing.in_transaction:
                existing.execute("BEGIN IMMEDIATE;")
            yield existing
            return

        conn = self._connect()
        token = self._tx_conn.set(conn)
        try:
            if immediate:
                conn.execute("BEGIN IMMEDIATE;")
            yield conn
            conn.commit()
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            self._tx_conn.reset(token)
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Acquire an immediate write transaction shared by all nested repository calls."""
        with self.session(immediate=True) as conn:
            yield conn

    @staticmethod
    def _read_schema_version(conn: sqlite3.Connection) -> int:
        if not _table_exists(conn, "schema_meta"):
            return 0
        row = conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
        if row is None:
            return 0
        try:
            return int(row["value"])
        except (TypeError, ValueError):
            return 0

    def init_schema(self) -> None:
        with self.session() as conn:
            current_ver = self._read_schema_version(conn)
            if current_ver >= SCHEMA_VERSION:
                existing_tables = {
                    str(r["name"])
                    for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
                }
                if _REQUIRED_TABLES.issubset(existing_tables):
                    return
            conn.executescript(SCHEMA_SQL)
            for target_ver in range(current_ver + 1, SCHEMA_VERSION + 1):
                migration_fn = MIGRATIONS.get(target_ver)
                if migration_fn is not None:
                    migration_fn(conn)
            conn.execute(
                "INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, ?)",
                ("schema_version", str(SCHEMA_VERSION)),
            )
