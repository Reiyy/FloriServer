<template>
  <div v-loading="loading">
    <div class="page-header">
      <div>
        <h2 class="page-title">存档曲包管理</h2>
        <p class="page-subtitle" v-if="overview">
          管理「<strong>{{ overview.active_save.display_name }}</strong>」的存档曲包列表与对应密钥状态（添加角色条目时将同步解锁对应驾驶员）。
        </p>
      </div>
      <div class="header-actions">
        <el-button @click="$router.push('/server/system?tab=packs')">管理本地密钥表</el-button>
      </div>
    </div>

    <div class="summary-strip card-panel" v-if="overview">
      <div class="summary-pill">
        <span class="summary-k">曲包条目</span>
        <strong class="summary-v">{{ overview.summary.server_total }} 项</strong>
      </div>
      <div class="summary-pill">
        <span class="summary-k">当前存档已拥有</span>
        <strong class="summary-v" style="color: var(--rotaeno-primary-dark)">{{ overview.summary.active_owned }} 项</strong>
      </div>
      <div class="summary-pill" v-if="emptyKeyCount > 0">
        <span class="summary-k">缺少密钥</span>
        <strong class="summary-v" style="color: #d97706">{{ emptyKeyCount }} 项</strong>
      </div>
    </div>

    <div class="card-panel">
      <div class="toolbar">
        <div class="toolbar-left">
          <el-radio-group v-model="saveFilter.ownership" size="small">
            <el-radio-button value="all">全部 ({{ totalCount }})</el-radio-button>
            <el-radio-button value="owned">已拥有 ({{ ownedCount }})</el-radio-button>
            <el-radio-button value="unowned">未拥有 ({{ unownedCount }})</el-radio-button>
            <el-radio-button v-if="emptyKeyCount > 0" value="empty_key">
              缺密钥 ({{ emptyKeyCount }})
            </el-radio-button>
          </el-radio-group>

          <el-select v-model="saveFilter.category" size="small" style="width: 120px">
            <el-option label="全部分类" value="all" />
            <el-option label="曲包" value="pack" />
            <el-option label="单曲" value="single" />
            <el-option label="角色" value="character" />
            <el-option label="基础" value="base" />
            <el-option label="其他" value="other" />
          </el-select>

          <el-input
            v-model="saveFilter.keyword"
            size="small"
            clearable
            placeholder="搜索名称或商品 SID"
            style="width: 220px"
          >
            <template #prefix>
              <el-icon><Search /></el-icon>
            </template>
          </el-input>
        </div>

        <div class="toolbar-right">
          <el-button
            size="small"
            type="success"
            :disabled="selectedSaveSids.length === 0"
            @click="grantSelected"
          >
            批量添加 / 写入密钥 ({{ selectedSaveSids.length }})
          </el-button>
          <el-button
            size="small"
            type="danger"
            plain
            :disabled="selectedSaveSids.length === 0"
            @click="revokeSelected"
          >
            批量移除 ({{ selectedSaveSids.length }})
          </el-button>
          <el-popconfirm
            title="将为当前存档添加密钥表中已存在密钥的全部条目（未找到密钥的条目自动跳过），确定继续？"
            @confirm="grantAllMissing"
          >
            <template #reference>
              <el-button size="small" type="primary">一键添加全部可用曲包</el-button>
            </template>
          </el-popconfirm>
        </div>
      </div>

      <el-table
        :data="filteredSaveItems"
        stripe
        style="width: 100%"
        @selection-change="onSaveSelectionChange"
      >
        <el-table-column type="selection" width="46" />
        <el-table-column label="曲包 / 条目" min-width="300">
          <template #default="{ row }">
            <div class="pack-cell">
              <AssetThumb
                :src="row.icon_url"
                :alt="row.name"
                :fallback="row.name"
                :width="44"
                :height="44"
                :tone="row.category === 'pack' || row.category === 'base' ? 'dark' : 'light'"
              />
              <div class="pack-cell-meta">
                <div class="pack-cell-title">
                  <span class="pack-name">{{ row.name }}</span>
                  <span v-if="row.subtitle" class="pack-subtitle">{{ row.subtitle }}</span>
                </div>
                <span class="mono pack-sid">{{ row.item_sid }}</span>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="分类" width="95">
          <template #default="{ row }">
            <el-tag size="small" :type="categoryTagType(row.category)" effect="plain">
              {{ categoryLabel(row.category) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="持有状态" width="195">
          <template #default="{ row }">
            <div v-if="row.owned_by_active" class="status-group">
              <el-tag size="small" type="success" effect="dark">已拥有</el-tag>
              <el-tooltip
                v-if="!row.active_has_key"
                :content="row.has_raw_key ? '当前存档缺少密钥，密钥表中已存在，点击右侧「写入密钥」同步' : '存档与密钥表中均未找到该密钥，请先在密钥表中导入'"
                placement="top"
              >
                <el-tag size="small" type="warning">缺密钥</el-tag>
              </el-tooltip>
            </div>
            <div v-else class="status-group">
              <el-tag size="small" type="info" effect="plain">未拥有</el-tag>
              <el-tooltip
                v-if="!row.has_raw_key"
                content="密钥表中未找到此条目的密钥，需先在密钥表中导入"
                placement="top"
              >
                <el-tag size="small" type="warning" effect="plain">未找到密钥</el-tag>
              </el-tooltip>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right" align="right">
          <template #default="{ row }">
            <el-button
              v-if="!row.owned_by_active"
              size="small"
              type="success"
              :disabled="!row.has_raw_key"
              @click="grantSingle(row.item_sid)"
            >
              {{ row.has_raw_key ? '添加到存档' : '无密钥' }}
            </el-button>
            <div v-else class="row-actions">
              <el-button
                v-if="!row.active_has_key && row.has_raw_key"
                size="small"
                type="warning"
                plain
                @click="grantSingle(row.item_sid, true)"
              >
                写入密钥
              </el-button>
              <el-popconfirm
                v-if="row.item_sid === 'main'"
                title="main 为本体基础曲库密钥，移除后将无法游玩本体曲目，确定移除？"
                @confirm="revokeSingle(row.item_sid)"
              >
                <template #reference>
                  <el-button size="small" type="danger" plain>移除</el-button>
                </template>
              </el-popconfirm>
              <el-button
                v-else
                size="small"
                type="danger"
                plain
                @click="revokeSingle(row.item_sid)"
              >
                移除
              </el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { adminApi, type PackItem, type PacksOverview } from '@/api/admin'
import AssetThumb from '@/components/common/AssetThumb.vue'
import { useAdminStore } from '@/stores/adminStore'

const store = useAdminStore()
const loading = ref(false)
const overview = ref<PacksOverview | null>(null)
const selectedSaveSids = ref<string[]>([])

const saveFilter = reactive({
  ownership: 'all' as 'all' | 'owned' | 'unowned' | 'empty_key',
  category: 'all',
  keyword: '',
})

function categoryLabel(cat: string) {
  switch (cat) {
    case 'pack':
      return '曲包'
    case 'single':
      return '单曲'
    case 'character':
      return '角色'
    case 'base':
      return '基础'
    default:
      return '其他'
  }
}

function categoryTagType(cat: string): 'primary' | 'success' | 'warning' | 'info' | 'danger' {
  switch (cat) {
    case 'pack':
      return 'primary'
    case 'single':
      return 'success'
    case 'character':
      return 'warning'
    default:
      return 'info'
  }
}

const totalCount = computed(() => overview.value?.items.length || 0)
const ownedCount = computed(() => (overview.value?.items || []).filter((i) => i.owned_by_active).length)
const unownedCount = computed(() => totalCount.value - ownedCount.value)
const emptyKeyCount = computed(
  () => (overview.value?.items || []).filter((i) => i.owned_by_active && !i.active_has_key).length,
)

const filteredSaveItems = computed(() => {
  const kw = saveFilter.keyword.trim().toLowerCase()
  return (overview.value?.items || []).filter((item) => {
    if (saveFilter.ownership === 'owned' && !item.owned_by_active) return false
    if (saveFilter.ownership === 'unowned' && item.owned_by_active) return false
    if (saveFilter.ownership === 'empty_key' && !(item.owned_by_active && !item.active_has_key)) return false
    if (saveFilter.category !== 'all' && item.category !== saveFilter.category) return false
    if (
      kw &&
      !item.item_sid.toLowerCase().includes(kw) &&
      !item.name.toLowerCase().includes(kw) &&
      !(item.subtitle || '').toLowerCase().includes(kw)
    ) {
      return false
    }
    return true
  })
})

function onSaveSelectionChange(rows: PackItem[]) {
  selectedSaveSids.value = rows.map((r) => r.item_sid)
}

async function loadPacks() {
  loading.value = true
  try {
    overview.value = await adminApi.listPacks()
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    loading.value = false
  }
}

async function grantSingle(sid: string, isRepair = false) {
  try {
    overview.value = await adminApi.grantPacksToActive([sid], true)
    await store.refreshCore()
    ElMessage.success(isRepair ? `已写入 ${sid} 密钥` : `已添加到存档：${sid}`)
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

async function revokeSingle(sid: string) {
  try {
    overview.value = await adminApi.revokePacksFromActive([sid])
    await store.refreshCore()
    ElMessage.success(`已移除 ${sid}`)
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

async function grantSelected() {
  if (!selectedSaveSids.value.length) return
  const itemMap = new Map((overview.value?.items || []).map((i) => [i.item_sid, i]))
  const validTargets = selectedSaveSids.value.filter((sid) => {
    const item = itemMap.get(sid)
    return item && item.has_raw_key
  })
  const skipped = selectedSaveSids.value.length - validTargets.length
  if (!validTargets.length) {
    ElMessage.warning('所选条目在密钥表中均未找到密钥，请先在「密钥表与系统」导入')
    return
  }
  try {
    overview.value = await adminApi.grantPacksToActive(validTargets, true)
    await store.refreshCore()
    ElMessage.success(
      skipped > 0
        ? `已添加 ${validTargets.length} 项到存档（跳过 ${skipped} 项未找到密钥的条目）`
        : `已向存档写入 ${validTargets.length} 项曲包`,
    )
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

async function revokeSelected() {
  if (!selectedSaveSids.value.length) return
  const hasMain = selectedSaveSids.value.includes('main')
  try {
    await ElMessageBox.confirm(
      hasMain
        ? `选中项包含本体基础密钥 (main)，移除后将无法游玩本体曲目！确定移除选中的 ${selectedSaveSids.value.length} 项？`
        : `确定从当前存档移除选中的 ${selectedSaveSids.value.length} 项曲包？`,
      '批量移除确认',
      {
        type: 'warning',
        confirmButtonText: '确认移除',
        cancelButtonText: '取消',
      },
    )
  } catch {
    return
  }
  try {
    overview.value = await adminApi.revokePacksFromActive(selectedSaveSids.value)
    await store.refreshCore()
    ElMessage.success(`已移除 ${selectedSaveSids.value.length} 项`)
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

async function grantAllMissing() {
  const items = overview.value?.items || []
  const targets = items
    .filter((i) => i.in_server_catalog && i.has_raw_key && (!i.owned_by_active || !i.active_has_key))
    .map((i) => i.item_sid)
  const missingKeyCount = items.filter((i) => i.in_server_catalog && !i.has_raw_key && !i.owned_by_active).length
  if (!targets.length) {
    ElMessage.info(
      missingKeyCount > 0
        ? `密钥表中已存在的曲包当前存档均已拥有（另有 ${missingKeyCount} 项未找到密钥已跳过）`
        : '当前存档已拥有全部曲包且密钥完整',
    )
    return
  }
  try {
    overview.value = await adminApi.grantPacksToActive(targets, true)
    await store.refreshCore()
    ElMessage.success(
      missingKeyCount > 0
        ? `已添加 ${targets.length} 项到存档（另有 ${missingKeyCount} 项未找到密钥已跳过）`
        : `已完成 ${targets.length} 项曲包与密钥写入`,
    )
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

watch(
  () => [store.activeSaveId, store.refreshTick],
  () => {
    loadPacks()
  },
)

onMounted(() => {
  loadPacks()
})
</script>

<style scoped>
.summary-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
  padding: 12px 18px;
  margin-bottom: 16px;
}

.summary-pill {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.summary-k {
  font-size: 12.5px;
  color: var(--rotaeno-muted);
}

.summary-v {
  font-size: 17px;
  color: var(--rotaeno-text);
}

.status-group,
.row-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
</style>
