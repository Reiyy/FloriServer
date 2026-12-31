from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.admin.auth_routes import router as auth_router
from app.api.admin.liveops_routes import router as liveops_router
from app.api.admin.pack_routes import router as pack_router
from app.api.admin.save_routes import router as save_router
from app.api.admin.system_routes import public_router as public_system_router
from app.api.admin.system_routes import router as system_router
from app.api.deps import require_admin_auth


router = APIRouter(prefix="/admin/api/v1", tags=["Admin WebGUI"])
router.include_router(auth_router)
router.include_router(public_system_router)

protected_router = APIRouter(dependencies=[Depends(require_admin_auth)])
protected_router.include_router(system_router)
protected_router.include_router(save_router)
protected_router.include_router(pack_router)
protected_router.include_router(liveops_router)
router.include_router(protected_router)

__all__ = ["router"]
