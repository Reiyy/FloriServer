<template>
  <div class="selector-panel">
    <div class="equipped-hero">
      <div class="equipped-main">
        <AssetThumb
          :src="currentPreset?.icon_url"
          :alt="currentPreset?.name || modelValue"
          :fallback="currentPreset?.name || modelValue"
          :width="112"
          :height="66"
          fit="cover"
        />
        <div class="equipped-info">
          <div class="equipped-label">
            <span>当前选定{{ title }}</span>
            <el-tag v-if="isDirty" size="small" type="warning" effect="dark">预览中（未保存）</el-tag>
            <el-tag v-else size="small" type="success" effect="plain">已同步存档</el-tag>
          </div>
          <div class="equipped-title-row">
            <span class="equipped-name">{{ currentPreset?.name || modelValue }}</span>
            <el-tag size="small" :type="categoryTagType(currentPreset?.category || 'other')" effect="plain">
              {{ categoryLabel(currentPreset?.category || 'other') }}
            </el-tag>
            <el-tag v-if="unlockedSet.has(modelValue)" size="small" type="success">已解锁</el-tag>
            <el-tag v-else size="small" type="warning">未解锁（保存时自动解锁）</el-tag>
          </div>
          <div v-if="currentPreset?.description" class="equipped-desc">{{ currentPreset.description }}</div>
          <div class="equipped-id mono">ID: {{ modelValue }}</div>
        </div>
      </div>

      <div class="equipped-controls">
        <div class="action-stack">
          <el-popover placement="bottom-end" :width="280" trigger="click">
            <template #reference>
              <el-button size="small" plain>手动输入 ID</el-button>
            </template>
            <div class="custom-popover">
              <div class="custom-popover-title">输入自定义或新增{{ title }} ID</div>
              <div class="inline-input">
                <el-input
                  v-model="customId"
                  size="small"
                  clearable
                  :placeholder="placeholder"
                  @keyup.enter="applyCustom"
                />
                <el-button size="small" type="primary" @click="applyCustom">应用</el-button>
              </div>
            </div>
          </el-popover>

          <el-popconfirm
            :title="`将解锁全部 ${items.length} 个已知${title}，确定继续？`"
            confirm-button-text="全部解锁"
            cancel-button-text="取消"
            @confirm="$emit('unlockAll')"
          >
            <template #reference>
              <el-button size="small" plain :loading="unlocking">
                解锁全部{{ title }} ({{ items.length }})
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
            保存{{ title }}设置
          </el-button>
        </div>
      </div>
    </div>

    <div class="category-bar">
      <el-button
        v-for="cat in categoryStats"
        :key="cat.key"
        size="small"
        :type="selectedCategory === cat.key ? 'primary' : 'default'"
        :plain="selectedCategory !== cat.key"
        round
        @click="selectedCategory = cat.key"
      >
        {{ cat.label }} ({{ cat.count }})
      </el-button>
    </div>

    <div class="filter-bar">
      <div class="filter-left">
        <el-input
          v-model="keyword"
          size="small"
          clearable
          :placeholder="`搜索${title}名称、ID 或说明`"
          style="width: 250px"
        >
          <template #prefix>
            <el-icon><Search /></el-icon>
          </template>
        </el-input>

        <el-radio-group v-model="unlockFilter" size="small">
          <el-radio-button value="all">全部 ({{ categoryScopedItems.length }})</el-radio-button>
          <el-radio-button value="unlocked">已解锁 ({{ unlockedScopedCount }})</el-radio-button>
          <el-radio-button value="locked">未解锁 ({{ lockedScopedCount }})</el-radio-button>
        </el-radio-group>
      </div>
      <div class="filter-right">
        <el-checkbox v-model="autoSaveOnPick" size="small">点击即保存</el-checkbox>
      </div>
    </div>

    <div class="item-grid">
      <div
        v-for="item in filteredItems"
        :key="item.id"
        class="item-card"
        :class="{
          selected: item.id === modelValue,
          locked: !unlockedSet.has(item.id) && item.id !== modelValue,
        }"
        :title="item.description ? `${item.name}\n${item.description}` : item.name"
        @click="selectItem(item.id)"
      >
        <div class="card-cover">
          <AssetThumb
            :src="item.icon_url"
            :alt="item.name"
            :fallback="item.name"
            :fluid="true"
            aspect-ratio="16 / 9"
            fit="cover"
          />
          <div v-if="item.id === modelValue" class="cover-equipped-badge">
            <el-tag size="small" type="primary" effect="dark">装备中</el-tag>
          </div>
        </div>
        <div class="card-body">
          <div class="card-title-row">
            <div class="card-name">{{ item.name }}</div>
            <span v-if="unlockedSet.has(item.id)" class="unlocked-dot">已解锁</span>
            <span v-else class="locked-dot">未解锁</span>
          </div>
          <div v-if="item.description" class="card-desc">{{ item.description }}</div>
          <div class="card-footer-row">
            <span class="card-id mono">{{ item.id }}</span>
            <span class="card-cat-text">{{ categoryLabel(item.category) }}</span>
          </div>
        </div>
      </div>
      <el-empty v-if="filteredItems.length === 0" :description="`没有匹配的${title}`" class="empty-span" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import AssetThumb from '@/components/common/AssetThumb.vue'
import type { CollectibleItemPreset } from '@/api/admin'

const props = defineProps<{
  title: string
  placeholder: string
  prefix: string
  modelValue: string
  savedValue: string
  items: CollectibleItemPreset[]
  unlockedIds: string[]
  categoryLabels: Record<string, string>
  saving: boolean
  unlocking: boolean
}>()

const emit = defineEmits<{
  'update:modelValue': [val: string]
  save: []
  unlockAll: []
}>()

const selectedCategory = ref('all')
const unlockFilter = ref<'all' | 'unlocked' | 'locked'>('all')
const keyword = ref('')
const autoSaveOnPick = ref(true)
const customId = ref('')

const isDirty = computed(() => props.modelValue !== props.savedValue)
const unlockedSet = computed(() => new Set(props.unlockedIds || []))
const currentPreset = computed(() => props.items.find((i) => i.id === props.modelValue))

function categoryLabel(cat: string) {
  return props.categoryLabels[cat] || '其他'
}

function categoryTagType(cat: string): 'primary' | 'success' | 'warning' | 'info' | 'danger' {
  switch (cat) {
    case 'cg':
    case 'collab':
      return 'warning'
    case 'location':
    case 'original':
      return 'primary'
    case 'default':
      return 'success'
    default:
      return 'info'
  }
}

const categoryStats = computed(() => {
  const counts: Record<string, number> = { all: props.items.length }
  for (const item of props.items) {
    counts[item.category] = (counts[item.category] || 0) + 1
  }
  const keys = ['all', ...Object.keys(props.categoryLabels), 'other']
  const seen = new Set<string>()
  return keys
    .filter((k) => {
      if (seen.has(k)) return false
      seen.add(k)
      return k === 'all' || (counts[k] || 0) > 0
    })
    .map((k) => ({
      key: k,
      label: k === 'all' ? `全部${props.title}` : categoryLabel(k),
      count: counts[k] || 0,
    }))
})

const categoryScopedItems = computed(() => {
  if (selectedCategory.value === 'all') return props.items
  return props.items.filter((item) => item.category === selectedCategory.value)
})

const unlockedScopedCount = computed(
  () => categoryScopedItems.value.filter((i) => unlockedSet.value.has(i.id)).length,
)
const lockedScopedCount = computed(
  () => categoryScopedItems.value.length - unlockedScopedCount.value,
)

const filteredItems = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return categoryScopedItems.value.filter((item) => {
    const isUnlocked = unlockedSet.value.has(item.id)
    if (unlockFilter.value === 'unlocked' && !isUnlocked) return false
    if (unlockFilter.value === 'locked' && isUnlocked) return false
    if (
      kw &&
      !item.id.toLowerCase().includes(kw) &&
      !item.name.toLowerCase().includes(kw) &&
      !(item.description || '').toLowerCase().includes(kw)
    ) {
      return false
    }
    return true
  })
})

function selectItem(id: string) {
  emit('update:modelValue', id)
  if (autoSaveOnPick.value) {
    emit('save')
  }
}

function applyCustom() {
  const raw = customId.value.trim()
  if (!raw) {
    ElMessage.warning(`请输入${props.title} ID`)
    return
  }
  const normalized = raw.startsWith(props.prefix) ? raw : `${props.prefix}${raw}`
  emit('update:modelValue', normalized)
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

.equipped-desc {
  font-size: 12px;
  color: #475569;
  margin-top: 3px;
  line-height: 1.4;
  max-width: 560px;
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

.custom-popover-title {
  font-size: 12px;
  color: var(--rotaeno-muted);
  margin-bottom: 8px;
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

.category-bar {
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

.item-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(245px, 1fr));
  gap: 14px;
}

.item-card {
  background: #ffffff;
  border: 1px solid var(--rotaeno-border);
  border-radius: 12px;
  overflow: hidden;
  cursor: pointer;
  transition: all 0.15s ease;
  display: flex;
  flex-direction: column;
}

.item-card.locked {
  opacity: 0.78;
}

.item-card:hover {
  opacity: 1;
  border-color: var(--rotaeno-primary);
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
  transform: translateY(-1px);
}

.item-card.selected {
  opacity: 1;
  border: 2px solid var(--rotaeno-primary);
  background: #ffffff;
}

.card-cover {
  position: relative;
  width: 100%;
  background: #233f5b;
}

.cover-equipped-badge {
  position: absolute;
  top: 8px;
  right: 8px;
  pointer-events: none;
}

.card-body {
  padding: 10px 12px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.card-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.card-name {
  font-size: 14px;
  font-weight: 700;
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

.locked-dot {
  flex: none;
  font-size: 11px;
  color: #94a3b8;
}

.card-desc {
  font-size: 11.5px;
  color: #64748b;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.card-footer-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.card-id {
  font-size: 11px;
  color: var(--rotaeno-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.card-cat-text {
  flex: none;
  font-size: 11px;
  color: #64748b;
}

.empty-span {
  grid-column: 1 / -1;
}
</style>
