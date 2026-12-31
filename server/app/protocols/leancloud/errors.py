from __future__ import annotations

import json

from app.services.errors import ApiErrorCode, BusinessError


class LeanCloudError(BusinessError):
    """Error formatted according to LeanCloud REST / CloudCodeErrorWrapper conventions."""

    def __init__(
        self,
        message: str,
        lc_code: int = 1,
        api_code: ApiErrorCode | int | None = None,
        status_code: int = 400,
    ) -> None:
        super().__init__(message, api_code=api_code, lc_code=lc_code, status_code=status_code)


def format_business_error_payload(exc: BusinessError) -> dict[str, object]:
    """Serialize any domain BusinessError or LeanCloudError to LeanCloud REST JSON."""
    if exc.api_code is not None:
        inner = json.dumps({"code": exc.api_code, "message": exc.message}, ensure_ascii=False)
        return {"code": int(ApiErrorCode.CLOUD_CODE_VALIDATION_FAILED), "error": inner}
    return {"code": exc.lc_code, "error": exc.message}
