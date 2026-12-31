<template>
  <div v-loading="loading">
    <div class="page-header">
      <div>
        <h2 class="page-title">公告与兑换码</h2>
        <p class="page-subtitle">配置游戏内公告板与礼包兑换码（对全部存档生效）。</p>
      </div>
      <div class="header-actions" v-if="activeTab === 'billboard' && isBillboardDirty">
        <el-tag type="warning" effect="plain">公告有未保存修改</el-tag>
        <el-button type="primary" :loading="savingBillboard" @click="saveBillboard">
          <el-icon><Check /></el-icon>
          <span>保存公告配置</span>
        </el-button>
      </div>
    </div>

    <div class="card-panel">
      <el-tabs v-model="activeTab">
        <el-tab-pane name="billboard">
          <template #label>
            <span>游戏内公告 ({{ billboardForm.activity_notices.length + billboardForm.game_notices.length }})</span>
            <el-badge v-if="isBillboardDirty" is-dot style="margin-left: 6px" />
          </template>

          <div class="toolbar">
            <div class="toolbar-left">
              <el-switch v-model="billboardForm.show_red_dot" active-text="端内显示公告红点" inactive-text="隐藏红点" />
            </div>
            <div class="toolbar-right">
              <el-button size="small" :disabled="!isBillboardDirty" @click="resetBillboard">重置修改</el-button>
              <el-button size="small" type="primary" :disabled="!isBillboardDirty" :loading="savingBillboard" @click="saveBillboard">
                保存公告配置
              </el-button>
            </div>
          </div>

          <div class="split-cards">
            <div class="sub-card">
              <div class="sub-card-head">
                <div class="sub-card-title">活动公告 ({{ billboardForm.activity_notices.length }})</div>
                <el-button size="small" type="primary" plain @click="openNewNotice('activity')">
                  <el-icon><Plus /></el-icon>
                  <span>新增活动公告</span>
                </el-button>
              </div>
              <el-empty v-if="billboardForm.activity_notices.length === 0" description="暂无活动公告" :image-size="60" />

              <div v-for="(item, idx) in billboardForm.activity_notices" :key="`act-${item.id || idx}`" class="notice-row-card">
                <div class="notice-row-main">
                  <div class="notice-badges">
                    <el-tag size="small" :type="idx === 0 ? 'primary' : 'info'">
                      {{ idx === 0 ? '首条主显' : `#${idx + 1}` }}
                    </el-tag>
                    <el-tag v-if="isExpiredNotice(item)" size="small" type="danger" effect="plain">已过期</el-tag>
                    <el-tooltip
                      v-if="hasRichFormat(item)"
                      content="原公告含富文本/链接：未修改正文与配图时原样保留，编辑正文后转为纯文本"
                      placement="top"
                    >
                      <el-tag size="small" type="warning" effect="plain">含富文本</el-tag>
                    </el-tooltip>
                    <span class="notice-short-title">{{ item.short_title || '未命名公告' }}</span>
                  </div>
                  <div class="notice-sub-meta">
                    <span v-if="item.long_title && item.long_title !== item.short_title">{{ item.long_title }} · </span>
                    <span>{{ item.expire_time ? `截止 ${tsToShort(item.expire_time)}` : '永不过期' }}</span>
                  </div>
                </div>
                <div class="notice-row-actions">
                  <el-button v-if="idx > 0" size="small" link @click="moveNotice('activity', idx, -1)" title="上移">
                    <el-icon><ArrowUp /></el-icon>
                  </el-button>
                  <el-button
                    v-if="idx < billboardForm.activity_notices.length - 1"
                    size="small"
                    link
                    @click="moveNotice('activity', idx, 1)"
                    title="下移"
                  >
                    <el-icon><ArrowDown /></el-icon>
                  </el-button>
                  <el-button v-if="idx > 0" size="small" link type="primary" @click="promoteNotice('activity', idx)">置顶</el-button>
                  <el-button size="small" link type="primary" @click="openEditNotice('activity', idx)">编辑</el-button>
                  <el-button size="small" link type="danger" @click="removeNotice('activity', idx)">删除</el-button>
                </div>
              </div>
            </div>

            <div class="sub-card">
              <div class="sub-card-head">
                <div class="sub-card-title">游戏公告 ({{ billboardForm.game_notices.length }})</div>
                <el-button size="small" type="primary" plain @click="openNewNotice('game')">
                  <el-icon><Plus /></el-icon>
                  <span>新增游戏公告</span>
                </el-button>
              </div>
              <el-empty v-if="billboardForm.game_notices.length === 0" description="暂无游戏公告" :image-size="60" />

              <div v-for="(item, idx) in billboardForm.game_notices" :key="`game-${item.id || idx}`" class="notice-row-card">
                <div class="notice-row-main">
                  <div class="notice-badges">
                    <el-tag size="small" :type="idx === 0 ? 'primary' : 'info'">
                      {{ idx === 0 ? '首条主显' : `#${idx + 1}` }}
                    </el-tag>
                    <el-tag v-if="isExpiredNotice(item)" size="small" type="danger" effect="plain">已过期</el-tag>
                    <el-tooltip
                      v-if="hasRichFormat(item)"
                      content="原公告含富文本/链接：未修改正文与配图时原样保留，编辑正文后转为纯文本"
                      placement="top"
                    >
                      <el-tag size="small" type="warning" effect="plain">含富文本</el-tag>
                    </el-tooltip>
                    <span class="notice-short-title">{{ item.short_title || '未命名公告' }}</span>
                  </div>
                  <div class="notice-sub-meta">
                    <span v-if="item.long_title && item.long_title !== item.short_title">{{ item.long_title }} · </span>
                    <span>{{ item.expire_time ? `截止 ${tsToShort(item.expire_time)}` : '永不过期' }}</span>
                  </div>
                </div>
                <div class="notice-row-actions">
                  <el-button v-if="idx > 0" size="small" link @click="moveNotice('game', idx, -1)" title="上移">
                    <el-icon><ArrowUp /></el-icon>
                  </el-button>
                  <el-button
                    v-if="idx < billboardForm.game_notices.length - 1"
                    size="small"
                    link
                    @click="moveNotice('game', idx, 1)"
                    title="下移"
                  >
                    <el-icon><ArrowDown /></el-icon>
                  </el-button>
                  <el-button v-if="idx > 0" size="small" link type="primary" @click="promoteNotice('game', idx)">置顶</el-button>
                  <el-button size="small" link type="primary" @click="openEditNotice('game', idx)">编辑</el-button>
                  <el-button size="small" link type="danger" @click="removeNotice('game', idx)">删除</el-button>
                </div>
              </div>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane :label="`兑换码管理 (${redeemCodes.length})`" name="redeem" lazy>
          <div class="toolbar">
            <div class="toolbar-left">
              <span class="muted-txt">玩家在游戏内设置 → 兑换码处兑换，每个存档限领一次。</span>
            </div>
            <div class="toolbar-right">
              <el-button size="small" type="primary" @click="openRedeemDialog()">
                <el-icon><Plus /></el-icon>
                <span>新增兑换码</span>
              </el-button>
            </div>
          </div>

          <el-table :data="redeemCodes" stripe style="width: 100%">
            <template #empty>
              <el-empty description="暂无兑换码，点击右上角新增" :image-size="70" />
            </template>
            <el-table-column label="兑换码" min-width="170">
              <template #default="{ row }">
                <span class="mono" style="font-weight: 700">{{ row.code }}</span>
              </template>
            </el-table-column>
            <el-table-column label="奖励内容" min-width="210">
              <template #default="{ row }">
                <div class="reward-list">
                  <el-tag v-for="(rw, idx) in row.rewards" :key="idx" size="small" type="warning" effect="plain">
                    {{ formatRewardLabel(rw) }}
                  </el-tag>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="使用次数" width="115" align="center">
              <template #default="{ row }">
                <span class="mono">{{ row.used_count }} / {{ row.max_uses }}</span>
              </template>
            </el-table-column>
            <el-table-column label="过期时间 (UTC+8)" width="175">
              <template #default="{ row }">
                <span v-if="row.expires_at" class="mono" style="font-size: 12px">{{ formatIsoShort(row.expires_at) }}</span>
                <span v-else class="muted-txt">永不过期</span>
              </template>
            </el-table-column>
            <el-table-column label="启用" width="90" align="center">
              <template #default="{ row }">
                <el-switch :model-value="row.enabled" @change="toggleRedeemEnabled(row)" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="140" align="right">
              <template #default="{ row }">
                <el-button size="small" link type="primary" @click="openRedeemDialog(row)">编辑</el-button>
                <el-popconfirm :title="`确定永久删除兑换码 ${row.code}？`" @confirm="handleDeleteRedeem(row.code)">
                  <template #reference>
                    <el-button size="small" link type="danger">删除</el-button>
                  </template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </div>

    <el-dialog
      v-model="noticeDialogVisible"
      :title="noticeEditTarget.isNew ? '新增公告' : '编辑公告'"
      width="560px"
    >
      <el-alert
        v-if="hasRichFormat(noticeDraft)"
        type="warning"
        :closable="false"
        style="margin-bottom: 12px"
        title="原公告含富文本/超链接：若未改动正文与配图将保留原样，修改正文后将转为纯文本。"
      />
      <el-form label-width="85px" size="small">
        <el-form-item label="短标题 *">
          <el-input v-model="noticeDraft.short_title" placeholder="左侧菜单显示标题" />
        </el-form-item>
        <el-form-item label="正文标题">
          <el-input v-model="noticeDraft.long_title" placeholder="留空则与短标题一致" />
        </el-form-item>
        <el-form-item label="配图 URL">
          <div class="img-input-row">
            <el-input v-model="noticeDraft.image_url" placeholder="可选图片地址" />
            <AssetThumb
              v-if="noticeDraft.image_url"
              :src="noticeDraft.image_url"
              alt="预览"
              fallback="图"
              :width="56"
              :height="32"
              fit="cover"
            />
          </div>
        </el-form-item>
        <el-form-item label="截止时间">
          <div class="inline-row">
            <el-date-picker
              :model-value="noticeDraft.expire_time ? tsToPickerLocal(noticeDraft.expire_time) : ''"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
              clearable
              placeholder="留空表示永不过期"
              style="width: 210px"
              @update:model-value="noticeDraft.expire_time = $event ? pickerLocalToTs(String($event)) : 0"
            />
            <el-button @click="setNoticeExpiryDays(7)">+7天</el-button>
            <el-button @click="setNoticeExpiryDays(30)">+30天</el-button>
            <el-button @click="noticeDraft.expire_time = 0">永久</el-button>
          </div>
        </el-form-item>
        <el-form-item label="正文">
          <el-input v-model="noticeDraft.content_text" type="textarea" :rows="6" placeholder="多行纯文本将自动转换为公告段落" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="noticeDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="applyNoticeDialog">确定</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="redeemDialogVisible"
      :title="redeemIsEdit ? `编辑兑换码：${redeemForm.code}` : '新增兑换码'"
      width="490px"
    >
      <el-form label-width="115px" size="small">
        <el-form-item label="兑换码 *">
          <el-input
            v-model="redeemForm.code"
            :disabled="redeemIsEdit"
            class="mono"
            placeholder="例如：ROTAENO2026"
          />
        </el-form-item>
        <el-form-item label="免费星钻奖励">
          <el-input-number v-model="redeemForm.gemsAmount" :min="1" :step="100" />
          <span class="muted-txt" style="margin-left: 8px">星钻</span>
        </el-form-item>
        <el-form-item v-if="redeemForm.extraRewards.length" label="其他保留奖励">
          <div class="reward-list">
            <el-tag v-for="(rw, i) in redeemForm.extraRewards" :key="i" size="small" type="info" effect="plain">
              {{ formatRewardLabel(rw) }}
            </el-tag>
          </div>
        </el-form-item>
        <el-form-item label="总可用次数">
          <el-input-number v-model="redeemForm.max_uses" :min="1" :max="99999" />
        </el-form-item>
        <el-form-item label="过期时间 (UTC+8)">
          <div class="inline-row">
            <el-date-picker
              v-model="redeemForm.expiresLocalDate"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
              clearable
              placeholder="留空表示永不过期"
              style="width: 215px"
            />
            <el-button @click="setRedeemExpiryDays(7)">+7天</el-button>
            <el-button @click="setRedeemExpiryDays(30)">+30天</el-button>
            <el-button @click="redeemForm.expiresLocalDate = ''">永久</el-button>
          </div>
        </el-form-item>
        <el-form-item label="立即启用">
          <el-switch v-model="redeemForm.enabled" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="redeemDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingRedeem" @click="submitRedeemCode">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import AssetThumb from '@/components/common/AssetThumb.vue'
import { useAdminStore } from '@/stores/adminStore'
import {
  adminApi,
  type BillboardNoticeItem,
  type RedeemCodeItem,
  type RedeemRewardItem,
} from '@/api/admin'
import {
  formatIsoShort,
  formatTsLocal,
  pickerLocalToTs,
  pickerLocalToUtcIso,
  toPickerLocal,
  tsToPickerLocal,
} from '@/utils/time'

const store = useAdminStore()
const loading = ref(false)
const savingBillboard = ref(false)
const savingRedeem = ref(false)
const activeTab = ref<'billboard' | 'redeem'>('billboard')
const serverNowTs = ref<number>(Math.floor(Date.now() / 1000))

const billboardForm = reactive<{
  show_red_dot: boolean
  activity_notices: BillboardNoticeItem[]
  game_notices: BillboardNoticeItem[]
}>({
  show_red_dot: false,
  activity_notices: [],
  game_notices: [],
})
const savedBillboardSnapshot = ref('')

function serializeBillboard(): string {
  return JSON.stringify({
    show_red_dot: billboardForm.show_red_dot,
    activity_notices: billboardForm.activity_notices,
    game_notices: billboardForm.game_notices,
  })
}

const isBillboardDirty = computed(
  () => Boolean(savedBillboardSnapshot.value) && serializeBillboard() !== savedBillboardSnapshot.value,
)

watch(isBillboardDirty, (dirty) => {
  store.setUnsavedChanges(dirty, '游戏内公告配置')
})

const noticeDialogVisible = ref(false)
const noticeEditTarget = reactive<{
  kind: 'activity' | 'game'
  index: number
  isNew: boolean
}>({
  kind: 'activity',
  index: 0,
  isNew: true,
})
const noticeDraft = reactive<BillboardNoticeItem>({
  type: 'activity',
  short_title: '',
  long_title: '',
  content_text: '',
  image_url: '',
  raw_content: '',
  jump_location: 'content',
  jump_link: '',
  publish_time: 0,
  expire_time: 0,
})

const redeemCodes = ref<RedeemCodeItem[]>([])
const redeemDialogVisible = ref(false)
const redeemIsEdit = ref(false)
const redeemForm = reactive<{
  code: string
  gemsAmount: number
  extraRewards: RedeemRewardItem[]
  max_uses: number
  expiresLocalDate: string
  enabled: boolean
}>({
  code: '',
  gemsAmount: 500,
  extraRewards: [],
  max_uses: 100,
  expiresLocalDate: '',
  enabled: true,
})

function tsToShort(ts: number): string {
  return formatTsLocal(ts)
}

function isExpiredNotice(item: BillboardNoticeItem): boolean {
  return Boolean(item.expire_time && item.expire_time > 0 && item.expire_time < serverNowTs.value)
}

function hasRichFormat(item: BillboardNoticeItem): boolean {
  const raw = item.raw_content || ''
  return raw.includes('"block-link"') || raw.includes('"bold":true') || raw.includes('"highlight":true')
}

function formatRewardLabel(rw: RedeemRewardItem): string {
  const t = String(rw.Type || rw.type || '').toLowerCase()
  const amt = Number(rw.Amount ?? rw.amount ?? 0)
  if (t === 'gems') return `免费星钻 ×${amt}`
  return `${rw.Type || '奖励'} ×${amt}`
}

async function loadAll() {
  loading.value = true
  try {
    const [ev, codes] = await Promise.all([adminApi.getEventsOverview(), adminApi.listRedeemCodes()])
    serverNowTs.value = Math.floor(Date.parse(ev.clock.server_now_utc) / 1000) || Math.floor(Date.now() / 1000)
    billboardForm.show_red_dot = ev.billboard.show_red_dot
    billboardForm.activity_notices = ev.billboard.activity_notices.map((n) => ({ ...n }))
    billboardForm.game_notices = ev.billboard.game_notices.map((n) => ({ ...n }))
    savedBillboardSnapshot.value = serializeBillboard()
    store.setUnsavedChanges(false)
    redeemCodes.value = codes
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    loading.value = false
  }
}

function resetBillboard() {
  if (!savedBillboardSnapshot.value) return
  const snap = JSON.parse(savedBillboardSnapshot.value) as {
    show_red_dot: boolean
    activity_notices: BillboardNoticeItem[]
    game_notices: BillboardNoticeItem[]
  }
  billboardForm.show_red_dot = snap.show_red_dot
  billboardForm.activity_notices = snap.activity_notices.map((n) => ({ ...n }))
  billboardForm.game_notices = snap.game_notices.map((n) => ({ ...n }))
}

function openNewNotice(kind: 'activity' | 'game') {
  noticeEditTarget.kind = kind
  noticeEditTarget.index = 0
  noticeEditTarget.isNew = true
  Object.assign(noticeDraft, {
    id: undefined,
    type: kind === 'activity' ? 'activity' : 'update',
    short_title: kind === 'activity' ? '新活动公告' : '新游戏通知',
    long_title: '',
    content_text: '',
    image_url: '',
    raw_content: '',
    jump_location: 'content',
    jump_link: '',
    publish_time: serverNowTs.value,
    expire_time: 0,
  })
  noticeDialogVisible.value = true
}

function openEditNotice(kind: 'activity' | 'game', idx: number) {
  const list = kind === 'activity' ? billboardForm.activity_notices : billboardForm.game_notices
  const item = list[idx]
  if (!item) return
  noticeEditTarget.kind = kind
  noticeEditTarget.index = idx
  noticeEditTarget.isNew = false
  Object.assign(noticeDraft, { ...item })
  noticeDialogVisible.value = true
}

function setNoticeExpiryDays(days: number) {
  noticeDraft.expire_time = serverNowTs.value + days * 86400
}

function applyNoticeDialog() {
  if (!noticeDraft.short_title.trim()) {
    ElMessage.warning('请填写公告短标题')
    return
  }
  const target =
    noticeEditTarget.kind === 'activity' ? billboardForm.activity_notices : billboardForm.game_notices
  const copy: BillboardNoticeItem = { ...noticeDraft, short_title: noticeDraft.short_title.trim() }
  if (noticeEditTarget.isNew) {
    target.unshift(copy)
  } else {
    target.splice(noticeEditTarget.index, 1, copy)
  }
  noticeDialogVisible.value = false
}

function moveNotice(kind: 'activity' | 'game', idx: number, delta: -1 | 1) {
  const target = kind === 'activity' ? billboardForm.activity_notices : billboardForm.game_notices
  const next = idx + delta
  if (next < 0 || next >= target.length) return
  const [item] = target.splice(idx, 1)
  if (item) target.splice(next, 0, item)
}

function promoteNotice(kind: 'activity' | 'game', idx: number) {
  const target = kind === 'activity' ? billboardForm.activity_notices : billboardForm.game_notices
  const [picked] = target.splice(idx, 1)
  if (picked) target.unshift(picked)
}

function removeNotice(kind: 'activity' | 'game', idx: number) {
  const target = kind === 'activity' ? billboardForm.activity_notices : billboardForm.game_notices
  target.splice(idx, 1)
}

async function saveBillboard() {
  savingBillboard.value = true
  try {
    const data = await adminApi.updateBillboard({
      show_red_dot: billboardForm.show_red_dot,
      activity_notices: billboardForm.activity_notices,
      game_notices: billboardForm.game_notices,
    })
    billboardForm.show_red_dot = data.billboard.show_red_dot
    billboardForm.activity_notices = data.billboard.activity_notices.map((n) => ({ ...n }))
    billboardForm.game_notices = data.billboard.game_notices.map((n) => ({ ...n }))
    savedBillboardSnapshot.value = serializeBillboard()
    store.setUnsavedChanges(false)
    ElMessage.success('公告配置已保存')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    savingBillboard.value = false
  }
}

function openRedeemDialog(row?: RedeemCodeItem) {
  if (row) {
    redeemIsEdit.value = true
    redeemForm.code = row.code
    const gemsIdx = row.rewards.findIndex((r) => String(r.Type || r.type || '').toLowerCase() === 'gems')
    const firstGems = gemsIdx >= 0 ? row.rewards[gemsIdx] : undefined
    redeemForm.gemsAmount = Number(firstGems?.Amount ?? firstGems?.amount ?? 500)
    redeemForm.extraRewards = row.rewards.filter((_, idx) => idx !== gemsIdx)
    redeemForm.max_uses = row.max_uses
    redeemForm.expiresLocalDate = toPickerLocal(row.expires_at)
    redeemForm.enabled = row.enabled
  } else {
    redeemIsEdit.value = false
    redeemForm.code = ''
    redeemForm.gemsAmount = 500
    redeemForm.extraRewards = []
    redeemForm.max_uses = 100
    redeemForm.expiresLocalDate = ''
    redeemForm.enabled = true
  }
  redeemDialogVisible.value = true
}

function setRedeemExpiryDays(days: number) {
  const targetIso = new Date((serverNowTs.value + days * 86400) * 1000).toISOString()
  redeemForm.expiresLocalDate = toPickerLocal(targetIso)
}

async function submitRedeemCode() {
  const cleanCode = redeemForm.code.trim()
  if (!cleanCode) {
    ElMessage.warning('请填写兑换码')
    return
  }
  savingRedeem.value = true
  try {
    const rewards: RedeemRewardItem[] = [
      { Type: 'Gems', Amount: Math.max(1, Math.floor(redeemForm.gemsAmount || 1)) },
      ...redeemForm.extraRewards,
    ]
    await adminApi.upsertRedeemCode({
      code: cleanCode,
      rewards,
      max_uses: redeemForm.max_uses,
      expires_at: redeemForm.expiresLocalDate ? pickerLocalToUtcIso(redeemForm.expiresLocalDate) : null,
      enabled: redeemForm.enabled,
    })
    redeemDialogVisible.value = false
    redeemCodes.value = await adminApi.listRedeemCodes()
    ElMessage.success('兑换码已保存')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    savingRedeem.value = false
  }
}

async function toggleRedeemEnabled(row: RedeemCodeItem) {
  try {
    await adminApi.upsertRedeemCode({
      code: row.code,
      rewards: row.rewards,
      max_uses: row.max_uses,
      expires_at: row.expires_at,
      enabled: !row.enabled,
    })
    redeemCodes.value = await adminApi.listRedeemCodes()
    ElMessage.success(`${row.code} 已${row.enabled ? '停用' : '启用'}`)
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

async function handleDeleteRedeem(code: string) {
  try {
    await adminApi.deleteRedeemCode(code)
    redeemCodes.value = await adminApi.listRedeemCodes()
    ElMessage.success(`已删除兑换码 ${code}`)
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

onBeforeRouteLeave(async () => {
  if (!isBillboardDirty.value) return true
  try {
    await ElMessageBox.confirm('「游戏内公告配置」中有未保存的修改，确定放弃并离开吗？', '未保存提醒', {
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
  () => store.refreshTick,
  () => {
    loadAll()
  },
)

onMounted(() => {
  loadAll()
})

onBeforeUnmount(() => {
  store.setUnsavedChanges(false)
})
</script>

<style scoped>
.notice-row-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  background: #ffffff;
  border: 1px solid var(--rotaeno-border);
  border-radius: 8px;
  padding: 10px 12px;
  margin-bottom: 8px;
}

.notice-row-main {
  min-width: 0;
  flex: 1;
}

.notice-badges {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.notice-short-title {
  font-weight: 600;
  font-size: 13.5px;
  color: var(--rotaeno-text);
}

.notice-sub-meta {
  margin-top: 4px;
  font-size: 12px;
  color: var(--rotaeno-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.notice-row-actions {
  display: flex;
  align-items: center;
  gap: 2px;
  flex: none;
}

.img-input-row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
}

.reward-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
</style>
