<template>
  <div class="split-cards" style="margin-bottom: 16px">
    <div class="card-panel">
      <div class="sub-card-head">
        <div>
          <div class="sub-card-title-row">
            <span class="sub-card-title">虚拟时钟基准</span>
            <el-tooltip
              content="调节全服时间以体验历史或常驻活动；更改后需重进一次游戏刷新大厅活动"
              placement="top"
            >
              <el-icon class="tip-icon"><QuestionFilled /></el-icon>
            </el-tooltip>
          </div>
          <div class="sub-card-desc">更改后需重进游戏生效</div>
        </div>
        <el-tag :type="clockModeTagType(overview.clock.mode)" effect="dark">
          {{ clockModeLabel(overview.clock.mode) }}
        </el-tag>
      </div>

      <el-alert
        :type="overview.clock.mode === 'realtime' ? 'success' : overview.clock.mode === 'loop' ? 'info' : 'warning'"
        :closable="false"
        show-icon
        style="margin-bottom: 12px"
      >
        <template #title>
          <div>
            服务端当前时间：<strong>{{ formatIsoLocal(overview.clock.server_now_utc) }}</strong> (UTC+8)
            <span v-if="overview.clock.drift_seconds !== 0 && overview.clock.mode !== 'loop'" class="muted-txt">
              · 偏移 {{ formatDrift(overview.clock.drift_seconds) }}
            </span>
          </div>
          <div
            v-if="overview.clock.mode === 'loop' && overview.clock.loop_start_utc && overview.clock.loop_end_utc"
            style="margin-top: 3px; font-size: 12px"
          >
            循环窗口：<span class="mono">{{ formatIsoShort(overview.clock.loop_start_utc) }}</span> ~
            <span class="mono">{{ formatIsoShort(overview.clock.loop_end_utc) }}</span>
            （第 {{ overview.clock.loop_cycle_count }} 轮 · 周期 {{ formatSpanDuration(overview.clock.loop_span_seconds) }}）
          </div>
        </template>
      </el-alert>

      <el-form label-width="110px" size="small">
        <el-form-item label="时钟模式">
          <el-radio-group v-model="clockForm.mode" @change="onClockModeChange">
            <el-radio-button value="realtime">实时时间</el-radio-button>
            <el-radio-button value="offset">定点偏移</el-radio-button>
            <el-radio-button value="loop">窗口循环（常驻）</el-radio-button>
          </el-radio-group>
        </el-form-item>

        <el-form-item v-if="clockForm.mode === 'offset'" label="目标北京时间">
          <el-date-picker
            v-model="clockForm.targetLocalDate"
            type="datetime"
            value-format="YYYY-MM-DD HH:mm:ss"
            placeholder="选择目标日期时间"
            style="width: 240px"
          />
        </el-form-item>

        <template v-if="clockForm.mode === 'loop'">
          <el-form-item label="锚定活动">
            <el-select
              v-model="clockForm.anchorEventId"
              clearable
              filterable
              placeholder="选择活动自动填充安全循环区间"
              style="width: 310px"
              @change="onLoopAnchorEventChange"
            >
              <el-option
                v-for="ev in loopSelectableEvents"
                :key="ev.id"
                :label="ev.title"
                :value="ev.id"
              >
                <div class="anchor-opt">
                  <span class="anchor-opt-title">{{ ev.title }}</span>
                  <el-tag size="small" :type="ev.has_client_assets ? 'success' : 'warning'" effect="plain">
                    {{ ev.has_client_assets ? '可用' : '缺资源' }}
                  </el-tag>
                </div>
              </el-option>
            </el-select>
            <div v-if="selectedAnchorMissingAssets" class="warn-txt">
              所选活动客户端缺少部分素材，大厅可能显示异常
            </div>
          </el-form-item>

          <el-form-item label="循环窗口">
            <div class="inline-row">
              <el-date-picker
                v-model="clockForm.loopStartLocalDate"
                type="datetime"
                value-format="YYYY-MM-DD HH:mm:ss"
                placeholder="循环起点"
                style="width: 190px"
              />
              <span class="muted-txt">至</span>
              <el-date-picker
                v-model="clockForm.loopEndLocalDate"
                type="datetime"
                value-format="YYYY-MM-DD HH:mm:ss"
                placeholder="循环终点"
                style="width: 190px"
              />
            </div>
          </el-form-item>
        </template>

        <el-form-item label="促销顺延">
          <el-checkbox v-model="clockForm.syncPromoEndTime">
            调时时同步顺延已过期限免与倍率 (+14 天)
          </el-checkbox>
        </el-form-item>

        <el-form-item>
          <el-button type="primary" :loading="savingClock" @click="applyClock">保存时钟设置</el-button>
        </el-form-item>
      </el-form>
    </div>

    <div class="card-panel">
      <div class="sub-card-head">
        <div>
          <div class="sub-card-title">航行数据倍率加成</div>
          <div class="sub-card-desc">结算时获得的航行数据加成倍率（官方常见 2x）。</div>
        </div>
        <el-tag :type="overview.multiplier.is_active_at_server_time ? 'success' : 'info'" effect="dark">
          {{
            overview.multiplier.enabled
              ? overview.multiplier.is_active_at_server_time
                ? `生效中 x${overview.multiplier.multiplier_rate}`
                : `已过期 x${overview.multiplier.multiplier_rate}`
              : '未开启'
          }}
        </el-tag>
      </div>

      <el-form label-width="110px" size="small">
        <el-form-item label="倍率开关">
          <el-switch v-model="multForm.enabled" active-text="开启倍率加成" inactive-text="关闭" />
        </el-form-item>

        <el-form-item label="倍率系数">
          <el-input-number
            v-model="multForm.multiplier_rate"
            :min="1"
            :max="20"
            :step="0.5"
            :disabled="!multForm.enabled"
          />
        </el-form-item>

        <el-form-item label="截止北京时间">
          <div class="inline-row">
            <el-date-picker
              v-model="multForm.endLocalDate"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
              :disabled="!multForm.enabled"
              placeholder="选择截止时间"
              style="width: 210px"
            />
            <el-button :disabled="!multForm.enabled" @click="setMultQuickDays(7)">+7天</el-button>
            <el-button :disabled="!multForm.enabled" @click="setMultQuickDays(14)">+14天</el-button>
            <el-button :disabled="!multForm.enabled" @click="setMultQuickDays(30)">+30天</el-button>
          </div>
          <div v-if="isMultEndExpired" class="warn-txt">
            截止时间早于当前服务端时间，保存后不会生效
          </div>
        </el-form-item>

        <el-form-item>
          <el-button type="primary" :loading="savingMult" @click="applyMultiplier">保存倍率设置</el-button>
        </el-form-item>
      </el-form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { adminApi, type EventPresetEntry, type EventsOverview } from '@/api/admin'
import { useAdminStore } from '@/stores/adminStore'
import {
  formatDrift,
  formatIsoLocal,
  formatIsoShort,
  formatSpanDuration,
  pickerLocalToUtcIso,
  toPickerLocal,
} from '@/utils/time'

const props = defineProps<{
  overview: EventsOverview
  syncPromoEndTime: boolean
}>()

const emit = defineEmits<{
  updated: [data: EventsOverview]
  'update:syncPromoEndTime': [val: boolean]
}>()

const store = useAdminStore()
const savingClock = ref(false)
const savingMult = ref(false)

const clockForm = reactive<{
  mode: 'realtime' | 'offset' | 'loop'
  targetLocalDate: string
  anchorEventId: string
  loopStartLocalDate: string
  loopEndLocalDate: string
  syncPromoEndTime: boolean
}>({
  mode: 'realtime',
  targetLocalDate: '',
  anchorEventId: '',
  loopStartLocalDate: '',
  loopEndLocalDate: '',
  syncPromoEndTime: true,
})

const multForm = reactive<{
  enabled: boolean
  multiplier_rate: number
  endLocalDate: string
}>({
  enabled: false,
  multiplier_rate: 2,
  endLocalDate: '',
})

watch(
  () => props.overview,
  (data) => {
    clockForm.mode = data.clock.mode
    clockForm.targetLocalDate = toPickerLocal(data.clock.server_now_utc)
    clockForm.anchorEventId = data.clock.anchor_event_id || ''
    clockForm.loopStartLocalDate = toPickerLocal(data.clock.loop_start_utc)
    clockForm.loopEndLocalDate = toPickerLocal(data.clock.loop_end_utc)
    multForm.enabled = data.multiplier.enabled
    multForm.multiplier_rate = data.multiplier.multiplier_rate || 2
    multForm.endLocalDate = toPickerLocal(data.multiplier.end_time_utc || data.clock.server_now_utc)
  },
  { immediate: true },
)

watch(
  () => clockForm.syncPromoEndTime,
  (val) => {
    emit('update:syncPromoEndTime', val)
  },
)

watch(
  () => props.syncPromoEndTime,
  (val) => {
    clockForm.syncPromoEndTime = val
  },
  { immediate: true },
)

function clockModeLabel(mode: string): string {
  if (mode === 'offset') return '相对偏移'
  if (mode === 'loop') return '窗口循环'
  return '实时同步'
}

function clockModeTagType(mode: string): 'primary' | 'success' | 'warning' {
  if (mode === 'realtime') return 'success'
  if (mode === 'loop') return 'primary'
  return 'warning'
}

function computeDefaultLoopBoundsForEvent(ev: EventPresetEntry): [number, number] {
  const dur = ev.end_ts - ev.start_ts
  if (dur > 3 * 86400) return [ev.start_ts + 3600, ev.end_ts - 86400]
  if (dur > 4 * 3600) return [ev.start_ts + 3600, ev.end_ts - 3600]
  return [ev.start_ts, Math.max(ev.start_ts + 3600, ev.end_ts)]
}

const isMultEndExpired = computed(() => {
  if (!multForm.enabled || !multForm.endLocalDate) return false
  const endIso = pickerLocalToUtcIso(multForm.endLocalDate)
  if (!endIso) return false
  return Date.parse(endIso) <= Date.parse(props.overview.clock.server_now_utc)
})

const loopSelectableEvents = computed(() => {
  const list = (props.overview.events || []).filter((e) => e.start_ts > 0 && e.end_ts > e.start_ts)
  return [...list].sort((a, b) => {
    if (a.has_client_assets !== b.has_client_assets) return a.has_client_assets ? -1 : 1
    return b.start_ts - a.start_ts
  })
})

const selectedAnchorMissingAssets = computed(() => {
  if (!clockForm.anchorEventId) return false
  const found = (props.overview.events || []).find((e) => e.id === clockForm.anchorEventId)
  return Boolean(found && !found.has_client_assets)
})

function onLoopAnchorEventChange(eventId: string) {
  if (!eventId) return
  const ev = (props.overview.events || []).find((e) => e.id === eventId)
  if (!ev || !ev.start_ts || ev.end_ts <= ev.start_ts) return
  const [lStart, lEnd] = computeDefaultLoopBoundsForEvent(ev)
  clockForm.loopStartLocalDate = toPickerLocal(new Date(lStart * 1000).toISOString())
  clockForm.loopEndLocalDate = toPickerLocal(new Date(lEnd * 1000).toISOString())
}

function onClockModeChange(nextMode: string | number | boolean | undefined) {
  if (nextMode !== 'loop') return
  if (clockForm.anchorEventId) {
    onLoopAnchorEventChange(clockForm.anchorEventId)
    if (clockForm.loopStartLocalDate && clockForm.loopEndLocalDate) return
  }
  if (clockForm.loopStartLocalDate && clockForm.loopEndLocalDate) return
  const baseIso = pickerLocalToUtcIso(clockForm.targetLocalDate) || props.overview.clock.server_now_utc
  const baseMs = baseIso ? Date.parse(baseIso) : Date.now()
  clockForm.loopStartLocalDate = toPickerLocal(new Date(baseMs).toISOString())
  clockForm.loopEndLocalDate = toPickerLocal(new Date(baseMs + 13 * 86400 * 1000).toISOString())
}

async function applyClock() {
  savingClock.value = true
  try {
    let offsetSec = 0
    let loopStartIso: string | null = null
    let loopEndIso: string | null = null
    let anchorEventId: string | null = clockForm.anchorEventId || null

    if (clockForm.mode === 'offset') {
      const iso = pickerLocalToUtcIso(clockForm.targetLocalDate)
      if (!iso) {
        ElMessage.warning('请选择目标日期时间')
        return
      }
      const targetTs = Math.floor(new Date(iso).getTime() / 1000)
      const realTs = Math.floor(Date.now() / 1000)
      offsetSec = targetTs - realTs
    } else if (clockForm.mode === 'loop') {
      loopStartIso = pickerLocalToUtcIso(clockForm.loopStartLocalDate)
      loopEndIso = pickerLocalToUtcIso(clockForm.loopEndLocalDate)
      if (!loopStartIso || !loopEndIso) {
        ElMessage.warning('请选择循环起点与终点（或选择锚定活动）')
        return
      }
      if (Date.parse(loopEndIso) - Date.parse(loopStartIso) < 60_000) {
        ElMessage.warning('循环终点必须晚于循环起点至少 1 分钟')
        return
      }
    } else {
      anchorEventId = null
    }

    const data = await adminApi.updateEventClock({
      mode: clockForm.mode,
      offset_seconds: offsetSec,
      anchor_event_id: anchorEventId,
      loop_start_utc: loopStartIso,
      loop_end_utc: loopEndIso,
      sync_promo_end_time: clockForm.syncPromoEndTime,
    })
    emit('updated', data)
    void store.refreshHealth().catch(() => undefined)
    ElMessage.success(clockForm.mode === 'loop' ? '活动循环时钟已开启（重进游戏生效）' : '服务器时钟已更新（重进游戏生效）')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    savingClock.value = false
  }
}

function setMultQuickDays(days: number) {
  const baseIso = props.overview.clock.server_now_utc
  const baseMs = baseIso ? new Date(baseIso).getTime() : Date.now()
  const targetIso = new Date(baseMs + days * 86400 * 1000).toISOString()
  multForm.endLocalDate = toPickerLocal(targetIso)
}

async function applyMultiplier() {
  savingMult.value = true
  try {
    const endIso = multForm.enabled ? pickerLocalToUtcIso(multForm.endLocalDate) : null
    const data = await adminApi.updateEventMultiplier({
      enabled: multForm.enabled,
      multiplier_rate: multForm.multiplier_rate,
      end_time_utc: endIso,
      duration_days: 14,
    })
    emit('updated', data)
    ElMessage.success('航行数据倍率设置已保存')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    savingMult.value = false
  }
}
</script>

<style scoped>
.sub-card-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.tip-icon {
  color: var(--rotaeno-muted);
  cursor: help;
}

.anchor-opt {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.anchor-opt-title {
  overflow: hidden;
  text-overflow: ellipsis;
}

.warn-txt {
  color: #d97706;
  font-size: 12px;
  margin-top: 4px;
}
</style>
