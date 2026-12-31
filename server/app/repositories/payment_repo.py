from __future__ import annotations

from typing import Any

from app.core.database import Database
from app.core.clock import format_lc_iso


class PaymentRepository:
    """Persistence for local XDG recharge payment orders and atomic gem crediting."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get_order(self, trade_no: str) -> dict[str, Any] | None:
        with self.db.session() as conn:
            row = conn.execute(
                "SELECT * FROM payment_orders WHERE trade_no = ?",
                (trade_no,),
            ).fetchone()
            return dict(row) if row is not None else None

    def create_order(
        self,
        *,
        trade_no: str,
        out_trade_no: str,
        user_id: str,
        xdg_uid: str,
        product_id: str,
        gems_amount: int,
        price_cents: int,
        currency: str = "CNY",
        channel_type: int = 21,
    ) -> None:
        now_iso = format_lc_iso()
        with self.db.session() as conn:
            conn.execute(
                """
                INSERT INTO payment_orders (
                    trade_no, out_trade_no, user_id, xdg_uid, product_id,
                    gems_amount, price_cents, currency, channel_type, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (
                    trade_no,
                    out_trade_no or trade_no,
                    user_id,
                    xdg_uid,
                    product_id,
                    int(gems_amount),
                    int(price_cents),
                    currency or "CNY",
                    int(channel_type),
                    now_iso,
                ),
            )

    def complete_order_and_credit_gems(self, trade_no: str) -> str | None:
        """Atomically transition pending order to paid and credit user's paid gems once. Returns final status or None."""
        now_iso = format_lc_iso()
        with self.db.session() as conn:
            cursor = conn.execute(
                """
                UPDATE payment_orders
                SET status = 'paid', paid_at = ?
                WHERE trade_no = ? AND status = 'pending'
                """,
                (now_iso, trade_no),
            )
            if cursor.rowcount == 1:
                row = conn.execute(
                    "SELECT user_id, gems_amount FROM payment_orders WHERE trade_no = ?",
                    (trade_no,),
                ).fetchone()
                if row and int(row["gems_amount"]) > 0:
                    conn.execute(
                        "UPDATE users SET gem_paid = gem_paid + ?, updated_at = ? WHERE object_id = ?",
                        (int(row["gems_amount"]), now_iso, row["user_id"]),
                    )
            order_row = conn.execute(
                "SELECT status FROM payment_orders WHERE trade_no = ?",
                (trade_no,),
            ).fetchone()
            return str(order_row["status"]) if order_row is not None else None
