from __future__ import annotations

import hashlib
import os
import secrets
import time

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad


def generate_object_id() -> str:
    """Generate a 24-hex-character Mongo/LeanCloud-compatible ObjectId."""
    ts = int(time.time()).to_bytes(4, "big")
    rand = secrets.token_bytes(8)
    return (ts + rand).hex()


def generate_session_token() -> str:
    """Generate a URL-safe alphanumeric session token."""
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    return "".join(secrets.choice(alphabet) for _ in range(25))


def generate_short_id(length: int = 6) -> str:
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def verify_lc_sign(sign_header: str | None, app_key: str) -> bool:
    """Validate LeanCloud X-LC-Sign header (`md5(timestamp + appKey),timestamp`)."""
    if not sign_header or "," not in sign_header:
        return False
    parts = [p.strip() for p in sign_header.split(",")]
    if len(parts) < 2:
        return False
    digest, timestamp = parts[0].lower(), parts[1]
    expected = hashlib.md5(f"{timestamp}{app_key}".encode("utf-8")).hexdigest().lower()
    return secrets.compare_digest(digest, expected)


def decrypt_raw_bytes(raw: bytes, key: bytes) -> bytes:
    """Decrypt AES-CBC payload formatted as 16-byte IV + PKCS7-padded ciphertext."""
    if len(raw) < 16:
        raise ValueError("Encrypted payload too short (missing 16-byte IV)")
    iv, ciphertext = raw[:16], raw[16:]
    return unpad(AES.new(key, AES.MODE_CBC, iv).decrypt(ciphertext), AES.block_size)


def encrypt_raw_bytes(payload: bytes, key: bytes, iv: bytes | None = None) -> bytes:
    """Encrypt raw bytes using AES-CBC with a 16-byte IV prefix and PKCS7 padding."""
    actual_iv = iv if iv is not None else os.urandom(16)
    if len(actual_iv) != 16:
        raise ValueError("AES-CBC IV must be 16 bytes")
    ciphertext = AES.new(key, AES.MODE_CBC, actual_iv).encrypt(pad(payload, AES.block_size))
    return actual_iv + ciphertext


def decrypt_bytes(raw: bytes, key: bytes) -> str:
    return decrypt_raw_bytes(raw, key).decode("utf-8")


def encrypt_string(text: str, key: bytes, iv: bytes | None = None) -> bytes:
    return encrypt_raw_bytes(text.encode("utf-8"), key, iv=iv)
