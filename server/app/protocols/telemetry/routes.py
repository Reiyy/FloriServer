from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Body, Request


router = APIRouter(tags=["Telemetry"])


@router.post("/v2/event")
@router.post("/ve/event")
async def ingest_tapdb_event(body: Any = Body(default=None)) -> dict[str, Any]:
    return {"code": 200, "msg": "ok", "success": True, "now": int(time.time())}


@router.api_route("/logstores/{logstore}/track", methods=["GET", "POST"])
async def ingest_aliyun_sls(logstore: str, request: Request) -> dict[str, Any]:
    return {"status": "ok", "logstore": logstore}


@router.post("/api/{project_id}/envelope/")
@router.post("/api/{project_id}/store/")
async def ingest_sentry_envelope(project_id: str) -> dict[str, Any]:
    return {"id": "00000000000000000000000000000000"}
