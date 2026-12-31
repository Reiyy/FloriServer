from __future__ import annotations

import inspect
import json
import logging
from typing import Any

from fastapi import APIRouter, Body, Depends, Request

# Ensure all handler modules register themselves on import
import app.protocols.leancloud.handlers  # noqa: F401
from app.core.unmatched_tracker import summarize_diagnostic_headers
from app.protocols.leancloud.deps import get_container, get_optional_user, verify_leancloud_headers
from app.protocols.leancloud.errors import LeanCloudError
from app.protocols.leancloud.registry import CloudFunctionContext, cloud_registry
from app.services.container import ServiceContainer
from app.services.errors import ApiErrorCode


logger = logging.getLogger("floriserver.leancloud")
router = APIRouter(prefix="/1.1", tags=["LeanCloud Functions"], dependencies=[Depends(verify_leancloud_headers)])


@router.post("/call/{func_name}")
@router.post("/functions/{func_name}")
async def invoke_cloud_function(
    func_name: str,
    request: Request,
    payload: dict[str, Any] = Body(default_factory=dict),
    current_user: dict[str, Any] | None = Depends(get_optional_user),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    handler = cloud_registry.get(func_name)
    if handler is None:
        if container.settings.log_unmatched_requests:
            request.state.unmatched_recorded = True
            target_host = getattr(request.state, "target_host", None) or request.headers.get("host", "-")
            keys_summary = ",".join(sorted(str(k) for k in payload.keys()))
            sample_body = json.dumps(payload, ensure_ascii=False)[:1024] if payload else ""
            container.unmatched_tracker.record(
                kind="cloud_function",
                method="POST",
                target_host=str(target_host),
                path_or_func=func_name,
                query_or_keys=keys_summary,
                sample_body=sample_body,
                sample_headers=summarize_diagnostic_headers(request.headers.raw),
            )
        logger.warning("Unimplemented LeanCloud Cloud Function called: %s payload=%s", func_name, payload)
        raise LeanCloudError(
            f"Cloud function '{func_name}' is not implemented yet",
            lc_code=141,
            api_code=ApiErrorCode.GW_INTERNAL_ERROR,
            status_code=404,
        )

    ctx = CloudFunctionContext(container=container, user=current_user, payload=payload)
    result = handler(ctx)
    if inspect.isawaitable(result):
        result = await result
    return {"result": result}
