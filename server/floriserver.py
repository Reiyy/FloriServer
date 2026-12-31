from __future__ import annotations

import argparse
import logging
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.core.config import Settings

SERVER_ROOT = Path(__file__).resolve().parent
# Keep in sync with app.core.runtime.RESTART_EXIT_CODE so supervisor stays import-light.
_RESTART_EXIT_CODE = 75

logger = logging.getLogger("flori.launcher")


def _is_packaged() -> bool:
    return (
        bool(getattr(sys, "frozen", False))
        or "__compiled__" in globals()
        or bool(os.environ.get("NUITKA_ONEFILE_DIRECTORY"))
        or bool(os.environ.get("NUITKA_ONEFILE_BINARY"))
    )


def _get_packaged_worker_executable() -> str:
    compiled = globals().get("__compiled__")
    if compiled is not None:
        proc_exe = getattr(compiled, "process_exe", None)
        if proc_exe and Path(proc_exe).is_file():
            return str(proc_exe)
        containing_dir = getattr(compiled, "containing_dir", None)
        orig_argv0 = getattr(compiled, "original_argv0", None)
        if containing_dir and orig_argv0:
            candidate = Path(containing_dir) / Path(str(orig_argv0)).name
            if candidate.is_file():
                return str(candidate)
    if Path(sys.executable).is_file():
        return sys.executable
    if sys.argv and sys.argv[0] and Path(sys.argv[0]).is_file():
        return str(Path(sys.argv[0]).resolve())
    return sys.executable


def _prioritize_local_sys_path(server_root: Path) -> None:
    """Place local stdlib & non-project site-packages ahead of project/SMB root to cut import stat latency."""
    try:
        resolved_root = server_root.resolve()
        resolved_root_str = str(resolved_root)
    except OSError:
        resolved_root = server_root
        resolved_root_str = str(server_root)

    try:
        resolved_cwd_str = str(Path.cwd().resolve())
    except OSError:
        resolved_cwd_str = ""

    local_prefixes = tuple(
        dict.fromkeys(
            str(Path(p).resolve()).lower()
            for p in (sys.base_prefix, sys.base_exec_prefix, sys.prefix, sys.exec_prefix)
            if p
        )
    )

    front: list[str] = []
    project_entries: list[str] = []
    back: list[str] = []
    has_server_root = False

    for entry in sys.path:
        if entry in ("", "."):
            project_entries.append(entry)
            continue
        try:
            resolved_entry = Path(entry).resolve()
            resolved_str = str(resolved_entry)
        except OSError:
            back.append(entry)
            continue

        if resolved_str == resolved_root_str:
            has_server_root = True
            project_entries.append(entry)
            continue
        if resolved_cwd_str and resolved_str == resolved_cwd_str:
            project_entries.append(entry)
            continue

        norm = resolved_str.lower()
        is_unc = norm.startswith("\\\\")
        is_under_project = norm == resolved_root_str.lower() or norm.startswith(resolved_root_str.lower() + os.sep)
        is_under_local = any(norm == lp or norm.startswith(lp + os.sep) for lp in local_prefixes)
        if is_under_local and not is_unc and not is_under_project:
            if resolved_entry.name == "site-packages" and (resolved_entry / "app").exists():
                back.append(entry)
            else:
                front.append(entry)
        else:
            back.append(entry)

    if not has_server_root:
        project_entries.insert(0, resolved_root_str)

    sys.path[:] = front + project_entries + back


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Start the FloriServer local server.")
    parser.add_argument("-H", "--host", default=None, help="Override listen host (e.g. 0.0.0.0 or 127.0.0.1)")
    parser.add_argument("-p", "--port", type=int, default=None, help="Override listen port (1-65535)")
    parser.add_argument("-c", "--config", type=Path, default=None, help="Path to server config.json")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging & uvicorn auto-reload")
    parser.add_argument("--save", action="store_true", help="Persist --host/--port into config.json before starting")
    parser.add_argument(
        "--no-supervisor",
        action="store_true",
        help="Run server directly without restart supervisor wrapper",
    )
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    return parser


def _print_startup_banner(settings: Settings, host: str, port: int) -> None:
    from app.core.config import DEFAULT_ADMIN_PASSWORD
    from app.core.runtime import build_access_urls, detect_lan_ipv4_addresses

    lan_ips = detect_lan_ipv4_addresses()
    urls = build_access_urls(host, port, lan_ips)
    logger.info("欢迎使用FloriServer，FloriServer是完全免费的开源软件，仅供学习使用。")
    logger.info("Version       : %s v%s (game=%s)", settings.app_name, settings.server_version, settings.client_version)
    logger.info("Listening on %s:%d", host, port)
    for url in urls["webui_urls"]:
        logger.info("WebUI Console : %s", url)
    for target in urls["proxypin_targets"]:
        logger.info("ProxyPin Host : %s", target)
    if settings.admin_password == DEFAULT_ADMIN_PASSWORD:
        logger.warning(
            "WebUI Auth    : using default password; customize 'admin_password' in %s (or FLORI_ADMIN_PASSWORD)",
            settings.config_path,
        )
    else:
        logger.info("WebUI Auth    : password login enabled (%s)", settings.config_path)


def _run_worker(supervised: bool) -> int:
    packaged = _is_packaged()
    if not packaged:
        _prioritize_local_sys_path(SERVER_ROOT)

    from app.core.config import get_settings
    from app.core.errors import AppError
    from app.core.runtime import (
        RESTART_EXIT_CODE,
        is_restart_requested,
        probe_listen_available,
        register_runtime_server,
        validate_listen_host_port,
    )

    try:
        settings = get_settings()
        host, port = validate_listen_host_port(settings.host, settings.port)
        probe_listen_available(host, port)
    except (AppError, ValueError) as exc:
        logger.error("启动配置无效或端口不可用: %s", exc)
        return 1

    if settings.resources_dir is None or not (settings.resources_dir / "game_profile.json").is_file():
        logger.error(
            "未找到外部游戏资源目录 Tables（缺少 %s）。请将 Tables 目录放置于程序同级目录，或通过 FLORI_TABLES_DIR 指定。",
            (settings.resources_dir / "game_profile.json") if settings.resources_dir else "Tables/game_profile.json",
        )
        return 1

    import uvicorn
    from app.main import create_app

    _print_startup_banner(settings, host, port)

    if settings.debug and not packaged:
        register_runtime_server(host, port, debug=True, supervised=supervised, shutdown_handler=None)
        uvicorn.run(
            "app.main:create_app",
            factory=True,
            host=host,
            port=port,
            reload=True,
            log_level="debug",
        )
        return 0

    if settings.debug and packaged:
        logger.warning("打包可执行文件模式不支持热重载，将以 debug 日志级别启动服务。")

    app = create_app(settings)
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="debug" if settings.debug else "info",
    )
    server = uvicorn.Server(config)

    def trigger_shutdown() -> None:
        server.should_exit = True

    register_runtime_server(
        host,
        port,
        debug=False,
        supervised=supervised,
        shutdown_handler=trigger_shutdown,
    )

    try:
        server.run()
    except KeyboardInterrupt:
        return 0
    except OSError as exc:
        logger.error("绑定监听地址 %s:%d 失败: %s", host, port, exc)
        return 1

    if is_restart_requested():
        logger.info("Graceful shutdown complete; handing off to supervisor for restart.")
        return RESTART_EXIT_CODE
    return 0


def _run_supervisor(args: argparse.Namespace) -> int:
    child_env = os.environ.copy()
    child_env["FLORI_SUPERVISED"] = "1"
    child_env["ROTAENO_SUPERVISED"] = "1"
    if args.config is not None:
        resolved_cfg = str(args.config.resolve())
        child_env["FLORI_CONFIG_PATH"] = resolved_cfg
        child_env["ROTAENO_CONFIG_PATH"] = resolved_cfg
    if args.host is not None and not args.save:
        child_env["FLORI_CLI_HOST"] = str(args.host)
        child_env["ROTAENO_CLI_HOST"] = str(args.host)
    if args.port is not None and not args.save:
        child_env["FLORI_CLI_PORT"] = str(args.port)
        child_env["ROTAENO_CLI_PORT"] = str(args.port)
    if args.debug:
        child_env["FLORI_CLI_DEBUG"] = "true"
        child_env["ROTAENO_CLI_DEBUG"] = "true"

    if _is_packaged():
        from app.core.paths import get_runtime_root

        child_env["NUITKA_ONEFILE_DIRECTORY"] = str(get_runtime_root())
        compiled = globals().get("__compiled__")
        orig_argv0 = getattr(compiled, "original_argv0", None) if compiled is not None else None
        if orig_argv0:
            child_env["NUITKA_ORIGINAL_ARGV0"] = str(orig_argv0)
        worker_cmd = [_get_packaged_worker_executable(), "--worker"]
    else:
        worker_cmd = [sys.executable]
        if sys.version_info >= (3, 11):
            worker_cmd.append("-P")
        worker_cmd.extend([str(Path(__file__).resolve()), "--worker"])

    shutdown_requested = False
    active_proc: subprocess.Popen[bytes] | None = None

    def _handle_stop_signal(_signum: int, _frame: object) -> None:
        nonlocal shutdown_requested
        shutdown_requested = True
        proc = active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    prev_sigterm = None
    if hasattr(signal, "SIGTERM"):
        prev_sigterm = signal.signal(signal.SIGTERM, _handle_stop_signal)

    try:
        while not shutdown_requested:
            active_proc = subprocess.Popen(worker_cmd, env=child_env)
            try:
                rc = active_proc.wait()
            except KeyboardInterrupt:
                shutdown_requested = True
                try:
                    rc = active_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    active_proc.terminate()
                    active_proc.wait(timeout=3)
                return 0

            if shutdown_requested:
                return 0

            if rc == _RESTART_EXIT_CODE:
                for key in ("FLORI_CLI_HOST", "FLORI_CLI_PORT", "ROTAENO_CLI_HOST", "ROTAENO_CLI_PORT"):
                    child_env.pop(key, None)
                logger.info("Restarting server with updated configuration...")
                time.sleep(0.35)
                continue
            return rc
        return 0
    finally:
        if prev_sigterm is not None and hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, prev_sigterm)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    parser = _build_arg_parser()
    args = parser.parse_args()

    if args.worker:
        supervised = os.getenv("FLORI_SUPERVISED") == "1" or os.getenv("ROTAENO_SUPERVISED") == "1"
        raise SystemExit(_run_worker(supervised=supervised))

    logger.info("Starting FloriServer...")

    if args.config is not None:
        resolved_cfg = str(args.config.resolve())
        os.environ["FLORI_CONFIG_PATH"] = resolved_cfg
        os.environ["ROTAENO_CONFIG_PATH"] = resolved_cfg

    if args.save:
        if not _is_packaged():
            _prioritize_local_sys_path(SERVER_ROOT)
        from app.core.config import get_settings, resolve_config_path, save_listen_config_file
        from app.core.errors import AppError
        from app.core.runtime import validate_listen_host_port

        try:
            cfg_path = resolve_config_path(args.config)
            cur = get_settings(cfg_path)
            target_host = args.host if args.host is not None else cur.host
            target_port = args.port if args.port is not None else cur.port
            clean_host, clean_port = validate_listen_host_port(target_host, target_port)
            save_listen_config_file(cfg_path, host=clean_host, port=clean_port)
            logger.info("Saved listen config to %s (%s:%d)", cfg_path, clean_host, clean_port)
        except (AppError, ValueError) as exc:
            logger.error("保存配置失败: %s", exc)
            raise SystemExit(1)

    if args.no_supervisor:
        if args.host is not None and not args.save:
            os.environ["FLORI_CLI_HOST"] = str(args.host)
        if args.port is not None and not args.save:
            os.environ["FLORI_CLI_PORT"] = str(args.port)
        if args.debug:
            os.environ["FLORI_CLI_DEBUG"] = "true"
        raise SystemExit(_run_worker(supervised=False))

    raise SystemExit(_run_supervisor(args))


if __name__ == "__main__":
    main()
