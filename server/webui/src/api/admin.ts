const API_BASE = '/admin/api/v1'

export interface AuthStatusResponse {
  authenticated: boolean
  app_name: string
}

export interface LoginResponse {
  authenticated: boolean
  expires_in: number
}

let unauthorizedHandler: (() => void) | null = null

export function setUnauthorizedHandler(handler: (() => void) | null) {
  unauthorizedHandler = handler
}

export interface SaveSummary {
  object_id: string
  username: string
  short_id: string
  xdg_uid: string | null
  display_name: string
  is_active: boolean
  level: number
  accum_xp: number
  rating: number
  gem_free: number
  gem_paid: number
  gem_total: number
  inventory_count: number
  purchased_count: number
  purchased_with_key_count: number
  cloud_save_counter: number | null
  updated_at: string
}

export interface SavesListResponse {
  active_save_id: string | null
  strict_active_save_session: boolean
  items: SaveSummary[]
}

export interface CharacterFormItem {
  id: string
  name: string
  icon_url?: string | null
}

export interface CharacterPreset {
  id: string
  short_id: string
  name: string
  base_name?: string
  subtitle?: string
  forms: string[]
  form_items?: CharacterFormItem[]
  icon_url?: string | null
}

export interface CollectibleItemPreset {
  id: string
  name: string
  category: string
  mission_backed?: boolean
  description?: string
  icon_url?: string | null
}

export interface MetadataOverview {
  characters: CharacterPreset[]
  backgrounds: CollectibleItemPreset[]
  startups: CollectibleItemPreset[]
  badges: CollectibleItemPreset[]
  strict_active_save_session: boolean
  active_save_id: string | null
  server_version?: string
  game_version?: string
  level_curve?: {
    xp_to_next_defined: number[]
    xp_after_defined: number
  }
}

export interface ActiveProfile {
  object_id: string
  username: string
  short_id: string
  xdg_uid: string | null
  display_name: string
  level: number
  accum_xp: number
  local_xp: number
  total_xp_to_next_level: number
  rating: number
  show_rating: boolean
  completion_point: number
  show_completion: boolean
  equipped_badge_id: string
  equipped_badge_form_id: string | null
  equipped_character_id: string
  equipped_character_form_id: string | null
  character_forms: Record<string, string | null>
  equipped_background_id: string
  equipped_startup_id: string
  traveler_badges: number
  traveler_redeemed_count: number
  mileage: number
  gem_free: number
  gem_paid: number
  gem_total: number
  stardust: number
  time_shard: number
  friend_cap: number
  ban_reason: string | null
  ban_until: string | null
  cloud_save_counter: number
  unlocked_collectables: {
    characters: string[]
    backgrounds: string[]
    startups: string[]
    badges: string[]
  }
  updated_at: string
}

export interface PackItem {
  item_sid: string
  name: string
  subtitle?: string
  icon_url?: string | null
  category: string
  has_raw_key: boolean
  raw_key_b64?: string
  key_sha256: string
  price: number
  owned_by_active: boolean
  active_has_key: boolean
  purchased_at: string | null
  in_server_catalog: boolean
  updated_at: string
}

export interface PacksOverview {
  active_save: {
    object_id: string
    short_id: string
    display_name: string
  }
  summary: {
    server_total: number
    server_with_key: number
    active_owned: number
    active_with_key: number
  }
  items: PackItem[]
}

export interface SystemOverview {
  app: string
  server_version?: string
  game_version?: string
  schema_version: number
  db_path: string
  data_dir?: string
  tables_dir?: string
  resources_dir?: string
  icons_dir?: string
  seeds_dir: string
  users_count: number
  listings_count: number
  server_packs_count: number
  unmatched_requests_count?: number
  active_save_id: string | null
  strict_active_save_session: boolean
  strict_lc_sign: boolean
  supported_client_min_version: string
  compatible_client_versions?: string[]
  registered_cloud_functions: string[]
}

export interface UnmatchedRequestEntry {
  kind: string
  method: string
  target_host: string
  path_or_func: string
  query_or_keys: string
  hit_count: number
  first_seen: string
  last_seen: string
  sample_body?: string
  sample_headers?: string
}

export interface HealthOverview {
  status: string
  app: string
  server_version?: string
  game_version?: string
  supported_client_min_version?: string
  compatible_client_versions?: string[]
  schema_version: number
  users_count: number
  listings_count: number
  boot_id?: string | null
  virtual_clock: {
    enabled: boolean
    mode: 'realtime' | 'offset' | 'loop'
    advance_realtime: boolean
    server_utc_ms: number
    real_utc_ms: number
    offset_seconds: number
    drift_seconds: number
    anchor_event_id: string | null
    loop_start_utc: string | null
    loop_end_utc: string | null
  }
}

export interface SaveImportPreviewResult {
  has_gamesave: boolean
  can_import: boolean
  resolved_source_object_id: string
  object_id_source: 'manual' | 'userdata' | 'settings_cache' | 'none'
  expected_gamesave_filename: string
  expected_gamesave_backup_filename: string
  settings_filename: string
  userdata_info: {
    object_id: string
    short_id: string
    display_name: string
    inventory_count: number
    gem_free: number
    gem_paid: number
  } | null
  settings_preview: {
    file_format: 'encrypted' | 'json' | string
    total_keys: number
    decryptable_keys: number
    skipped_keys: number
  } | null
  save_preview: {
    gamesave_kind: 'encrypted' | 'cloudsave' | 'bundle'
    display_name: string
    level: number
    accum_xp: number
    rating: number
    song_count: number
    cloud_save_counter: number | null
    client_version: string | null
    utc_last_modified: string | null
    bundle_purchased_count: number
    bundle_object_id: string
  } | null
  gamesave_error: string
  needs_source_identity: boolean
}

export interface ImportSettingsPreviewItem {
  item_sid: string
  name: string
  subtitle?: string
  category: string
  icon_url?: string | null
  status: 'added' | 'updated' | 'unchanged' | 'pending'
  in_server_catalog: boolean
  had_existing_key: boolean
  owned_by_active: boolean
  active_has_key: boolean
}

export interface ImportSettingsPreviewResult {
  can_import: boolean
  file_format: 'encrypted' | 'json'
  total_keys: number
  resolved_source_object_id: string
  object_id_source: 'manual' | 'userdata' | 'settings_cache' | 'none'
  settings_cached_object_id: string
  userdata_object_id: string
  userdata_invalid: boolean
  needs_object_id: boolean
  error_message: string
  warnings: string[]
  summary: {
    added: number
    updated: number
    missing_key_filled: number
    unchanged: number
    new_for_active: number
  }
  items: ImportSettingsPreviewItem[]
}

export interface ImportSettingsResult {
  source_object_id: string
  object_id_source?: 'manual' | 'userdata' | 'settings_cache' | 'none'
  added: string[]
  updated: string[]
  unchanged: string[]
  written_count?: number
  granted_to_active?: string[]
  total_processed: number
}

export interface EventClockInfo {
  mode: 'realtime' | 'offset' | 'loop'
  offset_seconds: number
  anchor_event_id: string | null
  loop_start_utc: string | null
  loop_end_utc: string | null
  loop_anchor_real_utc: string | null
  loop_span_seconds: number
  loop_cycle_count: number
  loop_next_reset_real_utc: string | null
  real_now_utc: string
  server_now_utc: string
  server_now_local: string
  drift_seconds: number
}

export interface EventMultiplierInfo {
  enabled: boolean
  multiplier_rate: number
  end_time_utc: string | null
  is_active_at_server_time: boolean
}

export interface EventLinkedSong {
  id: string
  title: string
}

export interface EventPresetEntry {
  id: string
  class_name: string
  event_type: string
  event_type_label: string
  title: string
  title_en: string
  start_ts: number
  end_ts: number
  start_iso: string
  end_iso: string
  hide_immediately: boolean
  is_rerun: boolean
  is_hardcoded_client: boolean
  has_client_assets: boolean
  client_assets_status: 'full' | 'partial' | 'none' | 'hardcoded'
  client_assets_resolved: number
  client_assets_total: number
  linked_pack_sid: string | null
  linked_pack_name: string | null
  linked_song_ids: string[]
  linked_songs: EventLinkedSong[]
  unlocked_song_ids: string[]
  icon: string | null
  icon_url: string | null
  web_urls?: { global: string; china: string }
  server_status: 'active' | 'coming_soon' | 'ended_recently' | 'upcoming' | 'expired'
  real_status: 'active' | 'coming_soon' | 'ended_recently' | 'upcoming' | 'expired'
  is_visible_in_lobby: boolean
  is_visible_at_server_clock?: boolean
  has_save_data: boolean
  save_data: Record<string, unknown> | null
  event_point: number
  total_played_count: number
  free_attempt_left: number | null
  paid_attempt_left: number | null
  local_spends: LocalSpendItem[]
}

export interface SeasonS0Info {
  preset: {
    id?: string
    title?: string
    start_ts?: number
    end_ts?: number
    season_pack_sid?: string
    cycle_days?: number
    has_mission_config?: boolean
    level_rewards?: Array<{ level: number; song_id: string; song_title: string }>
    level_sources?: Array<{
      source_id: string
      source_type: string
      price_season_token: number
      source_event_id: string | null
      unlock_version: string
    }>
    shop_items?: Array<{
      item_id: string
      category: string
      title?: string
      badge_id?: string | null
      unlock_version: string
      required_spent_token: number
      price_season_token: number
      purchase_limit: number
      unlimited_purchase?: boolean
      reset_every_cycle?: boolean
      required_cycle_spent_token?: number
      reward_type?: string
      reward_amount?: number
    }>
  }
  online_levels: string[]
  online_spent_token: number
  total_online_spent_token?: number
  cloud_levels: string[]
  cloud_spent_token: number
  total_cloud_spent_token?: number
  pending_reports: unknown[]
  in_sync: boolean
  shop_purchases: Record<string, number>
  final_boss: {
    HasClearedAnyDifficulty?: boolean
    HighestClearedLevelId?: number
    HasVerifiedSeasonEnd?: boolean
    TotalPlayedCount?: number
    PaidAttemptLeft?: number
    FreeAttemptLeft?: number
  }
  mission_save?: Record<string, unknown>
  cycle_days?: number
  current_cycle_index?: number
  current_cycle_start_ts?: number
  current_cycle_end_ts?: number
  total_earned_season_token: number
  total_local_spent_season_token: number
  total_overflowed_season_token: number
}

export type SeasonInfo = SeasonS0Info

export interface EventPromoItem {
  item_sid: string
  name: string
  subtitle: string
  category: string
  icon_url: string | null
  type_string: string
  base_price: number
  discounted_price: number
  current_price: number
  has_discount: boolean
  is_discount_ended: boolean
  discount_end_time: string | null
  is_retired: boolean
  retire_time_or_null: string | null
  is_bundle: boolean
}

export interface BillboardNoticeItem {
  id?: number
  type: string
  short_title: string
  long_title: string
  content_text: string
  image_url: string
  raw_content?: string
  jump_location: string
  jump_link: string
  publish_time: number
  expire_time: number
}

export interface BillboardView {
  show_red_dot: boolean
  activity_notices: BillboardNoticeItem[]
  game_notices: BillboardNoticeItem[]
}

export interface LocalSpendItem {
  local_spend_id: string
  local_spend_type: string
  local_event_id: string
  gems_spent: number
  created_at: string
}

export interface EventsOverview {
  active_save: {
    object_id: string
    short_id: string
    display_name: string
  } | null
  summary: {
    total_presets: number
    available_events: number
    unavailable_events: number
    visible_events: number
    visible_available_events: number
    active_events: number
    active_available_events: number
    promos_total: number
    promos_discounted: number
    promos_free: number
    promos_retired: number
    activity_notices: number
    game_notices: number
    local_spends_count: number
  }
  clock: EventClockInfo
  multiplier: EventMultiplierInfo
  events: EventPresetEntry[]
  active_season_id?: string
  seasons?: Record<string, SeasonInfo>
  season_s0: SeasonS0Info | null
  promos: EventPromoItem[]
  billboard: BillboardView
  local_spends: LocalSpendItem[]
}

export interface RedeemRewardItem {
  Type: string
  Amount: number
  [key: string]: unknown
}

export interface RedeemCodeItem {
  code: string
  rewards: RedeemRewardItem[]
  max_uses: number
  used_count: number
  expires_at: string | null
  enabled: boolean
}

export interface ProxyPinRewriteRule {
  name: string
  enabled: boolean
  url: string
  type: string
  items: Array<{
    enabled: boolean
    type: string
    values: {
      redirectUrl: string
      [key: string]: unknown
    }
  }>
}

export interface ProxyPinRewriteDefaults {
  template_available: boolean
  filename: string
  template_path: string
  rules_count: number
  template_host: string | null
  template_port: number | null
  suggested_host: string
  lan_ips: string[]
  active_port: number
}

export interface ProxyPinRewriteResult {
  filename: string
  server_ip: string
  port: number
  rules_count: number
  replaced_count: number
  rules: ProxyPinRewriteRule[]
  content: string
}

async function request<T>(
  path: string,
  init?: RequestInit,
  options?: { skipAuthHandler?: boolean },
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: 'same-origin',
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
    ...init,
  })
  const text = await res.text()
  let parsed: Record<string, unknown> = {}
  if (text) {
    try {
      parsed = JSON.parse(text) as Record<string, unknown>
    } catch {
      parsed = { detail: text }
    }
  }
  if (!res.ok) {
    if (res.status === 401 && !options?.skipAuthHandler && unauthorizedHandler) {
      unauthorizedHandler()
    }
    const msg = String(parsed.detail || parsed.error || `请求失败 (${res.status})`)
    throw new Error(msg)
  }
  return parsed as T
}

export const adminApi = {
  getAuthStatus: () => request<AuthStatusResponse>('/auth/status', undefined, { skipAuthHandler: true }),
  login: (password: string) =>
    request<LoginResponse>(
      '/auth/login',
      { method: 'POST', body: JSON.stringify({ password }) },
      { skipAuthHandler: true },
    ),
  logout: () => request<{ authenticated: boolean }>('/auth/logout', { method: 'POST' }, { skipAuthHandler: true }),
  getHealth: () => request<HealthOverview>('/health'),
  getSystem: () => request<SystemOverview>('/system'),
  getMetadata: () => request<MetadataOverview>('/metadata'),
  getUnmatchedRequests: () =>
    request<{ count: number; items: UnmatchedRequestEntry[] }>('/debug/unmatched'),
  clearUnmatchedRequests: () =>
    request<{ cleared: number }>('/debug/unmatched', { method: 'DELETE' }),

  listSaves: () => request<SavesListResponse>('/saves'),
  createSave: (body: {
    display_name: string
    short_id?: string | null
    grant_main_key: boolean
    activate: boolean
  }) => request<SaveSummary>('/saves', { method: 'POST', body: JSON.stringify(body) }),
  activateSave: (objectId: string) =>
    request<SaveSummary>(`/saves/${encodeURIComponent(objectId)}/activate`, { method: 'POST' }),
  cloneSave: (
    objectId: string,
    body: { display_name?: string | null; short_id?: string | null; activate: boolean },
  ) =>
    request<SaveSummary>(`/saves/${encodeURIComponent(objectId)}/clone`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  previewImportSave: (body: {
    gamesave_b64?: string
    source_object_id?: string
    userdata_b64?: string
    settings_b64?: string
  }) => request<SaveImportPreviewResult>('/saves/import/preview', { method: 'POST', body: JSON.stringify(body) }),
  importSave: (body: {
    gamesave_b64: string
    source_object_id?: string
    userdata_b64?: string
    settings_b64?: string
    display_name?: string
    mode: 'new' | 'overwrite'
    target_object_id?: string
    activate: boolean
  }) => request<SaveSummary>('/saves/import', { method: 'POST', body: JSON.stringify(body) }),
  exportSave: (objectId: string) =>
    request<Record<string, unknown>>(`/saves/${encodeURIComponent(objectId)}/export`),
  deleteSave: (objectId: string) =>
    request<{ deleted: string; active_save_id: string }>(`/saves/${encodeURIComponent(objectId)}`, {
      method: 'DELETE',
    }),
  updateSaveSettings: (strict: boolean) =>
    request<{ strict_active_save_session: boolean }>('/saves/settings', {
      method: 'PUT',
      body: JSON.stringify({ strict_active_save_session: strict }),
    }),

  getActiveProfile: () => request<ActiveProfile>('/active-save/profile'),
  updateActiveProfile: (body: Record<string, unknown>) =>
    request<ActiveProfile>('/active-save/profile', {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  unlockCollectables: (categories: Array<'characters' | 'backgrounds' | 'startups' | 'badges'>) =>
    request<ActiveProfile>('/active-save/unlock-collectables', {
      method: 'POST',
      body: JSON.stringify({ categories }),
    }),
  rotateObjectId: (newObjectId?: string | null) =>
    request<ActiveProfile>('/active-save/rotate-object-id', {
      method: 'POST',
      body: JSON.stringify({ new_object_id: newObjectId || null }),
    }),

  listPacks: () => request<PacksOverview>('/packs'),
  upsertServerPack: (body: {
    item_sid: string
    name: string
    category: string
    raw_key_input?: string
    encrypted_key_b64?: string
    source_object_id?: string
    price: number
    clear_raw_key?: boolean
    sync_to_listing?: boolean
  }) => request<Record<string, unknown>>('/packs/server', { method: 'POST', body: JSON.stringify(body) }),
  deleteServerPack: (itemSid: string) =>
    request<{ deleted: string }>(`/packs/server/${encodeURIComponent(itemSid)}`, { method: 'DELETE' }),
  previewSettingsPacks: (body: {
    settings_b64: string
    userdata_b64?: string
    source_object_id?: string
  }) =>
    request<ImportSettingsPreviewResult>('/packs/server/import-settings/preview', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  importSettingsPacks: (body: {
    settings_b64: string
    userdata_b64?: string
    source_object_id?: string
    also_grant_to_active: boolean
  }) =>
    request<ImportSettingsResult>('/packs/server/import-settings', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  syncServerPacksFromActive: () =>
    request<{ added: string[]; updated: string[]; total_processed: number }>(
      '/packs/server/sync-from-active',
      { method: 'POST' },
    ),
  grantPacksToActive: (itemSids: string[], syncCollectables = true) =>
    request<PacksOverview>('/active-save/packs/grant', {
      method: 'POST',
      body: JSON.stringify({ item_sids: itemSids, sync_collectables: syncCollectables }),
    }),
  revokePacksFromActive: (itemSids: string[]) =>
    request<PacksOverview>('/active-save/packs/revoke', {
      method: 'POST',
      body: JSON.stringify({ item_sids: itemSids }),
    }),

  getEventsOverview: () => request<EventsOverview>('/events/overview'),
  updateEventClock: (body: {
    mode?: 'realtime' | 'offset' | 'loop'
    offset_seconds?: number
    anchor_event_id?: string | null
    align_event_id?: string | null
    loop_start_utc?: string | null
    loop_end_utc?: string | null
    loop_initial_utc?: string | null
    sync_promo_end_time?: boolean
  }) =>
    request<EventsOverview>('/events/clock', {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  updateEventMultiplier: (body: {
    enabled: boolean
    multiplier_rate: number
    end_time_utc?: string | null
    duration_days?: number | null
  }) =>
    request<EventsOverview>('/events/multiplier', {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  batchUpdatePromos: (body: {
    item_sids: string[]
    action: 'set_free' | 'set_discount' | 'clear_discount' | 'extend_time' | 'set_retired'
    discounted_price?: number | null
    discount_percent?: number | null
    end_time_utc?: string | null
    duration_days?: number | null
    permanent?: boolean
    is_retired?: boolean | null
  }) =>
    request<EventsOverview>('/events/promos/batch', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  updateBillboard: (body: BillboardView) =>
    request<EventsOverview>('/events/billboard', {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  patchActiveSeason: (body: Record<string, unknown>) =>
    request<EventsOverview>('/events/active-save/season', {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  patchActiveSeasonById: (seasonId: string, body: Record<string, unknown>) =>
    request<EventsOverview>(`/events/active-save/seasons/${encodeURIComponent(seasonId)}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  restoreActiveSeasonFromCloud: (seasonId: string) =>
    request<EventsOverview>(`/events/active-save/seasons/${encodeURIComponent(seasonId)}/restore-from-cloud`, {
      method: 'POST',
    }),
  patchActiveEvent: (eventId: string, body: Record<string, unknown>) =>
    request<EventsOverview>(`/events/active-save/entries/${encodeURIComponent(eventId)}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  resetActiveEvent: (eventId: string) =>
    request<EventsOverview>(`/events/active-save/entries/${encodeURIComponent(eventId)}`, {
      method: 'DELETE',
    }),
  clearLocalSpends: (eventId?: string | null) =>
    request<EventsOverview>(
      eventId ? `/events/active-save/local-spends?event_id=${encodeURIComponent(eventId)}` : '/events/active-save/local-spends',
      { method: 'DELETE' },
    ),

  listRedeemCodes: () => request<RedeemCodeItem[]>('/redeem-codes'),
  upsertRedeemCode: (body: {
    code: string
    rewards: RedeemRewardItem[]
    max_uses: number
    expires_at?: string | null
    enabled: boolean
  }) =>
    request<RedeemCodeItem>('/redeem-codes', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  deleteRedeemCode: (code: string) =>
    request<{ deleted: string }>(`/redeem-codes/${encodeURIComponent(code)}`, {
      method: 'DELETE',
    }),

  listConfigs: () => request<Record<string, unknown>>('/configs'),
  updateConfig: (key: string, value: unknown) =>
    request<{ key: string; value: unknown }>(`/configs/${encodeURIComponent(key)}`, {
      method: 'PUT',
      body: JSON.stringify({ value }),
    }),

  getUserCloudSave: (objectId: string) =>
    request<Record<string, unknown>>(`/users/${encodeURIComponent(objectId)}/cloudsave`),
  updateUserCloudSave: (objectId: string, cloudSave: Record<string, unknown>, incrementCounter = true) =>
    request<Record<string, unknown>>(`/users/${encodeURIComponent(objectId)}/cloudsave`, {
      method: 'PUT',
      body: JSON.stringify({ cloud_save: cloudSave, increment_counter: incrementCounter }),
    }),

  getProxyPinRewriteDefaults: () =>
    request<ProxyPinRewriteDefaults>('/tools/proxypin-rewrite/defaults'),
  generateProxyPinRewrite: (body: { server_ip: string; port?: number | null }) =>
    request<ProxyPinRewriteResult>('/tools/proxypin-rewrite/generate', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
}
