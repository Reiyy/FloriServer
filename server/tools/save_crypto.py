from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SERVER_ROOT = Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from app.core.clock import format_dotnet_iso
from app.core.config import Settings, get_settings
from app.resources.registry import load_default_registry
from app.services.container import ServiceContainer
from app.services.save_codec import (
    account_save_filename,
    decrypt_game_save,
    decrypt_settings_save,
    encrypt_game_save,
    encrypt_settings_save,
    shared_save_filename,
)


def _cmd_filename(args: argparse.Namespace) -> None:
    print(f"Settings filename : {shared_save_filename('Settings')}")
    if args.user_id:
        print(f"GameSave filename : {account_save_filename(args.user_id, 'GameSave')}")


def _cmd_decrypt(args: argparse.Namespace) -> None:
    raw = args.input.read_bytes()
    if args.shared:
        data = decrypt_settings_save(raw)
    else:
        if not args.user_id:
            raise SystemExit("Either --user-id <objectId> or --shared is required.")
        data = decrypt_game_save(raw, args.user_id)

    rendered = json.dumps(data, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
        print(f"Decrypted JSON written to {args.output} ({len(rendered)} chars)")
    else:
        print(rendered[:2000])
        if len(rendered) > 2000:
            print(f"... ({len(rendered) - 2000} more chars; pass --output to save full JSON)")


def _cmd_encrypt(args: argparse.Namespace) -> None:
    data = json.loads(args.input.read_text(encoding="utf-8"))
    if args.shared:
        encrypted = encrypt_settings_save(data)
    else:
        if not args.user_id:
            raise SystemExit("Either --user-id <objectId> or --shared is required.")
        encrypted = encrypt_game_save(data, args.user_id)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(encrypted)
    print(f"Encrypted save written to {args.output} ({len(encrypted)} bytes)")


def _normalize_to_cloud_save(obj: dict[str, Any], prev_counter: int) -> dict[str, Any]:
    if "cloudSave" in obj and isinstance(obj["cloudSave"], dict):
        obj = obj["cloudSave"]
    if "CloudSaveCounter" in obj or "IsDirty" in obj:
        result = dict(obj)
        result["CloudSaveCounter"] = max(int(result.get("CloudSaveCounter", 0) or 0), prev_counter + 1)
        result.setdefault("UTCLastModified", {"__type": "Date", "iso": format_dotnet_iso(utc=True)})
        return result
    return {
        "data": obj,
        "IsDirty": False,
        "UTCLastModified": {"__type": "Date", "iso": format_dotnet_iso(utc=True)},
        "DeviceModel": "LocalImport",
        "ClientVersion": load_default_registry().profile.client_version,
        "CloudSaveCounter": prev_counter + 1,
    }


def _cmd_import_save(args: argparse.Namespace) -> None:
    base = get_settings()
    settings = Settings(
        tables_dir=base.tables_dir,
        data_dir=base.data_dir,
        resources_dir=base.resources_dir,
        icons_dir=base.icons_dir,
        db_path=args.db or base.db_path,
        seeds_dir=base.seeds_dir,
        client_version=base.client_version,
        auto_seed_on_startup=False,
    )
    container = ServiceContainer.build(settings)

    user = container.user_repo.get_by_object_id(args.user_id) if args.user_id else container.user_repo.get_first()
    if user is None:
        raise SystemExit("Target user not found in database.")
    user_id = user["object_id"]

    raw = args.input.read_bytes()
    if raw.lstrip().startswith(b"{"):
        parsed = json.loads(raw.decode("utf-8"))
    else:
        parsed = decrypt_game_save(raw, user_id)

    existing = container.cloudsave_repo.get_by_user_id(user_id)
    prev_counter = int(existing["cloudSave"].get("CloudSaveCounter", 0)) if existing else 0
    cloud_save = _normalize_to_cloud_save(parsed, prev_counter)

    if existing:
        res = container.cloudsave_service.update_save(existing["objectId"], user_id, cloud_save)
    else:
        res = container.cloudsave_service.create_save(user_id, cloud_save)
    print(f"Imported CloudSave for user {user_id}: objectId={res['objectId']}, counter={cloud_save['CloudSaveCounter']}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Rotaeno local save AES-256-CBC tool & importer.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_fn = sub.add_parser("filename", help="Compute SHA-256 local save filenames.")
    p_fn.add_argument("--user-id", default="", help="LeanCloud user objectId.")
    p_fn.set_defaults(func=_cmd_filename)

    p_dec = sub.add_parser("decrypt", help="Decrypt a local GameSave or Settings file.")
    p_dec.add_argument("--input", type=Path, required=True, help="Path to encrypted local save file.")
    p_dec.add_argument("--output", type=Path, default=None, help="Output JSON file path.")
    p_dec.add_argument("--user-id", default="", help="LeanCloud user objectId (for GameSave).")
    p_dec.add_argument("--shared", action="store_true", help="Decrypt shared Settings save.")
    p_dec.set_defaults(func=_cmd_decrypt)

    p_enc = sub.add_parser("encrypt", help="Encrypt a JSON file back to local GameSave or Settings format.")
    p_enc.add_argument("--input", type=Path, required=True, help="Path to plaintext JSON save.")
    p_enc.add_argument("--output", type=Path, required=True, help="Output encrypted binary path.")
    p_enc.add_argument("--user-id", default="", help="LeanCloud user objectId (for GameSave).")
    p_enc.add_argument("--shared", action="store_true", help="Encrypt shared Settings save.")
    p_enc.set_defaults(func=_cmd_encrypt)

    p_imp = sub.add_parser("import-save", help="Import an encrypted or JSON local save into SQLite CloudSave.")
    p_imp.add_argument("--input", type=Path, required=True, help="Encrypted GameSave or JSON file path.")
    p_imp.add_argument("--user-id", default="", help="Target user objectId (defaults to primary user).")
    p_imp.add_argument("--db", type=Path, default=None, help="Override SQLite database path.")
    p_imp.set_defaults(func=_cmd_import_save)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
