from __future__ import annotations

from app.core.database import Database
from app.core.clock import format_lc_iso


class SocialRepository:
    """Persistence for asymmetric follow relationships between players."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def list_followee_ids(self, follower_id: str) -> list[str]:
        with self.db.session() as conn:
            rows = conn.execute(
                "SELECT followee_id FROM friendships WHERE follower_id = ? ORDER BY created_at ASC",
                (follower_id,),
            ).fetchall()
            return [r["followee_id"] for r in rows]

    def is_following(self, follower_id: str, followee_id: str) -> bool:
        with self.db.session() as conn:
            row = conn.execute(
                "SELECT 1 FROM friendships WHERE follower_id = ? AND followee_id = ?",
                (follower_id, followee_id),
            ).fetchone()
            return row is not None

    def follow(self, follower_id: str, followee_id: str) -> None:
        with self.db.session() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO friendships (follower_id, followee_id, created_at) VALUES (?, ?, ?)",
                (follower_id, followee_id, format_lc_iso()),
            )

    def unfollow(self, follower_id: str, followee_id: str) -> bool:
        with self.db.session() as conn:
            cur = conn.execute(
                "DELETE FROM friendships WHERE follower_id = ? AND followee_id = ?",
                (follower_id, followee_id),
            )
            return cur.rowcount > 0
