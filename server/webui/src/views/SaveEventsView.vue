<template>
  <div v-loading="loading">
    <div class="page-header">
      <div>
        <h2 class="page-title">赛季与活动进度</h2>
        <p class="page-subtitle" v-if="overview?.active_save">
          编辑「<strong>{{ overview.active_save.display_name }}</strong>」的星际航行及限时活动进度。
        </p>
      </div>
      <div class="header-actions">
        <el-button @click="$router.push('/server/liveops')">前往活动与商店运营</el-button>
      </div>
    </div>

    <div class="card-panel" v-if="overview">
      <el-tabs v-model="activeTab">
        <el-tab-pane name="season">
          <template #label>
            <span>星际航行</span>
            <el-badge v-if="isSeasonDirty" is-dot style="margin-left: 6px" />
          </template>

          <template v-if="currentSeason">
            <div class="season-banner">
            <div class="season-banner-left">
              <el-select
                v-if="seasonEntries.length > 1"
                v-model="selectedSeasonId"
                size="small"
                style="width: 220px"
                @change="onSelectSeasonChange"
              >
                <el-option
                  v-for="[sid, sdata] in seasonEntries"
                  :key="sid"
                  :label="`${sdata.preset.title || sid} (${sid})`"
                  :value="sid"
                />
              </el-select>
              <strong v-else>{{ currentSeason.preset.title || selectedSeasonId }}</strong>
              <span class="muted-txt">
                · 已解锁等级 {{ seasonForm.online_levels.length }} / {{ (currentSeason.preset.level_sources || []).length }}
              </span>
              <el-tag :type="currentSeason.in_sync ? 'success' : 'warning'" size="small" effect="dark">
                {{ currentSeason.in_sync ? '线上与云存档已同步' : '存在待同步差异' }}
              </el-tag>
            </div>
            <div class="season-banner-actions">
              <el-button size="small" @click="unlockAllS0Levels">
                一键解锁全部 {{ (currentSeason.preset.level_sources || []).length }} 级
              </el-button>
              <el-button size="small" type="primary" :loading="savingSeason" @click="saveSeasonS0">
                <el-icon><Check /></el-icon>
                <span>保存星际航行配置</span>
              </el-button>
            </div>
          </div>

          <el-alert
            v-if="!currentSeason.in_sync"
            type="warning"
            :closable="false"
            show-icon
            class="sync-alert"
          >
            <template #title>
              线上赛季数据与云存档快照存在差异
            </template>
            <div class="sync-alert-body">
              <div>
                <strong>线上记录：</strong>
                {{ currentSeason.online_levels.length }} 个已解锁来源
                <span class="mono muted-txt">({{ formatLevelSourcesSummary(currentSeason.online_levels) }})</span>
                · 补购花费 <strong class="mono">{{ currentSeason.online_spent_token }}</strong>
              </div>
              <div>
                <strong>云存档快照：</strong>
                {{ currentSeason.cloud_levels.length }} 个已解锁来源
                <span class="mono muted-txt">({{ formatLevelSourcesSummary(currentSeason.cloud_levels) }})</span>
                · 快照花费 <strong class="mono">{{ currentSeason.cloud_spent_token }}</strong>
                <span v-if="currentSeason.pending_reports.length > 0" class="muted-txt">
                  · 含 {{ currentSeason.pending_reports.length }} 条待上报记录
                </span>
              </div>
              <div
                v-if="
                  currentSeason.online_levels.length === 0 &&
                  currentSeason.online_spent_token === 0 &&
                  (currentSeason.cloud_levels.length > 0 || currentSeason.cloud_spent_token > 0)
                "
                class="sync-alert-warn"
              >
                当前线上记录为空而云存档中已有进度，若直接点击「保存星际航行配置」可能会清空云存档快照；建议先从云存档快照恢复线上进度。
              </div>
              <div class="sync-alert-actions">
                <el-button
                  size="small"
                  type="warning"
                  plain
                  :loading="restoringSeason"
                  @click="restoreSeasonFromCloud"
                >
                  从云存档快照恢复线上进度
                </el-button>
              </div>
            </div>
          </el-alert>

          <div class="split-cards">
            <div class="sub-card">
              <div class="sub-card-head">
                <div class="sub-card-title">航行等级解锁</div>
              </div>
              <el-form label-width="120px" size="small">
                <el-form-item label="已解锁等级来源">
                  <el-checkbox-group v-model="seasonForm.online_levels" class="level-source-list">
                    <el-checkbox
                      v-for="src in currentSeason.preset.level_sources || []"
                      :key="src.source_id"
                      :value="src.source_id"
                    >
                      <span class="source-name">{{ resolveLevelSourceLabel(src, overview.events) }}</span>
                      <span class="muted-txt">（补购 {{ src.price_season_token }} 数据）</span>
                    </el-checkbox>
                  </el-checkbox-group>
                </el-form-item>

                <el-form-item label="云存档同步">
                  <el-checkbox v-model="seasonForm.sync_cloud_with_online">
                    同步更新本地云存档进度缓存（推荐）
                  </el-checkbox>
                </el-form-item>
              </el-form>

              <el-divider content-position="left">航行等级解锁歌曲</el-divider>
              <div class="reward-chips">
                <el-tag
                  v-for="rw in currentSeason.preset.level_rewards || []"
                  :key="rw.level"
                  :type="seasonForm.online_levels.length >= rw.level ? 'success' : 'info'"
                  effect="plain"
                >
                  Lv.{{ rw.level }} · {{ rw.song_title }}
                </el-tag>
              </div>
            </div>

            <div class="sub-card">
              <div class="sub-card-head">
                <div class="sub-card-title">航行数据与深渊挑战</div>
              </div>
              <el-form label-width="125px" size="small">
                <el-form-item label="当前可用航行数据">
                  <div class="inline-row">
                    <el-input-number
                      :model-value="estimatedAvailableSeasonTokens"
                      :min="0"
                      :step="500"
                      @update:model-value="setTargetBalance"
                    />
                    <el-button @click="setTargetBalance(estimatedAvailableSeasonTokens + 1000)">+1000</el-button>
                    <el-button @click="setTargetBalance(estimatedAvailableSeasonTokens + 5000)">+5000</el-button>
                  </div>
                </el-form-item>

                <el-divider content-position="left">航行深渊挑战</el-divider>
                <el-form-item label="最高通关难度">
                  <el-select v-model="seasonForm.final_boss_highest_cleared" style="width: 210px">
                    <el-option
                      v-for="d in FINAL_BOSS_DIFFICULTIES"
                      :key="d.value"
                      :label="d.label"
                      :value="d.value"
                    />
                  </el-select>
                </el-form-item>
                <el-form-item label="免费挑战次数">
                  <el-input-number v-model="seasonForm.final_boss_free_attempts" :min="0" />
                </el-form-item>
                <el-form-item label="额外付费次数">
                  <el-input-number v-model="seasonForm.final_boss_paid_attempts" :min="0" />
                </el-form-item>
              </el-form>

              <el-collapse class="ledger-collapse">
                <el-collapse-item title="高级：代币账本明细（修改可用数据会自动维护）" name="ledger">
                  <el-form label-width="140px" size="small">
                    <el-form-item label="累计获得航行数据">
                      <el-input-number v-model="seasonForm.total_earned_season_token" :min="0" :step="200" />
                    </el-form-item>
                    <el-form-item label="线上补购花费">
                      <el-input-number v-model="seasonForm.online_spent_token" :min="0" :step="100" />
                    </el-form-item>
                    <el-form-item label="本地商店累计花费">
                      <el-input-number v-model="seasonForm.total_local_spent_season_token" :min="0" :step="100" />
                    </el-form-item>
                    <el-form-item label="溢出转换代币">
                      <el-input-number v-model="seasonForm.total_overflowed_season_token" :min="0" :step="100" />
                    </el-form-item>
                  </el-form>
                </el-collapse-item>
              </el-collapse>
            </div>
          </div>

          <div class="sub-card" style="margin-top: 14px">
            <div class="sub-card-head">
              <div class="sub-card-title">
                数据商店限购记录 ({{ (currentSeason.preset.shop_items || []).length }} 项)
                <el-tag
                  v-if="currentSeason.current_cycle_start_ts && currentSeason.current_cycle_start_ts > 0"
                  size="small"
                  type="info"
                  effect="plain"
                  style="margin-left: 8px"
                >
                  当前周期 #{{ currentSeason.current_cycle_index ?? 0 }}（每{{ currentSeason.cycle_days ?? 14 }}天轮换）
                </el-tag>
              </div>
            </div>
            <div class="shop-grid">
              <div v-for="item in enrichedShopItems" :key="item.item_id" class="shop-cell">
                <div class="shop-cell-left">
                  <AssetThumb
                    v-if="item.meta.iconUrl"
                    :src="item.meta.iconUrl"
                    :alt="item.meta.title"
                    :fallback="item.meta.title"
                    :width="32"
                    :height="32"
                    :round="true"
                  />
                  <div class="shop-cell-info">
                    <div class="shop-cell-title">{{ item.meta.title }}</div>
                    <div class="muted-txt">
                      {{ item.price_season_token }} 航行数据
                      <span v-if="item.required_spent_token > 0"> · 总门槛 {{ item.required_spent_token }}</span>
                      <span v-if="(item.required_cycle_spent_token || 0) > 0"> · 周期门槛 {{ item.required_cycle_spent_token }}</span>
                      <span v-if="item.reset_every_cycle"> · {{ item.saveKey }}</span>
                      <span v-if="item.unlimited_purchase"> · 无限兑换</span>
                    </div>
                  </div>
                </div>
                <div class="shop-cell-right">
                  <el-input-number
                    v-model="seasonForm.shop_purchases[item.saveKey]"
                    :min="0"
                    :max="item.unlimited_purchase ? 9999 : item.purchase_limit"
                    size="small"
                    controls-position="right"
                    style="width: 72px"
                  />
                  <span class="muted-txt mono">/ {{ item.unlimited_purchase ? '∞' : item.purchase_limit }}</span>
                </div>
              </div>
            </div>
          </div>
          </template>
          <el-empty v-else description="当前未配置星际航行赛季预设" :image-size="60" />
        </el-tab-pane>

        <el-tab-pane label="限时活动个人进度" name="entries" lazy>
          <div class="toolbar">
            <div class="toolbar-left">
              <el-radio-group v-model="entryFilter.scope" size="small">
                <el-radio-button value="with_save">已参与 ({{ withSaveCount }})</el-radio-button>
                <el-radio-button value="available">可用活动 ({{ timedAvailableCount }})</el-radio-button>
                <el-radio-button value="all">全部 ({{ timedTotalCount }})</el-radio-button>
              </el-radio-group>

              <el-select v-model="entryFilter.type" size="small" style="width: 130px">
                <el-option label="全部类型" value="all" />
                <el-option label="赏金挑战" value="bounty" />
                <el-option label="风险挑战" value="risk" />
                <el-option label="星辰挑战" value="star" />
                <el-option label="漫游地图" value="wander" />
                <el-option label="周年签到" value="login" />
                <el-option label="网页活动" value="web" />
              </el-select>

              <el-input
                v-model="entryFilter.keyword"
                size="small"
                clearable
                placeholder="搜索活动名称或 ID"
                style="width: 215px"
              >
                <template #prefix>
                  <el-icon><Search /></el-icon>
                </template>
              </el-input>
            </div>

            <div class="toolbar-right" v-if="overview.summary.local_spends_count > 0">
              <el-popconfirm
                :title="`确认清空当前存档全部 ${overview.summary.local_spends_count} 条活动星钻消费记录？`"
                @confirm="clearAllSpends"
              >
                <template #reference>
                  <el-button size="small" type="danger" plain>
                    清空消费流水 ({{ overview.summary.local_spends_count }})
                  </el-button>
                </template>
              </el-popconfirm>
            </div>
          </div>

          <el-table :data="filteredEvents" stripe style="width: 100%">
            <el-table-column label="活动" min-width="260">
              <template #default="{ row }">
                <div class="pack-cell">
                  <AssetThumb :src="row.icon_url" :alt="row.title" :fallback="row.title" :width="40" :height="40" tone="dark" />
                  <div class="pack-cell-meta">
                    <div class="pack-name">{{ row.title }}</div>
                    <div class="mono sub-sid">{{ row.id }}</div>
                  </div>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="类型" width="100">
              <template #default="{ row }">
                <el-tag size="small" effect="plain">{{ row.event_type_label }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="存档进度" min-width="190">
              <template #default="{ row }">
                <div v-if="row.has_save_data" style="font-size: 12px; line-height: 1.5">
                  <div>积分：<strong class="mono">{{ row.event_point }}</strong> · 游玩 {{ row.total_played_count }} 次</div>
                  <div class="muted-txt" v-if="row.event_type !== 'wander' && row.event_type !== 'web'">
                    挑战次数：免费 {{ row.free_attempt_left ?? '-' }} / 付费 {{ row.paid_attempt_left ?? '-' }}
                  </div>
                </div>
                <span v-else class="muted-txt">尚未参与</span>
              </template>
            </el-table-column>
            <el-table-column label="关联活动曲" width="160">
              <template #default="{ row }">
                <span v-if="row.linked_song_ids.length" class="muted-txt">
                  已解锁 {{ row.unlocked_song_ids.length }} / {{ row.linked_song_ids.length }} 首
                </span>
                <span v-else class="muted-txt">—</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="140" align="right" fixed="right">
              <template #default="{ row }">
                <span v-if="row.is_hardcoded_client" class="muted-txt">客户端内置</span>
                <span v-else-if="row.event_type === 'web'" class="muted-txt">网页活动无点数</span>
                <el-button v-else size="small" type="primary" plain @click="openEventDialog(row)">
                  编辑进度
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </div>

    <EventProgressDialog
      v-model="dialogVisible"
      :event="editingEvent"
      :save-name="overview?.active_save?.display_name"
      @updated="onEventUpdated"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import AssetThumb from '@/components/common/AssetThumb.vue'
import EventProgressDialog from '@/components/events/EventProgressDialog.vue'
import { useAdminStore } from '@/stores/adminStore'
import { adminApi, type EventPresetEntry, type EventsOverview } from '@/api/admin'
import {
  FINAL_BOSS_DIFFICULTIES,
  resolveLevelSourceLabel,
  resolveSeasonShopItemMeta,
  resolveSeasonShopSaveKey,
} from '@/utils/season'

const store = useAdminStore()
const loading = ref(false)
const savingSeason = ref(false)
const restoringSeason = ref(false)
const activeTab = ref<'season' | 'entries'>('season')
const overview = ref<EventsOverview | null>(null)
const selectedSeasonId = ref<string>('')

const seasonEntries = computed(() => {
  const map = overview.value?.seasons
  if (map && Object.keys(map).length > 0) {
    return Object.entries(map)
  }
  if (overview.value?.season_s0) {
    return [[overview.value.active_season_id || 's0', overview.value.season_s0] as const]
  }
  return []
})

const currentSeason = computed(() => {
  if (!overview.value) return null
  return overview.value.seasons?.[selectedSeasonId.value] || overview.value.season_s0 || null
})

const dialogVisible = ref(false)
const editingEvent = ref<EventPresetEntry | null>(null)

const entryFilter = reactive({
  scope: 'available' as 'with_save' | 'available' | 'all',
  type: 'all',
  keyword: '',
})

const seasonForm = reactive<{
  online_levels: string[]
  online_spent_token: number
  sync_cloud_with_online: boolean
  total_earned_season_token: number
  total_local_spent_season_token: number
  total_overflowed_season_token: number
  final_boss_highest_cleared: number
  final_boss_free_attempts: number
  final_boss_paid_attempts: number
  shop_purchases: Record<string, number>
}>({
  online_levels: [],
  online_spent_token: 0,
  sync_cloud_with_online: true,
  total_earned_season_token: 0,
  total_local_spent_season_token: 0,
  total_overflowed_season_token: 0,
  final_boss_highest_cleared: 0,
  final_boss_free_attempts: 3,
  final_boss_paid_attempts: 0,
  shop_purchases: {},
})
const seasonSnapshot = ref('')

function serializeSeason(): string {
  return JSON.stringify({
    ...seasonForm,
    online_levels: [...seasonForm.online_levels].sort(),
  })
}

const isSeasonDirty = computed(
  () => Boolean(overview.value) && serializeSeason() !== seasonSnapshot.value,
)

watch(isSeasonDirty, (dirty) => {
  store.setUnsavedChanges(dirty, '星际航行配置')
})

function syncSeasonFromOverview(data: EventsOverview, preferSeasonId?: string) {
  const availableIds = Object.keys(data.seasons || {})
  const targetId =
    (preferSeasonId && availableIds.includes(preferSeasonId) ? preferSeasonId : '') ||
    (selectedSeasonId.value && availableIds.includes(selectedSeasonId.value) ? selectedSeasonId.value : '') ||
    data.active_season_id ||
    availableIds[0] ||
    ''
  selectedSeasonId.value = targetId
  const s0 = (targetId ? data.seasons?.[targetId] : undefined) || data.season_s0
  if (!s0) {
    seasonForm.online_levels = []
    seasonForm.online_spent_token = 0
    seasonForm.total_earned_season_token = 0
    seasonForm.total_local_spent_season_token = 0
    seasonForm.total_overflowed_season_token = 0
    seasonForm.final_boss_highest_cleared = 0
    seasonForm.final_boss_free_attempts = 3
    seasonForm.final_boss_paid_attempts = 0
    seasonForm.shop_purchases = {}
    seasonSnapshot.value = serializeSeason()
    return
  }
  seasonForm.online_levels = [...(s0.online_levels || [])]
  seasonForm.online_spent_token = s0.online_spent_token || 0
  seasonForm.total_earned_season_token = s0.total_earned_season_token || 0
  seasonForm.total_local_spent_season_token = s0.total_local_spent_season_token || 0
  seasonForm.total_overflowed_season_token = s0.total_overflowed_season_token || 0
  seasonForm.final_boss_highest_cleared = Number(s0.final_boss?.HighestClearedLevelId || 0)
  seasonForm.final_boss_free_attempts = Number(s0.final_boss?.FreeAttemptLeft ?? 3)
  seasonForm.final_boss_paid_attempts = Number(s0.final_boss?.PaidAttemptLeft ?? 0)
  const cycleIndex = Number(s0.current_cycle_index || 0)
  const purchases: Record<string, number> = { ...(s0.shop_purchases || {}) }
  for (const item of s0.preset?.shop_items || []) {
    const saveKey = resolveSeasonShopSaveKey(item, cycleIndex)
    purchases[saveKey] = Number(s0.shop_purchases?.[saveKey] || 0)
  }
  seasonForm.shop_purchases = purchases
  seasonSnapshot.value = serializeSeason()
}

function onSelectSeasonChange(nextSid: string) {
  if (!overview.value) return
  syncSeasonFromOverview(overview.value, nextSid)
}

const otherSeasonsOnlineSpent = computed(() => {
  const cur = currentSeason.value
  if (!cur || cur.total_online_spent_token == null) return 0
  return Math.max(0, Number(cur.total_online_spent_token) - Number(cur.online_spent_token || 0))
})

const estimatedAvailableSeasonTokens = computed(() => {
  return Math.max(
    0,
    seasonForm.total_earned_season_token -
      seasonForm.total_local_spent_season_token -
      seasonForm.total_overflowed_season_token -
      otherSeasonsOnlineSpent.value -
      seasonForm.online_spent_token,
  )
})

function setTargetBalance(val: number | undefined) {
  const target = Math.max(0, Math.floor(val ?? 0))
  seasonForm.total_earned_season_token =
    target +
    seasonForm.total_local_spent_season_token +
    seasonForm.total_overflowed_season_token +
    otherSeasonsOnlineSpent.value +
    seasonForm.online_spent_token
}

const enrichedShopItems = computed(() => {
  const badges = store.metadata?.badges || []
  const cycleIndex = Number(currentSeason.value?.current_cycle_index || 0)
  return (currentSeason.value?.preset.shop_items || []).map((item) => ({
    ...item,
    saveKey: resolveSeasonShopSaveKey(item, cycleIndex),
    meta: resolveSeasonShopItemMeta(item.item_id, item.category, badges, item),
  }))
})

const timedEvents = computed(() => {
  const seasonIds = new Set(Object.keys(overview.value?.seasons || {}))
  return (overview.value?.events || []).filter((e) => e.event_type !== 'season' && !seasonIds.has(e.id))
})
const timedTotalCount = computed(() => timedEvents.value.length)
const timedAvailableCount = computed(() => timedEvents.value.filter((e) => e.has_client_assets).length)
const withSaveCount = computed(() => timedEvents.value.filter((e) => e.has_save_data).length)

const filteredEvents = computed(() => {
  const kw = entryFilter.keyword.trim().toLowerCase()
  return timedEvents.value.filter((e) => {
    if (entryFilter.scope === 'with_save' && !e.has_save_data) return false
    if (entryFilter.scope === 'available' && !e.has_client_assets) return false
    if (entryFilter.type !== 'all' && e.event_type !== entryFilter.type) return false
    if (
      kw &&
      !e.id.toLowerCase().includes(kw) &&
      !e.title.toLowerCase().includes(kw) &&
      !(e.linked_pack_name || '').toLowerCase().includes(kw)
    ) {
      return false
    }
    return true
  })
})

async function loadOverview() {
  loading.value = true
  try {
    const data = await adminApi.getEventsOverview()
    overview.value = data
    syncSeasonFromOverview(data)
    store.setUnsavedChanges(false)
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    loading.value = false
  }
}

function formatLevelSourcesSummary(levels: string[]): string {
  return levels.length > 0 ? levels.join(', ') : '无'
}

function unlockAllS0Levels() {
  const allSources = (currentSeason.value?.preset.level_sources || []).map((s) => s.source_id)
  seasonForm.online_levels = allSources
  ElMessage.info('已勾选全部航行等级，请点击「保存星际航行配置」生效')
}

async function restoreSeasonFromCloud() {
  if (!selectedSeasonId.value) return
  if (isSeasonDirty.value) {
    try {
      await ElMessageBox.confirm('当前表单有未保存的修改，确定放弃修改并从云存档快照恢复线上赛季进度吗？', '恢复确认', {
        type: 'warning',
        confirmButtonText: '确认恢复',
        cancelButtonText: '取消',
      })
    } catch {
      return
    }
  }
  restoringSeason.value = true
  try {
    const data = await adminApi.restoreActiveSeasonFromCloud(selectedSeasonId.value)
    overview.value = data
    syncSeasonFromOverview(data, selectedSeasonId.value)
    store.setUnsavedChanges(false)
    ElMessage.success('已从云存档快照恢复线上赛季进度并同步')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    restoringSeason.value = false
  }
}

async function saveSeasonS0() {
  const cur = currentSeason.value
  if (
    cur &&
    !cur.in_sync &&
    seasonForm.sync_cloud_with_online &&
    seasonForm.online_levels.length === 0 &&
    seasonForm.online_spent_token === 0 &&
    (cur.cloud_levels.length > 0 || cur.cloud_spent_token > 0)
  ) {
    try {
      await ElMessageBox.confirm(
        `当前线上已解锁等级为空，而云存档快照中保留有 ${cur.cloud_levels.length} 个已解锁等级。继续保存将覆盖清空云存档中的赛季进度快照，确定继续吗？`,
        '覆盖云存档进度确认',
        {
          type: 'warning',
          confirmButtonText: '确认覆盖保存',
          cancelButtonText: '取消',
        },
      )
    } catch {
      return
    }
  }
  savingSeason.value = true
  try {
    const data = await adminApi.patchActiveSeasonById(selectedSeasonId.value, {
      season_id: selectedSeasonId.value,
      online_levels: seasonForm.online_levels,
      online_spent_token: seasonForm.online_spent_token,
      total_online_spent_token: otherSeasonsOnlineSpent.value + seasonForm.online_spent_token,
      sync_cloud_with_online: seasonForm.sync_cloud_with_online,
      clear_pending_reports: true,
      final_boss_highest_cleared: seasonForm.final_boss_highest_cleared,
      final_boss_free_attempts: seasonForm.final_boss_free_attempts,
      final_boss_paid_attempts: seasonForm.final_boss_paid_attempts,
      shop_purchases: seasonForm.shop_purchases,
      total_earned_season_token: seasonForm.total_earned_season_token,
      total_local_spent_season_token: seasonForm.total_local_spent_season_token,
      total_overflowed_season_token: seasonForm.total_overflowed_season_token,
    })
    overview.value = data
    syncSeasonFromOverview(data, selectedSeasonId.value)
    ElMessage.success('星际航行配置已保存并同步')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    savingSeason.value = false
  }
}

function openEventDialog(row: EventPresetEntry) {
  editingEvent.value = row
  dialogVisible.value = true
}

function onEventUpdated(data: EventsOverview) {
  overview.value = data
  syncSeasonFromOverview(data)
}

async function clearAllSpends() {
  try {
    const data = await adminApi.clearLocalSpends(null)
    overview.value = data
    ElMessage.success('已清空当前存档本地消费流水')
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

onBeforeRouteLeave(async () => {
  if (!isSeasonDirty.value) return true
  try {
    await ElMessageBox.confirm('「星际航行配置」中有未保存的修改，确定放弃并离开吗？', '未保存提醒', {
      type: 'warning',
      confirmButtonText: '放弃并离开',
      cancelButtonText: '留在此页',
    })
    store.setUnsavedChanges(false)
    return true
  } catch {
    return false
  }
})

watch(
  () => [store.activeSaveId, store.refreshTick],
  () => {
    loadOverview()
  },
)

onMounted(() => {
  void store.ensureMetadata().catch(() => undefined)
  loadOverview()
})

onBeforeUnmount(() => {
  store.setUnsavedChanges(false)
})
</script>

<style scoped>
.season-banner {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 14px;
  border-radius: 8px;
  background: #ffffff;
  border: 1px solid var(--rotaeno-border);
  border-left: 3px solid var(--rotaeno-primary);
  margin-bottom: 14px;
}

.season-banner-left,
.season-banner-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.sync-alert {
  margin-bottom: 14px;
}

.sync-alert-body {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 13px;
  line-height: 1.5;
  margin-top: 4px;
}

.sync-alert-warn {
  color: #b45309;
  font-weight: 500;
}

.sync-alert-actions {
  margin-top: 6px;
}

.level-source-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.source-name {
  font-weight: 600;
  color: var(--rotaeno-text);
}

.reward-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.ledger-collapse {
  margin-top: 8px;
  border-top: 1px solid var(--rotaeno-border);
}

.shop-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
  gap: 10px;
}

.shop-cell {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  background: #ffffff;
  border: 1px solid var(--rotaeno-border);
  border-radius: 8px;
}

.shop-cell-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.shop-cell-info {
  min-width: 0;
}

.shop-cell-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--rotaeno-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.shop-cell-right {
  display: flex;
  align-items: center;
  gap: 5px;
  flex: none;
}
</style>
