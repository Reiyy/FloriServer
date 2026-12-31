<template>
  <div class="selector-panel">
    <div class="equipped-hero">
      <div class="equipped-main">
        <AssetThumb
          :src="currentPreset?.icon_url"
          :alt="currentPreset?.name || badgeId"
          :fallback="currentPreset?.name || badgeId || 'BD'"
          :width="64"
          :height="64"
          :round="true"
        />
        <div class="equipped-info">
          <div class="equipped-label">
            <span>当前选定徽章</span>
            <el-tag v-if="isDirty" size="small" type="warning" effect="dark">预览中（未保存）</el-tag>
            <el-tag v-else size="small" type="success" effect="plain">已同步存档</el-tag>
          </div>
          <div class="equipped-title-row">
            <span class="equipped-name">{{ currentPreset?.name || badgeId || '未设置' }}</span>
            <el-tag size="small" :type="categoryTagType(currentPreset?.category || 'other')" effect="plain">
              {{ categoryLabel(currentPreset?.category || 'other') }}
            </el-tag>
            <el-tag v-if="unlockedSet.has(badgeId)" size="small" type="success">已解锁</el-tag>
            <el-tag v-else size="small" type="warning">未解锁（保存时自动解锁）</el-tag>
          </div>
          <div v-if="currentPreset?.description" class="equipped-desc">
            {{ currentPreset.description }}
          </div>
          <div class="equipped-id mono">ID: {{ badgeId || '-' }}</div>
        </div>
      </div>

      <div class="equipped-controls">
        <div class="control-group">
          <span class="ctrl-label">徽章形态（特殊徽章可选，普通留空）</span>
          <el-input
            :model-value="badgeFormId"
            clearable
            size="small"
            placeholder="留空为默认形态"
            style="width: 195px"
            @update:model-value="$emit('update:badgeFormId', String($event ?? ''))"
          />
        </div>

        <div class="action-stack">
          <el-popover placement="bottom-end" :width="280" trigger="click">
            <template #reference>
              <el-button size="small" plain>手动输入 ID</el-button>
            </template>
            <div class="custom-popover">
              <div class="custom-popover-title">输入自定义或新增徽章 ID</div>
              <div class="inline-input">
                <el-input
                  v-model="customId"
                  size="small"
                  clearable
                  placeholder="例如：song-after-rain"
                  @keyup.enter="applyCustomId"
                />
                <el-button size="small" type="primary" @click="applyCustomId">应用</el-button>
              </div>
            </div>
          </el-popover>

          <el-popconfirm
            :title="`确定解锁全部 ${missionBadgeCount} 枚任务徽章？`"
            confirm-button-text="全部解锁"
            cancel-button-text="取消"
            @confirm="$emit('unlockAll')"
          >
            <template #reference>
              <el-button size="small" plain :loading="unlocking">
                解锁全部任务徽章 ({{ missionBadgeCount }})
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
            保存徽章设置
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
        @click="onSelectCategory(cat.key)"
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
          placeholder="搜索徽章名称、ID 或说明"
          style="width: 260px"
          @input="currentPage = 1"
        >
          <template #prefix>
            <el-icon><Search /></el-icon>
          </template>
        </el-input>

        <el-radio-group v-model="unlockFilter" size="small" @change="currentPage = 1">
          <el-radio-button value="all">全部 ({{ categoryScopedBadges.length }})</el-radio-button>
          <el-radio-button value="unlocked">已解锁 ({{ unlockedScopedCount }})</el-radio-button>
          <el-radio-button value="locked">未解锁 ({{ lockedScopedCount }})</el-radio-button>
        </el-radio-group>
      </div>

      <div class="filter-right">
        <el-checkbox v-model="autoSaveOnPick" size="small">点击即保存</el-checkbox>
        <el-radio-group v-model="viewMode" size="small">
          <el-radio-button value="grid">网格卡片</el-radio-button>
          <el-radio-button value="table">紧凑列表</el-radio-button>
        </el-radio-group>
      </div>
    </div>

    <div class="pager-bar">
      <span class="result-count">
        当前匹配 <strong>{{ filteredBadges.length }}</strong> 枚徽章（总库 {{ badges.length }} 枚）
      </span>
      <el-pagination
        v-model:current-page="currentPage"
        v-model:page-size="pageSize"
        :page-sizes="[48, 96, 144, 240]"
        :total="filteredBadges.length"
        size="small"
        layout="sizes, prev, pager, next, jumper"
      />
    </div>

    <div v-if="viewMode === 'grid'" class="badge-grid">
      <div
        v-for="item in pagedBadges"
        :key="item.id"
        class="badge-card"
        :class="{
          selected: item.id === badgeId,
          unlocked: unlockedSet.has(item.id),
          locked: !unlockedSet.has(item.id) && item.id !== badgeId,
        }"
        :title="item.description ? `${item.name}：${item.description}` : item.name"
        @click="selectBadge(item.id)"
      >
        <div class="badge-body">
          <AssetThumb
            :src="item.icon_url"
            :alt="item.name"
            :fallback="item.name"
            :width="44"
            :height="44"
            :round="true"
          />
          <div class="badge-meta">
            <div class="card-top">
              <div class="card-name" :title="item.name">{{ item.name }}</div>
              <el-tag v-if="item.id === badgeId" size="small" type="primary" effect="dark">装备中</el-tag>
              <span v-else-if="unlockedSet.has(item.id)" class="unlocked-dot" title="已解锁">已解锁</span>
            </div>
            <div class="card-sub-row">
              <span class="card-id mono" :title="item.id">{{ item.id }}</span>
              <span v-if="selectedCategory === 'all'" class="card-cat-text">
                {{ categoryLabel(item.category) }}
              </span>
            </div>
          </div>
        </div>
      </div>
      <el-empty v-if="pagedBadges.length === 0" description="没有匹配的徽章" class="empty-span" />
    </div>

    <el-table
      v-else
      :data="pagedBadges"
      size="small"
      stripe
      style="width: 100%"
      @row-click="(row: CollectibleItemPreset) => selectBadge(row.id)"
    >
      <el-table-column label="状态" width="95" align="center">
        <template #default="{ row }">
          <el-tag v-if="row.id === badgeId" size="small" type="primary" effect="dark">装备中</el-tag>
          <el-tag v-else-if="unlockedSet.has(row.id)" size="small" type="success" effect="plain">已解锁</el-tag>
          <el-tag v-else size="small" type="info" effect="plain">未解锁</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="徽章" min-width="300">
        <template #default="{ row }">
          <div class="table-badge-cell">
            <AssetThumb
              :src="row.icon_url"
              :alt="row.name"
              :fallback="row.name"
              :width="36"
              :height="36"
              :round="true"
            />
            <div class="table-badge-meta">
              <div class="table-badge-name">{{ row.name }}</div>
              <div class="mono table-badge-id">{{ row.id }}</div>
            </div>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="说明" min-width="200" show-overflow-tooltip>
        <template #default="{ row }">
          <span class="table-badge-desc">{{ row.description || '-' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="分类" width="110">
        <template #default="{ row }">
          <el-tag size="small" :type="categoryTagType(row.category)" effect="plain">
            {{ categoryLabel(row.category) }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="100" align="right">
        <template #default="{ row }">
          <el-button
            size="small"
            :type="row.id === badgeId ? 'primary' : 'default'"
            :plain="row.id !== badgeId"
            @click.stop="selectBadge(row.id)"
          >
            {{ row.id === badgeId ? '已装备' : '装备' }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import AssetThumb from '@/components/common/AssetThumb.vue'
import type { CollectibleItemPreset } from '@/api/admin'

const props = defineProps<{
  badgeId: string
  badgeFormId: string
  savedBadgeId: string
  savedBadgeFormId: string
  badges: CollectibleItemPreset[]
  unlockedBadges: string[]
  saving: boolean
  unlocking: boolean
}>()

const emit = defineEmits<{
  'update:badgeId': [val: string]
  'update:badgeFormId': [val: string]
  save: []
  unlockAll: []
}>()

const selectedCategory = ref<string>('all')
const unlockFilter = ref<'all' | 'unlocked' | 'locked'>('all')
const keyword = ref('')
const viewMode = ref<'grid' | 'table'>('grid')
const autoSaveOnPick = ref(true)
const currentPage = ref(1)
const pageSize = ref(48)
const customId = ref('')

const isDirty = computed(
  () => props.badgeId !== props.savedBadgeId || props.badgeFormId !== props.savedBadgeFormId,
)

const unlockedSet = computed(() => new Set(props.unlockedBadges || []))
const currentPreset = computed(() => props.badges.find((b) => b.id === props.badgeId))
const missionBadgeCount = computed(() => props.badges.filter((b) => b.mission_backed).length)

const categoryMeta = [
  { key: 'all', label: '全部徽章' },
  { key: 'song', label: '歌曲徽章' },
  { key: 'challenge', label: '挑战/Boss' },
  { key: 'event', label: '活动/赛季' },
  { key: 'character', label: '驾驶员' },
  { key: 'achievement', label: '成就/评分' },
  { key: 'special', label: '特殊/隐藏' },
  { key: 'other', label: '其他' },
]

function categoryLabel(cat: string) {
  return categoryMeta.find((c) => c.key === cat)?.label || '其他'
}

function categoryTagType(cat: string): 'primary' | 'success' | 'warning' | 'info' | 'danger' {
  switch (cat) {
    case 'song':
      return 'primary'
    case 'challenge':
      return 'danger'
    case 'event':
      return 'warning'
    case 'character':
      return 'success'
    default:
      return 'info'
  }
}

const categoryStats = computed(() => {
  const counts: Record<string, number> = { all: props.badges.length }
  for (const b of props.badges) {
    counts[b.category] = (counts[b.category] || 0) + 1
  }
  return categoryMeta
    .map((m) => ({ ...m, count: counts[m.key] || 0 }))
    .filter((m) => m.key === 'all' || m.count > 0)
})

const categoryScopedBadges = computed(() => {
  if (selectedCategory.value === 'all') return props.badges
  return props.badges.filter((b) => b.category === selectedCategory.value)
})

const unlockedScopedCount = computed(() => {
  return categoryScopedBadges.value.filter((b) => unlockedSet.value.has(b.id)).length
})

const lockedScopedCount = computed(() => {
  return categoryScopedBadges.value.length - unlockedScopedCount.value
})

const filteredBadges = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return categoryScopedBadges.value.filter((b) => {
    const isUnlocked = unlockedSet.value.has(b.id)
    if (unlockFilter.value === 'unlocked' && !isUnlocked) return false
    if (unlockFilter.value === 'locked' && isUnlocked) return false
    if (
      kw &&
      !b.id.toLowerCase().includes(kw) &&
      !b.name.toLowerCase().includes(kw) &&
      !(b.description || '').toLowerCase().includes(kw)
    ) {
      return false
    }
    return true
  })
})

const pagedBadges = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return filteredBadges.value.slice(start, start + pageSize.value)
})

function onSelectCategory(cat: string) {
  selectedCategory.value = cat
  currentPage.value = 1
}

function selectBadge(id: string) {
  emit('update:badgeId', id)
  if (autoSaveOnPick.value) {
    emit('save')
  }
}

function applyCustomId() {
  const val = customId.value.trim()
  if (!val) {
    ElMessage.warning('请输入徽章 ID')
    return
  }
  emit('update:badgeId', val)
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
  color: var(--rotaeno-text);
}

.equipped-desc {
  font-size: 12px;
  color: #475569;
  margin-top: 3px;
  line-height: 1.4;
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

.action-stack {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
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

.pager-bar {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
}

.result-count {
  font-size: 12px;
  color: var(--rotaeno-muted);
}

.badge-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 10px;
}

.badge-card {
  background: #ffffff;
  border: 1px solid var(--rotaeno-border);
  border-radius: 10px;
  padding: 10px 12px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.badge-card.locked {
  opacity: 0.68;
  background: #ffffff;
}

.badge-card:hover {
  opacity: 1;
  border-color: var(--rotaeno-primary);
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
  transform: translateY(-1px);
}

.badge-card.selected {
  opacity: 1;
  border: 2px solid var(--rotaeno-primary);
  background: #ffffff;
}

.badge-body {
  display: flex;
  align-items: center;
  gap: 10px;
}

.badge-meta {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.card-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
}

.card-name {
  font-size: 13px;
  font-weight: 600;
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

.card-sub-row {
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

.table-badge-cell {
  display: flex;
  align-items: center;
  gap: 10px;
}

.table-badge-meta {
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.table-badge-name {
  font-weight: 600;
  color: var(--rotaeno-text);
  font-size: 13px;
}

.table-badge-id,
.table-badge-desc {
  font-size: 11.5px;
  color: var(--rotaeno-muted);
}

.empty-span {
  grid-column: 1 / -1;
}
</style>
