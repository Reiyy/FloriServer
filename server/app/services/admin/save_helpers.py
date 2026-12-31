from __future__ import annotations

import base64
import binascii
import json
import re
from typing import Any

from app.core.errors import AppError
from app.services.save_codec import SaveCodec
from app.services.save_helpers import (
    build_effective_private_social_data,
    bump_cloud_save_counter,
    extract_save_inner,
    extract_season_data_from_cloud_save,
    has_nonempty_season_data,
    normalize_char_ids,
    normalize_season_data_payload,
    peek_save_inner,
    resolve_display_name,
    strip_redundant_social_user_data,
)

__all__ = [
    "build_effective_private_social_data",
    "bump_cloud_save_counter",
    "decode_raw_key_input",
    "diagnose_object_id_format",
    "encrypt_pack_key_for_user",
    "extract_save_inner",
    "extract_season_data_from_cloud_save",
    "has_nonempty_season_data",
    "normalize_char_ids",
    "normalize_season_data_payload",
    "parse_settings_json_or_encrypted",
    "parse_userdata_json",
    "peek_save_inner",
    "resolve_display_name",
    "strip_redundant_social_user_data",
]

LEANCLOUD_OID_RE = re.compile(r"^[0-9a-fA-F]{24}$")


def diagnose_object_id_format(oid: str) -> str | None:
    """Return a user-facing reason if oid is not a 24-hex LeanCloud ObjectId, else None."""
    if LEANCLOUD_OID_RE.fullmatch(oid):
        return None
    if oid.isdigit():
        return f"'{oid}' 为纯数字 UID（通常来自 Tap/XDG 账号或根目录 files/.userdata），并非 24 位十六进制 LeanCloud ObjectId"
    if len(oid) == 6 and oid.isalnum():
        return f"'{oid}' 看起来是 6 位玩家 ID（shortId），并非 24 位十六进制 LeanCloud ObjectId"
    return f"'{oid}' 格式无效（应为 24 位十六进制字符串，当前为 {len(oid)} 位）"


def parse_userdata_json(userdata_bytes: bytes) -> dict[str, Any]:
    try:
        parsed = json.loads(userdata_bytes.decode("utf-8"))
    except Exception as exc:
        raise AppError(f"无法解析 .userdata 文件: {exc}", status_code=400) from exc
    if not isinstance(parsed, dict):
        raise AppError(".userdata 内容格式不正确，顶层不是 JSON 对象", status_code=400)
    return parsed


def parse_settings_json_or_encrypted(settings_bytes: bytes, save_codec: SaveCodec) -> tuple[dict[str, Any], str]:
    is_json = settings_bytes.lstrip().startswith(b"{")
    if is_json:
        try:
            settings_obj = json.loads(settings_bytes.decode("utf-8"))
            file_format = "json"
        except (UnicodeDecodeError, json.JSONDecodeError) as json_exc:
            # Random AES-CBC IV may start with 0x7b ('{'); fall back to decryption before failing.
            try:
                settings_obj = save_codec.decrypt_settings_save(settings_bytes)
                file_format = "encrypted"
            except Exception:
                raise AppError(f"无法解密或解析 Settings 文件: {json_exc}", status_code=400) from json_exc
    else:
        file_format = "encrypted"
        try:
            settings_obj = save_codec.decrypt_settings_save(settings_bytes)
        except Exception as exc:
            raise AppError(
                f"无法解密或解析 Settings 文件: {exc}"
                "（请确认上传的是固定的 Settings 文件，而不是 GameSave 存档或 .userdata 文件）",
                status_code=400,
            ) from exc

    if not isinstance(settings_obj, dict):
        raise AppError("Settings 内容格式不正确，顶层不是 JSON 对象", status_code=400)
    return settings_obj, file_format


def decode_raw_key_input(raw_key_input: str) -> bytes:
    cleaned = raw_key_input.strip()
    if not cleaned:
        return b""
    if len(cleaned) == 64:
        try:
            raw = bytes.fromhex(cleaned)
            if len(raw) == 32:
                return raw
        except ValueError:
            pass
    try:
        raw = base64.b64decode(cleaned, validate=True)
        if len(raw) == 32:
            return raw
    except (binascii.Error, ValueError):
        pass
    raise AppError("源密钥格式无效：请提供 32 字节 Base64（44 位）或十六进制（64 位）密钥", status_code=400)


def encrypt_pack_key_for_user(
    server_pack: dict[str, Any] | None,
    target_object_id: str,
    save_codec: SaveCodec,
) -> str:
    if not server_pack or not server_pack.get("raw_key_b64"):
        return ""
    raw_bytes = base64.b64decode(server_pack["raw_key_b64"])
    return save_codec.encrypt_item_key(raw_bytes, target_object_id)
