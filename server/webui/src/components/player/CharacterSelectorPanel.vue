<template>
  <div class="selector-panel">
    <div class="equipped-hero">
      <div class="equipped-main">
        <AssetThumb
          :src="activeHeroIcon"
          :alt="currentPreset?.name || characterId"
          :fallback="currentPreset?.base_name || currentPreset?.name || characterId"
          :width="64"
          :height="64"
        />
        <div class="equipped-info">
          <div class="equipped-label">
            <span>当前选定驾驶员</span>
            <el-tag v-if="isDirty" size="small" type="warning" effect="dark">预览中（未保存）</el-tag>
            <el-tag v-else size="small" type="success" effect="plain">已同步存档</el-tag>
          </div>
          <div class="equipped-title-row">
            <span class="equipped-name">{{ currentPreset?.base_name || currentPreset?.name || characterId }}</span>
            <el-tag v-if="currentPreset?.subtitle" size="small" type="info" effect="plain">
              {{ currentPreset.subtitle }}
            </el-tag>
            <el-tag v-if="activeFormLabel" size="small" type="warning">
              形态: {{ activeFormLabel }}
            </el-tag>
            <el-tag v-if="unlockedSet.has(characterId)" size="small" type="success">已解锁</el-tag>
            <el-tag v-else size="small" type="warning">未解锁（保存时自动解锁）</el-tag>
          </div>
          <div class="equipped-id mono">ID: {{ characterId }}</div>
        </div>
      </div>

      <div class="equipped-controls">
        <div v-if="currentFormOptions.length > 0" class="control-group">
          <span class="ctrl-label">换装形态</span>
          <el-select
            :model-value="characterFormId"
            filterable
            allow-create
            clearable
            default-first-option
            size="small"
            placeholder="选择形态"
            style="width: 190px"
            @update:model-value="$emit('update:characterFormId', String($event ?? ''))"
          >
            <el-option
              v-for="f in currentFormOptions"
              :key="f.id || '__base__'"
              :label="f.id ? `${f.name} (${f.id})` : f.name"
              :value="f.id"
            >
              <div class="form-option-row">
                <AssetThumb :src="f.icon_url" :alt="f.name" :fallback="f.name" :width="20" :height="20" />
                <span>{{ f.name }}</span>
                <span v-if="f.id" class="mono form-option-id">{{ f.id }}</span>
              </div>
            </el-option>
          </el-select>
        </div>

        <div class="action-stack">
          <el-popover placement="bottom-end" :width="300" trigger="click">
            <template #reference>
              <el-button size="small" plain>手动输入 ID / 形态</el-button>
            </template>
            <div class="custom-popover">
              <div class="custom-popover-title">输入自定义或新增驾驶员 ID</div>
              <div class="inline-input" style="margin-bottom: 10px">
                <el-input
                  v-model="customId"
                  size="small"
                  clearable
                  placeholder="character_xxx"
                  @keyup.enter="applyCustom"
                />
                <el-button size="small" type="primary" @click="applyCustom">应用</el-button>
              </div>
              <div class="custom-popover-title">自定义换装形态 ID（可选）</div>
              <el-input
                :model-value="characterFormId"
                size="small"
                clearable
                placeholder="留空为原版形态"
                @update:model-value="$emit('update:characterFormId', String($event ?? ''))"
              />
            </div>
          </el-popover>

          <el-popconfirm
            :title="`将解锁全部 ${characters.length} 名已知驾驶员，确定继续？`"
            confirm-button-text="全部解锁"
            cancel-button-text="取消"
            @confirm="$emit('unlockAll')"
          >
            <template #reference>
              <el-button size="small" plain :loading="unlocking">
                解锁全部驾驶员 ({{ characters.length }})
              </el-button>
            </template>
          </el-popconfirm>

          <el-button
            size="small"
            type="primary"
            :disabled="!isDirty"
            :loading="saving"
            @click="$emit('save')"
          >
            保存驾驶员设置
          </el-button>
        </div>
      </div>
    </div>

    <div class="filter-bar">
      <div class="filter-left">
        <el-input
          v-model="keyword"
          size="small"
          clearable
          placeholder="搜索驾驶员名称、称号或 ID"
          style="width: 250px"
        >
          <template #prefix>
            <el-icon><Search /></el-icon>
          </template>
        </el-input>

        <el-radio-group v-model="unlockFilter" size="small">
          <el-radio-button value="all">全部 ({{ characters.length }})</el-radio-button>
          <el-radio-button value="unlocked">已解锁 ({{ unlockedCount }})</el-radio-button>
          <el-radio-button value="locked">未解锁 ({{ lockedCount }})</el-radio-button>
        </el-radio-group>

        <el-checkbox v-model="onlyMultiForm" size="small">仅看含换装形态</el-checkbox>
      </div>
      <div class="filter-right">
        <el-checkbox v-model="autoSaveOnPick" size="small">点击即保存</el-checkbox>
      </div>
    </div>

    <div class="char-grid">
      <div
        v-for="item in filteredCharacters"
        :key="item.id"
        class="char-card"
        :class="{
          selected: item.id === characterId,
          locked: !unlockedSet.has(item.id) && item.id !== characterId,
        }"
        @click="pickCharacter(item)"
      >
        <div class="char-header">
          <AssetThumb
            :src="cardIcon(item)"
            :alt="item.name"
            :fallback="item.base_name || item.name"
            :width="52"
            :height="52"
          />
          <div class="char-meta">
            <div class="card-top">
              <span class="char-title">{{ item.base_name || item.name }}</span>
              <el-tag v-if="item.id === characterId" size="small" type="primary" effect="dark">装备中</el-tag>
              <span v-else-if="unlockedSet.has(item.id)" class="unlocked-dot">已解锁</span>
            </div>
            <div v-if="item.subtitle" class="char-subtitle">{{ item.subtitle }}</div>
            <div class="card-id mono">{{ item.id }}</div>
          </div>
        </div>

        <div class="forms-row" v-if="cardFormOptions(item).length > 0">
          <el-tag
            v-for="f in cardFormOptions(item)"
            :key="f.id || '__base__'"
            size="small"
            class="form-chip"
            :type="isFormActive(item, f.id) ? 'primary' : f.id && f.id !== 'default' ? 'warning' : 'info'"
            :effect="isFormActive(item, f.id) ? 'dark' : 'plain'"
            @click.stop="pickCharacter(item, f.id)"
          >
            <span class="form-chip-inner">
              <AssetThumb
                :src="f.icon_url || item.icon_url"
                :alt="f.name"
                :fallback="f.name"
                :width="16"
                :height="16"
                :round="true"
              />
              <span>{{ f.name }}</span>
            </span>
          </el-tag>
        </div>
      </div>
      <el-empty v-if="filteredCharacters.length === 0" description="没有匹配的驾驶员" class="empty-span" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import AssetThumb from '@/components/common/AssetThumb.vue'
import type { CharacterFormItem, CharacterPreset } from '@/api/admin'

const props = defineProps<{
  characterId: string
  characterFormId: string
  savedCharacterId: string
  savedCharacterFormId: string
  characters: CharacterPreset[]
  unlockedCharacters: string[]
  characterFormsMap: Record<string, string | null>
  saving: boolean
  unlocking: boolean
}>()

const emit = defineEmits<{
  'update:characterId': [val: string]
  'update:characterFormId': [val: string]
  save: []
  unlockAll: []
}>()

const keyword = ref('')
const unlockFilter = ref<'all' | 'unlocked' | 'locked'>('all')
const onlyMultiForm = ref(false)
const autoSaveOnPick = ref(true)
const customId = ref('')

const isDirty = computed(
  () =>
    props.characterId !== props.savedCharacterId ||
    props.characterFormId !== props.savedCharacterFormId,
)

const unlockedSet = computed(() => new Set(props.unlockedCharacters || []))
const unlockedCount = computed(() => props.characters.filter((c) => unlockedSet.value.has(c.id)).length)
const lockedCount = computed(() => props.characters.length - unlockedCount.value)
const currentPreset = computed(() => props.characters.find((c) => c.id === props.characterId))

function buildPresetForms(item: CharacterPreset | undefined): CharacterFormItem[] {
  if (!item) return []
  const rawList: CharacterFormItem[] = item.form_items?.length
    ? item.form_items
    : (item.forms || []).map((id) => ({
        id,
        name: id === 'default' ? '默认' : id,
        icon_url: item.icon_url,
      }))
  return rawList
}

function cardFormOptions(item: CharacterPreset | undefined): CharacterFormItem[] {
  if (!item) return []
  const raw = buildPresetForms(item)
  if (raw.length === 0) return []
  const hasExplicitDefault = raw.some((f) => f.id === 'default')
  if (hasExplicitDefault) {
    return raw
  }
  return [
    {
      id: '',
      name: '原版',
      icon_url: item.icon_url,
    },
    ...raw,
  ]
}

const currentFormOptions = computed<CharacterFormItem[]>(() => {
  const opts = cardFormOptions(currentPreset.value)
  if (
    props.characterFormId &&
    !opts.some((f) => f.id === props.characterFormId)
  ) {
    return [
      ...opts,
      {
        id: props.characterFormId,
        name: props.characterFormId,
        icon_url: currentPreset.value?.icon_url,
      },
    ]
  }
  return opts
})

const activeFormItem = computed(() => {
  const list = currentFormOptions.value
  if (!props.characterFormId) {
    return list.find((f) => f.id === '' || f.id === 'default') || null
  }
  return list.find((f) => f.id === props.characterFormId) || null
})

const activeFormLabel = computed(() => {
  if (currentFormOptions.value.length === 0 && !props.characterFormId) return ''
  if (!props.characterFormId) return '原版'
  if (activeFormItem.value && activeFormItem.value.name !== props.characterFormId) {
    return `${activeFormItem.value.name} (${props.characterFormId})`
  }
  return props.characterFormId
})

const activeHeroIcon = computed(
  () => activeFormItem.value?.icon_url || currentPreset.value?.icon_url || null,
)

function isFormActive(item: CharacterPreset, formId: string): boolean {
  if (item.id !== props.characterId) return false
  if (formId === 'default' && !props.characterFormId) return true
  return props.characterFormId === formId
}

function cardIcon(item: CharacterPreset): string | null | undefined {
  if (item.id === props.characterId) {
    const targetId = props.characterFormId || (item.forms.includes('default') ? 'default' : '')
    const matched = (item.form_items || []).find((f) => f.id === targetId)
    if (matched?.icon_url) return matched.icon_url
  }
  const def = (item.form_items || []).find((f) => f.id === 'default')
  return def?.icon_url || item.icon_url
}

const filteredCharacters = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return props.characters.filter((c) => {
    const unlocked = unlockedSet.value.has(c.id)
    if (unlockFilter.value === 'unlocked' && !unlocked) return false
    if (unlockFilter.value === 'locked' && unlocked) return false
    if (onlyMultiForm.value && c.forms.length === 0) return false
    if (
      kw &&
      !c.id.toLowerCase().includes(kw) &&
      !c.short_id.toLowerCase().includes(kw) &&
      !c.name.toLowerCase().includes(kw) &&
      !(c.base_name || '').toLowerCase().includes(kw) &&
      !(c.subtitle || '').toLowerCase().includes(kw)
    ) {
      return false
    }
    return true
  })
})

function pickCharacter(item: CharacterPreset, explicitForm?: string) {
  emit('update:characterId', item.id)
  if (explicitForm !== undefined) {
    emit('update:characterFormId', explicitForm)
  } else {
    const saved = props.characterFormsMap[item.short_id]
    const fallback = item.forms.includes('default') ? 'default' : ''
    emit('update:characterFormId', saved ?? fallback)
  }
  if (autoSaveOnPick.value) {
    emit('save')
  }
}

function applyCustom() {
  const val = customId.value.trim()
  if (!val) {
    ElMessage.warning('请输入驾驶员 ID')
    return
  }
  const normalized = val.startsWith('character_') ? val : `character_${val}`
  emit('update:characterId', normalized)
  customId.value = ''
  if (autoSaveOnPick.value) {
    emit('save')
  }
}
</script>

<style scoped>
.selector-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.equipped-hero {
  background: #ffffff;
  border: 1px solid var(--rotaeno-border);
  border-radius: 12px;
  padding: 14px 18px;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}

.equipped-main {
  display: flex;
  align-items: center;
  gap: 14px;
}

.equipped-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--rotaeno-muted);
  margin-bottom: 4px;
}

.equipped-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.equipped-name {
  font-size: 18px;
  font-weight: 700;
}

.equipped-id {
  font-size: 12px;
  color: var(--rotaeno-muted);
  margin-top: 4px;
}

.equipped-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
}

.control-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.ctrl-label {
  font-size: 11px;
  color: var(--rotaeno-muted);
}

.custom-popover-title {
  font-size: 12px;
  color: var(--rotaeno-muted);
  margin-bottom: 6px;
}

.inline-input {
  display: flex;
  gap: 6px;
}

.action-stack {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
}

.filter-left,
.filter-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.char-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(265px, 1fr));
  gap: 12px;
}

.form-option-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.form-option-id {
  margin-left: auto;
  font-size: 11px;
  color: var(--rotaeno-muted);
}

.char-header {
  display: flex;
  align-items: center;
  gap: 12px;
}

.char-meta {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.char-subtitle {
  font-size: 12px;
  color: var(--rotaeno-primary-dark);
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.form-chip-inner {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.char-card {
  background: #ffffff;
  border: 1px solid var(--rotaeno-border);
  border-radius: 10px;
  padding: 12px 14px;
  cursor: pointer;
  transition: all 0.15s ease;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.char-card.locked {
  opacity: 0.68;
  background: #ffffff;
}

.char-card:hover {
  opacity: 1;
  border-color: var(--rotaeno-primary);
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
}

.char-card.selected {
  opacity: 1;
  border: 2px solid var(--rotaeno-primary);
  background: #ffffff;
}

.card-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.char-title {
  font-weight: 700;
  font-size: 14px;
  color: var(--rotaeno-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.unlocked-dot {
  flex: none;
  font-size: 11px;
  color: #3a9c72;
  font-weight: 600;
}

.card-id {
  font-size: 11px;
  color: var(--rotaeno-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.forms-row {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 4px;
}

.form-chip {
  cursor: pointer;
}

.empty-span {
  grid-column: 1 / -1;
}
</style>
