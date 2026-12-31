<template>
  <el-dialog
    :model-value="modelValue"
    :title="saveName ? `活动进度：${event?.title || ''}（${saveName}）` : `活动进度：${event?.title || ''}`"
    width="540px"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <el-form v-if="event" label-width="130px" size="small">
      <el-form-item label="活动积分">
        <div class="inline-row">
          <el-input-number v-model="form.event_point" :min="0" :step="5000" />
          <el-button @click="form.event_point = 200000">设为 200k</el-button>
        </div>
      </el-form-item>

      <el-form-item label="累计游玩次数">
        <el-input-number v-model="form.total_played_count" :min="0" />
      </el-form-item>

      <el-form-item v-if="event.event_type === 'wander'" label="漫游里程">
        <el-input-number v-model="form.event_miles" :min="0" :step="100" />
      </el-form-item>

      <template v-if="event.event_type !== 'wander'">
        <el-form-item label="免费挑战次数">
          <div class="inline-row">
            <el-input-number v-model="form.free_attempt_left" :min="0" />
            <el-button @click="form.free_attempt_left = 3">补满 3 次</el-button>
          </div>
        </el-form-item>
        <el-form-item label="付费挑战次数">
          <el-input-number v-model="form.paid_attempt_left" :min="0" />
        </el-form-item>
      </template>

      <template v-if="event.event_type === 'bounty' || event.event_type === 'star'">
        <el-form-item label="Boss 挑战次数">
          <el-input-number v-model="form.boss_attempt_count" :min="0" />
        </el-form-item>
        <el-form-item label="Boss 待领点数">
          <el-input-number v-model="form.boss_pending_points" :min="0" :step="100" />
        </el-form-item>
      </template>

      <template v-if="event.event_type === 'risk'">
        <el-form-item label="Risk 最高等级">
          <el-input-number v-model="form.risk_level_best" :min="0" />
        </el-form-item>
        <el-form-item label="Risk 累计经验">
          <el-input-number v-model="form.total_risk_level_exp" :min="0" :step="10" />
        </el-form-item>
      </template>

      <el-form-item v-if="event.linked_song_ids.length" label="关联活动曲">
        <div class="linked-songs-box">
          <el-switch
            v-model="form.unlock_linked_songs"
            active-text="解锁全部关联活动曲"
            inactive-text="未解锁 / 取消解锁"
          />
          <div class="song-tags" v-if="event.linked_songs.length">
            <el-tag v-for="s in event.linked_songs" :key="s.id" size="small" effect="plain">
              {{ s.title }}
            </el-tag>
          </div>
        </div>
      </el-form-item>

      <el-form-item v-if="event.local_spends.length" label="本地消费流水">
        <span class="muted-txt">当前活动有 {{ event.local_spends.length }} 条星钻消费记录</span>
        <el-popconfirm title="确认清理该活动的本地星钻消费校验记录？" @confirm="onClearSpends">
          <template #reference>
            <el-button type="danger" link style="margin-left: 8px">清理记录</el-button>
          </template>
        </el-popconfirm>
      </el-form-item>
    </el-form>

    <template #footer>
      <div class="dialog-footer">
        <el-popconfirm title="清除当前激活存档中该活动的进度与消费记录？" @confirm="onReset">
          <template #reference>
            <el-button type="danger" plain :loading="saving">重置该活动进度</el-button>
          </template>
        </el-popconfirm>
        <div class="footer-right">
          <el-button @click="$emit('update:modelValue', false)">取消</el-button>
          <el-button type="primary" :loading="saving" @click="onSave">保存至当前存档</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { adminApi, type EventPresetEntry, type EventsOverview } from '@/api/admin'

const props = defineProps<{
  modelValue: boolean
  event: EventPresetEntry | null
  saveName?: string
}>()

const emit = defineEmits<{
  'update:modelValue': [val: boolean]
  updated: [overview: EventsOverview]
}>()

const saving = ref(false)
const form = reactive({
  event_point: 0,
  total_played_count: 0,
  event_miles: 0,
  free_attempt_left: 3,
  paid_attempt_left: 0,
  boss_attempt_count: 0,
  boss_pending_points: 0,
  risk_level_best: 0,
  total_risk_level_exp: 0,
  unlock_linked_songs: false,
})

watch(
  () => [props.modelValue, props.event] as const,
  ([open, row]) => {
    if (!open || !row) return
    const sd = (row.save_data || {}) as Record<string, any>
    form.event_point = Number(sd.EventPoint || 0)
    form.total_played_count = Number(sd.TotalPlayedCount || 0)
    form.event_miles = Number(sd.EventMiles || 0)
    form.free_attempt_left = Number(sd.FreeAttemptLeft ?? 3)
    form.paid_attempt_left = Number(sd.PaidAttemptLeft ?? 0)
    form.boss_attempt_count = Number(sd.BossChallengeSave?.AttemptCount || 0)
    form.boss_pending_points = Number(sd.BossChallengeSave?.PendingEventPoints || 0)
    form.risk_level_best = Number(sd.RiskLevelBest || 0)
    form.total_risk_level_exp = Number(sd.TotalRiskLevelExp || 0)
    form.unlock_linked_songs =
      row.linked_song_ids.length > 0 && row.unlocked_song_ids.length >= row.linked_song_ids.length
  },
  { immediate: true },
)

async function onSave() {
  if (!props.event) return
  saving.value = true
  try {
    const payload: Record<string, unknown> = {
      event_point: form.event_point,
      total_played_count: form.total_played_count,
    }
    if (props.event.event_type === 'wander') {
      payload.event_miles = form.event_miles
    } else {
      payload.free_attempt_left = form.free_attempt_left
      payload.paid_attempt_left = form.paid_attempt_left
    }
    if (props.event.event_type === 'bounty' || props.event.event_type === 'star') {
      payload.boss_attempt_count = form.boss_attempt_count
      payload.boss_pending_points = form.boss_pending_points
    }
    if (props.event.event_type === 'risk') {
      payload.risk_level_best = form.risk_level_best
      payload.total_risk_level_exp = form.total_risk_level_exp
    }
    if (props.event.linked_song_ids.length > 0) {
      payload.unlock_linked_songs = form.unlock_linked_songs
    }
    const data = await adminApi.patchActiveEvent(props.event.id, payload)
    emit('updated', data)
    emit('update:modelValue', false)
    ElMessage.success('活动存档进度已更新')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    saving.value = false
  }
}

async function onReset() {
  if (!props.event) return
  saving.value = true
  try {
    const data = await adminApi.resetActiveEvent(props.event.id)
    emit('updated', data)
    emit('update:modelValue', false)
    ElMessage.success('已重置该活动在当前存档中的记录')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    saving.value = false
  }
}

async function onClearSpends() {
  if (!props.event) return
  try {
    const data = await adminApi.clearLocalSpends(props.event.id)
    emit('updated', data)
    ElMessage.success('已清理本地星钻消费记录')
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}
</script>

<style scoped>
.inline-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.linked-songs-box {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.song-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.muted-txt {
  color: var(--rotaeno-muted);
  font-size: 12px;
}

.dialog-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  width: 100%;
}

.footer-right {
  display: flex;
  gap: 8px;
}
</style>
