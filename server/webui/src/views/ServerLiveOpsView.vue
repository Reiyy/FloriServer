<template>
  <div v-loading="loading">
    <div class="page-header">
      <div>
        <h2 class="page-title">活动与商店运营</h2>
        <p class="page-subtitle">调节全服虚拟时钟、数据倍率、活动排期与商店促销（对全部存档生效）。</p>
      </div>
      <div class="header-actions">
        <el-button
          v-if="overview && overview.clock.mode !== 'realtime'"
          type="warning"
          plain
          @click="resetClockRealtime"
        >
          恢复实时时间
        </el-button>
        <el-button @click="$router.push('/save/events')">前往当前存档活动进度</el-button>
      </div>
    </div>

    <template v-if="overview">
      <ClockAndMultiplierPanel
        :overview="overview"
        v-model:sync-promo-end-time="syncPromoEndTime"
        @updated="onOverviewUpdated"
      />

      <div class="card-panel">
        <el-tabs v-model="activeTab" @tab-change="onTabChange">
          <el-tab-pane :label="`活动排期 (${filteredEvents.length})`" name="events">
            <el-alert
              v-if="hiddenLoopedAnchor"
              type="info"
              :closable="false"
              style="margin-bottom: 12px"
            >
              <template #title>
                <span>
                  当前循环锁定了缺资源活动「{{ hiddenLoopedAnchor.title }}」，已从默认列表隐藏。
                </span>
                <el-button link type="primary" size="small" @click="eventFilter.showUnavailable = true">
                  展开显示
                </el-button>
              </template>
            </el-alert>

            <div class="toolbar">
              <div class="toolbar-left">
                <el-select v-model="eventFilter.type" size="small" style="width: 130px">
                  <el-option label="全部类型" value="all" />
                  <el-option label="赏金挑战" value="bounty" />
                  <el-option label="风险挑战" value="risk" />
                  <el-option label="星辰挑战" value="star" />
                  <el-option label="漫游地图" value="wander" />
                  <el-option label="周年签到" value="login" />
                  <el-option label="星际航行" value="season" />
                  <el-option label="网页活动" value="web" />
                  <el-option label="愚人节彩蛋" value="april_fools" />
                </el-select>

                <el-radio-group v-model="eventFilter.status" size="small">
                  <el-radio-button value="all">全部</el-radio-button>
                  <el-radio-button value="visible">
                    大厅可见 ({{ eventFilter.showUnavailable ? overview.summary.visible_events : overview.summary.visible_available_events }})
                  </el-radio-button>
                </el-radio-group>

                <el-input
                  v-model="eventFilter.keyword"
                  size="small"
                  clearable
                  placeholder="搜索活动名称、ID 或曲包"
                  style="width: 220px"
                >
                  <template #prefix>
                    <el-icon><Search /></el-icon>
                  </template>
                </el-input>
              </div>

              <div class="toolbar-right">
                <el-tooltip content="客户端缺少部分历史活动素材，开启后大厅可能缺图">
                  <el-switch
                    v-model="eventFilter.showUnavailable"
                    size="small"
                    :active-text="`显示缺资源 (${overview.summary.unavailable_events})`"
                    :inactive-text="`仅可用 (${overview.summary.available_events})`"
                  />
                </el-tooltip>
              </div>
            </div>

            <el-table :data="filteredEvents" stripe style="width: 100%">
              <template #empty>
                <div style="padding: 18px 0">
                  <div class="muted-txt">暂无匹配活动</div>
                  <el-button
                    v-if="!eventFilter.showUnavailable && overview.summary.unavailable_events > 0"
                    size="small"
                    type="primary"
                    link
                    style="margin-top: 6px"
                    @click="eventFilter.showUnavailable = true"
                  >
                    显示全部历史活动
                  </el-button>
                </div>
              </template>

              <el-table-column label="活动" min-width="280">
                <template #default="{ row }">
                  <div class="pack-cell">
                    <AssetThumb :src="row.icon_url" :alt="row.title" :fallback="row.title" :width="42" :height="42" tone="dark" />
                    <div class="pack-cell-meta">
                      <div class="pack-cell-title">
                        <span class="pack-name">{{ row.title }}</span>
                        <el-tag
                          v-if="overview?.clock.mode === 'loop' && overview?.clock.anchor_event_id === row.id"
                          size="small"
                          type="primary"
                          effect="dark"
                        >
                          循环常驻中
                        </el-tag>
                        <el-tag v-if="row.is_rerun" size="small" type="info" effect="plain">复刻</el-tag>
                        <el-tag v-if="!row.has_client_assets" size="small" type="danger" effect="plain">
                          缺资源 ({{ row.client_assets_resolved }}/{{ row.client_assets_total }})
                        </el-tag>
                      </div>
                      <div class="mono sub-sid">{{ row.id }}</div>
                    </div>
                  </div>
                </template>
              </el-table-column>

              <el-table-column label="类型" width="105">
                <template #default="{ row }">
                  <el-tag size="small" :type="eventTypeTag(row.event_type)">{{ row.event_type_label }}</el-tag>
                </template>
              </el-table-column>

              <el-table-column label="排期窗口 (UTC+8)" min-width="190">
                <template #default="{ row }">
                  <div v-if="row.start_ts" class="mono" style="font-size: 12px; line-height: 1.5">
                    <div>{{ formatTsLocal(row.start_ts) }}</div>
                    <div class="muted-txt">~ {{ formatTsLocal(row.end_ts) }}</div>
                  </div>
                  <span v-else class="muted-txt">—</span>
                </template>
              </el-table-column>

              <el-table-column label="当前虚拟时间状态" width="130">
                <template #default="{ row }">
                  <el-tag
                    size="small"
                    :type="statusTagType(row.server_status)"
                    :effect="row.server_status === 'active' ? 'dark' : 'light'"
                  >
                    {{ statusLabel(row.server_status) }}
                  </el-tag>
                </template>
              </el-table-column>

              <el-table-column label="关联曲包" min-width="150">
                <template #default="{ row }">
                  <span v-if="row.linked_pack_name" style="font-size: 12px">{{ row.linked_pack_name }}</span>
                  <span v-else class="muted-txt">—</span>
                </template>
              </el-table-column>

              <el-table-column label="操作" width="175" align="right" fixed="right">
                <template #default="{ row }">
                  <el-button
                    v-if="row.start_ts"
                    size="small"
                    type="primary"
                    link
                    @click="alignClockToEvent(row)"
                  >
                    对齐时钟
                  </el-button>
                  <el-button
                    v-if="row.start_ts && row.end_ts > row.start_ts"
                    size="small"
                    type="success"
                    link
                    @click="loopClockToEvent(row)"
                  >
                    循环锁定
                  </el-button>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>

          <el-tab-pane :label="`商店价格与促销 (${promos.length})`" name="promos" lazy>
            <ShopPromosPanel :promos="promos" @updated="onOverviewUpdated" />
          </el-tab-pane>
        </el-tabs>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import AssetThumb from '@/components/common/AssetThumb.vue'
import ClockAndMultiplierPanel from '@/components/liveops/ClockAndMultiplierPanel.vue'
import ShopPromosPanel from '@/components/liveops/ShopPromosPanel.vue'
import { useAdminStore } from '@/stores/adminStore'
import { adminApi, type EventPresetEntry, type EventsOverview } from '@/api/admin'
import { formatTsLocal } from '@/utils/time'

const route = useRoute()
const router = useRouter()
const store = useAdminStore()

const loading = ref(false)
const syncPromoEndTime = ref(true)
const activeTab = ref<'events' | 'promos'>(
  route.query.tab === 'promos' ? 'promos' : 'events',
)
const overview = ref<EventsOverview | null>(null)
const eventFilter = reactive({ type: 'all', status: 'all', keyword: '', showUnavailable: false })

const promos = computed(() => overview.value?.promos || [])

function onTabChange(tab: string | number) {
  const next = String(tab)
  if (route.query.tab !== next) {
    router.replace({ path: '/server/liveops', query: next === 'promos' ? { tab: 'promos' } : {} })
  }
}

function eventTypeTag(etype: string): 'primary' | 'success' | 'warning' | 'danger' | 'info' {
  if (etype === 'season') return 'primary'
  if (etype === 'risk') return 'danger'
  if (etype === 'wander') return 'success'
  if (etype === 'star' || etype === 'april_fools') return 'warning'
  return 'info'
}

function statusTagType(st: string): 'primary' | 'success' | 'warning' | 'danger' | 'info' {
  if (st === 'active') return 'success'
  if (st === 'coming_soon') return 'warning'
  if (st === 'ended_recently' || st === 'upcoming') return 'primary'
  return 'info'
}

function statusLabel(st: string): string {
  if (st === 'active') return '进行中'
  if (st === 'coming_soon') return '即将开启'
  if (st === 'ended_recently') return '刚结束(可见)'
  if (st === 'upcoming') return '未来排期'
  return '已结束'
}

const hiddenLoopedAnchor = computed(() => {
  if (!overview.value || overview.value.clock.mode !== 'loop' || eventFilter.showUnavailable) return null
  const aid = overview.value.clock.anchor_event_id
  if (!aid) return null
  const found = overview.value.events.find((e) => e.id === aid)
  return found && !found.has_client_assets ? found : null
})

const filteredEvents = computed(() => {
  const list = overview.value?.events || []
  const kw = eventFilter.keyword.trim().toLowerCase()
  return list.filter((e) => {
    if (!eventFilter.showUnavailable && !e.has_client_assets) return false
    if (eventFilter.type !== 'all' && e.event_type !== eventFilter.type) return false
    if (eventFilter.status === 'visible' && !e.is_visible_in_lobby) return false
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

function onOverviewUpdated(data: EventsOverview) {
  overview.value = data
}

async function loadOverview() {
  loading.value = true
  try {
    overview.value = await adminApi.getEventsOverview()
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    loading.value = false
  }
}

async function resetClockRealtime() {
  loading.value = true
  try {
    const data = await adminApi.updateEventClock({
      mode: 'realtime',
      sync_promo_end_time: true,
    })
    overview.value = data
    void store.refreshHealth().catch(() => undefined)
    ElMessage.success('已恢复实时系统时间')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    loading.value = false
  }
}

async function alignClockToEvent(row: EventPresetEntry) {
  loading.value = true
  try {
    const data = await adminApi.updateEventClock({
      mode: 'offset',
      align_event_id: row.id,
      sync_promo_end_time: syncPromoEndTime.value,
    })
    overview.value = data
    void store.refreshHealth().catch(() => undefined)
    ElMessage.success(`已对齐时钟至「${row.title}」（重进游戏生效）`)
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    loading.value = false
  }
}

async function loopClockToEvent(row: EventPresetEntry) {
  loading.value = true
  try {
    const data = await adminApi.updateEventClock({
      mode: 'loop',
      align_event_id: row.id,
      sync_promo_end_time: syncPromoEndTime.value,
    })
    overview.value = data
    void store.refreshHealth().catch(() => undefined)
    ElMessage.success(`已开启「${row.title}」窗口循环常驻（重进游戏生效）`)
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    loading.value = false
  }
}

watch(
  () => route.query.tab,
  (val) => {
    const next = val === 'promos' ? 'promos' : 'events'
    if (activeTab.value !== next) activeTab.value = next
  },
)

watch(
  () => store.refreshTick,
  () => {
    loadOverview()
  },
)

onMounted(() => {
  loadOverview()
})
</script>
