from __future__ import annotations

from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class FlexibleModel(BaseModel):
    """Base schema that preserves unknown fields for forward compatibility across game updates."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)


class VirtualClockHealthOut(BaseModel):
    enabled: bool
    mode: str
    advance_realtime: bool
    server_utc_ms: int
    real_utc_ms: int
    offset_seconds: int
    drift_seconds: int
    anchor_event_id: str | None = None
    loop_start_utc: str | None = None
    loop_end_utc: str | None = None


class HealthResponse(BaseModel):
    status: str
    app: str
    server_version: str | None = None
    game_version: str | None = None
    supported_client_min_version: str | None = None
    compatible_client_versions: list[str] = Field(default_factory=list)
    schema_version: int
    users_count: int
    listings_count: int
    boot_id: str | None = None
    virtual_clock: VirtualClockHealthOut | None = None


def pick_field(payload: dict[str, Any], *names: str, default: Any = None) -> Any:
    """Case-insensitive / multi-alias lookup to gracefully support PascalCase & camelCase inputs."""
    for name in names:
        if name in payload:
            return payload[name]
    lower_map = {k.lower(): v for k, v in payload.items()}
    for name in names:
        if name.lower() in lower_map:
            return lower_map[name.lower()]
    return default
