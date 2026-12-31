from app.protocols.billboard import router as billboard_router
from app.protocols.leancloud import classes_router, functions_router, users_router
from app.protocols.tapsdk import router as tapsdk_router
from app.protocols.telemetry import router as telemetry_router
from app.protocols.xdg import router as xdg_router

__all__ = [
    "billboard_router",
    "classes_router",
    "functions_router",
    "tapsdk_router",
    "telemetry_router",
    "users_router",
    "xdg_router",
]
