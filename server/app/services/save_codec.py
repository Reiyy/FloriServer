from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from app.core.crypto import decrypt_bytes, decrypt_raw_bytes, encrypt_raw_bytes, encrypt_string
from app.resources.registry import load_default_registry
from app.resources.schemas import CryptoProfile


class SaveCodec:
    """AES-256-CBC and SHA-256 save/key codec parameterized by CryptoProfile."""

    def __init__(self, crypto: CryptoProfile) -> None:
        self.crypto = crypto

    def account_save_filename(self, user_object_id: str, file_name: str = "GameSave") -> str:
        return hashlib.sha256(f"{file_name}{user_object_id}".encode("utf-8")).hexdigest()

    def shared_save_filename(self, file_name: str = "Settings") -> str:
        return hashlib.sha256(f"{self.crypto.shared_path_prefix}{file_name}".encode("utf-8")).hexdigest()

    def derive_account_key(self, user_object_id: str) -> bytes:
        return hashlib.sha256(f"{user_object_id}{self.crypto.account_key_salt}".encode("utf-8")).digest()

    def derive_shared_key(self) -> bytes:
        return hashlib.sha256(self.crypto.shared_key_source.encode("utf-8")).digest()

    def derive_transmission_key(self, user_object_id: str) -> bytes:
        return hashlib.sha256(f"{self.crypto.transmission_key_salt}{user_object_id}".encode("utf-8")).digest()

    def decrypt_item_key(self, encrypted_b64: str, user_object_id: str) -> bytes:
        raw = base64.b64decode(encrypted_b64)
        return decrypt_raw_bytes(raw, self.derive_transmission_key(user_object_id))

    def encrypt_item_key(self, raw_item_key: bytes, user_object_id: str, iv: bytes | None = None) -> str:
        blob = encrypt_raw_bytes(raw_item_key, self.derive_transmission_key(user_object_id), iv=iv)
        return base64.b64encode(blob).decode("ascii")

    def reencrypt_item_key(self, encrypted_b64: str, old_user_object_id: str, new_user_object_id: str) -> str:
        if not encrypted_b64:
            return ""
        raw_key = self.decrypt_item_key(encrypted_b64, old_user_object_id)
        return self.encrypt_item_key(raw_key, new_user_object_id)

    def decrypt_game_save(self, raw: bytes, user_object_id: str) -> dict[str, Any]:
        return json.loads(decrypt_bytes(raw, self.derive_account_key(user_object_id)))

    def encrypt_game_save(self, save_obj: dict[str, Any], user_object_id: str, iv: bytes | None = None) -> bytes:
        payload = json.dumps(save_obj, ensure_ascii=False, separators=(",", ":"))
        return encrypt_string(payload, self.derive_account_key(user_object_id), iv=iv)

    def decrypt_settings_save(self, raw: bytes) -> dict[str, Any]:
        return json.loads(decrypt_bytes(raw, self.derive_shared_key()))

    def encrypt_settings_save(self, settings_obj: dict[str, Any], iv: bytes | None = None) -> bytes:
        payload = json.dumps(settings_obj, ensure_ascii=False, separators=(",", ":"))
        return encrypt_string(payload, self.derive_shared_key(), iv=iv)


def _default_codec() -> SaveCodec:
    return SaveCodec(load_default_registry().profile.crypto)


def account_save_filename(user_object_id: str, file_name: str = "GameSave") -> str:
    return _default_codec().account_save_filename(user_object_id, file_name)


def shared_save_filename(file_name: str = "Settings") -> str:
    return _default_codec().shared_save_filename(file_name)


def derive_account_key(user_object_id: str) -> bytes:
    return _default_codec().derive_account_key(user_object_id)


def derive_shared_key() -> bytes:
    return _default_codec().derive_shared_key()


def derive_transmission_key(user_object_id: str) -> bytes:
    return _default_codec().derive_transmission_key(user_object_id)


def decrypt_item_key(encrypted_b64: str, user_object_id: str) -> bytes:
    return _default_codec().decrypt_item_key(encrypted_b64, user_object_id)


def encrypt_item_key(raw_item_key: bytes, user_object_id: str, iv: bytes | None = None) -> str:
    return _default_codec().encrypt_item_key(raw_item_key, user_object_id, iv=iv)


def reencrypt_item_key(encrypted_b64: str, old_user_object_id: str, new_user_object_id: str) -> str:
    return _default_codec().reencrypt_item_key(encrypted_b64, old_user_object_id, new_user_object_id)


def decrypt_game_save(raw: bytes, user_object_id: str) -> dict[str, Any]:
    return _default_codec().decrypt_game_save(raw, user_object_id)


def encrypt_game_save(save_obj: dict[str, Any], user_object_id: str, iv: bytes | None = None) -> bytes:
    return _default_codec().encrypt_game_save(save_obj, user_object_id, iv=iv)


def decrypt_settings_save(raw: bytes) -> dict[str, Any]:
    return _default_codec().decrypt_settings_save(raw)


def encrypt_settings_save(settings_obj: dict[str, Any], iv: bytes | None = None) -> bytes:
    return _default_codec().encrypt_settings_save(settings_obj, iv=iv)
