from __future__ import annotations

import base64
from decimal import Decimal, InvalidOperation
import re
import threading
import time
from typing import Any, Callable
import uuid

from app.core.clock import (
    format_lc_iso,
    parse_iso_utc,
    resolve_server_utc_now,
)
from app.core.crypto import generate_object_id
from app.core.database import Database
from app.repositories.liveops_repo import LiveOpsRepository
from app.repositories.pack_repo import PackRepository
from app.repositories.payment_repo import PaymentRepository
from app.repositories.redeem_repo import RedeemRepository
from app.repositories.user_repo import UserRepository
from app.resources.registry import ResourceRegistry
from app.services.catalog_service import CatalogService
from app.services.cloudsave_service import CloudSaveService
from app.services.errors import ApiErrorCode, BusinessError
from app.services.save_codec import SaveCodec


class EconomyService:
    """Handles item purchases, gem spending, recharge orders, and redeem code redemptions."""

    def __init__(
        self,
        *,
        user_repo: UserRepository,
        catalog_service: CatalogService,
        pack_repo: PackRepository,
        payment_repo: PaymentRepository,
        redeem_repo: RedeemRepository,
        liveops_repo: LiveOpsRepository,
        resources: ResourceRegistry,
        save_codec: SaveCodec,
        pay_base_url_provider: Callable[[], str],
        db: Database | None = None,
        cloudsave_service: CloudSaveService | None = None,
    ) -> None:
        self.user_repo = user_repo
        self.catalog_service = catalog_service
        self.pack_repo = pack_repo
        self.payment_repo = payment_repo
        self.redeem_repo = redeem_repo
        self.liveops_repo = liveops_repo
        self.resources = resources
        self.save_codec = save_codec
        self._pay_base_url_provider = pay_base_url_provider
        self.db = db or user_repo.db
        self.cloudsave_service = cloudsave_service
        self._payable_lock = threading.Lock()
        self._last_payable_cents: dict[str, int] = {}

    @staticmethod
    def parse_sku_gems(product_id: str) -> int:
        match = re.search(r"(\d+)$", product_id.strip())
        return int(match.group(1)) if match else 0

    @staticmethod
    def _parse_price_cents(price_str: Any) -> int | None:
        if price_str is None or price_str == "":
            return None
        try:
            val = Decimal(str(price_str))
        except (InvalidOperation, ValueError):
            return None
        if val <= 0:
            return None
        return int((val * 100).to_integral_value())

    def remember_payable_amount(self, user_identifier: str | None, amount_cents: int | None) -> None:
        """Cache recent anti-addiction payable check amount (in cents) to price unknown SKUs."""
        if amount_cents is None or amount_cents <= 0:
            return
        key = (user_identifier or "").strip() or "_default"
        with self._payable_lock:
            self._last_payable_cents[key] = int(amount_cents)
            self._last_payable_cents["_default"] = int(amount_cents)

    def _resolve_sku_gems_and_cents(
        self, product_id: str, user_identifier: str | None = None, explicit_price: Any = None
    ) -> tuple[int, int]:
        xdg_ov = self.liveops_repo.get_config_override("xdg_config", {}) or {}
        custom_map = xdg_ov.get("payment_skus") if isinstance(xdg_ov, dict) else None
        custom_entry = custom_map.get(product_id) if isinstance(custom_map, dict) else None
        if isinstance(custom_entry, dict):
            gems = int(custom_entry.get("gems", 0))
            cents = int(custom_entry.get("priceCents", 0))
            if gems > 0 and cents > 0:
                return gems, cents

        gems = self.parse_sku_gems(product_id)
        explicit_cents = self._parse_price_cents(explicit_price)
        if explicit_cents is not None:
            return gems, explicit_cents

        profile = self.resources.profile
        credit_map = profile.credit_price_map()
        key = (user_identifier or "").strip() or "_default"
        if gems in credit_map:
            return gems, credit_map[gems]
        with self._payable_lock:
            if key in self._last_payable_cents:
                return gems, self._last_payable_cents[key]
            if "_default" in self._last_payable_cents:
                return gems, self._last_payable_cents["_default"]
        return gems, max(gems * 10, 100) if gems > 0 else profile.economy.fallback_sku_cents

    def query_game_skus(
        self, skus: list[str], region: str | None = None, user_identifier: str | None = None
    ) -> list[dict[str, Any]]:
        """Build XDG ProductSkuInfo records for requested IAP product codes."""
        econ = self.resources.profile.economy
        normalized_region = (region or "CN").strip() or "CN"
        results: list[dict[str, Any]] = []
        for raw_sku in skus:
            sku = raw_sku.strip()
            if not sku:
                continue
            gems, price_cents = self._resolve_sku_gems_and_cents(sku, user_identifier=user_identifier)
            price_str = f"{price_cents / 100:.2f}"
            title = f"{gems} {econ.gem_label}" if gems > 0 else sku
            results.append(
                {
                    "channelSkuCode": sku,
                    "productSkuCode": sku,
                    "productSkuName": title,
                    "desc": title,
                    "currency": econ.currency,
                    "costPrice": price_str,
                    "displayCostPrice": f"{econ.currency_symbol}{price_str}",
                    "salePrice": price_str,
                    "region": normalized_region,
                }
            )
        return results

    def create_recharge_order(
        self,
        user: dict[str, Any],
        product_id: str,
        out_trade_no: str = "",
        price: Any = None,
        currency: str | None = None,
        channel_type: int | None = None,
        xdg_uid: str = "",
        base_url_override: str | None = None,
    ) -> dict[str, Any]:
        """Create a pending local recharge order and return XDG CheckPayResult."""
        econ = self.resources.profile.economy
        resolved_currency = currency or econ.currency
        resolved_channel = int(channel_type if channel_type is not None else econ.default_channel_type)

        gems_amount, price_cents = self._resolve_sku_gems_and_cents(
            product_id,
            user_identifier=xdg_uid or user.get("xdg_uid"),
            explicit_price=price,
        )
        trade_no = f"local_{uuid.uuid4().hex[:20]}"
        self.payment_repo.create_order(
            trade_no=trade_no,
            out_trade_no=out_trade_no or trade_no,
            user_id=user["object_id"],
            xdg_uid=xdg_uid or str(user.get("xdg_uid") or ""),
            product_id=product_id,
            gems_amount=gems_amount,
            price_cents=price_cents,
            currency=resolved_currency,
            channel_type=resolved_channel,
        )
        base_url = (base_url_override or self._pay_base_url_provider()).rstrip("/")
        return {
            "tradeNo": trade_no,
            "outTradNo": out_trade_no or trade_no,
            "payUrl": f"{base_url}/pay/mock/{trade_no}",
            "paymentEnvCode": 0,
            "pollingTime": 1,
            "timeExpire": int((time.time() + 180) * 1000),
        }

    def get_order(self, trade_no: str) -> dict[str, Any] | None:
        return self.payment_repo.get_order(trade_no)

    def complete_recharge_order(self, trade_no: str) -> dict[str, Any]:
        """Atomically mark a pending recharge order paid and credit gem_paid once."""
        status = self.payment_repo.complete_order_and_credit_gems(trade_no)
        if status is None:
            return {"orderStatus": 3}
        return {"orderStatus": 0 if status == "paid" else 3}

    @staticmethod
    def _deduct_gems(user: dict[str, Any], cost: int) -> None:
        if cost < 0:
            raise BusinessError("Invalid gem cost", api_code=ApiErrorCode.INVALID_FUNCTION_PARAMETERS)
        total = int(user["gem_free"]) + int(user["gem_paid"])
        if total < cost:
            raise BusinessError("Not enough gems", api_code=ApiErrorCode.NOT_ENOUGH_GEMS)
        free_deduct = min(int(user["gem_free"]), cost)
        paid_deduct = cost - free_deduct
        user["gem_free"] = int(user["gem_free"]) - free_deduct
        user["gem_paid"] = int(user["gem_paid"]) - paid_deduct

    def purchase_item(self, user: dict[str, Any], item_sid: str, try_price: int) -> dict[str, Any]:
        listing = self.catalog_service.get_listing(item_sid)
        if not listing:
            raise BusinessError(f"Item not found: {item_sid}", api_code=ApiErrorCode.ITEM_NOT_FOUND)

        with self.db.transaction():
            fresh_user = self.user_repo.get_by_object_id(user["object_id"]) or user
            if item_sid in fresh_user["inventory_sids"]:
                raise BusinessError(f"Item already owned: {item_sid}", api_code=ApiErrorCode.ITEM_ALREADY_OWNED)

            now_utc = resolve_server_utc_now(self.liveops_repo.get_virtual_clock())
            evaluated = self.catalog_service.evaluate_listing_for_user(listing, fresh_user, now_utc)
            expected_price = int(evaluated.get("currentPrice", evaluated.get("basePrice", 0)))
            if try_price != expected_price:
                raise BusinessError(
                    f"Item price mismatch: expected {expected_price}, got {try_price}",
                    api_code=ApiErrorCode.ITEM_PRICE_CHANGED,
                )

            self._deduct_gems(fresh_user, expected_price)

            now = format_lc_iso()
            inventory = list(fresh_user["inventory_sids"])
            item_model = listing["item"]

            granted_sids = [item_sid]
            for b_entry in item_model.get("bundleItems") or []:
                b_sid = b_entry.get("bundleItemSid") or b_entry.get("BundleItemSid")
                if b_sid and b_sid not in granted_sids:
                    granted_sids.append(b_sid)

            for sid in granted_sids:
                if sid not in inventory:
                    inventory.append(sid)
                item_key = ""
                pack = self.pack_repo.get_by_sid(sid)
                if pack and pack.get("raw_key_b64"):
                    item_key = self.save_codec.encrypt_item_key(
                        base64.b64decode(pack["raw_key_b64"]),
                        fresh_user["object_id"],
                    )
                self.user_repo.add_purchased_item(fresh_user["object_id"], sid, item_key, now)

            fresh_user["inventory_sids"] = inventory
            fresh_user["updated_at"] = now
            self.user_repo.upsert_user(fresh_user)

            if self.cloudsave_service is not None:
                self.cloudsave_service.unlock_characters_for_sids(
                    fresh_user["object_id"], granted_sids, self.resources
                )

        return {
            "__type": "Object",
            "className": "UserInventoryItem",
            "objectId": generate_object_id(),
            "createdAt": now,
            "updatedAt": now,
            "user": {"__type": "Pointer", "className": "_User", "objectId": fresh_user["object_id"]},
            "item": item_model,
        }

    def spend_gems_on_local_content(
        self,
        user: dict[str, Any],
        gems_to_spend: int,
        local_spend_type: str,
        local_spend_id: str,
        local_event_id: str = "",
    ) -> dict[str, str]:
        if not local_spend_id:
            raise BusinessError("Missing LocalSpendId", api_code=ApiErrorCode.INVALID_FUNCTION_PARAMETERS)
        with self.db.transaction():
            fresh_user = self.user_repo.get_by_object_id(user["object_id"]) or user
            if self.user_repo.has_local_spend(fresh_user["object_id"], local_spend_id):
                return {"message": "Already spent"}

            self._deduct_gems(fresh_user, gems_to_spend)
            fresh_user["updated_at"] = format_lc_iso()
            self.user_repo.upsert_user(fresh_user)
            self.user_repo.record_local_spend(
                user_id=fresh_user["object_id"],
                local_spend_id=local_spend_id,
                local_spend_type=local_spend_type,
                local_event_id=local_event_id,
                gems_spent=gems_to_spend,
            )
        return {"message": "Success"}

    def check_local_spend_has_been_made(self, user_id: str, local_spend_id: str) -> dict[str, bool]:
        return {"isAlreadySpent": self.user_repo.has_local_spend(user_id, local_spend_id)}

    def use_redeem_code(self, user: dict[str, Any], code: str) -> dict[str, Any]:
        normalized = code.strip()
        with self.db.transaction():
            fresh_user = self.user_repo.get_by_object_id(user["object_id"]) or user
            record = self.redeem_repo.get_redeem_code(normalized)
            if not record or not record["enabled"]:
                raise BusinessError("Redeem code invalid", api_code=ApiErrorCode.REDEEM_CODE_INVALID)

            if record["expires_at"]:
                exp = parse_iso_utc(record["expires_at"])
                server_now = resolve_server_utc_now(self.liveops_repo.get_virtual_clock())
                if exp is not None and server_now > exp:
                    raise BusinessError("Redeem code expired", api_code=ApiErrorCode.REDEEM_CODE_EXPIRED)

            if self.redeem_repo.has_user_claimed_code(fresh_user["object_id"], normalized):
                raise BusinessError("Redeem code already used", api_code=ApiErrorCode.REDEEM_CODE_ALREADY_USED)

            if record["used_count"] >= record["max_uses"]:
                raise BusinessError("Redeem code already used", api_code=ApiErrorCode.REDEEM_CODE_ALREADY_USED)

            rewards = record["rewards"]
            for reward in rewards:
                if str(reward.get("Type", reward.get("type", ""))).lower() == "gems":
                    fresh_user["gem_free"] = int(fresh_user["gem_free"]) + int(
                        reward.get("Amount", reward.get("amount", 0))
                    )

            fresh_user["updated_at"] = format_lc_iso()
            self.user_repo.upsert_user(fresh_user)
            self.redeem_repo.mark_code_claimed(fresh_user["object_id"], normalized)

        return {"redeemedRewards": rewards}
