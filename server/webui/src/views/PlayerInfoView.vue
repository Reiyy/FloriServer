<template>
  <div v-loading="loading">
    <div class="page-header">
      <div>
        <h2 class="page-title">玩家资料与装扮</h2>
        <p class="page-subtitle" v-if="profile">
          正在编辑：<strong class="text-main">{{ profile.display_name }}</strong>
          （ID：<span class="mono">{{ formatSaveId(profile.short_id) }}</span> · 云存档 #{{ profile.cloud_save_counter }}）
        </p>
      </div>
      <div class="header-actions" v-if="activeTab === 'basic'">
        <el-button :disabled="!isBasicDirty" @click="resetBasicForm">重置修改</el-button>
        <el-button type="primary" :disabled="!isBasicDirty" :loading="savingBasic" @click="saveBasicProfile">
          <el-icon><Check /></el-icon>
          <span>保存基础资料</span>
        </el-button>
      </div>
      <div class="header-actions" v-else-if="isBasicDirty">
        <el-tag type="warning" effect="plain">「基础信息与货币」有未保存修改</el-tag>
        <el-button size="small" type="primary" :loading="savingBasic" @click="saveBasicProfile">保存基础资料</el-button>
      </div>
    </div>

    <div v-if="profile" class="card-panel">
      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <el-tab-pane name="basic">
          <template #label>
            <span>基础信息与货币</span>
            <el-badge v-if="isBasicDirty" is-dot style="margin-left: 6px" />
          </template>

          <div class="equip-strip">
            <span class="equip-strip-label">当前装扮</span>
            <button type="button" class="equip-pill" @click="switchTab('badges')">
              <AssetThumb
                :src="currentBadge?.icon_url"
                :alt="currentBadge?.name || savedEquip.badgeId"
                :fallback="currentBadge?.name || savedEquip.badgeId"
                :width="24"
                :height="24"
                :round="true"
              />
              <span>徽章：{{ currentBadge?.name || savedEquip.badgeId }}</span>
            </button>
            <button type="button" class="equip-pill" @click="switchTab('characters')">
              <AssetThumb
                :src="currentCharacterIcon"
                :alt="currentCharacter?.name || savedEquip.characterId"
                :fallback="currentCharacter?.base_name || currentCharacter?.name || savedEquip.characterId"
                :width="24"
                :height="24"
              />
              <span>驾驶员：{{ currentCharacter?.name || savedEquip.characterId }}</span>
            </button>
            <button type="button" class="equip-pill" @click="switchTab('backgrounds')">
              <AssetThumb
                :src="currentBackground?.icon_url"
                :alt="currentBackground?.name || savedEquip.backgroundId"
                :fallback="currentBackground?.name || savedEquip.backgroundId"
                :width="36"
                :height="22"
                fit="cover"
              />
              <span>照片：{{ currentBackground?.name || savedEquip.backgroundId }}</span>
            </button>
            <button type="button" class="equip-pill" @click="switchTab('startups')">
              <AssetThumb
                :src="currentStartup?.icon_url"
                :alt="currentStartup?.name || savedEquip.startupId"
                :fallback="currentStartup?.name || savedEquip.startupId"
                :width="36"
                :height="22"
                fit="cover"
              />
              <span>标题画面：{{ currentStartup?.name || savedEquip.startupId }}</span>
            </button>
          </div>

          <div class="profile-grid">
            <div class="sub-card">
              <h3 class="section-title">身份与等级评分</h3>
              <el-form label-width="105px">
                <el-form-item label="用户名">
                  <el-input v-model="basicForm.display_name" maxlength="64" />
                </el-form-item>

                <el-form-item label="玩家 ID">
                  <el-input v-model="basicForm.short_id" maxlength="32" class="mono" />
                </el-form-item>

                <el-divider />

                <el-form-item label="等级与经验">
                  <div class="xp-row">
                    <span class="xp-label">Lv.</span>
                    <el-input-number
                      v-model="basicForm.level"
                      :min="1"
                      :max="99999"
                      size="small"
                      @change="onLevelOrLocalXpChange"
                    />
                    <span class="xp-label">当前经验</span>
                    <el-input-number
                      v-model="basicForm.local_xp"
                      :min="0"
                      :max="Math.max(0, levelProgress.totalXpToNext - 1)"
                      size="small"
                      @change="onLevelOrLocalXpChange"
                    />
                    <span class="xp-slash">/ {{ levelProgress.totalXpToNext }}</span>
                  </div>
                  <el-progress
                    :percentage="xpPercent"
                    :stroke-width="8"
                    style="width: 100%; margin-top: 8px"
                  />
                </el-form-item>

                <el-form-item label="总累计经验">
                  <el-input-number
                    v-model="basicForm.accum_xp"
                    :min="0"
                    :step="100"
                    style="width: 100%"
                    @change="onAccumXpChange"
                  />
                </el-form-item>

                <el-divider />

                <el-form-item>
                  <template #label>
                    <span class="label-with-tip">
                      <span>音律值</span>
                      <el-tooltip content="打歌上传新成绩后，游戏会按实测成绩覆盖此值" placement="top">
                        <el-icon class="tip-icon"><QuestionFilled /></el-icon>
                      </el-tooltip>
                    </span>
                  </template>
                  <div class="inline-row" style="width: 100%">
                    <el-input-number
                      v-model="basicForm.rating"
                      :min="0"
                      :max="99"
                      :precision="3"
                      :step="0.01"
                      style="flex: 1"
                    />
                    <el-switch v-model="basicForm.show_rating" active-text="资料展示" />
                  </div>
                </el-form-item>

                <el-form-item label="完成度点数">
                  <div class="inline-row" style="width: 100%">
                    <el-input-number
                      v-model="basicForm.completion_point"
                      :min="0"
                      :max="99999"
                      :precision="3"
                      :step="0.1"
                      style="flex: 1"
                    />
                    <el-switch v-model="basicForm.show_completion" active-text="资料展示" />
                  </div>
                </el-form-item>
              </el-form>

              <el-collapse class="advanced-identity-collapse">
                <el-collapse-item title="高级：存档标识 (ObjectId)" name="oid">
                  <div class="identity-row">
                    <span class="identity-key">OID</span>
                    <span class="mono identity-val">{{ profile.object_id }}</span>
                    <el-button link size="small" type="primary" @click="copyText(profile.object_id, 'ObjectId')">
                      复制
                    </el-button>
                    <el-button size="small" @click="openRotateDialog">更换</el-button>
                  </div>
                  <div class="hint-text">用于绑定本地加密文件与曲包密钥，更换后需在游戏内重登。</div>
                </el-collapse-item>
              </el-collapse>
            </div>

            <div class="sub-card">
              <h3 class="section-title">货币与社交上限</h3>
              <el-form label-width="105px">
                <el-form-item label="免费星钻">
                  <el-input-number v-model="basicForm.gem_free" :min="0" :step="100" style="width: 100%" />
                </el-form-item>
                <el-form-item label="付费星钻">
                  <el-input-number v-model="basicForm.gem_paid" :min="0" :step="100" style="width: 100%" />
                </el-form-item>
                <el-form-item label="星钻总计">
                  <el-tag size="large" type="warning" effect="dark" class="mono">
                    {{ (basicForm.gem_free || 0) + (basicForm.gem_paid || 0) }} 星钻
                  </el-tag>
                </el-form-item>

                <el-divider />

                <el-form-item label="旅行者徽章">
                  <el-input-number v-model="basicForm.traveler_badges" :min="0" :step="1" style="width: 100%" />
                  <div class="hint-text">已使用徽章兑换 {{ profile.traveler_redeemed_count }} 首曲目</div>
                </el-form-item>

                <el-form-item label="里程">
                  <el-input-number v-model="basicForm.mileage" :min="0" :step="100" style="width: 100%" />
                </el-form-item>

                <el-divider />

                <el-form-item label="星尘">
                  <el-input-number v-model="basicForm.stardust" :min="0" :step="100" style="width: 100%" />
                </el-form-item>

                <el-form-item label="时之碎片">
                  <el-input-number v-model="basicForm.time_shard" :min="0" :step="10" style="width: 100%" />
                </el-form-item>

                <el-form-item label="好友上限">
                  <el-input-number v-model="basicForm.friend_cap" :min="1" :max="500" style="width: 100%" />
                </el-form-item>
              </el-form>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane name="badges" lazy>
          <template #label>
            <span>徽章设置 ({{ badgeList.length }})</span>
            <el-badge v-if="isBadgeDirty" is-dot style="margin-left: 6px" />
          </template>
          <BadgeSelectorPanel
            v-model:badge-id="equipDraft.badgeId"
            v-model:badge-form-id="equipDraft.badgeFormId"
            :saved-badge-id="savedEquip.badgeId"
            :saved-badge-form-id="savedEquip.badgeFormId"
            :badges="badgeList"
            :unlocked-badges="profile.unlocked_collectables.badges"
            :saving="savingEquip"
            :unlocking="unlocking"
            @save="saveBadgeEquip"
            @unlock-all="unlockCollectables(['badges'])"
          />
        </el-tab-pane>

        <el-tab-pane name="characters" lazy>
          <template #label>
            <span>驾驶员设置 ({{ characterList.length }})</span>
            <el-badge v-if="isCharacterDirty" is-dot style="margin-left: 6px" />
          </template>
          <CharacterSelectorPanel
            v-model:character-id="equipDraft.characterId"
            v-model:character-form-id="equipDraft.characterFormId"
            :saved-character-id="savedEquip.characterId"
            :saved-character-form-id="savedEquip.characterFormId"
            :characters="characterList"
            :unlocked-characters="profile.unlocked_collectables.characters"
            :character-forms-map="profile.character_forms"
            :saving="savingEquip"
            :unlocking="unlocking"
            @save="saveCharacterEquip"
            @unlock-all="unlockCollectables(['characters'])"
          />
        </el-tab-pane>

        <el-tab-pane name="backgrounds" lazy>
          <template #label>
            <span>照片设置 ({{ backgroundList.length }})</span>
            <el-badge v-if="isBackgroundDirty" is-dot style="margin-left: 6px" />
          </template>
          <CollectableGridPanel
            v-model="equipDraft.backgroundId"
            :saved-value="savedEquip.backgroundId"
            title="照片"
            prefix="background_"
            placeholder="background_xxx"
            :items="backgroundList"
            :unlocked-ids="profile.unlocked_collectables.backgrounds"
            :category-labels="{ default: '默认', cg: '剧情 CG / 纪念', location: '星球地点' }"
            :saving="savingEquip"
            :unlocking="unlocking"
            @save="saveBackgroundEquip"
            @unlock-all="unlockCollectables(['backgrounds'])"
          />
        </el-tab-pane>

        <el-tab-pane name="startups" lazy>
          <template #label>
            <span>标题画面 ({{ startupList.length }})</span>
            <el-badge v-if="isStartupDirty" is-dot style="margin-left: 6px" />
          </template>
          <CollectableGridPanel
            v-model="equipDraft.startupId"
            :saved-value="savedEquip.startupId"
            title="标题画面"
            prefix="startup_"
            placeholder="startup_xxx"
            :items="startupList"
            :unlocked-ids="profile.unlocked_collectables.startups"
            :category-labels="{ default: '默认', original: '原创章节/周年', collab: '联动主题' }"
            :saving="savingEquip"
            :unlocking="unlocking"
            @save="saveStartupEquip"
            @unlock-all="unlockCollectables(['startups'])"
          />
        </el-tab-pane>
      </el-tabs>
    </div>

    <el-dialog v-model="rotateVisible" title="更换存档识别码 (ObjectId)" width="460px">
      <el-alert
        type="warning"
        :closable="false"
        style="margin-bottom: 14px"
        title="更换后本地存档文件名将改变，客户端需退出并重新登录；服务端会自动重加密所有曲包密钥。"
      />
      <el-form label-width="110px">
        <el-form-item label="新 ObjectId">
          <el-input v-model="rotateNewOid" placeholder="24 位十六进制（留空则自动生成）" class="mono" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="rotateVisible = false">取消</el-button>
        <el-button type="warning" :loading="rotating" @click="submitRotate">确认更换并重加密</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  adminApi,
  type ActiveProfile,
  type CharacterPreset,
  type CollectibleItemPreset,
} from '@/api/admin'
import { useAdminStore } from '@/stores/adminStore'
import { accumXpToLevelProgress, levelToAccumXp } from '@/utils/level'
import { formatSaveId } from '@/utils/save'
import AssetThumb from '@/components/common/AssetThumb.vue'
import BadgeSelectorPanel from '@/components/player/BadgeSelectorPanel.vue'
import CharacterSelectorPanel from '@/components/player/CharacterSelectorPanel.vue'
import CollectableGridPanel from '@/components/player/CollectableGridPanel.vue'

const VALID_TABS = new Set(['basic', 'badges', 'characters', 'backgrounds', 'startups'])

const route = useRoute()
const router = useRouter()
const store = useAdminStore()

const loading = ref(false)
const savingBasic = ref(false)
const savingEquip = ref(false)
const unlocking = ref(false)
const profile = ref<ActiveProfile | null>(null)
const xpMode = ref<'level' | 'accum_xp'>('level')
const activeTab = ref<string>(
  VALID_TABS.has(String(route.query.tab || '')) ? String(route.query.tab) : 'basic',
)

const rotateVisible = ref(false)
const rotateNewOid = ref('')
const rotating = ref(false)

interface BasicFormState {
  display_name: string
  short_id: string
  level: number
  local_xp: number
  accum_xp: number
  rating: number
  show_rating: boolean
  completion_point: number
  show_completion: boolean
  gem_free: number
  gem_paid: number
  traveler_badges: number
  mileage: number
  stardust: number
  time_shard: number
  friend_cap: number
}

const basicForm = reactive<BasicFormState>({
  display_name: '',
  short_id: '',
  level: 1,
  local_xp: 0,
  accum_xp: 0,
  rating: 0,
  show_rating: true,
  completion_point: 0,
  show_completion: false,
  gem_free: 0,
  gem_paid: 0,
  traveler_badges: 0,
  mileage: 0,
  stardust: 0,
  time_shard: 0,
  friend_cap: 10,
})
const basicSnapshot = ref('')

const savedEquip = reactive({
  badgeId: 'default',
  badgeFormId: '',
  characterId: 'character_ilot',
  characterFormId: '',
  backgroundId: 'background_default',
  startupId: 'startup_default',
})

const equipDraft = reactive({
  badgeId: 'default',
  badgeFormId: '',
  characterId: 'character_ilot',
  characterFormId: '',
  backgroundId: 'background_default',
  startupId: 'startup_default',
})

function serializeBasic(f: BasicFormState): string {
  return JSON.stringify(f)
}

const isBasicDirty = computed(
  () => Boolean(profile.value) && serializeBasic(basicForm) !== basicSnapshot.value,
)
const isBadgeDirty = computed(
  () =>
    Boolean(profile.value) &&
    (equipDraft.badgeId !== savedEquip.badgeId || equipDraft.badgeFormId !== savedEquip.badgeFormId),
)
const isCharacterDirty = computed(
  () =>
    Boolean(profile.value) &&
    (equipDraft.characterId !== savedEquip.characterId ||
      equipDraft.characterFormId !== savedEquip.characterFormId),
)
const isBackgroundDirty = computed(
  () => Boolean(profile.value) && equipDraft.backgroundId !== savedEquip.backgroundId,
)
const isStartupDirty = computed(
  () => Boolean(profile.value) && equipDraft.startupId !== savedEquip.startupId,
)
const isAnyDirty = computed(
  () =>
    isBasicDirty.value ||
    isBadgeDirty.value ||
    isCharacterDirty.value ||
    isBackgroundDirty.value ||
    isStartupDirty.value,
)

const dirtyLabelText = computed(() => {
  const parts: string[] = []
  if (isBasicDirty.value) parts.push('基础信息与货币')
  if (isBadgeDirty.value) parts.push('徽章')
  if (isCharacterDirty.value) parts.push('驾驶员')
  if (isBackgroundDirty.value) parts.push('照片')
  if (isStartupDirty.value) parts.push('标题画面')
  return parts.join('、') || '玩家资料与装扮'
})

watch([isAnyDirty, dirtyLabelText], ([dirty, label]) => {
  store.setUnsavedChanges(dirty, label)
})

const levelProgress = computed(() => accumXpToLevelProgress(basicForm.accum_xp))
const xpPercent = computed(() => {
  const total = levelProgress.value.totalXpToNext || 1
  return Math.min(100, Math.round((levelProgress.value.localXp / total) * 100))
})

const badgeList = computed<CollectibleItemPreset[]>(() => {
  const items = [...(store.metadata?.badges || [])]
  if (savedEquip.badgeId && !items.some((x) => x.id === savedEquip.badgeId)) {
    items.unshift({
      id: savedEquip.badgeId,
      name: savedEquip.badgeId,
      category: 'other',
    })
  }
  return items
})

const characterList = computed<CharacterPreset[]>(() => {
  const items = [...(store.metadata?.characters || [])]
  if (savedEquip.characterId && !items.some((x) => x.id === savedEquip.characterId)) {
    const short = savedEquip.characterId.replace(/^character_/, '')
    items.unshift({
      id: savedEquip.characterId,
      short_id: short,
      name: short,
      forms: savedEquip.characterFormId ? [savedEquip.characterFormId] : [],
    })
  }
  return items
})

const backgroundList = computed<CollectibleItemPreset[]>(() => {
  const items = [...(store.metadata?.backgrounds || [])]
  if (savedEquip.backgroundId && !items.some((x) => x.id === savedEquip.backgroundId)) {
    items.unshift({
      id: savedEquip.backgroundId,
      name: savedEquip.backgroundId,
      category: 'other',
    })
  }
  return items
})

const startupList = computed<CollectibleItemPreset[]>(() => {
  const items = [...(store.metadata?.startups || [])]
  if (savedEquip.startupId && !items.some((x) => x.id === savedEquip.startupId)) {
    items.unshift({
      id: savedEquip.startupId,
      name: savedEquip.startupId,
      category: 'other',
    })
  }
  return items
})

const currentBadge = computed(() => badgeList.value.find((x) => x.id === savedEquip.badgeId))
const currentCharacter = computed(() => characterList.value.find((x) => x.id === savedEquip.characterId))
const currentCharacterIcon = computed(() => {
  const c = currentCharacter.value
  if (!c) return null
  if (savedEquip.characterFormId) {
    const f = (c.form_items || []).find((fi) => fi.id === savedEquip.characterFormId)
    if (f?.icon_url) return f.icon_url
  }
  return (c.form_items || []).find((fi) => fi.id === 'default')?.icon_url || c.icon_url || null
})
const currentBackground = computed(() => backgroundList.value.find((x) => x.id === savedEquip.backgroundId))
const currentStartup = computed(() => startupList.value.find((x) => x.id === savedEquip.startupId))

function switchTab(tab: string) {
  activeTab.value = tab
  router.replace({ path: '/save/profile', query: { tab } })
}

function onTabChange(tab: string | number) {
  const next = String(tab)
  if (route.query.tab !== next) {
    router.replace({ path: '/save/profile', query: { tab: next } })
  }
}

function syncBasicFromProfile(p: ActiveProfile) {
  basicForm.display_name = p.display_name
  basicForm.short_id = p.short_id
  basicForm.level = p.level
  basicForm.local_xp = p.local_xp
  basicForm.accum_xp = p.accum_xp
  basicForm.rating = p.rating
  basicForm.show_rating = p.show_rating
  basicForm.completion_point = p.completion_point
  basicForm.show_completion = p.show_completion
  basicForm.gem_free = p.gem_free
  basicForm.gem_paid = p.gem_paid
  basicForm.traveler_badges = p.traveler_badges
  basicForm.mileage = p.mileage
  basicForm.stardust = p.stardust
  basicForm.time_shard = p.time_shard
  basicForm.friend_cap = p.friend_cap
  basicSnapshot.value = serializeBasic(basicForm)
}

function syncEquipFromProfile(p: ActiveProfile, scope: 'all' | 'badges' | 'characters' | 'backgrounds' | 'startups' = 'all') {
  if (scope === 'all' || scope === 'badges') {
    savedEquip.badgeId = p.equipped_badge_id || 'default'
    savedEquip.badgeFormId = p.equipped_badge_form_id || ''
    equipDraft.badgeId = savedEquip.badgeId
    equipDraft.badgeFormId = savedEquip.badgeFormId
  }
  if (scope === 'all' || scope === 'characters') {
    savedEquip.characterId = p.equipped_character_id || 'character_ilot'
    savedEquip.characterFormId = p.equipped_character_form_id || ''
    equipDraft.characterId = savedEquip.characterId
    equipDraft.characterFormId = savedEquip.characterFormId
  }
  if (scope === 'all' || scope === 'backgrounds') {
    savedEquip.backgroundId = p.equipped_background_id || 'background_default'
    equipDraft.backgroundId = savedEquip.backgroundId
  }
  if (scope === 'all' || scope === 'startups') {
    savedEquip.startupId = p.equipped_startup_id || 'startup_default'
    equipDraft.startupId = savedEquip.startupId
  }
}

function resetBasicForm() {
  if (!profile.value) return
  syncBasicFromProfile(profile.value)
}

function onLevelOrLocalXpChange() {
  xpMode.value = 'level'
  basicForm.accum_xp = levelToAccumXp(basicForm.level || 1, basicForm.local_xp || 0)
  const calc = accumXpToLevelProgress(basicForm.accum_xp)
  basicForm.level = calc.level
  basicForm.local_xp = calc.localXp
}

function onAccumXpChange() {
  xpMode.value = 'accum_xp'
  const calc = accumXpToLevelProgress(basicForm.accum_xp || 0)
  basicForm.level = calc.level
  basicForm.local_xp = calc.localXp
}

async function copyText(text: string, label: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success(`已复制 ${label}`)
  } catch {
    ElMessage.info(text)
  }
}

async function loadProfile() {
  loading.value = true
  try {
    const p = await adminApi.getActiveProfile()
    profile.value = p
    syncBasicFromProfile(p)
    syncEquipFromProfile(p, 'all')
    store.setUnsavedChanges(false)
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    loading.value = false
  }
}

async function saveBasicProfile() {
  savingBasic.value = true
  try {
    const updated = await adminApi.updateActiveProfile({
      display_name: basicForm.display_name,
      short_id: basicForm.short_id,
      level: basicForm.level,
      local_xp: basicForm.local_xp,
      accum_xp: basicForm.accum_xp,
      xp_mode: xpMode.value,
      rating: basicForm.rating,
      show_rating: basicForm.show_rating,
      completion_point: basicForm.completion_point,
      show_completion: basicForm.show_completion,
      gem_free: basicForm.gem_free,
      gem_paid: basicForm.gem_paid,
      traveler_badges: basicForm.traveler_badges,
      mileage: basicForm.mileage,
      stardust: basicForm.stardust,
      time_shard: basicForm.time_shard,
      friend_cap: basicForm.friend_cap,
    })
    profile.value = updated
    syncBasicFromProfile(updated)
    await store.refreshCore()
    ElMessage.success('基础资料与货币已保存')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    savingBasic.value = false
  }
}

async function saveEquipPatch(
  scope: 'badges' | 'characters' | 'backgrounds' | 'startups',
  payload: Record<string, unknown>,
  successMsg: string,
) {
  savingEquip.value = true
  try {
    const updated = await adminApi.updateActiveProfile(payload)
    profile.value = updated
    syncEquipFromProfile(updated, scope)
    void store.refreshMetadata(true).catch(() => undefined)
    ElMessage.success(successMsg)
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    savingEquip.value = false
  }
}

function saveBadgeEquip() {
  return saveEquipPatch(
    'badges',
    {
      equipped_badge_id: equipDraft.badgeId,
      equipped_badge_form_id: equipDraft.badgeFormId || null,
    },
    '徽章设置已保存',
  )
}

function saveCharacterEquip() {
  return saveEquipPatch(
    'characters',
    {
      equipped_character_id: equipDraft.characterId,
      equipped_character_form_id: equipDraft.characterFormId || null,
    },
    '驾驶员设置已保存',
  )
}

function saveBackgroundEquip() {
  return saveEquipPatch(
    'backgrounds',
    { equipped_background_id: equipDraft.backgroundId },
    '照片设置已保存',
  )
}

function saveStartupEquip() {
  return saveEquipPatch(
    'startups',
    { equipped_startup_id: equipDraft.startupId },
    '标题画面设置已保存',
  )
}

async function unlockCollectables(categories: Array<'characters' | 'backgrounds' | 'startups' | 'badges'>) {
  unlocking.value = true
  try {
    const updated = await adminApi.unlockCollectables(categories)
    profile.value = updated
    ElMessage.success('已解锁该类别全部已知收藏品')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    unlocking.value = false
  }
}

function openRotateDialog() {
  rotateNewOid.value = ''
  rotateVisible.value = true
}

async function submitRotate() {
  rotating.value = true
  try {
    const updated = await adminApi.rotateObjectId(rotateNewOid.value.trim() || null)
    rotateVisible.value = false
    profile.value = updated
    await store.refreshCore()
    ElMessage.success('ObjectId 已更换，所有曲包密钥已自动重加密')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    rotating.value = false
  }
}

onBeforeRouteLeave(async () => {
  if (!isAnyDirty.value) return true
  try {
    await ElMessageBox.confirm(`「${dirtyLabelText.value}」中有未保存的修改，确定放弃并离开吗？`, '未保存提醒', {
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
  () => route.query.tab,
  (val) => {
    const tabStr = String(val || 'basic')
    if (VALID_TABS.has(tabStr) && activeTab.value !== tabStr) {
      activeTab.value = tabStr
    }
  },
)

watch(
  () => [store.activeSaveId, store.refreshTick],
  () => {
    loadProfile()
  },
)

onMounted(() => {
  void store.ensureMetadata().catch(() => undefined)
  loadProfile()
})

onBeforeUnmount(() => {
  store.setUnsavedChanges(false)
})
</script>

<style scoped>
.text-main {
  color: var(--rotaeno-text);
}

.equip-strip {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 12px;
  background: var(--rotaeno-surface-soft);
  border: 1px solid var(--rotaeno-border);
  border-radius: 10px;
  margin-bottom: 16px;
}

.equip-strip-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--rotaeno-muted);
  margin-right: 4px;
}

.equip-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 4px 10px 4px 6px;
  border: 1px solid var(--rotaeno-border);
  background: #ffffff;
  border-radius: 999px;
  font-size: 12px;
  color: var(--rotaeno-text);
  cursor: pointer;
  transition: all 0.15s ease;
}

.equip-pill:hover {
  border-color: var(--rotaeno-primary);
  background: #ffffff;
}

.profile-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
}

@media (max-width: 1024px) {
  .profile-grid {
    grid-template-columns: 1fr;
  }
}

.section-title {
  margin: 0 0 16px;
  font-size: 15px;
  font-weight: 700;
  color: var(--rotaeno-text);
}

.label-with-tip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.tip-icon {
  color: var(--rotaeno-muted);
  cursor: help;
}

.advanced-identity-collapse {
  margin-top: 12px;
  border-top: 1px solid var(--rotaeno-border);
}

.identity-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.identity-key {
  font-size: 11px;
  font-weight: 700;
  color: var(--rotaeno-primary-dark);
  background: var(--rotaeno-primary-soft);
  padding: 1px 6px;
  border-radius: 4px;
}

.identity-val {
  font-size: 12px;
  color: var(--rotaeno-text);
  word-break: break-all;
  flex: 1;
}

.xp-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  width: 100%;
}

.xp-label,
.xp-slash {
  font-size: 12.5px;
  color: var(--rotaeno-muted);
}

.hint-text {
  font-size: 12px;
  color: var(--rotaeno-muted);
  margin-top: 4px;
  line-height: 1.4;
}
</style>
