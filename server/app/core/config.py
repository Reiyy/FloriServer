from __future__ import annotations

import errno
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.paths import get_runtime_root


SERVER_ROOT = get_runtime_root()
DEFAULT_CONFIG_PATH = SERVER_ROOT / "config.json"
DEFAULT_TABLES_DIR = SERVER_ROOT / "Tables"
DEFAULT_DATA_DIR = SERVER_ROOT / "data"
DEFAULT_RESOURCES_DIR = DEFAULT_TABLES_DIR
DEFAULT_ICONS_DIR = DEFAULT_TABLES_DIR / "icons"
DEFAULT_SEEDS_DIR = DEFAULT_TABLES_DIR / "seeds"
DEFAULT_ADMIN_PASSWORD = "floriserver"
SERVER_VERSION = "1.0.0"


def _env_compat(flori_key: str, legacy_key: str, default: str = "") -> str:
    val = os.getenv(flori_key)
    if val is not None and val.strip() != "":
        return val.strip()
    leg = os.getenv(legacy_key)
    if leg is not None and leg.strip() != "":
        return leg.strip()
    return default


def _env_compat_raw(flori_key: str, legacy_key: str) -> str | None:
    val = os.getenv(flori_key)
    if val is not None:
        return val
    return os.getenv(legacy_key)


def _read_profile_summary(resources_dir: Path) -> dict[str, Any]:
    """Read basic client/SDK identity fields from game_profile.json without importing app.resources."""
    candidates = [
        resources_dir / "game_profile.json",
        DEFAULT_RESOURCES_DIR / "game_profile.json",
    ]
    for path in candidates:
        if path.is_file():
            try:
                parsed = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(parsed, dict):
                    return parsed
            except (OSError, json.JSONDecodeError):
                continue
    return {}


def resolve_config_path(explicit: Path | None = None) -> Path:
    if explicit is not None:
        return explicit.resolve()
    env_cfg = _env_compat("FLORI_CONFIG_PATH", "ROTAENO_CONFIG_PATH")
    if env_cfg:
        return Path(env_cfg).resolve()
    return DEFAULT_CONFIG_PATH


def load_config_file(config_path: Path) -> dict[str, Any]:
    if not config_path.is_file():
        return {}
    raw = config_path.read_text(encoding="utf-8-sig")
    if not raw.strip():
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError(f"配置文件根节点必须为 JSON 对象: {config_path}")
    return parsed


def save_listen_config_file(config_path: Path, *, host: str, port: int) -> Path:
    """Atomically persist `host` and `port` into `config.json`, preserving other keys."""
    existing: dict[str, Any] = {}
    if config_path.is_file():
        try:
            existing = load_config_file(config_path)
        except Exception:
            existing = {}

    payload = dict(existing)
    payload["host"] = host
    payload["port"] = int(port)

    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = config_path.with_suffix(".json.tmp")
    tmp_path.write_text(serialized, encoding="utf-8")
    try:
        os.replace(tmp_path, config_path)
    except OSError as exc:
        if exc.errno not in (errno.EBUSY, errno.EXDEV, errno.EPERM):
            raise
        # Single-file bind mounts (e.g. Docker -v ./config.json:/app/config.json) disallow inode replacement.
        config_path.write_text(serialized, encoding="utf-8")
        tmp_path.unlink(missing_ok=True)
    return config_path


def _parse_bool(val: Any, default: bool) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("1", "true", "yes", "on")


def _parse_port(val: Any, default: int = 8080) -> int:
    if val is None or str(val).strip() == "":
        return default
    return int(val)


def _resolve_admin_password(file_cfg: dict[str, Any]) -> str:
    env_raw = _env_compat_raw("FLORI_ADMIN_PASSWORD", "ROTAENO_ADMIN_PASSWORD")
    if env_raw is not None and env_raw.strip() != "":
        return env_raw

    file_raw = file_cfg.get("admin_password")
    if file_raw is not None and not isinstance(file_raw, bool):
        candidate = str(file_raw)
        if candidate.strip() != "":
            return candidate
    return DEFAULT_ADMIN_PASSWORD


@dataclass(frozen=True)
class Settings:
    """Infrastructure settings with identity defaults loaded from game_profile.json."""

    app_name: str = "FloriServer"
    server_version: str = SERVER_VERSION
    host: str = "0.0.0.0"
    port: int = 8080
    debug: bool = False

    config_path: Path = field(default_factory=resolve_config_path)
    tables_dir: Path = field(default_factory=lambda: DEFAULT_TABLES_DIR)
    data_dir: Path = field(default_factory=lambda: DEFAULT_DATA_DIR)
    resources_dir: Path | None = None
    icons_dir: Path | None = None
    seeds_dir: Path | None = None
    db_path: Path | None = None

    client_version: str = ""
    lc_app_id: str = ""
    lc_app_key: str = ""
    xd_client_id: str = ""
    xd_app_id: int = 0
    supported_client_min_version: str = ""

    strict_lc_sign: bool = False
    auto_seed_on_startup: bool = True
    log_unmatched_requests: bool = True
    admin_password: str = DEFAULT_ADMIN_PASSWORD
    cors_origins: tuple[str, ...] = field(default_factory=lambda: ("*",))

    def __post_init__(self) -> None:
        if not str(self.server_version).strip():
            object.__setattr__(self, "server_version", SERVER_VERSION)
        if not str(self.admin_password).strip():
            object.__setattr__(self, "admin_password", DEFAULT_ADMIN_PASSWORD)
        resolved_res = self.resources_dir if self.resources_dir is not None else self.tables_dir
        resolved_icons = self.icons_dir if self.icons_dir is not None else (self.tables_dir / "icons")
        resolved_seeds = self.seeds_dir if self.seeds_dir is not None else (self.tables_dir / "seeds")
        resolved_db = self.db_path if self.db_path is not None else (self.data_dir / "runtime" / "rotaeno.db")
        object.__setattr__(self, "resources_dir", resolved_res)
        object.__setattr__(self, "icons_dir", resolved_icons)
        object.__setattr__(self, "seeds_dir", resolved_seeds)
        object.__setattr__(self, "db_path", resolved_db)

        if (
            not self.client_version
            or not self.lc_app_id
            or not self.lc_app_key
            or not self.xd_client_id
            or not self.xd_app_id
            or not self.supported_client_min_version
        ):
            profile_raw = _read_profile_summary(resolved_res)
            if not self.client_version:
                object.__setattr__(self, "client_version", str(profile_raw.get("client_version") or "2.99.0"))
            if not self.supported_client_min_version:
                object.__setattr__(
                    self,
                    "supported_client_min_version",
                    str(profile_raw.get("supported_client_min_version") or "2.0.0"),
                )
            if not self.lc_app_id:
                object.__setattr__(self, "lc_app_id", str(profile_raw.get("lc_app_id") or ""))
            if not self.lc_app_key:
                object.__setattr__(self, "lc_app_key", str(profile_raw.get("lc_app_key") or ""))
            if not self.xd_client_id:
                object.__setattr__(self, "xd_client_id", str(profile_raw.get("xd_client_id") or ""))
            if not self.xd_app_id:
                object.__setattr__(self, "xd_app_id", int(profile_raw.get("xd_app_id") or 0))


def get_settings(config_path: Path | None = None, *, ignore_cli: bool = False) -> Settings:
    """Resolve settings at call time: CLI override > Env vars > config.json > game_profile/defaults."""
    resolved_cfg = resolve_config_path(config_path)
    file_cfg = load_config_file(resolved_cfg)

    cli_host = "" if ignore_cli else _env_compat("FLORI_CLI_HOST", "ROTAENO_CLI_HOST")
    cli_port = "" if ignore_cli else _env_compat("FLORI_CLI_PORT", "ROTAENO_CLI_PORT")
    env_host = _env_compat("FLORI_HOST", "ROTAENO_HOST")
    env_port = _env_compat("FLORI_PORT", "ROTAENO_PORT")

    host = cli_host or env_host or str(file_cfg.get("host") or "").strip() or "0.0.0.0"
    port = _parse_port(cli_port or env_port or file_cfg.get("port"), default=8080)

    debug_raw = _env_compat_raw("FLORI_DEBUG", "ROTAENO_DEBUG")
    if not ignore_cli:
        cli_debug = _env_compat("FLORI_CLI_DEBUG", "ROTAENO_CLI_DEBUG")
        if cli_debug:
            debug_raw = cli_debug
    debug = _parse_bool(debug_raw if debug_raw is not None else file_cfg.get("debug"), False)

    data_dir = Path(_env_compat("FLORI_DATA_DIR", "ROTAENO_DATA_DIR") or file_cfg.get("data_dir") or str(DEFAULT_DATA_DIR))
    tables_dir = Path(
        _env_compat("FLORI_TABLES_DIR", "ROTAENO_TABLES_DIR")
        or file_cfg.get("tables_dir")
        or str(DEFAULT_TABLES_DIR)
    )
    resources_dir = Path(
        _env_compat("FLORI_RESOURCES_DIR", "ROTAENO_RESOURCES_DIR")
        or file_cfg.get("resources_dir")
        or str(tables_dir)
    )
    icons_dir = Path(
        _env_compat("FLORI_ICONS_DIR", "ROTAENO_ICONS_DIR")
        or file_cfg.get("icons_dir")
        or str(tables_dir / "icons")
    )
    seeds_dir = Path(
        _env_compat("FLORI_SEEDS_DIR", "ROTAENO_SEEDS_DIR")
        or file_cfg.get("seeds_dir")
        or str(tables_dir / "seeds")
    )
    db_path = Path(
        _env_compat("FLORI_DB_PATH", "ROTAENO_DB_PATH")
        or file_cfg.get("db_path")
        or str(data_dir / "runtime" / "rotaeno.db")
    )

    profile_raw = _read_profile_summary(resources_dir)

    strict_env = _env_compat_raw("FLORI_STRICT_LC_SIGN", "ROTAENO_STRICT_LC_SIGN")
    strict_lc_sign = _parse_bool(strict_env if strict_env is not None else file_cfg.get("strict_lc_sign"), False)

    auto_seed_env = _env_compat_raw("FLORI_AUTO_SEED", "ROTAENO_AUTO_SEED")
    auto_seed = _parse_bool(auto_seed_env if auto_seed_env is not None else file_cfg.get("auto_seed"), True)

    log_unmatched_env = _env_compat_raw("FLORI_LOG_UNMATCHED", "ROTAENO_LOG_UNMATCHED")
    log_unmatched = _parse_bool(
        log_unmatched_env if log_unmatched_env is not None else file_cfg.get("log_unmatched"),
        True,
    )

    min_ver = (
        _env_compat("FLORI_MIN_VERSION", "ROTAENO_MIN_VERSION")
        or str(file_cfg.get("min_version") or "")
        or str(profile_raw.get("supported_client_min_version") or "2.0.0")
    )
    client_ver = (
        _env_compat("FLORI_CLIENT_VERSION", "ROTAENO_CLIENT_VERSION")
        or str(file_cfg.get("client_version") or "")
        or str(profile_raw.get("client_version") or "2.99.0")
    )

    return Settings(
        host=host,
        port=port,
        debug=debug,
        config_path=resolved_cfg,
        tables_dir=tables_dir,
        data_dir=data_dir,
        resources_dir=resources_dir,
        icons_dir=icons_dir,
        seeds_dir=seeds_dir,
        db_path=db_path,
        client_version=client_ver,
        lc_app_id=_env_compat("FLORI_LC_APP_ID", "ROTAENO_LC_APP_ID") or str(profile_raw.get("lc_app_id") or ""),
        lc_app_key=_env_compat("FLORI_LC_APP_KEY", "ROTAENO_LC_APP_KEY") or str(profile_raw.get("lc_app_key") or ""),
        xd_client_id=_env_compat("FLORI_XD_CLIENT_ID", "ROTAENO_XD_CLIENT_ID") or str(profile_raw.get("xd_client_id") or ""),
        xd_app_id=int(_env_compat("FLORI_XD_APP_ID", "ROTAENO_XD_APP_ID") or str(profile_raw.get("xd_app_id") or 0)),
        strict_lc_sign=strict_lc_sign,
        auto_seed_on_startup=auto_seed,
        log_unmatched_requests=log_unmatched,
        admin_password=_resolve_admin_password(file_cfg),
        supported_client_min_version=min_ver,
    )


def get_listen_config_state(settings: Settings) -> dict[str, Any]:
    """Return persisted file listen values and whether shell env vars currently override them."""
    file_cfg: dict[str, Any] = {}
    if settings.config_path.is_file():
        try:
            file_cfg = load_config_file(settings.config_path)
        except Exception:
            file_cfg = {}

    configured_host = str(file_cfg.get("host") or "").strip() or "0.0.0.0"
    try:
        configured_port = _parse_port(file_cfg.get("port"), default=8080)
    except (TypeError, ValueError):
        configured_port = 8080

    env_host = _env_compat("FLORI_HOST", "ROTAENO_HOST") or None
    env_port_raw = _env_compat("FLORI_PORT", "ROTAENO_PORT")
    env_port = int(env_port_raw) if env_port_raw.isdigit() else None

    cli_host = _env_compat("FLORI_CLI_HOST", "ROTAENO_CLI_HOST") or None
    cli_port_raw = _env_compat("FLORI_CLI_PORT", "ROTAENO_CLI_PORT")
    cli_port = int(cli_port_raw) if cli_port_raw.isdigit() else None

    return {
        "configured_host": configured_host,
        "configured_port": configured_port,
        "config_file_exists": settings.config_path.is_file(),
        "config_path": str(settings.config_path),
        "env_override_host": env_host,
        "env_override_port": env_port,
        "cli_override_host": cli_host,
        "cli_override_port": cli_port,
    }
