from __future__ import annotations

import hashlib
import json
from pathlib import Path
import pytest

from app.services.save_codec import (
    account_save_filename,
    decrypt_bytes,
    decrypt_game_save,
    decrypt_item_key,
    decrypt_settings_save,
    encrypt_game_save,
    encrypt_item_key,
    encrypt_settings_save,
    reencrypt_item_key,
    shared_save_filename,
)


def test_deterministic_filenames() -> None:
    uid = "665c7fb11b3eb500083b4104"
    assert account_save_filename(uid) == hashlib.sha256(f"GameSave{uid}".encode("utf-8")).hexdigest()
    assert shared_save_filename() == hashlib.sha256(b"shared_Settings").hexdigest()


def test_game_save_encrypt_decrypt_roundtrip() -> None:
    uid = "665c7fb11b3eb500083b4104"
    sample = {"DisplayName": "TestPilot", "Gems": 420, "Songs": {"excez": {"IV": 1008500}}}
    iv = b"0123456789abcdef"

    blob = encrypt_game_save(sample, uid, iv=iv)
    assert blob[:16] == iv
    decoded = decrypt_game_save(blob, uid)
    assert decoded == sample

    with pytest.raises(Exception):
        decrypt_game_save(blob, "wrong_object_id_123456")


def test_settings_save_encrypt_decrypt_roundtrip() -> None:
    settings_obj = {"OffsetMs": -12, "AudioVolume": 0.9, "Language": "zh-Hans"}
    blob = encrypt_settings_save(settings_obj)
    assert decrypt_settings_save(blob) == settings_obj


def test_short_payload_rejected() -> None:
    with pytest.raises(ValueError, match="missing 16-byte IV"):
        decrypt_bytes(b"short", b"0" * 32)


def test_purchased_item_key_reencryption_and_seed_consistency() -> None:
    old_uid = "665c7faabd8b97410c3e11a8"
    new_uid = "69f0fd3bcd1a4022aa2a2252"
    raw_chart_key = bytes(range(32))

    enc_old = encrypt_item_key(raw_chart_key, old_uid, iv=b"0123456789abcdef")
    assert decrypt_item_key(enc_old, old_uid) == raw_chart_key

    enc_new = reencrypt_item_key(enc_old, old_uid, new_uid)
    assert decrypt_item_key(enc_new, new_uid) == raw_chart_key
    assert reencrypt_item_key("", old_uid, new_uid) == ""

    seed_path = Path(__file__).resolve().parents[1] / "Tables" / "seeds" / "default_user.json"
    bundle = json.loads(seed_path.read_text(encoding="utf-8"))
    uid = bundle["user"]["objectId"]
    non_empty = [
        (sid, pdata["key"])
        for sid, pdata in (bundle.get("purchasedItems") or {}).items()
        if pdata.get("key")
    ]
    assert len(non_empty) >= 1
    for sid, enc_key in non_empty:
        pt = decrypt_item_key(enc_key, uid)
        assert len(pt) == 32, f"Unexpected key length for {sid}"
