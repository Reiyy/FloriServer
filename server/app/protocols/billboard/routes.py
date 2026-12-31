from __future__ import annotations

import html
import json
from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request, Response
from fastapi.responses import HTMLResponse

from app.protocols.common import virtual_now_ts
from app.protocols.leancloud.deps import get_container
from app.services.container import ServiceContainer


router = APIRouter(tags=["Billboard"])


@router.get("/billboard/rest-api/v1/pattern/detail-all")
async def get_pattern_detail_all(container: ServiceContainer = Depends(get_container)) -> dict[str, Any]:
    return container.billboard_service.get_pattern_detail_payload()


@router.post("/billboard/rest-api/v1/dot/read")
async def mark_billboard_dot_read(
    body: dict[str, Any] = Body(default_factory=dict),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.billboard_service.get_dot_read_payload()


@router.post("/billboard/rest-api/v1/dot/submit")
async def submit_billboard_dot_read(
    body: dict[str, Any] = Body(default_factory=dict),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return {"success": True, "data": {"msg": "ok"}, "now": virtual_now_ts(container)}


@router.post("/billboard/rest-api/v1/announcement/list")
async def list_announcements(
    request: Request,
    body: dict[str, Any] = Body(default_factory=dict),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    hint = " ".join(
        [
            str(request.query_params),
            str(body.get("template") or ""),
            str(body.get("type") or ""),
            str(body.get("category") or ""),
            str(body.get("short_title") or ""),
        ]
    ).lower()
    section = "announcement_activity" if "activity" in hint else "announcement_game"
    return container.billboard_service.get_announcement_list_payload(section)


@router.get("/billboard/rest-api/v1/announcement/detail")
async def get_announcement_detail(
    id: int = Query(...),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.billboard_service.get_billboard_detail(id)


@router.get("/webapp/favicon.ico", include_in_schema=False)
async def billboard_favicon() -> Response:
    return Response(status_code=204)


@router.get("/webapp/{client_id}", response_class=HTMLResponse)
@router.get("/webapp/{client_id}/{sub_path:path}", response_class=HTMLResponse)
async def render_billboard_webapp(
    client_id: str,
    sub_path: str = "",
    container: ServiceContainer = Depends(get_container),
) -> str:
    safe_id = html.escape(client_id, quote=True)
    bb_view = container.billboard_service.get_billboard_view()
    payload_json = json.dumps(
        {
            "game": bb_view.get("game_notices") or [],
            "activity": bb_view.get("activity_notices") or [],
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")
    return container.resources.render_billboard_html(
        safe_client_id=safe_id,
        payload_json=payload_json,
    )
