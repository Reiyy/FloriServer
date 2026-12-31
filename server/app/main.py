from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.admin import router as admin_router
from app.core.config import Settings, get_settings
from app.core.errors import AppError, NotFoundError
from app.core.paths import get_bundle_root
from app.core.unmatched_tracker import (
    UnmatchedRequestTracker,
    preview_body_bytes,
    summarize_diagnostic_headers,
)
from app.protocols import (
    billboard_router,
    classes_router,
    functions_router,
    tapsdk_router,
    telemetry_router,
    users_router,
    xdg_router,
)
from app.protocols.common import resolve_protocol_domain
from app.protocols.leancloud.errors import format_business_error_payload
from app.protocols.leancloud.registry import cloud_registry
from app.services.container import ServiceContainer
from app.services.errors import BusinessError


logger = logging.getLogger("floriserver.server")


def _extract_header_value(scope: Scope, target_name: bytes) -> str:
    for raw_k, raw_v in scope.get("headers") or ():
        if raw_k.lower() == target_name:
            return raw_v.decode("latin-1").strip()
    return ""


class NormalizeAbsoluteUriMiddleware:
    """Normalize ProxyPin absolute-URI prefixes and record incoming target host & protocol domain."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            path = scope.get("path", "")
            candidate = path[1:] if path.startswith(("/http://", "/https://")) else path
            scope = dict(scope)
            state = dict(scope.get("state") or {})
            if candidate.startswith(("http://", "https://")):
                parts = urlsplit(candidate)
                new_path = parts.path or "/"
                scope["path"] = new_path
                scope["raw_path"] = new_path.encode("utf-8")
                if parts.query and not scope.get("query_string"):
                    scope["query_string"] = parts.query.encode("utf-8")
                if parts.netloc:
                    state["target_host"] = parts.netloc
            if not state.get("target_host"):
                host_hdr = _extract_header_value(scope, b"x-forwarded-host") or _extract_header_value(scope, b"host")
                if host_hdr:
                    state["target_host"] = host_hdr
            state["protocol_domain"] = resolve_protocol_domain(str(state.get("target_host") or ""))
            scope["state"] = state
        await self.app(scope, receive, send)


class UnmatchedCaptureMiddleware:
    """Zero-overhead pure ASGI middleware capturing 404 routes and bounded request body samples."""

    def __init__(self, app: ASGIApp, *, tracker: UnmatchedRequestTracker) -> None:
        self.app = app
        self.tracker = tracker

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        captured = bytearray()
        body_done = False
        method = str(scope.get("method") or "GET").upper()

        async def wrapped_receive():
            nonlocal body_done
            msg = await receive()
            if msg.get("type") == "http.request":
                chunk = msg.get("body") or b""
                if chunk and len(captured) < 1024:
                    captured.extend(chunk[: 1024 - len(captured)])
                if not msg.get("more_body", False):
                    body_done = True
            return msg

        status_code = 200

        async def wrapped_send(msg):
            nonlocal status_code
            if msg.get("type") == "http.response.start":
                status_code = int(msg.get("status") or 200)
            await send(msg)

        await self.app(scope, wrapped_receive, wrapped_send)

        path = str(scope.get("path") or "/")
        state = scope.get("state") or {}
        if (
            status_code == 404
            and path != "/favicon.ico"
            and not path.startswith("/admin")
            and not state.get("unmatched_recorded", False)
        ):
            if method in ("POST", "PUT", "PATCH") and not body_done:
                try:
                    while not body_done and len(captured) < 1024:
                        msg = await asyncio.wait_for(receive(), timeout=0.15)
                        if msg.get("type") != "http.request":
                            break
                        chunk = msg.get("body") or b""
                        if chunk:
                            captured.extend(chunk[: 1024 - len(captured)])
                        if not msg.get("more_body", False):
                            body_done = True
                except Exception:
                    pass

            target_host = str(state.get("target_host") or _extract_header_value(scope, b"host") or "-")
            query = (scope.get("query_string") or b"").decode("utf-8", errors="replace")
            self.tracker.record(
                kind="http",
                method=method,
                target_host=target_host,
                path_or_func=path,
                query_or_keys=query,
                sample_body=preview_body_bytes(bytes(captured)),
                sample_headers=summarize_diagnostic_headers(scope.get("headers") or ()),
            )
            logger.warning(
                "Unmatched route (candidate for future capture): %s %s (host=%s, query=%s)",
                method,
                path,
                target_host,
                query,
            )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FloriServer FastAPI application."""
    active_settings = settings or get_settings()
    container = ServiceContainer.build(active_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Started %s v%s (game=%s) | db=%s | users=%d | listings=%d | cloud_functions=%d",
            active_settings.app_name,
            active_settings.server_version,
            active_settings.client_version,
            active_settings.db_path,
            app.state.container.user_repo.count(),
            app.state.container.catalog_service.count_listings(),
            len(cloud_registry.list_names()),
        )
        yield

    app = FastAPI(
        title=active_settings.app_name,
        version=active_settings.server_version,
        description="Modular local server emulator for Rotaeno (LeanCloud + XDG + TapSDK + Billboard + Admin API).",
        lifespan=lifespan,
    )
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(active_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.exception_handler(BusinessError)
    async def business_error_handler(_: Request, exc: BusinessError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=format_business_error_payload(exc))

    @app.exception_handler(NotFoundError)
    async def not_found_handler(_: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": exc.message})

    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    app.include_router(users_router)
    app.include_router(classes_router)
    app.include_router(functions_router)
    app.include_router(xdg_router)
    app.include_router(tapsdk_router)
    app.include_router(billboard_router)
    app.include_router(telemetry_router)
    app.include_router(admin_router)

    @app.get("/")
    def root() -> dict[str, object]:
        return {
            "name": active_settings.app_name,
            "server_version": active_settings.server_version,
            "game_version": active_settings.client_version,
            "docs": "/docs",
            "admin_webui": "/admin",
            "admin_health": "/admin/api/v1/health",
            "cloud_functions": cloud_registry.list_names(),
        }

    icons_dirs = container.resources.icon_roots
    webui_dir = (get_bundle_root() / "app" / "static" / "webui").resolve()

    @app.get("/admin/icons/{icon_path:path}", include_in_schema=False)
    def serve_admin_icon(icon_path: str) -> FileResponse:
        for base_dir in icons_dirs:
            if not base_dir.is_dir():
                continue
            candidate = (base_dir / icon_path).resolve()
            if candidate.is_relative_to(base_dir) and candidate.is_file():
                return FileResponse(candidate, headers={"Cache-Control": "public, max-age=86400"})
        raise HTTPException(status_code=404, detail="Icon not found")

    @app.get("/admin", include_in_schema=False)
    @app.get("/admin/{full_path:path}", include_in_schema=False)
    def serve_admin_webui(full_path: str = "") -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        index_file = webui_dir / "index.html"
        if not index_file.is_file():
            raise HTTPException(status_code=404, detail="WebUI static bundle not built")
        if full_path:
            candidate = (webui_dir / full_path).resolve()
            if candidate.is_relative_to(webui_dir) and candidate.is_file():
                if full_path.startswith("assets/"):
                    return FileResponse(
                        candidate,
                        headers={"Cache-Control": "public, max-age=31536000, immutable"},
                    )
                return FileResponse(candidate)
        return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

    # Register last so NormalizeAbsoluteUriMiddleware runs outermost, followed by UnmatchedCaptureMiddleware
    if active_settings.log_unmatched_requests:
        app.add_middleware(UnmatchedCaptureMiddleware, tracker=container.unmatched_tracker)
    app.add_middleware(NormalizeAbsoluteUriMiddleware)

    return app
