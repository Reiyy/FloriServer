from __future__ import annotations

from enum import IntEnum

from app.core.errors import AppError


class ApiErrorCode(IntEnum):
    """Business error codes observed in GW.API.Rotaeno.ApiErrorCodes."""

    UNAUTHORIZED = 401
    CLOUD_CODE_VALIDATION_FAILED = 142

    NOT_ENOUGH_GEMS = 10001
    ITEM_NOT_FOUND = 10002
    ITEM_PRICE_CHANGED = 10003
    ITEM_ALREADY_OWNED = 10004
    PREV_TRANSACTION_IN_PROGRESS = 10005
    TRANSACTION_FAILED = 10006

    CLIENT_VERSION_OUTDATED = 10100
    CLIENT_VERSION_AHEAD = 10101
    SERVER_MAINTENANCE = 10102
    ACCOUNT_BANNED = 10103

    FRIEND_SHORT_ID_NOT_FOUND = 10200
    FRIEND_ALREADY_ADDED = 10201
    FRIEND_MAX_LIMIT_REACHED = 10202
    FRIEND_ALREADY_UNFOLLOWED = 10203

    REDEEM_CODE_INVALID = 10300
    REDEEM_CODE_ALREADY_USED = 10301
    REDEEM_CODE_EXPIRED = 10302

    GW_INTERNAL_ERROR = 20000
    DEFAULT_ASSERT_ERROR = 20001
    INVALID_FUNCTION_PARAMETERS = 20003


class BusinessError(AppError):
    """Domain business error carrying an ApiErrorCode independent of wire serialization."""

    def __init__(
        self,
        message: str,
        *,
        api_code: ApiErrorCode | int | None = None,
        lc_code: int = 1,
        status_code: int = 400,
    ) -> None:
        super().__init__(message, status_code=status_code)
        self.api_code = int(api_code) if api_code is not None else None
        self.lc_code = lc_code
