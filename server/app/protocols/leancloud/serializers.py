from __future__ import annotations

from typing import Any

from app.services.auth_service import build_user_bundle_dict


def to_leancloud_user_dict(
    user: dict[str, Any],
    cloud_save: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return build_user_bundle_dict(user, cloud_save=cloud_save)
