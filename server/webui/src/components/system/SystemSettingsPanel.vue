<template>
  <div>
    <div class="split-cards" style="margin-bottom: 16px">
      <div class="sub-card">
        <div class="sub-card-head">
          <div>
            <div class="sub-card-title">客户端切换存档策略</div>
            <div class="sub-card-desc">切换激活存档后，游戏端旧会话的认证处理方式。</div>
          </div>
          <el-switch
            :model-value="store.strictActiveSaveSession"
            active-text="强制接管"
            inactive-text="兼容模式"
            :loading="togglingPolicy"
            @change="onTogglePolicy"
          />
        </div>

        <div class="policy-modes">
          <div class="mode-box" :class="{ active: !store.strictActiveSaveSession }">
            <div class="mode-title">兼容模式（默认）</div>
            <div class="mode-desc">保留各存档独立会话；切换后在游戏设置退出并重登即可。</div>
          </div>
          <div class="mode-box" :class="{ active: store.strictActiveSaveSession }">
            <div class="mode-title">强制接管</div>
            <div class="mode-desc">旧会话请求立即失效，促使游戏端自动重登到当前激活存档。</div>
          </div>
        </div>
      </div>

      <div class="sub-card">
        <div class="sub-card-head">
          <div>
            <div class="sub-card-title">基础参数与服务概览</div>
            <div class="sub-card-desc">控制新存档默认好友上限与服务状态。</div>
          </div>
          <el-button size="small" type="primary" :loading="savingSeasonCfg" @click="saveSeasonBasics">
            保存参数
          </el-button>
        </div>

        <el-form label-width="110px" size="small">
          <el-form-item label="默认好友上限">
            <el-input-number v-model="seasonBasics.defaultFriendCap" :min="1" :max="500" />
          </el-form-item>
        </el-form>

        <div v-if="store.systemInfo" class="stat-pills">
          <div class="stat-chip">
            <span class="muted-txt">状态</span>
            <el-tag size="small" :type="store.connectionOk ? 'success' : 'danger'" effect="dark">
              {{ store.connectionOk ? '在线' : '离线' }}
            </el-tag>
          </div>
          <div class="stat-chip">
            <span class="muted-txt">存档数</span>
            <strong class="mono">{{ store.systemInfo.users_count }}</strong>
          </div>
          <div class="stat-chip">
            <span class="muted-txt">密钥池</span>
            <strong class="mono">{{ store.systemInfo.server_packs_count }}</strong>
          </div>
          <div class="stat-chip">
            <span class="muted-txt">商店条目</span>
            <strong class="mono">{{ store.systemInfo.listings_count }}</strong>
          </div>
        </div>

        <el-collapse class="adv-collapse">
          <el-collapse-item title="高级：客户端更新响应参数" name="update-meta">
            <el-form label-width="115px" size="small">
              <el-form-item label="下发版本号">
                <el-input v-model="seasonBasics.latestVersion" class="mono" placeholder="2.99.0" />
              </el-form-item>
              <el-form-item label="商店跳转链接">
                <el-input v-model="seasonBasics.storeUrl" placeholder="https://www.taptap.cn/app/166257" />
              </el-form-item>
            </el-form>
          </el-collapse-item>
        </el-collapse>
      </div>
    </div>

    <div class="dev-toggle-bar">
      <div>
        <strong>开发者调试工具</strong>
        <span class="muted-txt" style="margin-left: 8px">包含未匹配接口捕获、原始 CloudSave 与底层 server_configs JSON 编辑器，仅排障或适配新版本时开启</span>
      </div>
      <el-switch v-model="showDevTools" active-text="显示" inactive-text="隐藏" />
    </div>

    <template v-if="showDevTools">
      <div v-if="store.systemInfo" class="sub-card" style="margin-bottom: 14px">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="服务端标识">
            {{ store.systemInfo.app }} (v{{ store.systemInfo.server_version || '-' }})
          </el-descriptions-item>
          <el-descriptions-item label="Schema 版本">v{{ store.systemInfo.schema_version }}</el-descriptions-item>
          <el-descriptions-item label="目标游戏版本">v{{ store.systemInfo.game_version || '-' }}</el-descriptions-item>
          <el-descriptions-item label="最低客户端版本">v{{ store.systemInfo.supported_client_min_version || '-' }}</el-descriptions-item>
          <el-descriptions-item label="严格 LC 签名校验">{{ store.systemInfo.strict_lc_sign ? '开启' : '关闭' }}</el-descriptions-item>
          <el-descriptions-item label="兼容客户端版本">
            {{ (store.systemInfo.compatible_client_versions || []).map((v) => `v${v}`).join(', ') || '-' }}
          </el-descriptions-item>
          <el-descriptions-item label="数据库路径" :span="2">
            <span class="mono" style="font-size: 12px">{{ store.systemInfo.db_path }}</span>
          </el-descriptions-item>
          <el-descriptions-item v-if="store.systemInfo.tables_dir" label="资源数据表目录" :span="2">
            <span class="mono" style="font-size: 12px">{{ store.systemInfo.tables_dir }}</span>
          </el-descriptions-item>
        </el-descriptions>
      </div>

      <el-collapse v-model="openPanels">
        <el-collapse-item :title="`未匹配请求捕获 (新版本协议探测 · ${unmatchedItems.length} 条)`" name="unmatched">
          <div class="toolbar">
            <div class="toolbar-left">
              <span class="muted-txt" style="font-size: 12px">
                记录游戏客户端发来但当前服务端尚未实现的 HTTP 404 路径或 LeanCloud 云函数（内存环形缓冲，最多 100 条）。
              </span>
            </div>
            <div class="toolbar-right">
              <el-button size="small" :loading="loadingUnmatched" @click="loadUnmatched">刷新列表</el-button>
              <el-button size="small" type="danger" plain :disabled="unmatchedItems.length === 0" @click="clearUnmatched">
                清空记录
              </el-button>
            </div>
          </div>
          <el-empty v-if="unmatchedItems.length === 0" description="暂无未匹配请求记录" :image-size="56" />
          <el-table v-else :data="unmatchedItems" stripe size="small" style="width: 100%">
            <el-table-column type="expand">
              <template #default="{ row }">
                <div class="unmatched-detail">
                  <div v-if="row.sample_headers" class="unmatched-detail-row">
                    <span class="muted-txt">Headers：</span>
                    <span class="mono">{{ row.sample_headers }}</span>
                  </div>
                  <div v-if="row.sample_body" class="unmatched-detail-row">
                    <span class="muted-txt">Body 样本：</span>
                    <pre class="mono unmatched-body-pre">{{ row.sample_body }}</pre>
                  </div>
                  <span v-if="!row.sample_headers && !row.sample_body" class="muted-txt">无附加请求样本</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="类型" width="110">
              <template #default="{ row }">
                <el-tag
                  size="small"
                  :type="row.kind === 'cloud_function' ? 'warning' : row.kind === 'leancloud_class' ? 'primary' : 'info'"
                >
                  {{ row.kind === 'cloud_function' ? '云函数' : row.kind === 'leancloud_class' ? 'LC Class' : 'HTTP 404' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="Method" width="85" prop="method" />
            <el-table-column label="Target Host" min-width="170" prop="target_host" show-overflow-tooltip />
            <el-table-column label="路径 / 函数名" min-width="210">
              <template #default="{ row }">
                <span class="mono">{{ row.path_or_func }}</span>
              </template>
            </el-table-column>
            <el-table-column label="Query / 参数键" min-width="160" prop="query_or_keys" show-overflow-tooltip />
            <el-table-column label="命中" width="70" align="right" prop="hit_count" />
            <el-table-column label="最近时间" width="165">
              <template #default="{ row }">
                <span class="mono" style="font-size: 11.5px">{{ formatIsoLocal(row.last_seen) }}</span>
              </template>
            </el-table-column>
          </el-table>
        </el-collapse-item>

        <el-collapse-item title="原始存档 CloudSave JSON 检视与编辑" name="cloudsave">
          <div class="toolbar">
            <div class="toolbar-left">
              <el-select v-model="selectedCloudSaveOid" placeholder="选择存档" size="small" style="width: 240px">
                <el-option
                  v-for="s in store.saves"
                  :key="s.object_id"
                  :label="`${s.display_name} (${formatSaveId(s.short_id)})`"
                  :value="s.object_id"
                />
              </el-select>
              <el-button size="small" @click="loadRawCloudSave">加载 JSON</el-button>
            </div>
            <div class="toolbar-right">
              <el-checkbox v-model="incrementCounterOnSave" size="small">保存时递增版本号</el-checkbox>
              <el-popconfirm
                title="直接覆盖原始 CloudSave JSON 风险较高，确定写入？"
                @confirm="saveRawCloudSave"
              >
                <template #reference>
                  <el-button size="small" type="warning" :disabled="!rawCloudSaveText" :loading="savingCloudSave">
                    写入 CloudSave
                  </el-button>
                </template>
              </el-popconfirm>
            </div>
          </div>
          <el-input
            v-model="rawCloudSaveText"
            type="textarea"
            :rows="12"
            class="mono"
            placeholder="点击「加载 JSON」查看选中存档的完整 CloudSave 数据"
          />
        </el-collapse-item>

        <el-collapse-item title="原始 server_configs 配置表编辑" name="configs">
          <div class="toolbar">
            <div class="toolbar-left">
              <el-select v-model="selectedConfigKey" size="small" style="width: 220px" @change="onSelectConfigKey">
                <el-option v-for="k in Object.keys(allConfigs)" :key="k" :label="k" :value="k" />
              </el-select>
            </div>
            <div class="toolbar-right">
              <el-popconfirm title="修改底层配置可能影响登录或商店行为，确认覆写？" @confirm="saveRawConfig">
                <template #reference>
                  <el-button size="small" type="warning" :disabled="!selectedConfigKey">保存配置 JSON</el-button>
                </template>
              </el-popconfirm>
            </div>
          </div>
          <el-input v-model="rawConfigText" type="textarea" :rows="10" class="mono" />
        </el-collapse-item>
      </el-collapse>
    </template>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  adminApi,
  type UnmatchedRequestEntry,
} from '@/api/admin'
import { useAdminStore } from '@/stores/adminStore'
import { formatSaveId } from '@/utils/save'
import { formatIsoLocal } from '@/utils/time'

const props = defineProps<{
  allConfigs: Record<string, unknown>
}>()

const emit = defineEmits<{
  refresh: []
}>()

const store = useAdminStore()

const togglingPolicy = ref(false)
const savingSeasonCfg = ref(false)
const savingCloudSave = ref(false)
const showDevTools = ref(false)
const openPanels = ref<string[]>([])

const loadingUnmatched = ref(false)
const unmatchedItems = ref<UnmatchedRequestEntry[]>([])

const seasonBasics = reactive({
  latestVersion: '2.99.0',
  storeUrl: 'https://www.taptap.cn/app/166257',
  defaultFriendCap: 10,
})

const selectedCloudSaveOid = ref('')
const rawCloudSaveText = ref('')
const incrementCounterOnSave = ref(true)

const selectedConfigKey = ref('')
const rawConfigText = ref('')

function syncFromProps() {
  const sc = (props.allConfigs.season_config as Record<string, unknown>) || {}
  const defaultVer = store.systemInfo?.game_version || '2.99.0'
  seasonBasics.latestVersion = String(sc.latestVersion || defaultVer)
  seasonBasics.storeUrl = String(sc.storeUrl || 'https://www.taptap.cn/app/166257')
  seasonBasics.defaultFriendCap = Number(sc.defaultFriendCap ?? 10)
  if (!selectedCloudSaveOid.value && store.activeSaveId) {
    selectedCloudSaveOid.value = store.activeSaveId
  }
  const keys = Object.keys(props.allConfigs)
  if (!selectedConfigKey.value && keys.length > 0) {
    selectedConfigKey.value = keys[0]
    onSelectConfigKey(selectedConfigKey.value)
  } else if (selectedConfigKey.value) {
    onSelectConfigKey(selectedConfigKey.value)
  }
}

watch(
  () => [props.allConfigs, store.systemInfo, store.activeSaveId],
  () => {
    syncFromProps()
  },
  { immediate: true },
)

watch(showDevTools, (val) => {
  if (val) {
    void loadUnmatched()
  }
})

async function loadUnmatched() {
  loadingUnmatched.value = true
  try {
    const res = await adminApi.getUnmatchedRequests()
    unmatchedItems.value = res.items
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    loadingUnmatched.value = false
  }
}

async function clearUnmatched() {
  try {
    await adminApi.clearUnmatchedRequests()
    unmatchedItems.value = []
    ElMessage.success('已清空未匹配请求记录')
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

async function onTogglePolicy(val: boolean | string | number) {
  togglingPolicy.value = true
  try {
    await store.setStrictSessionMode(Boolean(val))
    ElMessage.success('会话策略已更新')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    togglingPolicy.value = false
  }
}

async function saveSeasonBasics() {
  savingSeasonCfg.value = true
  try {
    const latestConfigs = await adminApi.listConfigs()
    const currentSc = (latestConfigs.season_config as Record<string, unknown>) || {}
    const merged = {
      ...currentSc,
      latestVersion: seasonBasics.latestVersion.trim() || store.systemInfo?.game_version || '2.99.0',
      storeUrl: seasonBasics.storeUrl.trim(),
      defaultFriendCap: Math.max(1, Math.floor(seasonBasics.defaultFriendCap || 10)),
    }
    await adminApi.updateConfig('season_config', merged)
    if (selectedConfigKey.value === 'season_config') {
      rawConfigText.value = JSON.stringify(merged, null, 2)
    }
    emit('refresh')
    ElMessage.success('基础参数已保存')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    savingSeasonCfg.value = false
  }
}

async function loadRawCloudSave() {
  if (!selectedCloudSaveOid.value) {
    ElMessage.warning('请先选择存档')
    return
  }
  try {
    const res = await adminApi.getUserCloudSave(selectedCloudSaveOid.value)
    const inner = (res.cloudSave as Record<string, unknown>) || res
    rawCloudSaveText.value = JSON.stringify(inner, null, 2)
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

async function saveRawCloudSave() {
  if (!selectedCloudSaveOid.value || !rawCloudSaveText.value.trim()) return
  let parsed: Record<string, unknown>
  try {
    parsed = JSON.parse(rawCloudSaveText.value) as Record<string, unknown>
  } catch (err) {
    ElMessage.error(`JSON 格式错误：${(err as Error).message}`)
    return
  }
  savingCloudSave.value = true
  try {
    const updated = await adminApi.updateUserCloudSave(
      selectedCloudSaveOid.value,
      parsed,
      incrementCounterOnSave.value,
    )
    const inner = (updated.cloudSave as Record<string, unknown>) || updated
    rawCloudSaveText.value = JSON.stringify(inner, null, 2)
    await store.refreshCore()
    ElMessage.success('CloudSave 已保存')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    savingCloudSave.value = false
  }
}

function onSelectConfigKey(key: string) {
  rawConfigText.value = JSON.stringify(props.allConfigs[key] ?? null, null, 2)
}

async function saveRawConfig() {
  if (!selectedConfigKey.value) return
  let parsed: unknown
  try {
    parsed = JSON.parse(rawConfigText.value)
  } catch (err) {
    ElMessage.error(`JSON 格式错误：${(err as Error).message}`)
    return
  }
  try {
    await adminApi.updateConfig(selectedConfigKey.value, parsed)
    emit('refresh')
    ElMessage.success(`配置项 ${selectedConfigKey.value} 已保存`)
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}
</script>

<style scoped>
.policy-modes {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 10px;
}

.mode-box {
  border: 1px solid var(--rotaeno-border);
  border-radius: 8px;
  padding: 10px 12px;
  background: #ffffff;
}

.mode-box.active {
  border-color: var(--rotaeno-primary);
  box-shadow: 0 0 0 1px var(--rotaeno-primary) inset;
  background: #ffffff;
}

.mode-title {
  font-weight: 600;
  font-size: 13px;
  margin-bottom: 4px;
}

.mode-desc {
  font-size: 12px;
  color: var(--rotaeno-muted);
  line-height: 1.5;
}

.stat-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin: 8px 0 12px;
}

.stat-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  background: #ffffff;
  border: 1px solid var(--rotaeno-border);
  border-radius: 8px;
  font-size: 12.5px;
}

.adv-collapse {
  border-top: 1px solid var(--rotaeno-border);
}

.dev-toggle-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px 14px;
  background: var(--rotaeno-surface-soft);
  border: 1px solid var(--rotaeno-border);
  border-radius: 10px;
  margin-bottom: 12px;
  font-size: 13px;
}

.unmatched-detail {
  padding: 6px 14px;
  font-size: 12px;
  line-height: 1.5;
}

.unmatched-detail-row {
  margin-bottom: 6px;
}

.unmatched-body-pre {
  margin: 4px 0 0;
  padding: 8px 10px;
  background: var(--rotaeno-surface-soft);
  border: 1px solid var(--rotaeno-border);
  border-radius: 6px;
  white-space: pre-wrap;
  word-break: break-all;
  font-size: 11.5px;
}
</style>
