from __future__ import annotations

from typing import Any
from pydantic import Field

from app.schemas.common import FlexibleModel


class LoginWithAuthDataRequest(FlexibleModel):
    authData: dict[str, Any] = Field(default_factory=dict)


class CloudSaveWriteRequest(FlexibleModel):
    user: dict[str, Any] | None = None
    cloudSave: dict[str, Any] = Field(default_factory=dict)


class CheckForUpdatesRequest(FlexibleModel):
    PlatformCode: str = "googleplay"
    ClientVersion: str = ""
