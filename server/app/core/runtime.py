from __future__ import annotations

import ipaddress
import os
import re
import socket
import threading
import uuid
from dataclasses import dataclass
from typing import Callable

from app.core.errors import AppError

RESTART_EXIT_CODE = 75
BOOT_ID = uuid.uuid4().hex[:12]

_HOSTNAME_RE = re.compile(
    r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*$"
)


@dataclass
class _RuntimeServerState:
    active_host: str | None = None
    active_port: int | None = None
    supervised: bool = False
    debug_mode: bool = False
    restart_requested: bool = False
    shutdown_handler: Callable[[], None] | None = None


_lock = threading.Lock()
_state = _RuntimeServerState()


def register_runtime_server(
    host: str,
    port: int,
    *,
    debug: bool = False,
    supervised: bool | None = None,
    shutdown_handler: Callable[[], None] | None = None,
) -> None:
    """Record active listen socket metadata and graceful shutdown callback for the current worker."""
    with _lock:
        _state.active_host = host
        _state.active_port = int(port)
        _state.debug_mode = bool(debug)
        if supervised is None:
            _state.supervised = (
                os.getenv("FLORI_SUPERVISED") == "1" or os.getenv("ROTAENO_SUPERVISED") == "1"
            )
        else:
            _state.supervised = bool(supervised)
        _state.restart_requested = False
        _state.shutdown_handler = shutdown_handler


def clear_runtime_server() -> None:
    """Reset runtime server state (primarily for tests)."""
    with _lock:
        _state.active_host = None
        _state.active_port = None
        _state.supervised = False
        _state.debug_mode = False
        _state.restart_requested = False
        _state.shutdown_handler = None


def get_active_listen(fallback_host: str, fallback_port: int) -> tuple[str, int]:
    """Return currently bound (host, port), falling back to configured settings when not started via floriserver.py."""
    with _lock:
        host = _state.active_host or fallback_host
        port = _state.active_port or int(fallback_port)
    return host, port


def get_restart_capability(debug: bool) -> tuple[bool, str | None]:
    """Check whether in-place WebUI restart is supported in the current execution mode."""
    with _lock:
        supervised = _state.supervised or (
            os.getenv("FLORI_SUPERVISED") == "1" or os.getenv("ROTAENO_SUPERVISED") == "1"
        )
        has_handler = _state.shutdown_handler is not None
        in_debug = _state.debug_mode or debug
    if in_debug:
        return False, "调试热重载模式下不支持网页重启，请在终端按 Ctrl+C 后重启"
    if not supervised or not has_handler:
        return False, "当前非 floriserver.py 托管模式启动，请在终端手动重启服务端"
    return True, None


def request_restart(delay_seconds: float = 0.25) -> None:
    """Schedule graceful server shutdown so the supervisor restarts with updated config."""
    with _lock:
        handler = _state.shutdown_handler
        already = _state.restart_requested
        _state.restart_requested = True
    if handler is not None and not already:
        timer = threading.Timer(max(0.05, delay_seconds), handler)
        timer.daemon = True
        timer.start()


def is_restart_requested() -> bool:
    with _lock:
        return _state.restart_requested


def validate_listen_host_port(raw_host: str, raw_port: int) -> tuple[str, int]:
    """Validate and normalize user-supplied listen host and TCP port."""
    host = (raw_host or "").strip()
    if host.startswith("[") and host.endswith("]") and len(host) > 2:
        host = host[1:-1].strip()
    if not host:
        raise AppError("监听地址不能为空", status_code=400)
    if "://" in host or "/" in host or any(ch.isspace() for ch in host):
        raise AppError("监听地址只需填写 IP 或主机名（如 0.0.0.0 或 127.0.0.1），不要包含协议或路径", status_code=400)

    is_ip = False
    try:
        ipaddress.ip_address(host)
        is_ip = True
    except ValueError:
        pass

    if not is_ip:
        if ":" in host:
            raise AppError("监听地址请勿包含端口号，端口请在下方单独填写", status_code=400)
        if len(host) > 253 or not _HOSTNAME_RE.match(host):
            raise AppError(f"无效的监听地址: {host}", status_code=400)

    try:
        port = int(raw_port)
    except (TypeError, ValueError) as exc:
        raise AppError("监听端口必须是整数", status_code=400) from exc
    if not (1 <= port <= 65535):
        raise AppError("监听端口必须在 1 到 65535 之间", status_code=400)
    return host, port


def detect_lan_ipv4_addresses() -> list[str]:
    """Best-effort discovery of non-loopback local IPv4 addresses for LAN/ProxyPin guidance."""
    found: list[str] = []

    def _add(ip_str: str) -> None:
        clean = ip_str.strip()
        if not clean or clean in found:
            return
        try:
            addr = ipaddress.ip_address(clean)
        except ValueError:
            return
        if addr.version != 4 or addr.is_loopback or addr.is_link_local or addr.is_unspecified:
            return
        found.append(clean)

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 80))
            _add(probe.getsockname()[0])
    except OSError:
        pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            if info[4]:
                _add(str(info[4][0]))
    except OSError:
        pass

    return found


def format_url_host(host: str) -> str:
    try:
        addr = ipaddress.ip_address(host)
        if addr.version == 6:
            return f"[{host}]"
    except ValueError:
        pass
    return host


def build_access_urls(host: str, port: int, lan_ips: list[str] | None = None) -> dict[str, list[str]]:
    """Build clickable WebUI URLs and ProxyPin forwarding target URLs for the given bind address."""
    ips = lan_ips if lan_ips is not None else detect_lan_ipv4_addresses()
    if host in ("0.0.0.0", "::", ""):
        webui_hosts = ["127.0.0.1", *ips]
        proxypin_hosts = [*ips, "127.0.0.1"] if ips else ["127.0.0.1"]
    else:
        formatted = format_url_host(host)
        webui_hosts = [formatted]
        proxypin_hosts = [formatted]

    return {
        "webui_urls": [f"http://{h}:{port}/admin" for h in webui_hosts],
        "proxypin_targets": [f"http://{h}:{port}" for h in proxypin_hosts],
    }


def probe_listen_available(
    host: str,
    port: int,
    *,
    active_host: str | None = None,
    active_port: int | None = None,
) -> None:
    """Verify the target (host, port) can be bound, skipping when overlapping our own active socket."""
    if active_port is not None and port == active_port:
        if host == active_host:
            return
        if active_host in ("0.0.0.0", "::") or host in ("0.0.0.0", "::"):
            return

    try:
        infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM, 0, socket.AI_PASSIVE)
    except socket.gaierror as exc:
        raise AppError(f"无法解析监听地址 '{host}': {exc}", status_code=400) from exc

    last_err: OSError | None = None
    for family, socktype, proto, _, sockaddr in infos:
        sock = socket.socket(family, socktype, proto)
        try:
            sock.bind(sockaddr)
            return
        except OSError as exc:
            last_err = exc
        finally:
            sock.close()

    if last_err is not None:
        raise AppError(
            f"无法监听 {host}:{port}（端口可能已被占用、地址不可用或缺少权限）: {last_err}",
            status_code=409,
        )
