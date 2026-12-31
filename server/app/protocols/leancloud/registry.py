from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from app.protocols.leancloud.errors import LeanCloudError
from app.services.container import ServiceContainer
from app.services.errors import ApiErrorCode


@dataclass
class CloudFunctionContext:
    container: ServiceContainer
    user: dict[str, Any] | None
    payload: dict[str, Any]

    def require_user(self) -> dict[str, Any]:
        if not self.user:
            raise LeanCloudError("Unauthorized", lc_code=211, api_code=ApiErrorCode.UNAUTHORIZED, status_code=401)
        if self.container.auth_service.is_strict_active_mode():
            active = self.container.auth_service.get_active_fallback_user()
            if active is not None and active["object_id"] != self.user["object_id"]:
                raise LeanCloudError(
                    "Session invalidated by active save switch",
                    lc_code=211,
                    api_code=ApiErrorCode.UNAUTHORIZED,
                    status_code=401,
                )
        return self.user


CloudFunctionHandler = Callable[[CloudFunctionContext], Awaitable[Any] | Any]


class CloudFunctionRegistry:
    """Extensible decorator registry mapping Cloud Function names to handler callables."""

    def __init__(self) -> None:
        self._handlers: dict[str, CloudFunctionHandler] = {}

    def register(self, *names: str) -> Callable[[CloudFunctionHandler], CloudFunctionHandler]:
        def decorator(func: CloudFunctionHandler) -> CloudFunctionHandler:
            for name in names:
                self._handlers[name] = func
            return func

        return decorator

    def get(self, name: str) -> CloudFunctionHandler | None:
        return self._handlers.get(name)

    def list_names(self) -> list[str]:
        return sorted(self._handlers.keys())


cloud_registry = CloudFunctionRegistry()
cloud_function = cloud_registry.register
