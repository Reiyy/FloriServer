from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class UserSummaryOut(BaseModel):
    object_id: str
    username: str
    short_id: str
    xdg_uid: str | None
    display_name: str
    gem_free: int
    gem_paid: int
    gem_total: int
    friend_cap: int
    inventory_count: int
    cloud_save_counter: int | None
    ban_reason: str | None = None
    ban_until: str | None = None
    updated_at: str


class UserDetailOut(UserSummaryOut):
    session_token: str
    inventory_sids: list[str]
    purchased_items: dict[str, Any]
    season_data: dict[str, Any]
    private_social_data: dict[str, Any]
    login_record: dict[str, Any]
    auth_data: dict[str, Any]


class UserUpdateIn(BaseModel):
    display_name: str | None = None
    gem_free: int | None = Field(default=None, ge=0)
    gem_paid: int | None = Field(default=None, ge=0)
    friend_cap: int | None = Field(default=None, ge=1)
    inventory_sids: list[str] | None = None
    season_data: dict[str, Any] | None = None
    ban_reason: str | None = None
    ban_until: str | None = None


class GrantInventoryIn(BaseModel):
    item_sid: str
    item_key: str = ""


class CloudSaveUpdateIn(BaseModel):
    cloud_save: dict[str, Any]
    increment_counter: bool = True


class RedeemCodeCreateIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    rewards: list[dict[str, Any]]
    max_uses: int = Field(default=1, ge=1)
    expires_at: str | None = None
    enabled: bool = True


class RedeemCodeOut(BaseModel):
    code: str
    rewards: list[dict[str, Any]]
    max_uses: int
    used_count: int
    expires_at: str | None
    enabled: bool


class ServerConfigUpdateIn(BaseModel):
    value: Any


class ProxyPinRewriteGenerateIn(BaseModel):
    server_ip: str = Field(min_length=1, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)


class AdminLoginIn(BaseModel):
    password: str = ""


class AdminAuthStatusOut(BaseModel):
    authenticated: bool
    app_name: str


class SaveCreateIn(BaseModel):
    display_name: str = "RotaenoPlayer"
    short_id: str | None = None
    grant_main_key: bool = True
    activate: bool = True


class SaveCloneIn(BaseModel):
    display_name: str | None = None
    short_id: str | None = None
    activate: bool = False


class SaveImportPreviewIn(BaseModel):
    gamesave_b64: str = ""
    source_object_id: str = ""
    userdata_b64: str = ""
    settings_b64: str = ""


class SaveImportIn(BaseModel):
    gamesave_b64: str = Field(min_length=1)
    source_object_id: str = ""
    userdata_b64: str = ""
    settings_b64: str = ""
    display_name: str = ""
    mode: Literal["new", "overwrite"] = "new"
    target_object_id: str = ""
    activate: bool = True


class SaveSettingsIn(BaseModel):
    strict_active_save_session: bool


class ActiveProfileUpdateIn(BaseModel):
    short_id: str | None = None
    display_name: str | None = None
    level: int | None = Field(default=None, ge=1)
    local_xp: int | None = Field(default=None, ge=0)
    accum_xp: int | None = Field(default=None, ge=0)
    xp_mode: Literal["level", "accum_xp"] | None = None
    rating: float | None = Field(default=None, ge=0.0)
    show_rating: bool | None = None
    completion_point: float | None = Field(default=None, ge=0.0)
    show_completion: bool | None = None
    equipped_badge_id: str | None = None
    equipped_badge_form_id: str | None = None
    equipped_character_id: str | None = None
    equipped_character_form_id: str | None = None
    equipped_background_id: str | None = None
    equipped_startup_id: str | None = None
    traveler_badges: int | None = Field(default=None, ge=0)
    mileage: int | None = Field(default=None, ge=0)
    gem_free: int | None = Field(default=None, ge=0)
    gem_paid: int | None = Field(default=None, ge=0)
    stardust: int | None = Field(default=None, ge=0)
    time_shard: int | None = Field(default=None, ge=0)
    friend_cap: int | None = Field(default=None, ge=1)
    ban_reason: str | None = None
    ban_until: str | None = None


class UnlockCollectablesIn(BaseModel):
    categories: list[Literal["characters", "backgrounds", "startups", "badges"]]


class RotateObjectIdIn(BaseModel):
    new_object_id: str | None = None


class ServerPackUpsertIn(BaseModel):
    item_sid: str = Field(min_length=1, max_length=128)
    name: str = ""
    category: str = ""
    raw_key_input: str = ""
    encrypted_key_b64: str = ""
    source_object_id: str = ""
    price: int = Field(default=0, ge=0)
    clear_raw_key: bool = False
    sync_to_listing: bool = False


class PreviewSettingsPacksIn(BaseModel):
    settings_b64: str = Field(min_length=1)
    userdata_b64: str = ""
    source_object_id: str = ""


class ImportSettingsPacksIn(PreviewSettingsPacksIn):
    also_grant_to_active: bool = False


class ActiveSavePackBatchIn(BaseModel):
    item_sids: list[str]
    sync_collectables: bool = True


class VirtualClockUpdateIn(BaseModel):
    mode: Literal["realtime", "offset", "loop"] = "realtime"
    offset_seconds: int = 0
    anchor_event_id: str | None = None
    align_event_id: str | None = None
    loop_start_utc: str | None = None
    loop_end_utc: str | None = None
    loop_initial_utc: str | None = None
    sync_promo_end_time: bool = True


class SeasonMultiplierUpdateIn(BaseModel):
    enabled: bool = True
    multiplier_rate: float = Field(default=2.0, ge=1.0, le=20.0)
    end_time_utc: str | None = None
    duration_days: int | None = Field(default=14, ge=1, le=3650)


class ShopPromoBatchIn(BaseModel):
    item_sids: list[str]
    action: Literal["set_free", "set_discount", "clear_discount", "extend_time", "set_retired"]
    discounted_price: int | None = Field(default=None, ge=0)
    discount_percent: int | None = Field(default=None, ge=0, le=100)
    end_time_utc: str | None = None
    duration_days: int | None = Field(default=14, ge=1, le=3650)
    permanent: bool = False
    is_retired: bool | None = None


class BillboardNoticeItemIn(BaseModel):
    id: int | None = None
    type: str = "activity"
    short_title: str = Field(min_length=1, max_length=120)
    long_title: str = ""
    content_text: str = ""
    image_url: str = ""
    raw_content: str = ""
    jump_location: str = "content"
    jump_link: str = ""
    publish_time: int | None = None
    expire_time: int = 0


class BillboardConfigUpdateIn(BaseModel):
    show_red_dot: bool = False
    activity_notices: list[BillboardNoticeItemIn] = Field(default_factory=list)
    game_notices: list[BillboardNoticeItemIn] = Field(default_factory=list)


class ActiveSaveSeasonPatchIn(BaseModel):
    season_id: str | None = None
    online_levels: list[str] | None = None
    online_spent_token: int | None = Field(default=None, ge=0)
    total_online_spent_token: int | None = Field(default=None, ge=0)
    sync_cloud_with_online: bool = True
    clear_pending_reports: bool = True
    final_boss_highest_cleared: int | None = Field(default=None, ge=0, le=4)
    final_boss_free_attempts: int | None = Field(default=None, ge=0)
    final_boss_paid_attempts: int | None = Field(default=None, ge=0)
    final_boss_total_played: int | None = Field(default=None, ge=0)
    shop_purchases: dict[str, int] | None = None
    total_earned_season_token: int | None = Field(default=None, ge=0)
    total_local_spent_season_token: int | None = Field(default=None, ge=0)
    total_overflowed_season_token: int | None = Field(default=None, ge=0)


class ActiveSaveEventPatchIn(BaseModel):
    event_point: int | None = Field(default=None, ge=0)
    total_played_count: int | None = Field(default=None, ge=0)
    free_attempt_left: int | None = Field(default=None, ge=0)
    paid_attempt_left: int | None = Field(default=None, ge=0)
    unspent_gem_boost_count: int | None = Field(default=None, ge=0)
    unspent_km_boost_count: int | None = Field(default=None, ge=0)
    event_miles: int | None = Field(default=None, ge=0)
    total_risk_level_exp: int | None = Field(default=None, ge=0)
    risk_level_best: int | None = Field(default=None, ge=0)
    boss_attempt_count: int | None = Field(default=None, ge=0)
    boss_pending_points: int | None = Field(default=None, ge=0)
    is_previous_pack_bonus_granted: bool | None = None
    unlock_linked_songs: bool | None = None
