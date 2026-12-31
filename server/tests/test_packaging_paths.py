from __future__ import annotations

import importlib
import sys
from pathlib import Path

from app.core import paths
from app.core.config import get_settings


def test_source_mode_paths_point_to_server_root(monkeypatch) -> None:
    monkeypatch.delenv("NUITKA_ONEFILE_DIRECTORY", raising=False)
    monkeypatch.delenv("NUITKA_ONEFILE_BINARY", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)

    expected_root = Path(__file__).resolve().parents[1]
    assert paths.is_nuitka_compiled() is False
    assert paths.is_packaged() is False
    assert paths.get_bundle_root() == expected_root
    assert paths.get_runtime_root() == expected_root


def test_nuitka_onefile_uses_external_binary_dir_and_internal_bundle_root(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace

    exe_dir = tmp_path / "release_pkg"
    exe_dir.mkdir(parents=True)
    fake_exe = exe_dir / "FloriServer.exe"
    fake_exe.write_bytes(b"")
    cache_exe = tmp_path / "cache" / "FloriServer.exe"
    cache_exe.parent.mkdir(parents=True)
    cache_exe.write_bytes(b"")

    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.delenv("NUITKA_ONEFILE_BINARY", raising=False)
    monkeypatch.delenv("NUITKA_ONEFILE_DIRECTORY", raising=False)
    monkeypatch.setitem(
        paths.__dict__,
        "__compiled__",
        SimpleNamespace(
            containing_dir=str(exe_dir),
            original_argv0=str(fake_exe),
            process_exe=str(cache_exe),
        ),
    )

    assert paths.is_nuitka_compiled() is True
    assert paths.is_packaged() is True
    assert paths.get_executable_path() == fake_exe.resolve()
    assert paths.get_runtime_root() == exe_dir.resolve()
    assert paths.get_bundle_root() == Path(__file__).resolve().parents[1]


def test_config_and_registry_pick_up_packaged_runtime_root(tmp_path: Path, monkeypatch) -> None:
    import app.core.config as cfg_mod
    import app.resources.registry as reg_mod
    import floriserver as run_mod

    exe_dir = tmp_path / "dist_server"
    exe_dir.mkdir(parents=True)
    fake_exe = exe_dir / "FloriServer.exe"
    fake_exe.write_bytes(b"")

    for env_key in (
        "FLORI_CONFIG_PATH", "ROTAENO_CONFIG_PATH",
        "FLORI_TABLES_DIR", "ROTAENO_TABLES_DIR",
        "FLORI_DATA_DIR", "ROTAENO_DATA_DIR",
        "FLORI_RESOURCES_DIR", "ROTAENO_RESOURCES_DIR",
        "FLORI_ICONS_DIR", "ROTAENO_ICONS_DIR",
        "FLORI_SEEDS_DIR", "ROTAENO_SEEDS_DIR",
        "FLORI_DB_PATH", "ROTAENO_DB_PATH",
    ):
        monkeypatch.delenv(env_key, raising=False)

    monkeypatch.delenv("NUITKA_ONEFILE_BINARY", raising=False)
    monkeypatch.setenv("NUITKA_ONEFILE_DIRECTORY", str(exe_dir))
    try:
        reloaded_cfg = importlib.reload(cfg_mod)
        reloaded_reg = importlib.reload(reg_mod)
        assert run_mod._is_packaged() is True
        assert reloaded_cfg.SERVER_ROOT == exe_dir.resolve()
        assert reloaded_cfg.DEFAULT_TABLES_DIR == (exe_dir / "Tables").resolve()
        assert reloaded_cfg.DEFAULT_DATA_DIR == (exe_dir / "data").resolve()
        assert reloaded_reg.DEFAULT_TABLES_DIR == (exe_dir / "Tables").resolve()

        settings = get_settings()
        assert settings.tables_dir == (exe_dir / "Tables").resolve()
        assert settings.data_dir == (exe_dir / "data").resolve()
        assert settings.config_path == (exe_dir / "config.json").resolve()
    finally:
        monkeypatch.delenv("NUITKA_ONEFILE_DIRECTORY", raising=False)
        importlib.reload(cfg_mod)
        importlib.reload(reg_mod)


def test_run_packaged_worker_executable_prefers_nuitka_process_exe(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace

    import floriserver as run_mod

    outer_dir = tmp_path / "outer"
    outer_dir.mkdir(parents=True)
    outer_exe = outer_dir / "FloriServer.exe"
    outer_exe.write_bytes(b"")

    cached_dir = tmp_path / "cache"
    cached_dir.mkdir(parents=True)
    cached_exe = cached_dir / "FloriServer.exe"
    cached_exe.write_bytes(b"")

    monkeypatch.setitem(
        run_mod.__dict__,
        "__compiled__",
        SimpleNamespace(
            containing_dir=str(outer_dir),
            original_argv0=str(outer_exe),
            process_exe=str(cached_exe),
        ),
    )
    assert run_mod._is_packaged() is True
    assert run_mod._get_packaged_worker_executable() == str(cached_exe)


def test_save_listen_config_falls_back_on_ebusy_bind_mount(tmp_path: Path, monkeypatch) -> None:
    import errno
    import json

    from app.core.config import save_listen_config_file

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text('{"admin_password": "keep-me", "port": 8080}\n', encoding="utf-8")

    def _raise_ebusy(_src, _dst):
        raise OSError(errno.EBUSY, "Device or resource busy")

    monkeypatch.setattr("app.core.config.os.replace", _raise_ebusy)
    save_listen_config_file(cfg_path, host="127.0.0.1", port=9090)

    saved = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert saved["host"] == "127.0.0.1"
    assert saved["port"] == 9090
    assert saved["admin_password"] == "keep-me"
    assert not cfg_path.with_suffix(".json.tmp").exists()
