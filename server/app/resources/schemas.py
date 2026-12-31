from __future__ import annotations

from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class _ResourceModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class CryptoProfile(_ResourceModel):
    account_key_salt: str
    shared_key_source: str
    shared_path_prefix: str
    transmission_key_salt: str


class LevelCurveProfile(_ResourceModel):
    xp_to_next_defined: list[int] = Field(min_length=2)
    xp_after_defined: int = Field(ge=1)


class DefaultsProfile(_ResourceModel):
    display_name: str = "RotaenoPlayer"
    friend_cap: int = Field(default=10, ge=1)
    character_id: str = "character_ilot"
    background_id: str = "background_default"
    startup_id: str = "startup_default"
    badge_id: str = "default"
    always_unlocked_badges: list[str] = Field(default_factory=lambda: ["default", "def-ilot"])
    non_mission_badges: list[str] = Field(default_factory=lambda: ["default", "def-ilot", "def-hoope"])


class EconomyProfile(_ResourceModel):
    currency: str = "CNY"
    currency_symbol: str = "¥"
    gem_label: str = "星钻"
    default_channel_type: int = 21
    fallback_sku_cents: int = Field(default=600, ge=1)
    friend_cap_step: int = Field(default=5, ge=1)
    friend_cap_max: int = Field(default=100, ge=1)


class PackCategoryRule(_ResourceModel):
    prefix: str
    category: str


class PackRulesProfile(_ResourceModel):
    main_sid: str = "main"
    main_display_name: str = "本体基础曲库密钥 (main)"
    prefix_categories: list[PackCategoryRule] = Field(default_factory=list)
    slug_strip_prefixes: list[str] = Field(default_factory=list)


class LiveOpsDefaultsProfile(_ResourceModel):
    default_season_id: str = "s0"
    season_multiplier: dict[str, Any] = Field(default_factory=dict)


class GameProfileResource(_ResourceModel):
    client_version: str
    supported_client_min_version: str = "2.0.0"
    compatible_client_versions: list[str] = Field(default_factory=list)
    default_store_url: str
    lc_app_id: str
    lc_app_key: str
    xd_client_id: str
    xd_app_id: int
    crypto: CryptoProfile
    level_curve: LevelCurveProfile
    credit_price_cents: dict[int, int] = Field(default_factory=dict)
    defaults: DefaultsProfile = Field(default_factory=DefaultsProfile)
    economy: EconomyProfile = Field(default_factory=EconomyProfile)
    difficulty_stat_map: dict[str, str] = Field(
        default_factory=lambda: {"I": "i", "II": "ii", "III": "iii", "IV": "iv", "IV_Alpha": "ivAlpha"}
    )
    pack_rules: PackRulesProfile = Field(default_factory=PackRulesProfile)
    liveops_defaults: LiveOpsDefaultsProfile = Field(default_factory=LiveOpsDefaultsProfile)

    def credit_price_map(self) -> dict[int, int]:
        return {int(k): int(v) for k, v in self.credit_price_cents.items()}

    def classify_pack_sid(self, item_sid: str) -> str:
        if item_sid == self.pack_rules.main_sid:
            return "base"
        for rule in self.pack_rules.prefix_categories:
            if item_sid.startswith(rule.prefix):
                return rule.category
        return "other"

    def format_pack_display_name(self, item_sid: str) -> str:
        if item_sid == self.pack_rules.main_sid:
            return self.pack_rules.main_display_name
        for prefix in self.pack_rules.slug_strip_prefixes:
            if item_sid.startswith(prefix):
                slug = item_sid[len(prefix) :]
                return slug.replace("_", " ").replace("-", " ").title()
        return item_sid


class BundleItemDef(_ResourceModel):
    bundleItemSid: str
    referenceBasePrice: int = 0


class BundlePricingDataDef(_ResourceModel):
    allItemBasePrice: int = 0
    basicDiscountedPrice: int = 0
    allUnownedItemBasePrice: int = 0
    userOwnedDiscountedPrice: int = 0
    basicDiscountPercentage: float = 1.0


class ShopListingDef(_ResourceModel):
    sort_order: int = 0
    object_id: str = ""
    type_string: str = "Single"
    type_enum: int = 0
    total_song_count: int = 0
    created_at: str = ""
    updated_at: str = ""
    acl: Any = None
    base_price: int = Field(default=0, ge=0)
    discounted_price: int = -1
    discount_end_time: str | None = None
    discount_local_end_time: str = "0001-01-01T00:00:00"
    bundle_items: list[BundleItemDef] | None = None
    bundle_pricing_data: BundlePricingDataDef | None = None
    is_retired: bool = False
    retire_time_or_null: str | None = None


class CatalogItemResource(_ResourceModel):
    sid: str = Field(min_length=1)
    name: str = ""
    subtitle: str = ""
    category: str = "other"
    icon: str | None = None
    reference_price: int = Field(default=0, ge=0)
    is_pack_key_candidate: bool = True
    shop: ShopListingDef | None = None


class ItemsCatalogResource(_ResourceModel):
    client_version: str = "2.99.0"
    items: list[CatalogItemResource] = Field(default_factory=list)


class CharacterFormItemDef(_ResourceModel):
    id: str = Field(min_length=1)
    name: str = ""
    icon: str | None = None


class CharacterPresetDef(_ResourceModel):
    id: str = Field(min_length=1)
    short_id: str = ""
    name: str = ""
    base_name: str = ""
    subtitle: str | None = None
    forms: list[str] = Field(default_factory=list)
    form_items: list[CharacterFormItemDef] = Field(default_factory=list)
    icon: str | None = None


class CollectableItemDef(_ResourceModel):
    id: str = Field(min_length=1)
    name: str = ""
    category: str = "other"
    description: str | None = None
    icon: str | None = None
    mission_backed: bool = False


class CollectablesCatalogResource(_ResourceModel):
    characters: list[CharacterPresetDef] = Field(default_factory=list)
    backgrounds: list[CollectableItemDef] = Field(default_factory=list)
    startups: list[CollectableItemDef] = Field(default_factory=list)
    badges: list[CollectableItemDef] = Field(default_factory=list)


class EventLinkedSongDef(_ResourceModel):
    id: str
    title: str = ""


class EventPresetDef(_ResourceModel):
    id: str = Field(min_length=1)
    class_name: str = "Unknown"
    event_type: str = "other"
    event_type_label: str = ""
    title: str = ""
    title_en: str = ""
    start_ts: int = 0
    end_ts: int = 0
    start_iso: str = ""
    end_iso: str = ""
    hide_immediately: bool = False
    is_rerun: bool = False
    is_hardcoded_client: bool = False
    has_client_assets: bool = False
    client_assets_status: str = "none"
    client_assets_resolved: int = 0
    client_assets_total: int = 0
    linked_pack_sid: str | None = None
    linked_pack_name: str | None = None
    linked_song_ids: list[str] = Field(default_factory=list)
    linked_songs: list[EventLinkedSongDef] = Field(default_factory=list)
    icon: str | None = None
    web_urls: dict[str, str] | None = None


class EventsCatalogResource(_ResourceModel):
    client_version: str = "2.99.0"
    events: list[EventPresetDef] = Field(default_factory=list)


class SeasonLevelRewardDef(_ResourceModel):
    level: int
    song_id: str
    song_title: str = ""


class SeasonLevelSourceDef(_ResourceModel):
    source_id: str
    source_type: str
    price_season_token: int = 0
    source_event_id: str | None = None
    unlock_version: str = ""


class SeasonShopItemDef(_ResourceModel):
    item_id: str
    category: str = ""
    unlock_version: str = ""
    required_spent_token: int = 0
    price_season_token: int = 0
    purchase_limit: int = 1
    unlimited_purchase: bool = False
    reset_every_cycle: bool = False
    required_cycle_spent_token: int = 0
    title: str = ""
    badge_id: str | None = None
    reward_type: str = ""
    reward_amount: int = 0


class SeasonPresetDef(_ResourceModel):
    id: str = Field(min_length=1)
    title: str = ""
    start_ts: int = 0
    end_ts: int = 0
    start_iso: str = ""
    end_iso: str = ""
    season_pack_sid: str = ""
    cycle_days: int = 14
    has_mission_config: bool = False
    level_rewards: list[SeasonLevelRewardDef] = Field(default_factory=list)
    level_sources: list[SeasonLevelSourceDef] = Field(default_factory=list)
    shop_items: list[SeasonShopItemDef] = Field(default_factory=list)


class SeasonsCatalogResource(_ResourceModel):
    seasons: dict[str, SeasonPresetDef] = Field(default_factory=dict)


class UserInitTemplate(_ResourceModel):
    inventory_sids: list[str] = Field(default_factory=lambda: ["main"])
    season_data: dict[str, Any] = Field(default_factory=dict)
    private_social_data: dict[str, Any] = Field(default_factory=dict)
    login_record: dict[str, Any] = Field(default_factory=dict)


class CloudSaveInitTemplate(_ResourceModel):
    data: dict[str, Any] = Field(default_factory=dict)
    IsDirty: bool = False
    UTCLastModified: dict[str, Any] = Field(default_factory=dict)
    DeviceModel: str = "WebUI"
    ClientVersion: str = "3.1.0"
    CloudSaveCounter: int = 1
    TotalPlayTime: int = 0


class EventSavesTemplate(_ResourceModel):
    event_types: dict[str, dict[str, Any]] = Field(default_factory=dict)
    season_save: dict[str, Any] = Field(default_factory=dict)


class XdgPresetsResource(_ResourceModel):
    init_config: dict[str, Any]
    init_agreement: dict[str, Any]
    account_info: dict[str, Any]
    token_refresh: dict[str, Any]
    device_set: dict[str, Any]
    bind_list: dict[str, Any]
    ip_region: dict[str, Any]
    repay_orders: dict[str, Any]
    union_login_defaults: dict[str, Any]


class TapSdkPresetsResource(_ResourceModel):
    oauth_token: dict[str, Any]
    real_name_global_config: dict[str, Any]
    anti_addiction_config: dict[str, Any]
    anti_addiction_heartbeat: dict[str, Any]
    real_name_token: dict[str, Any]
    account_profile_defaults: dict[str, Any]
    payable_default: dict[str, Any]
    status_default: dict[str, Any]


class BillboardPresetsResource(_ResourceModel):
    pattern_detail_all: dict[str, Any]
    dot_read_defaults: dict[str, Any]
