<template>
  <div>
    <div class="toolbar">
      <div class="toolbar-left">
        <el-radio-group v-model="serverFilter.keyState" size="small">
          <el-radio-button value="all">全部 ({{ serverPacks.length }})</el-radio-button>
          <el-radio-button value="ready">存在 ({{ serverWithKeyCount }})</el-radio-button>
          <el-radio-button v-if="serverMissingKeyCount > 0" value="missing">
            未找到 ({{ serverMissingKeyCount }})
          </el-radio-button>
        </el-radio-group>

        <el-select v-model="serverFilter.category" size="small" style="width: 115px">
          <el-option label="全部分类" value="all" />
          <el-option label="曲包" value="pack" />
          <el-option label="单曲" value="single" />
          <el-option label="角色" value="character" />
          <el-option label="基础" value="base" />
          <el-option label="其他" value="other" />
        </el-select>

        <el-input
          v-model="serverFilter.keyword"
          size="small"
          clearable
          placeholder="搜索名称或 SID"
          style="width: 215px"
        >
          <template #prefix>
            <el-icon><Search /></el-icon>
          </template>
        </el-input>
      </div>

      <div class="toolbar-right">
        <el-button size="small" type="primary" @click="openSettingsImportDialog">
          <el-icon><Upload /></el-icon>
          <span>从 Settings 导入密钥</span>
        </el-button>
        <el-tooltip content="从当前激活存档提取已有密钥并写入本地密钥表">
          <el-button size="small" @click="syncFromActive">
            从存档「{{ packsOverview?.active_save.display_name || '当前' }}」提取写入
          </el-button>
        </el-tooltip>
        <el-button size="small" plain @click="openServerPackDialog()">
          <el-icon><Plus /></el-icon>
          <span>添加自定义曲包</span>
        </el-button>
      </div>
    </div>

    <el-table :data="filteredServerItems" stripe style="width: 100%">
      <el-table-column label="曲包 / 条目" min-width="290">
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
      <el-table-column label="密钥状态" width="115">
        <template #default="{ row }">
          <el-tag v-if="row.has_raw_key" size="small" type="success">存在</el-tag>
          <el-tag v-else size="small" type="warning">未找到</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="商店基础价" width="105" align="right">
        <template #default="{ row }">
          <span v-if="row.item_sid === 'main'" class="muted-txt">—</span>
          <span v-else class="mono">{{ row.price }} 星钻</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="155" fixed="right" align="right">
        <template #default="{ row }">
          <el-button size="small" @click="openServerPackDialog(row)">编辑</el-button>
          <el-popconfirm
            title="确认从密钥表中删除此条目？（不影响已写入存档的数据）"
            @confirm="deleteServerPack(row.item_sid)"
          >
            <template #reference>
              <el-button size="small" type="danger" plain>删除</el-button>
            </template>
          </el-popconfirm>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog
      v-model="packDialogVisible"
      :title="packDialogIsEdit ? '编辑密钥表条目' : '添加自定义条目'"
      width="540px"
    >
      <el-form :model="packForm" label-width="120px" size="small">
        <el-form-item label="曲包 SID *">
          <el-input
            v-model="packForm.item_sid"
            :disabled="packDialogIsEdit"
            class="mono"
            placeholder="例如：dlc-pack-future-collab"
          />
        </el-form-item>
        <el-form-item label="显示名称">
          <el-input v-model="packForm.name" placeholder="留空则按 SID 自动格式化" />
        </el-form-item>
        <el-form-item label="分类">
          <el-select v-model="packForm.category" style="width: 100%">
            <el-option label="曲包 (pack)" value="pack" />
            <el-option label="单曲 (single)" value="single" />
            <el-option label="角色 (character)" value="character" />
            <el-option label="基础 (base)" value="base" />
            <el-option label="其他 (other)" value="other" />
          </el-select>
        </el-form-item>

        <template v-if="packForm.item_sid.trim() !== 'main'">
          <el-form-item label="商店基础售价">
            <el-input-number v-model="packForm.price" :min="0" :step="100" />
          </el-form-item>
          <el-form-item label="同步至商店">
            <el-switch v-model="packForm.sync_to_listing" />
            <span class="form-hint">开启后将同步更新商店列表售价</span>
          </el-form-item>
        </template>

        <el-form-item label="密钥录入方式">
          <el-radio-group v-model="packForm.keyMode">
            <el-radio value="raw">源密钥 (Hex / Base64)</el-radio>
            <el-radio value="encrypted">抓包密文解析（高级）</el-radio>
          </el-radio-group>
        </el-form-item>

        <el-form-item v-if="packForm.keyMode === 'raw'" label="源密钥">
          <el-input
            v-model="packForm.raw_key_input"
            type="textarea"
            :rows="2"
            class="mono"
            placeholder="支持 64 位 Hex 或 44 位 Base64（留空即暂不配置或清空）"
          />
          <div class="key-helper-row">
            <span class="muted-txt">
              {{ packDialogIsEdit ? '展示当前密钥，修改或清空后保存生效' : '可先留空稍后再由 Settings 导入' }}
            </span>
            <el-button v-if="packForm.raw_key_input.trim()" link size="small" type="primary" @click="copyRawKey">
              复制密钥
            </el-button>
          </div>
        </el-form-item>

        <template v-if="packForm.keyMode === 'encrypted'">
          <el-form-item label="源账号 ObjectId *">
            <el-input
              v-model="packForm.source_object_id"
              class="mono"
              clearable
              placeholder="24 位十六进制 LeanCloud ObjectId，如 65797c78a5a5f27381eeb247"
            />
            <div v-if="packFormOidHint" class="oid-warn-txt">{{ packFormOidHint }}</div>
            <div v-else class="muted-txt" style="margin-top: 3px">
              请填写抓包/导出该密文时的 LeanCloud 24 位 ObjectId（勿填 6 位玩家 ID 或数字 Tap UID）
            </div>
          </el-form-item>
          <el-form-item label="Base64 密文 *">
            <el-input
              v-model="packForm.encrypted_key_b64"
              type="textarea"
              :rows="2"
              class="mono"
              placeholder="填入抓包或 Settings 中的密文"
            />
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="packDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitServerPack">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="settingsDialogVisible"
      title="从 Settings 文件批量导入密钥"
      width="650px"
      style="max-width: 94vw"
      class="settings-import-dialog"
      @closed="resetSettingsDialogState"
    >
      <el-alert
        type="info"
        show-icon
        :closable="false"
        class="guide-banner"
      >
        <template #title>只需上传 1 个 Settings 文件即可自动完成识别与批量导入</template>
        <div class="guide-banner-body">
          <div>
            位置：<span class="mono">/sdcard/Android/data/&lt;包名&gt;/files/</span> 下的固定文件（支持加密原文件或已解密 JSON）：
          </div>
          <div class="filename-copy-row">
            <code class="mono filename-chip">{{ SETTINGS_FILENAME }}</code>
            <el-button link size="small" type="primary" @click="copySettingsFilename">
              <el-icon><CopyDocument /></el-icon>
              <span>复制文件名</span>
            </el-button>
          </div>
        </div>
      </el-alert>

      <el-form label-width="125px" class="settings-form">
        <el-form-item label="Settings 文件 *">
          <el-upload
            ref="settingsUploadRef"
            v-model:file-list="settingsFileList"
            drag
            class="settings-drag-upload"
            :auto-upload="false"
            :limit="1"
            :on-change="onPickSettingsFile"
            :on-exceed="onExceedSettingsFile"
            :on-remove="onRemoveSettingsFile"
          >
            <div class="drag-upload-inner">
              <el-icon class="drag-upload-icon"><Upload /></el-icon>
              <div class="drag-upload-text">
                将 <strong>Settings</strong> 原文件或解密 JSON 拖到此处，或 <em>点击选择</em>
              </div>
              <div class="drag-upload-sub">选中后将自动解析并预检曲包密钥，不会立即写入数据库</div>
            </div>
          </el-upload>
        </el-form-item>

        <el-form-item label="同步写入激活存档">
          <div class="grant-active-row">
            <el-switch v-model="settingsForm.also_grant_to_active" />
            <span class="muted-txt">
              导入后同步添加到「{{ packsOverview?.active_save.display_name || '当前' }}」
              <template v-if="previewResult?.can_import">
                （{{
                  previewResult.summary.new_for_active > 0
                    ? `将补充或更新 ${previewResult.summary.new_for_active} 项`
                    : '该批条目当前存档均已存在'
                }}）
              </template>
            </span>
          </div>
        </el-form-item>
      </el-form>

      <div v-if="previewing" class="preview-loading-box" v-loading="true">
        <span>正在解析 Settings 文件并预检曲包密钥...</span>
      </div>

      <el-alert
        v-else-if="previewFatalError"
        type="error"
        show-icon
        :closable="false"
        :title="previewFatalError"
        style="margin-top: 10px"
      />

      <template v-else-if="previewResult">
        <el-alert
          v-if="previewResult.can_import"
          type="success"
          show-icon
          :closable="false"
          style="margin-top: 10px"
        >
          <template #title>
            预检通过：共解析 {{ previewResult.total_keys }} 项密钥（新增 {{ previewResult.summary.added }} · 更新/补全 {{ previewResult.summary.updated }} · 无变化 {{ previewResult.summary.unchanged }}）
          </template>
          <div class="preview-meta-line">
            <el-tag size="small" type="success" effect="plain">
              {{ oidSourceLabel(previewResult.object_id_source) }}
            </el-tag>
            <span class="mono">{{ previewResult.resolved_source_object_id }}</span>
            <el-tag size="small" type="info" effect="plain">
              {{ previewResult.file_format === 'encrypted' ? '加密原文件' : '明文 JSON' }}
            </el-tag>
          </div>
          <div v-for="(w, idx) in previewResult.warnings" :key="idx" class="preview-warning-line">
            {{ w }}
          </div>
        </el-alert>

        <el-alert
          v-else
          type="warning"
          show-icon
          :closable="false"
          style="margin-top: 10px"
        >
          <template #title>
            已读取 Settings（包含 {{ previewResult.total_keys }} 个曲包条目），但需要确认源 ObjectId
          </template>
          <div class="preview-error-body">
            <div>{{ previewResult.error_message }}</div>
            <el-button
              v-if="previewResult.userdata_invalid"
              size="small"
              type="warning"
              plain
              style="margin-top: 6px"
              @click="clearInvalidUserdata"
            >
              移除无效的 .userdata 并重新预检
            </el-button>
          </div>
        </el-alert>

        <div v-if="previewResult.items.length > 0" class="preview-table-card">
          <div class="preview-table-head">
            <div class="preview-table-title">
              <span>待导入条目预览</span>
              <span v-if="previewResult.summary.missing_key_filled > 0" class="muted-txt">
                （含补充未找到的密钥 {{ previewResult.summary.missing_key_filled }} 项）
              </span>
            </div>
            <el-radio-group v-model="previewFilter" size="small">
              <el-radio-button value="changes">
                仅看变更 ({{ previewChangedCount }})
              </el-radio-button>
              <el-radio-button value="all">
                全部 ({{ previewResult.items.length }})
              </el-radio-button>
            </el-radio-group>
          </div>

          <el-table
            :data="filteredPreviewItems"
            size="small"
            max-height="210"
            empty-text="当前筛选条件下无变更条目，所有条目密钥均已存在"
            style="width: 100%"
          >
            <el-table-column label="曲包 / 条目" min-width="230">
              <template #default="{ row }">
                <div class="preview-item-cell">
                  <AssetThumb
                    :src="row.icon_url"
                    :alt="row.name"
                    :fallback="row.name"
                    :width="28"
                    :height="28"
                    :tone="row.category === 'pack' || row.category === 'base' ? 'dark' : 'light'"
                  />
                  <div class="preview-item-meta">
                    <span class="preview-item-name">{{ row.name }}</span>
                    <span class="mono preview-item-sid">{{ row.item_sid }}</span>
                  </div>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="分类" width="72">
              <template #default="{ row }">
                <span class="muted-txt">{{ categoryLabel(row.category) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="密钥变更" width="95">
              <template #default="{ row }">
                <el-tag v-if="row.status === 'added'" size="small" type="success">新增条目</el-tag>
                <el-tag v-else-if="row.status === 'updated' && !row.had_existing_key" size="small" type="primary">
                  补充密钥
                </el-tag>
                <el-tag v-else-if="row.status === 'updated'" size="small" type="warning">密钥更新</el-tag>
                <el-tag v-else-if="row.status === 'unchanged'" size="small" type="info" effect="plain">
                  已存在
                </el-tag>
                <el-tag v-else size="small" type="info" effect="plain">待解密</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="当前存档" width="90" align="right">
              <template #default="{ row }">
                <span v-if="row.owned_by_active && row.active_has_key" class="muted-txt">已持有</span>
                <span v-else-if="row.owned_by_active" style="color: #d97706; font-size: 12px">缺密钥</span>
                <span v-else class="muted-txt">未拥有</span>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </template>

      <el-collapse v-model="settingsAdvancedCollapse" class="advanced-collapse">
        <el-collapse-item name="advanced">
          <template #title>
            <div class="advanced-collapse-title">
              <span>高级选项（仅自动识别失败或需覆盖源账号时填写）</span>
              <el-tag
                v-if="settingsForm.source_object_id.trim() || settingsFiles.userdata"
                size="small"
                type="primary"
                effect="plain"
              >
                已配置覆盖项
              </el-tag>
            </div>
          </template>

          <el-form label-width="115px" size="small">
            <el-form-item label="源 ObjectId">
              <div class="oid-input-row">
                <el-input
                  v-model="settingsForm.source_object_id"
                  clearable
                  class="mono"
                  placeholder="24 位十六进制 LeanCloud ObjectId，如 65797c78a5a5f27381eeb247"
                  @input="onSourceOidInput"
                  @keyup.enter="runSettingsPreview()"
                />
                <el-button
                  :disabled="!settingsFiles.settings || previewing"
                  @click="runSettingsPreview()"
                >
                  重新预检
                </el-button>
              </div>
              <div v-if="settingsOidHint" class="oid-warn-txt">{{ settingsOidHint }}</div>
              <div v-else class="muted-txt" style="margin-top: 3px">
                留空则自动识别；仅当 Settings 缺失离线缓存或密文属于另一账号时手填（优先级最高）
              </div>
            </el-form-item>

            <el-form-item label=".userdata (可选)">
              <el-upload
                ref="userdataUploadRef"
                v-model:file-list="userdataFileList"
                :auto-upload="false"
                :limit="1"
                :on-change="onPickUserdataFile"
                :on-exceed="onExceedUserdataFile"
                :on-remove="onRemoveUserdataFile"
              >
                <el-button size="small">选择 files/RotaenoLC/.userdata</el-button>
                <template #tip>
                  <div class="el-upload__tip">
                    仅限 <span class="mono">files/RotaenoLC/.userdata</span>（含 24 位 objectId）；切勿选择根目录 <span class="mono">files/.userdata</span>（仅含数字 UID）
                  </div>
                </template>
              </el-upload>
            </el-form-item>
          </el-form>
        </el-collapse-item>
      </el-collapse>

      <el-alert
        v-if="importResult"
        :type="importResultWrittenCount > 0 || (importResult.granted_to_active?.length || 0) > 0 ? 'success' : 'info'"
        :closable="false"
        show-icon
        style="margin-top: 12px"
        :title="importResultTitle"
      />

      <template #footer>
        <el-button @click="settingsDialogVisible = false">关闭</el-button>
        <el-button
          type="primary"
          :disabled="!canSubmitSettingsImport"
          :loading="submitting"
          @click="submitSettingsImport"
        >
          {{ importButtonLabel }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import {
  ElMessage,
  genFileId,
  type UploadFile,
  type UploadInstance,
  type UploadRawFile,
  type UploadUserFile,
} from 'element-plus'
import {
  adminApi,
  type ImportSettingsPreviewResult,
  type ImportSettingsResult,
  type PackItem,
  type PacksOverview,
} from '@/api/admin'
import AssetThumb from '@/components/common/AssetThumb.vue'
import { fileToBase64 } from '@/utils/level'
import { diagnoseObjectIdInput, LEANCLOUD_OID_RE } from '@/utils/save'

const SETTINGS_FILENAME = 'a5c8fd3f090460f36640d4189b452a73cf47d14de7cd4a4648867d3248662956'

const props = defineProps<{
  packsOverview: PacksOverview | null
}>()

const emit = defineEmits<{
  refresh: []
}>()

const submitting = ref(false)
const serverFilter = reactive({ keyState: 'all' as 'all' | 'ready' | 'missing', category: 'all', keyword: '' })

const packDialogVisible = ref(false)
const packDialogIsEdit = ref(false)
const packForm = reactive({
  item_sid: '',
  name: '',
  category: 'pack',
  price: 0,
  keyMode: 'raw' as 'raw' | 'encrypted',
  initial_raw_key: '',
  raw_key_input: '',
  encrypted_key_b64: '',
  source_object_id: '',
  sync_to_listing: true,
})

const settingsDialogVisible = ref(false)
const settingsUploadRef = ref<UploadInstance>()
const userdataUploadRef = ref<UploadInstance>()
const settingsFileList = ref<UploadUserFile[]>([])
const userdataFileList = ref<UploadUserFile[]>([])
const settingsFiles = reactive<{ settings: File | null; userdata: File | null }>({
  settings: null,
  userdata: null,
})
const cachedPayloads = reactive<{ settings_b64: string; userdata_b64: string }>({
  settings_b64: '',
  userdata_b64: '',
})
const settingsForm = reactive({
  source_object_id: '',
  also_grant_to_active: false,
})
const settingsAdvancedCollapse = ref<string[]>([])
const previewing = ref(false)
const previewResult = ref<ImportSettingsPreviewResult | null>(null)
const previewFatalError = ref('')
const previewFilter = ref<'changes' | 'all'>('changes')
const importResult = ref<ImportSettingsResult | null>(null)

let previewSeq = 0
let oidDebounceTimer: ReturnType<typeof setTimeout> | null = null

const serverPacks = computed(() =>
  (props.packsOverview?.items || []).filter((item) => item.in_server_catalog),
)
const serverWithKeyCount = computed(() => serverPacks.value.filter((p) => p.has_raw_key).length)
const serverMissingKeyCount = computed(() => serverPacks.value.length - serverWithKeyCount.value)

const filteredServerItems = computed(() => {
  const kw = serverFilter.keyword.trim().toLowerCase()
  return serverPacks.value.filter((item) => {
    if (serverFilter.keyState === 'ready' && !item.has_raw_key) return false
    if (serverFilter.keyState === 'missing' && item.has_raw_key) return false
    if (serverFilter.category !== 'all' && item.category !== serverFilter.category) return false
    if (kw && !item.item_sid.toLowerCase().includes(kw) && !item.name.toLowerCase().includes(kw)) {
      return false
    }
    return true
  })
})

const packFormOidHint = computed(() =>
  packForm.keyMode === 'encrypted' ? diagnoseObjectIdInput(packForm.source_object_id) : '',
)

const settingsOidHint = computed(() => diagnoseObjectIdInput(settingsForm.source_object_id))

const previewChangedCount = computed(() =>
  (previewResult.value?.items || []).filter((i) => i.status === 'added' || i.status === 'updated').length,
)

const filteredPreviewItems = computed(() => {
  const items = previewResult.value?.items || []
  if (previewFilter.value === 'changes') {
    return items.filter((i) => i.status === 'added' || i.status === 'updated')
  }
  return items
})

const canSubmitSettingsImport = computed(
  () =>
    Boolean(settingsFiles.settings) &&
    !previewing.value &&
    !submitting.value &&
    Boolean(previewResult.value?.can_import) &&
    !settingsOidHint.value,
)

const importButtonLabel = computed(() => {
  if (!previewResult.value?.can_import) return '确认导入'
  const changed = previewResult.value.summary.added + previewResult.value.summary.updated
  if (changed > 0) return `确认导入 (${changed} 项变更)`
  if (settingsForm.also_grant_to_active && previewResult.value.summary.new_for_active > 0) {
    return `同步写入存档 (${previewResult.value.summary.new_for_active} 项)`
  }
  return `确认导入 (无新增/更新)`
})

const importResultWrittenCount = computed(() => {
  if (!importResult.value) return 0
  return importResult.value.written_count ?? importResult.value.added.length + importResult.value.updated.length
})

const importResultTitle = computed(() => {
  const res = importResult.value
  if (!res) return ''
  const written = importResultWrittenCount.value
  const granted = res.granted_to_active?.length ?? 0
  const grantSuffix = granted > 0 ? `；另同步写入当前存档 ${granted} 项` : ''
  if (written > 0) {
    return `导入完成：共解析 ${res.total_processed} 项，实际写入 ${written} 项（新增 ${res.added.length}，更新 ${res.updated.length}），跳过已存在 ${res.unchanged.length} 项${grantSuffix}`
  }
  if (granted > 0) {
    return `密钥表无新增/更新（${res.total_processed} 项已跳过），已同步写入当前存档 ${granted} 项`
  }
  return `共解析 ${res.total_processed} 项，密钥表中均已存在，无需写入`
})

function oidSourceLabel(source: ImportSettingsPreviewResult['object_id_source']) {
  switch (source) {
    case 'settings_cache':
      return 'Settings 自动识别'
    case 'userdata':
      return '.userdata 识别'
    case 'manual':
      return '手动指定'
    default:
      return '未识别'
  }
}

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

function openServerPackDialog(row?: PackItem) {
  if (row) {
    packDialogIsEdit.value = true
    packForm.item_sid = row.item_sid
    packForm.name = row.name
    packForm.category = row.category
    packForm.price = row.price
    packForm.keyMode = 'raw'
    packForm.initial_raw_key = row.raw_key_b64 || ''
    packForm.raw_key_input = row.raw_key_b64 || ''
    packForm.encrypted_key_b64 = ''
    packForm.source_object_id = ''
    packForm.sync_to_listing = row.item_sid !== 'main'
  } else {
    packDialogIsEdit.value = false
    packForm.item_sid = ''
    packForm.name = ''
    packForm.category = 'pack'
    packForm.price = 500
    packForm.keyMode = 'raw'
    packForm.initial_raw_key = ''
    packForm.raw_key_input = ''
    packForm.encrypted_key_b64 = ''
    packForm.source_object_id = ''
    packForm.sync_to_listing = true
  }
  packDialogVisible.value = true
}

async function copyRawKey() {
  const val = packForm.raw_key_input.trim()
  if (!val) return
  try {
    await navigator.clipboard.writeText(val)
    ElMessage.success('已复制密钥')
  } catch {
    ElMessage.info(val)
  }
}

async function copySettingsFilename() {
  try {
    await navigator.clipboard.writeText(SETTINGS_FILENAME)
    ElMessage.success('已复制 Settings 文件名')
  } catch {
    ElMessage.info(SETTINGS_FILENAME)
  }
}

async function submitServerPack() {
  const sid = packForm.item_sid.trim()
  if (!sid) {
    ElMessage.warning('请填写曲包 SID')
    return
  }
  if (packForm.keyMode === 'encrypted') {
    if (!packForm.source_object_id.trim() || !packForm.encrypted_key_b64.trim()) {
      ElMessage.warning('请填写源账号 ObjectId 与 Base64 密文')
      return
    }
    if (packFormOidHint.value) {
      ElMessage.warning(packFormOidHint.value)
      return
    }
  }
  const trimmedRaw = packForm.raw_key_input.trim()
  const isRawUnchanged = packDialogIsEdit.value && trimmedRaw === packForm.initial_raw_key
  const shouldClearRaw = packDialogIsEdit.value && Boolean(packForm.initial_raw_key) && trimmedRaw === ''
  submitting.value = true
  try {
    await adminApi.upsertServerPack({
      item_sid: sid,
      name: packForm.name.trim(),
      category: packForm.category,
      price: sid === 'main' ? 0 : packForm.price,
      raw_key_input: packForm.keyMode === 'raw' && !isRawUnchanged ? trimmedRaw : '',
      encrypted_key_b64: packForm.keyMode === 'encrypted' ? packForm.encrypted_key_b64.trim() : '',
      source_object_id: packForm.keyMode === 'encrypted' ? packForm.source_object_id.trim() : '',
      clear_raw_key: packForm.keyMode === 'raw' && shouldClearRaw,
      sync_to_listing: sid !== 'main' && packForm.sync_to_listing,
    })
    packDialogVisible.value = false
    emit('refresh')
    ElMessage.success('密钥表条目已保存')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    submitting.value = false
  }
}

async function deleteServerPack(sid: string) {
  try {
    await adminApi.deleteServerPack(sid)
    emit('refresh')
    ElMessage.success(`已移除 ${sid}`)
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

function resetSettingsDialogState() {
  if (oidDebounceTimer) {
    clearTimeout(oidDebounceTimer)
    oidDebounceTimer = null
  }
  previewSeq += 1
  settingsFileList.value = []
  userdataFileList.value = []
  settingsFiles.settings = null
  settingsFiles.userdata = null
  cachedPayloads.settings_b64 = ''
  cachedPayloads.userdata_b64 = ''
  settingsForm.source_object_id = ''
  settingsForm.also_grant_to_active = false
  settingsAdvancedCollapse.value = []
  previewing.value = false
  previewResult.value = null
  previewFatalError.value = ''
  previewFilter.value = 'changes'
  importResult.value = null
}

function openSettingsImportDialog() {
  resetSettingsDialogState()
  settingsDialogVisible.value = true
}

function expandAdvancedOptions() {
  if (!settingsAdvancedCollapse.value.includes('advanced')) {
    settingsAdvancedCollapse.value = ['advanced']
  }
}

async function runSettingsPreview() {
  if (!settingsFiles.settings) return
  const seq = ++previewSeq
  previewing.value = true
  previewFatalError.value = ''
  try {
    if (!cachedPayloads.settings_b64) {
      cachedPayloads.settings_b64 = await fileToBase64(settingsFiles.settings)
    }
    if (settingsFiles.userdata && !cachedPayloads.userdata_b64) {
      cachedPayloads.userdata_b64 = await fileToBase64(settingsFiles.userdata)
    }
    const res = await adminApi.previewSettingsPacks({
      settings_b64: cachedPayloads.settings_b64,
      userdata_b64: cachedPayloads.userdata_b64,
      source_object_id: settingsForm.source_object_id.trim(),
    })
    if (seq !== previewSeq) return
    previewResult.value = res
    if (res.can_import) {
      const changed = res.summary.added + res.summary.updated
      previewFilter.value = changed > 0 ? 'changes' : 'all'
    } else {
      previewFilter.value = 'all'
      expandAdvancedOptions()
    }
  } catch (err) {
    if (seq !== previewSeq) return
    previewResult.value = null
    previewFatalError.value = (err as Error).message
  } finally {
    if (seq === previewSeq) {
      previewing.value = false
    }
  }
}

async function onPickSettingsFile(file: UploadFile) {
  const raw = file.raw || null
  settingsFiles.settings = raw
  cachedPayloads.settings_b64 = ''
  importResult.value = null
  previewResult.value = null
  previewFatalError.value = ''
  if (raw) {
    await runSettingsPreview()
  }
}

function onExceedSettingsFile(files: File[]) {
  const raw = files[0] as UploadRawFile | undefined
  if (!raw || !settingsUploadRef.value) return
  settingsUploadRef.value.clearFiles()
  raw.uid = genFileId()
  settingsUploadRef.value.handleStart(raw)
}

function onRemoveSettingsFile() {
  previewSeq += 1
  settingsFiles.settings = null
  cachedPayloads.settings_b64 = ''
  previewing.value = false
  previewResult.value = null
  previewFatalError.value = ''
  importResult.value = null
}

async function onPickUserdataFile(file: UploadFile) {
  settingsFiles.userdata = file.raw || null
  cachedPayloads.userdata_b64 = ''
  importResult.value = null
  if (settingsFiles.settings) {
    await runSettingsPreview()
  }
}

function onExceedUserdataFile(files: File[]) {
  const raw = files[0] as UploadRawFile | undefined
  if (!raw || !userdataUploadRef.value) return
  userdataUploadRef.value.clearFiles()
  raw.uid = genFileId()
  userdataUploadRef.value.handleStart(raw)
}

async function onRemoveUserdataFile() {
  settingsFiles.userdata = null
  cachedPayloads.userdata_b64 = ''
  importResult.value = null
  if (settingsFiles.settings) {
    await runSettingsPreview()
  }
}

async function clearInvalidUserdata() {
  userdataUploadRef.value?.clearFiles()
  userdataFileList.value = []
  await onRemoveUserdataFile()
}

function onSourceOidInput() {
  importResult.value = null
  if (oidDebounceTimer) {
    clearTimeout(oidDebounceTimer)
    oidDebounceTimer = null
  }
  if (!settingsFiles.settings) return
  const val = settingsForm.source_object_id.trim()
  if (val === '' || LEANCLOUD_OID_RE.test(val)) {
    oidDebounceTimer = setTimeout(() => {
      void runSettingsPreview()
    }, 300)
  }
}

async function submitSettingsImport() {
  if (!settingsFiles.settings) {
    ElMessage.warning('请先选择 Settings 文件')
    return
  }
  if (settingsOidHint.value) {
    ElMessage.warning(settingsOidHint.value)
    return
  }
  submitting.value = true
  try {
    const settings_b64 = cachedPayloads.settings_b64 || (await fileToBase64(settingsFiles.settings))
    const userdata_b64 = settingsFiles.userdata
      ? cachedPayloads.userdata_b64 || (await fileToBase64(settingsFiles.userdata))
      : ''
    const res = await adminApi.importSettingsPacks({
      settings_b64,
      userdata_b64,
      source_object_id: settingsForm.source_object_id.trim(),
      also_grant_to_active: settingsForm.also_grant_to_active,
    })
    importResult.value = res
    emit('refresh')
    const written = res.written_count ?? res.added.length + res.updated.length
    const granted = res.granted_to_active?.length ?? 0
    if (written > 0 && granted > 0) {
      ElMessage.success(`已写入 ${written} 项密钥（跳过 ${res.unchanged.length} 项已存在），并同步写入当前存档 ${granted} 项`)
    } else if (written > 0) {
      ElMessage.success(`已写入 ${written} 项密钥（新增 ${res.added.length}，更新 ${res.updated.length}，跳过 ${res.unchanged.length} 项已存在）`)
    } else if (granted > 0) {
      ElMessage.success(`密钥表无需更新，已同步写入当前存档 ${granted} 项`)
    } else {
      ElMessage.info(`共解析 ${res.total_processed} 项，密钥表中均已存在，无需写入`)
    }
    await runSettingsPreview()
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    submitting.value = false
  }
}

async function syncFromActive() {
  try {
    const res = await adminApi.syncServerPacksFromActive()
    emit('refresh')
    ElMessage.success(`已从存档提取写入：新增 ${res.added.length}，更新 ${res.updated.length}`)
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}
</script>

<style scoped>
.form-hint {
  font-size: 12px;
  color: var(--rotaeno-muted);
  margin-left: 8px;
}

.key-helper-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  margin-top: 4px;
}

.guide-banner {
  margin-bottom: 14px;
}

.guide-banner-body {
  font-size: 12px;
  line-height: 1.55;
  margin-top: 2px;
}

.filename-copy-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 4px;
}

.filename-chip {
  font-size: 11px;
  padding: 2px 6px;
  border-radius: 4px;
  background: rgba(85, 152, 204, 0.1);
  color: var(--rotaeno-text);
  word-break: break-all;
}

.settings-form :deep(.el-form-item) {
  margin-bottom: 14px;
}

.settings-drag-upload {
  width: 100%;
}

.settings-drag-upload :deep(.el-upload-dragger) {
  padding: 18px 14px;
}

.drag-upload-inner {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}

.drag-upload-icon {
  font-size: 24px;
  color: var(--rotaeno-primary);
  margin-bottom: 2px;
}

.drag-upload-text {
  font-size: 13px;
  color: var(--rotaeno-text);
}

.drag-upload-text em {
  color: var(--rotaeno-primary-dark);
  font-style: normal;
  font-weight: 600;
}

.drag-upload-sub {
  font-size: 11.5px;
  color: var(--rotaeno-muted);
}

.grant-active-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.preview-loading-box {
  margin-top: 10px;
  padding: 18px 14px;
  border: 1px dashed var(--rotaeno-border);
  border-radius: 8px;
  text-align: center;
  font-size: 12.5px;
  color: var(--rotaeno-muted);
}

.preview-meta-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 4px;
  font-size: 12px;
}

.preview-warning-line {
  margin-top: 4px;
  font-size: 12px;
  color: #b97c2d;
}

.preview-error-body {
  font-size: 12.5px;
  line-height: 1.5;
  margin-top: 2px;
}

.preview-table-card {
  margin-top: 12px;
  border: 1px solid var(--rotaeno-border);
  border-radius: 8px;
  overflow: hidden;
}

.preview-table-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 12px;
  background: #f8fbfe;
  border-bottom: 1px solid var(--rotaeno-border);
}

.preview-table-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--rotaeno-text);
}

.preview-item-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.preview-item-meta {
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.preview-item-name {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--rotaeno-text);
  line-height: 1.25;
}

.preview-item-sid {
  font-size: 11px;
  color: var(--rotaeno-muted);
}

.advanced-collapse {
  margin-top: 14px;
  border-radius: 8px;
  border: 1px solid var(--rotaeno-border);
  padding: 0 12px;
}

.advanced-collapse :deep(.el-collapse-item__header) {
  border-bottom: none;
  font-size: 12.5px;
  color: var(--rotaeno-muted);
  height: 40px;
}

.advanced-collapse :deep(.el-collapse-item__wrap) {
  border-bottom: none;
}

.advanced-collapse :deep(.el-collapse-item__content) {
  padding-bottom: 10px;
}

.advanced-collapse-title {
  display: flex;
  align-items: center;
  gap: 8px;
}

.oid-input-row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
}

.oid-warn-txt {
  margin-top: 4px;
  font-size: 12px;
  color: #d97706;
  line-height: 1.4;
}
</style>
