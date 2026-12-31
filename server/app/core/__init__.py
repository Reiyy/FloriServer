from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

_EXPORTS: dict[str, str] = {
    "AppError": "app.core.errors",
    "ConflictError": "app.core.errors",
    "Database": "app.core.database",
    "NotFoundError": "app.core.errors",
    "SCHEMA_VERSION": "app.core.database",
    "SERVER_VERSION": "app.core.config",
    "Settings": "app.core.config",
    "decrypt_bytes": "app.core.crypto",
    "decrypt_raw_bytes": "app.core.crypto",
    "encrypt_raw_bytes": "app.core.crypto",
    "encrypt_string": "app.core.crypto",
    "format_dotnet_iso": "app.core.clock",
    "format_lc_iso": "app.core.clock",
    "generate_object_id": "app.core.crypto",
    "generate_session_token": "app.core.crypto",
    "generate_short_id": "app.core.crypto",
    "get_settings": "app.core.config",
    "utc_now": "app.core.clock",
    "verify_lc_sign": "app.core.crypto",
}

__all__ = list(_EXPORTS.keys())

if TYPE_CHECKING:
    from app.core.clock import format_dotnet_iso, format_lc_iso, utc_now
    from app.core.config import SERVER_VERSION, Settings, get_settings
    from app.core.crypto import (
        decrypt_bytes,
        decrypt_raw_bytes,
        encrypt_raw_bytes,
        encrypt_string,
        generate_object_id,
        generate_session_token,
        generate_short_id,
        verify_lc_sign,
    )
    from app.core.database import SCHEMA_VERSION, Database
    from app.core.errors import AppError, ConflictError, NotFoundError


def __getattr__(name: str) -> Any:
    mod_name = _EXPORTS.get(name)
    if mod_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    val = getattr(importlib.import_module(mod_name), name)
    globals()[name] = val
    return val
