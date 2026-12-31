from __future__ import annotations

import base64
import binascii

from app.core.errors import AppError


def decode_b64_payload(raw_b64: str, field_name: str) -> bytes:
    """Decode strict Base64 (optionally data-URI prefixed) or raise HTTP 400 AppError."""
    cleaned = raw_b64.strip()
    if "," in cleaned and cleaned.startswith("data:"):
        cleaned = cleaned.split(",", 1)[1]
    try:
        return base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppError(f"字段 '{field_name}' 不是有效的 Base64 数据: {exc}", status_code=400) from exc
