from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request, status

from app.core.unmatched_tracker import summarize_diagnostic_headers
from app.protocols.leancloud.deps import get_container, get_current_user, get_optional_user, verify_leancloud_headers
from app.protocols.leancloud.errors import LeanCloudError
from app.services.container import ServiceContainer


router = APIRouter(prefix="/1.1/classes", tags=["LeanCloud Classes"], dependencies=[Depends(verify_leancloud_headers)])


def _extract_user_id_from_where(where_raw: str | None, fallback_user: dict[str, Any] | None) -> str | None:
    if where_raw:
        try:
            parsed = json.loads(where_raw)
            user_filter = parsed.get("user")
            if isinstance(user_filter, dict) and user_filter.get("objectId"):
                return str(user_filter["objectId"])
        except json.JSONDecodeError:
            pass
    return fallback_user["object_id"] if fallback_user else None


def _record_unmatched_class(
    request: Request,
    container: ServiceContainer,
    *,
    method: str,
    body: dict[str, Any] | None = None,
) -> None:
    if not container.settings.log_unmatched_requests:
        return
    request.state.unmatched_recorded = True
    target_host = getattr(request.state, "target_host", None) or request.headers.get("host", "-")
    query_or_keys = request.url.query
    if not query_or_keys and isinstance(body, dict) and body:
        query_or_keys = ",".join(sorted(str(k) for k in body.keys()))
    sample_body = json.dumps(body, ensure_ascii=False)[:1024] if isinstance(body, dict) and body else ""
    container.unmatched_tracker.record(
        kind="leancloud_class",
        method=method,
        target_host=str(target_host),
        path_or_func=request.url.path,
        query_or_keys=query_or_keys,
        sample_body=sample_body,
        sample_headers=summarize_diagnostic_headers(request.headers.raw),
    )


@router.get("/{class_name}")
async def query_class_objects(
    class_name: str,
    request: Request,
    where: str | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=1000, ge=1, le=1000),
    current_user: dict[str, Any] | None = Depends(get_optional_user),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    if class_name == "CloudSave":
        target_uid = _extract_user_id_from_where(where, current_user)
        if not target_uid:
            return {"results": []}
        rows = container.cloudsave_service.query_by_user(target_uid)
        return {"results": rows[skip : skip + limit]}

    if class_name == "Item":
        listings = container.catalog_service.get_all_listings()
        items = [entry["item"] for entry in listings if isinstance(entry, dict) and "item" in entry]
        return {"results": items[skip : skip + limit]}

    if class_name == "UserInventoryItem" and current_user:
        purchased = container.user_repo.get_purchased_items(current_user["object_id"])
        results = [
            {
                "objectId": f"inv_{sid}",
                "user": {"__type": "Pointer", "className": "_User", "objectId": current_user["object_id"]},
                "item": {"sid": sid},
                "createdAt": pdata["purchasedDateTimeUtc"],
                "updatedAt": pdata["purchasedDateTimeUtc"],
            }
            for sid, pdata in purchased.items()
        ]
        return {"results": results[skip : skip + limit]}

    if class_name == "_User" and current_user:
        return {"results": [container.auth_service.serialize_leancloud_user(current_user)][skip : skip + limit]}

    if class_name not in ("UserInventoryItem", "_User"):
        _record_unmatched_class(request, container, method="GET")
    return {"results": []}


@router.get("/{class_name}/{object_id}")
async def get_class_object(
    class_name: str,
    object_id: str,
    request: Request,
    current_user: dict[str, Any] | None = Depends(get_optional_user),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    if class_name == "CloudSave":
        row = container.cloudsave_repo.get_by_object_id(object_id)
        if not row:
            raise LeanCloudError("Object not found", lc_code=101, status_code=404)
        return row
    if class_name == "_User":
        if current_user and current_user["object_id"] == object_id:
            return container.auth_service.serialize_leancloud_user(current_user)
        target = container.user_repo.get_by_object_id(object_id)
        if target:
            return container.auth_service.serialize_leancloud_user(target)
        raise LeanCloudError("Object not found", lc_code=101, status_code=404)
    _record_unmatched_class(request, container, method="GET")
    raise LeanCloudError("Object not found", lc_code=101, status_code=404)


@router.post("/{class_name}", status_code=status.HTTP_201_CREATED)
async def create_class_object(
    class_name: str,
    request: Request,
    body: dict[str, Any] = Body(default_factory=dict),
    current_user: dict[str, Any] = Depends(get_current_user),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    if class_name != "CloudSave":
        _record_unmatched_class(request, container, method="POST", body=body)
        raise LeanCloudError(f"Class creation unsupported: {class_name}", lc_code=403, status_code=403)
    cloud_save_payload = body.get("cloudSave") if isinstance(body.get("cloudSave"), dict) else body
    return container.cloudsave_service.create_save(current_user["object_id"], cloud_save_payload)


@router.put("/{class_name}/{object_id}")
async def update_class_object(
    class_name: str,
    object_id: str,
    request: Request,
    body: dict[str, Any] = Body(default_factory=dict),
    current_user: dict[str, Any] = Depends(get_current_user),
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    if class_name != "CloudSave":
        _record_unmatched_class(request, container, method="PUT", body=body)
        raise LeanCloudError(f"Class update unsupported: {class_name}", lc_code=403, status_code=403)
    cloud_save_payload = body.get("cloudSave") if isinstance(body.get("cloudSave"), dict) else body
    return container.cloudsave_service.update_save(object_id, current_user["object_id"], cloud_save_payload)
