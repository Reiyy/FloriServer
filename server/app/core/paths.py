from __future__ import annotations

import os
import sys
from pathlib import Path

_SOURCE_SERVER_ROOT = Path(__file__).resolve().parents[2]


def _get_compiled_info() -> object | None:
    return globals().get("__compiled__")


def is_nuitka_compiled() -> bool:
    """Return True when running inside a Nuitka-compiled binary (onefile or standalone)."""
    return (
        _get_compiled_info() is not None
        or bool(os.environ.get("NUITKA_ONEFILE_DIRECTORY"))
        or bool(os.environ.get("NUITKA_ONEFILE_BINARY"))
    )


def is_packaged() -> bool:
    """Return True when running as a packaged binary (Nuitka or PyInstaller)."""
    return bool(getattr(sys, "frozen", False)) or is_nuitka_compiled()


def get_executable_path() -> Path:
    """Return the outer executable path when packaged, or sys.executable in source mode."""
    onefile_bin = os.environ.get("NUITKA_ONEFILE_BINARY")
    if onefile_bin:
        return Path(onefile_bin).resolve()

    compiled = _get_compiled_info()
    if compiled is not None:
        containing_dir = getattr(compiled, "containing_dir", None)
        orig_argv0 = getattr(compiled, "original_argv0", None)
        if containing_dir and orig_argv0:
            candidate = (Path(containing_dir) / Path(str(orig_argv0)).name).resolve()
            if candidate.is_file():
                return candidate
        proc_exe = getattr(compiled, "process_exe", None)
        if proc_exe:
            return Path(proc_exe).resolve()

    onefile_dir = os.environ.get("NUITKA_ONEFILE_DIRECTORY")
    if onefile_dir:
        orig_argv0 = os.environ.get("NUITKA_ORIGINAL_ARGV0") or (sys.argv[0] if sys.argv else "")
        exe_name = Path(orig_argv0).name if orig_argv0 else Path(sys.executable).name
        return (Path(onefile_dir) / exe_name).resolve()

    return Path(sys.executable).resolve()


def get_bundle_root() -> Path:
    """Return the read-only root directory holding bundled static assets (e.g. app/static/webui)."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return _SOURCE_SERVER_ROOT


def get_runtime_root() -> Path:
    """Return the external root directory for config.json, data/, and external Tables/."""
    compiled = _get_compiled_info()
    if compiled is not None:
        containing_dir = getattr(compiled, "containing_dir", None)
        if containing_dir:
            return Path(containing_dir).resolve()

    onefile_dir = os.environ.get("NUITKA_ONEFILE_DIRECTORY")
    if onefile_dir:
        return Path(onefile_dir).resolve()
    onefile_bin = os.environ.get("NUITKA_ONEFILE_BINARY")
    if onefile_bin:
        return Path(onefile_bin).resolve().parent
    if is_packaged():
        return Path(sys.executable).resolve().parent
    return _SOURCE_SERVER_ROOT
