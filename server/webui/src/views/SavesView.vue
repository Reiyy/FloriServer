<template>
  <div>
    <div class="page-header">
      <div>
        <h2 class="page-title">存档管理</h2>
        <p class="page-subtitle">切换「当前激活存档」后，玩家资料、曲包授权与活动进度均针对该存档生效。</p>
      </div>
      <div class="header-actions">
        <el-button @click="openImportDialog">
          <el-icon><Upload /></el-icon>
          <span>导入存档</span>
        </el-button>
        <el-button type="primary" @click="openCreateDialog">
          <el-icon><Plus /></el-icon>
          <span>新建空白存档</span>
        </el-button>
      </div>
    </div>

    <div class="card-panel">
      <el-table :data="store.saves" v-loading="store.loading" stripe style="width: 100%">
        <el-table-column label="状态" width="95" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.is_active" type="success" effect="dark">已激活</el-tag>
            <el-tag v-else type="info" effect="plain">未激活</el-tag>
          </template>
        </el-table-column>

        <el-table-column label="玩家 / 存档" min-width="190">
          <template #default="{ row }">
            <div class="user-cell">
              <div class="user-name">{{ row.display_name }}</div>
              <div class="sub-text mono">ID: {{ formatSaveId(row.short_id) }}</div>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="等级 / 音律值" width="145">
          <template #default="{ row }">
            <div>Lv.{{ row.level }}</div>
            <div class="sub-text">Rating {{ row.rating.toFixed(3) }}</div>
          </template>
        </el-table-column>

        <el-table-column label="星钻" width="145">
          <template #default="{ row }">
            <div>{{ row.gem_total }} 星钻</div>
            <div class="sub-text">免费 {{ row.gem_free }} / 付费 {{ row.gem_paid }}</div>
          </template>
        </el-table-column>

        <el-table-column label="持有曲包" width="160">
          <template #default="{ row }">
            <div>{{ row.purchased_count }} 项</div>
            <el-tag
              v-if="row.purchased_with_key_count < row.purchased_count"
              size="small"
              type="warning"
              effect="plain"
              style="margin-top: 2px"
            >
              含 {{ row.purchased_count - row.purchased_with_key_count }} 项缺密钥
            </el-tag>
          </template>
        </el-table-column>

        <el-table-column label="云存档 / 更新时间 (UTC+8)" min-width="180">
          <template #default="{ row }">
            <div class="mono">#{{ row.cloud_save_counter ?? '-' }}</div>
            <div class="sub-text mono">{{ formatIsoLocal(row.updated_at) }}</div>
          </template>
        </el-table-column>

        <el-table-column label="操作" width="200" fixed="right" align="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button
                v-if="!row.is_active"
                size="small"
                type="success"
                @click="handleActivate(row)"
              >
                激活
              </el-button>
              <el-button
                v-else
                size="small"
                type="primary"
                plain
                @click="$router.push('/save/profile')"
              >
                编辑资料
              </el-button>

              <el-button size="small" @click="handleExport(row)">导出</el-button>

              <el-dropdown trigger="click" @command="(cmd: string) => onRowCommand(cmd, row)">
                <el-button size="small" plain>
                  <el-icon><MoreFilled /></el-icon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="clone">克隆为新存档</el-dropdown-item>
                    <el-dropdown-item command="delete" :disabled="store.saves.length <= 1" divided>
                      <span style="color: #ef4444">删除此存档</span>
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="createVisible" title="新建空白存档" width="460px">
      <el-form :model="createForm" label-width="115px">
        <el-form-item label="用户名">
          <el-input v-model="createForm.display_name" placeholder="例如：小号存档" />
        </el-form-item>
        <el-form-item label="玩家 ID">
          <el-input v-model="createForm.short_id" placeholder="留空则自动生成 6 位 ID" />
        </el-form-item>
        <el-form-item label="基础曲库密钥">
          <el-switch v-model="createForm.grant_main_key" />
          <span class="form-hint">写入本体基础密钥 (main)，确保可正常进入游戏</span>
        </el-form-item>
        <el-form-item label="创建后激活">
          <el-switch v-model="createForm.activate" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitCreate">创建</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="cloneVisible" title="克隆存档" width="460px">
      <el-form :model="cloneForm" label-width="115px">
        <el-form-item label="源存档">
          <el-input :model-value="`${cloneTarget?.display_name || ''} (${formatSaveId(cloneTarget?.short_id)})`" disabled />
        </el-form-item>
        <el-form-item label="新用户名">
          <el-input v-model="cloneForm.display_name" placeholder="留空则使用“原名_副本”" />
        </el-form-item>
        <el-form-item label="新玩家 ID">
          <el-input v-model="cloneForm.short_id" placeholder="留空则自动生成" />
        </el-form-item>
        <el-form-item label="克隆后激活">
          <el-switch v-model="cloneForm.activate" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="cloneVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitClone">确定克隆</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="importVisible"
      title="导入存档向导"
      width="650px"
      style="max-width: 94vw"
      @closed="resetImportDialogState"
    >
      <el-steps :active="wizardStep" finish-status="success" simple class="wizard-steps">
        <el-step title="定位 .userdata" />
        <el-step title="上传 GameSave 并导入" />
      </el-steps>

      <template v-if="wizardStep === 0">
        <el-alert
          type="info"
          show-icon
          :closable="false"
          class="wizard-guide-alert"
        >
          <template #title>第 1 步：上传 files/RotaenoLC/.userdata 计算当前账号的存档文件名</template>
          <div class="wizard-guide-body">
            <div>
              登录过多个账号后，手机目录中会留下多个 64 位哈希命名的 <span class="mono">GameSave</span> 文件。先上传路径唯一且固定的
              <span class="mono">/sdcard/Android/data/&lt;包名&gt;/files/RotaenoLC/.userdata</span>，系统即可为你算出当前账号精确的存档文件名。
            </div>
            <div class="warn-note">注意：请勿误选根目录的 <span class="mono">files/.userdata</span>（其内部只有纯数字 Tap UID）。</div>
          </div>
        </el-alert>

        <el-upload
          ref="udWizardUploadRef"
          v-model:file-list="udFileList"
          drag
          class="wizard-drag-upload"
          :auto-upload="false"
          :limit="1"
          :on-change="onUdWizardChange"
          :on-exceed="onUdWizardExceed"
          :on-remove="onUdWizardRemove"
        >
          <div class="drag-upload-inner">
            <el-icon class="drag-upload-icon"><Upload /></el-icon>
            <div class="drag-upload-text">
              将 <span class="mono">files/RotaenoLC/.userdata</span> 拖到此处，或 <em>点击选择</em>
            </div>
            <div class="drag-upload-sub">仅用于识别源账号并计算对应 GameSave 文件名</div>
          </div>
        </el-upload>

        <div v-if="previewing" class="preview-loading-box" v-loading="true">
          <span>正在解析 .userdata 并计算对应的 GameSave 文件名...</span>
        </div>

        <el-alert
          v-else-if="step1Error"
          type="error"
          show-icon
          :closable="false"
          :title="step1Error"
          style="margin-top: 12px"
        />

        <div v-else-if="previewData?.userdata_info && previewData?.expected_gamesave_filename" class="locator-card">
          <div class="locator-card-header">
            <el-tag size="small" type="success" effect="dark">已识别源账号</el-tag>
            <strong class="locator-player-name">
              {{ previewData.userdata_info.display_name || '未命名账号' }}
            </strong>
            <span v-if="previewData.userdata_info.short_id" class="sub-text mono">
              ID: {{ formatSaveId(previewData.userdata_info.short_id) }}
            </span>
            <span class="sub-text">
              已购记录 {{ previewData.userdata_info.inventory_count }} 项
            </span>
          </div>

          <div class="locator-oid-row">
            <span class="sub-text">源账号 ObjectId：</span>
            <code class="mono locator-oid">{{ previewData.userdata_info.object_id }}</code>
          </div>

          <div class="locator-filename-box">
            <div class="locator-filename-label">
              请前往 <span class="mono">/sdcard/Android/data/&lt;包名&gt;/files/</span> 目录找到以下文件：
            </div>
            <div class="locator-filename-row">
              <code class="mono locator-filename-code">{{ previewData.expected_gamesave_filename }}</code>
              <el-button size="small" type="primary" plain @click="copyGameSaveFilename">
                <el-icon><CopyDocument /></el-icon>
                <span>复制文件名</span>
              </el-button>
            </div>
            <div class="sub-text" style="margin-top: 4px">
              注：同目录的 <span class="mono">..._backup</span> 内容相同也可使用。
            </div>
          </div>
        </div>
      </template>

      <template v-else>
        <el-alert
          v-if="previewData?.expected_gamesave_filename"
          type="success"
          :closable="false"
          class="target-reminder-alert"
        >
          <template #title>
            <div class="reminder-title-row">
              <span>
                目标 GameSave 文件名
                <template v-if="previewData.userdata_info?.display_name || previewData.resolved_source_object_id">
                  （{{ previewData.userdata_info?.display_name || previewData.resolved_source_object_id }}）
                </template>
              </span>
              <el-button link size="small" type="primary" @click="wizardStep = 0">
                ← 返回更换 .userdata
              </el-button>
            </div>
          </template>
          <div class="locator-filename-row" style="margin-top: 4px">
            <code class="mono reminder-filename-code">{{ previewData.expected_gamesave_filename }}</code>
            <el-button link size="small" type="primary" @click="copyGameSaveFilename">
              <el-icon><CopyDocument /></el-icon>
              <span>复制文件名</span>
            </el-button>
          </div>
        </el-alert>

        <el-alert
          v-else
          type="info"
          :closable="false"
          class="target-reminder-alert"
        >
          <template #title>
            <div class="reminder-title-row">
              <span>直接导入模式（未上传 .userdata）</span>
              <el-button link size="small" type="primary" @click="wizardStep = 0">
                ← 返回第 1 步定位 .userdata
              </el-button>
            </div>
          </template>
          <div class="sub-text" style="margin-top: 2px">
            可直接上传本后台导出的完整 JSON 备份包或明文进度 JSON；若上传手机加密 <span class="mono">GameSave</span>，请在下方高级扩展选项填写源 ObjectId 或附带 Settings。
          </div>
        </el-alert>

        <el-upload
          ref="gsUploadRef"
          v-model:file-list="gsFileList"
          drag
          class="wizard-drag-upload"
          :auto-upload="false"
          :limit="1"
          :on-change="onGsFileChange"
          :on-exceed="onGsExceed"
          :on-remove="onGsFileRemove"
        >
          <div class="drag-upload-inner">
            <el-icon class="drag-upload-icon"><Upload /></el-icon>
            <div class="drag-upload-text">
              <template v-if="previewData?.expected_gamesave_filename">
                将匹配的 <span class="mono">GameSave</span> 文件（或 JSON 备份）拖到此处，或 <em>点击选择</em>
              </template>
              <template v-else>
                将 <span class="mono">GameSave</span> 原文件或 JSON 备份拖到此处，或 <em>点击选择</em>
              </template>
            </div>
            <div class="drag-upload-sub">选中后自动解密并预检存档内容</div>
          </div>
        </el-upload>

        <div v-if="previewing" class="preview-loading-box" v-loading="true">
          <span>正在解析并预检存档内容...</span>
        </div>

        <el-alert
          v-else-if="step2Error"
          type="error"
          show-icon
          :closable="false"
          :title="step2Error"
          style="margin-top: 12px"
        />

        <div v-else-if="previewData?.save_preview" class="save-preview-card">
          <div class="save-preview-head">
            <el-tag size="small" type="success" effect="dark">
              {{ saveKindLabel(previewData.save_preview.gamesave_kind) }}
            </el-tag>
            <strong>{{ previewData.save_preview.display_name }}</strong>
            <span v-if="previewData.save_preview.gamesave_kind === 'bundle'" class="sub-text">
              含 {{ previewData.save_preview.bundle_purchased_count }} 项曲包密钥
            </span>
          </div>

          <div class="save-preview-grid">
            <div class="preview-metric">
              <span class="sub-text">等级</span>
              <strong>Lv.{{ previewData.save_preview.level }}</strong>
            </div>
            <div class="preview-metric">
              <span class="sub-text">音律值</span>
              <strong>{{ previewData.save_preview.rating.toFixed(3) }}</strong>
            </div>
            <div class="preview-metric">
              <span class="sub-text">曲目记录</span>
              <strong>{{ previewData.save_preview.song_count }} 首</strong>
            </div>
            <div class="preview-metric">
              <span class="sub-text">云存档计数</span>
              <strong class="mono">#{{ previewData.save_preview.cloud_save_counter ?? '-' }}</strong>
            </div>
            <div class="preview-metric">
              <span class="sub-text">客户端版本</span>
              <strong class="mono">{{ previewData.save_preview.client_version || '-' }}</strong>
            </div>
          </div>

          <div v-if="previewData.settings_preview" class="settings-attach-summary">
            <el-tag size="small" :type="previewData.settings_preview.decryptable_keys > 0 ? 'success' : 'warning'" effect="plain">
              已附带 Settings 曲包密钥
            </el-tag>
            <span class="sub-text">
              共 {{ previewData.settings_preview.total_keys }} 项，可解密写入新存档 {{ previewData.settings_preview.decryptable_keys }} 项
              <template v-if="previewData.settings_preview.skipped_keys > 0">
                （{{ previewData.settings_preview.skipped_keys }} 项与当前源 OID 不匹配将跳过）
              </template>
            </span>
          </div>
        </div>

        <el-collapse v-model="advancedCollapse" class="advanced-collapse">
          <el-collapse-item name="advanced">
            <template #title>
              <div class="advanced-collapse-title">
                <span>高级扩展选项（导入模式、附带 Settings 密钥、手动 OID 等）</span>
                <el-tag v-if="hasAdvancedOverrides" size="small" type="primary" effect="plain">
                  已配置扩展项
                </el-tag>
              </div>
            </template>

            <el-form :model="importForm" label-width="125px" size="small">
              <el-form-item label="导入模式">
                <el-radio-group v-model="importForm.mode">
                  <el-radio value="new">导入为新存档</el-radio>
                  <el-radio value="overwrite">覆盖已有存档</el-radio>
                </el-radio-group>
              </el-form-item>

              <el-form-item v-if="importForm.mode === 'overwrite'" label="覆盖目标存档 *">
                <el-select v-model="importForm.target_object_id" placeholder="请选择要被覆盖的存档" style="width: 100%">
                  <el-option
                    v-for="s in store.saves"
                    :key="s.object_id"
                    :label="`${s.display_name} (${formatSaveId(s.short_id)})${s.is_active ? ' [当前激活]' : ''}`"
                    :value="s.object_id"
                  />
                </el-select>
              </el-form-item>

              <template v-if="previewData?.save_preview?.gamesave_kind !== 'bundle'">
                <el-form-item label="Settings (可选)">
                  <el-upload
                    ref="stUploadRef"
                    v-model:file-list="stFileList"
                    :auto-upload="false"
                    :limit="1"
                    :on-change="onStFileChange"
                    :on-exceed="onStExceed"
                    :on-remove="onStFileRemove"
                  >
                    <el-button size="small">选择 Settings 文件 (a5c8fd3f...)</el-button>
                    <template #tip>
                      <div class="el-upload__tip">
                        可选：一并把该账号的已购曲包密钥重加密写入导入的存档（不会自动改动本地密钥表）
                      </div>
                    </template>
                  </el-upload>
                </el-form-item>

                <el-form-item label="源账号 ObjectId">
                  <div class="oid-input-row">
                    <el-input
                      v-model="importForm.source_object_id"
                      class="mono"
                      clearable
                      placeholder="未传 .userdata / Settings 或需覆盖时填 24 位 OID"
                      @input="onSourceOidInput"
                      @keyup.enter="runImportPreview('step2')"
                    />
                    <el-button :disabled="previewing" @click="runImportPreview('step2')">
                      重新预检
                    </el-button>
                  </div>
                  <div v-if="importOidHint" class="oid-warn-txt">{{ importOidHint }}</div>
                  <div v-else class="sub-text" style="margin-top: 3px">
                    填写 24 位十六进制 OID 后可自动计算对应 GameSave 文件名并覆盖 .userdata
                  </div>
                </el-form-item>
              </template>

              <el-form-item label="自定义用户名">
                <el-input v-model="importForm.display_name" placeholder="留空则保留原存档昵称" />
              </el-form-item>

              <el-form-item label="导入后立即激活">
                <el-switch v-model="importForm.activate" />
              </el-form-item>
            </el-form>
          </el-collapse-item>
        </el-collapse>
      </template>

      <template #footer>
        <div class="wizard-footer">
          <div>
            <el-button v-if="wizardStep === 0" link type="primary" @click="skipToStep2">
              已有 JSON 备份包或已知源 ObjectId？跳过此步 →
            </el-button>
            <el-button v-else @click="wizardStep = 0">← 上一步</el-button>
          </div>
          <div class="footer-right-actions">
            <el-button @click="importVisible = false">取消</el-button>
            <el-button
              v-if="wizardStep === 0"
              type="primary"
              :disabled="!canProceedToStep2"
              @click="wizardStep = 1"
            >
              下一步：上传 GameSave →
            </el-button>
            <el-button
              v-else
              type="primary"
              :disabled="!canSubmitImport"
              :loading="submitting"
              @click="submitImport"
            >
              {{ importForm.mode === 'overwrite' ? '确认覆盖导入' : '确认导入存档' }}
            </el-button>
          </div>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import {
  ElMessage,
  ElMessageBox,
  genFileId,
  type UploadFile,
  type UploadInstance,
  type UploadRawFile,
  type UploadUserFile,
} from 'element-plus'
import { adminApi, type SaveImportPreviewResult, type SaveSummary } from '@/api/admin'
import { useAdminStore } from '@/stores/adminStore'
import { fileToBase64 } from '@/utils/level'
import { diagnoseObjectIdInput, formatSaveId, LEANCLOUD_OID_RE } from '@/utils/save'
import { formatIsoLocal } from '@/utils/time'

const store = useAdminStore()
const submitting = ref(false)

const createVisible = ref(false)
const createForm = reactive({
  display_name: '新本地存档',
  short_id: '',
  grant_main_key: true,
  activate: true,
})

const cloneVisible = ref(false)
const cloneTarget = ref<SaveSummary | null>(null)
const cloneForm = reactive({
  display_name: '',
  short_id: '',
  activate: false,
})

const importVisible = ref(false)
const wizardStep = ref(0)
const udWizardUploadRef = ref<UploadInstance>()
const gsUploadRef = ref<UploadInstance>()
const stUploadRef = ref<UploadInstance>()
const udFileList = ref<UploadUserFile[]>([])
const gsFileList = ref<UploadUserFile[]>([])
const stFileList = ref<UploadUserFile[]>([])
const importFiles = reactive<{
  userdata: File | null
  gamesave: File | null
  settings: File | null
}>({
  userdata: null,
  gamesave: null,
  settings: null,
})
const cachedB64 = reactive<{
  userdata: string
  gamesave: string
  settings: string
}>({
  userdata: '',
  gamesave: '',
  settings: '',
})
const importForm = reactive<{
  mode: 'new' | 'overwrite'
  target_object_id: string
  source_object_id: string
  display_name: string
  activate: boolean
}>({
  mode: 'new',
  target_object_id: '',
  source_object_id: '',
  display_name: '',
  activate: true,
})

const advancedCollapse = ref<string[]>([])
const previewing = ref(false)
const previewData = ref<SaveImportPreviewResult | null>(null)
const step1Error = ref('')
const step2Error = ref('')

let previewSeq = 0
let oidDebounceTimer: ReturnType<typeof setTimeout> | null = null

const importOidHint = computed(() => diagnoseObjectIdInput(importForm.source_object_id))

const hasAdvancedOverrides = computed(
  () =>
    importForm.mode !== 'new' ||
    Boolean(importFiles.settings) ||
    Boolean(importForm.source_object_id.trim()) ||
    Boolean(importForm.display_name.trim()) ||
    !importForm.activate,
)

const canProceedToStep2 = computed(
  () =>
    Boolean(previewData.value?.expected_gamesave_filename) &&
    !step1Error.value &&
    !previewing.value,
)

const canSubmitImport = computed(
  () =>
    Boolean(importFiles.gamesave) &&
    !previewing.value &&
    !submitting.value &&
    !step2Error.value &&
    Boolean(previewData.value?.can_import) &&
    !importOidHint.value,
)

function saveKindLabel(kind: 'encrypted' | 'cloudsave' | 'bundle') {
  switch (kind) {
    case 'bundle':
      return '完整备份包 JSON'
    case 'cloudsave':
      return '明文进度 JSON'
    default:
      return '加密 GameSave 预检通过'
  }
}

function onRowCommand(cmd: string, row: SaveSummary) {
  if (cmd === 'clone') {
    openCloneDialog(row)
    return
  }
  if (cmd === 'delete') {
    ElMessageBox.confirm(
      `确定永久删除存档「${row.display_name} (${formatSaveId(row.short_id)})」？此操作不可恢复。`,
      '删除存档',
      {
        type: 'warning',
        confirmButtonText: '确认删除',
        cancelButtonText: '取消',
      },
    )
      .then(() => handleDelete(row))
      .catch(() => undefined)
  }
}

async function handleActivate(row: SaveSummary) {
  try {
    await store.activateSave(row.object_id)
    ElMessage.success(`已激活存档「${row.display_name}」`)
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

function openCreateDialog() {
  createForm.display_name = '新本地存档'
  createForm.short_id = ''
  createForm.grant_main_key = true
  createForm.activate = true
  createVisible.value = true
}

async function submitCreate() {
  submitting.value = true
  try {
    await adminApi.createSave({
      display_name: createForm.display_name.trim() || 'RotaenoPlayer',
      short_id: createForm.short_id.trim() || null,
      grant_main_key: createForm.grant_main_key,
      activate: createForm.activate,
    })
    createVisible.value = false
    await store.refreshCore()
    ElMessage.success('空白存档创建成功')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    submitting.value = false
  }
}

function openCloneDialog(row: SaveSummary) {
  cloneTarget.value = row
  cloneForm.display_name = `${row.display_name}_副本`
  cloneForm.short_id = ''
  cloneForm.activate = false
  cloneVisible.value = true
}

async function submitClone() {
  if (!cloneTarget.value) return
  submitting.value = true
  try {
    await adminApi.cloneSave(cloneTarget.value.object_id, {
      display_name: cloneForm.display_name.trim() || null,
      short_id: cloneForm.short_id.trim() || null,
      activate: cloneForm.activate,
    })
    cloneVisible.value = false
    await store.refreshCore()
    ElMessage.success('存档克隆成功')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    submitting.value = false
  }
}

function resetImportDialogState() {
  if (oidDebounceTimer) {
    clearTimeout(oidDebounceTimer)
    oidDebounceTimer = null
  }
  previewSeq += 1
  wizardStep.value = 0
  udFileList.value = []
  gsFileList.value = []
  stFileList.value = []
  importFiles.userdata = null
  importFiles.gamesave = null
  importFiles.settings = null
  cachedB64.userdata = ''
  cachedB64.gamesave = ''
  cachedB64.settings = ''
  importForm.mode = 'new'
  importForm.target_object_id = ''
  importForm.source_object_id = ''
  importForm.display_name = ''
  importForm.activate = true
  advancedCollapse.value = []
  previewing.value = false
  previewData.value = null
  step1Error.value = ''
  step2Error.value = ''
}

function openImportDialog() {
  resetImportDialogState()
  importVisible.value = true
}

function expandAdvancedOptions() {
  if (!advancedCollapse.value.includes('advanced')) {
    advancedCollapse.value = ['advanced']
  }
}

async function copyGameSaveFilename() {
  const filename = previewData.value?.expected_gamesave_filename
  if (!filename) return
  try {
    await navigator.clipboard.writeText(filename)
    ElMessage.success('已复制 GameSave 文件名')
  } catch {
    ElMessage.info(filename)
  }
}

function skipToStep2() {
  wizardStep.value = 1
}

async function runImportPreview(context: 'step1' | 'step2') {
  const hasAny =
    Boolean(importFiles.userdata) ||
    Boolean(importFiles.gamesave) ||
    Boolean(importFiles.settings) ||
    Boolean(importForm.source_object_id.trim())
  if (!hasAny) {
    previewData.value = null
    step1Error.value = ''
    step2Error.value = ''
    return
  }

  const seq = ++previewSeq
  previewing.value = true
  if (context === 'step1') {
    step1Error.value = ''
  } else {
    step2Error.value = ''
  }

  try {
    if (importFiles.userdata && !cachedB64.userdata) {
      cachedB64.userdata = await fileToBase64(importFiles.userdata)
    }
    if (importFiles.gamesave && !cachedB64.gamesave) {
      cachedB64.gamesave = await fileToBase64(importFiles.gamesave)
    }
    if (importFiles.settings && !cachedB64.settings) {
      cachedB64.settings = await fileToBase64(importFiles.settings)
    }
    const res = await adminApi.previewImportSave({
      userdata_b64: cachedB64.userdata,
      gamesave_b64: cachedB64.gamesave,
      settings_b64: cachedB64.settings,
      source_object_id: importForm.source_object_id.trim(),
    })
    if (seq !== previewSeq) return
    previewData.value = res
    step1Error.value = ''
    step2Error.value = res.gamesave_error || ''
    if (res.gamesave_error && res.needs_source_identity) {
      expandAdvancedOptions()
    }
  } catch (err) {
    if (seq !== previewSeq) return
    const msg = (err as Error).message
    if (context === 'step1') {
      previewData.value = null
      step1Error.value = msg
    } else {
      if (previewData.value) {
        previewData.value = {
          ...previewData.value,
          can_import: false,
          save_preview: null,
        }
      }
      step2Error.value = msg
    }
  } finally {
    if (seq === previewSeq) {
      previewing.value = false
    }
  }
}

async function onUdWizardChange(file: UploadFile) {
  importFiles.userdata = file.raw || null
  cachedB64.userdata = ''
  step1Error.value = ''
  if (importFiles.userdata) {
    await runImportPreview('step1')
  }
}

function onUdWizardExceed(files: File[]) {
  const raw = files[0] as UploadRawFile | undefined
  if (!raw || !udWizardUploadRef.value) return
  udWizardUploadRef.value.clearFiles()
  raw.uid = genFileId()
  udWizardUploadRef.value.handleStart(raw)
}

async function onUdWizardRemove() {
  importFiles.userdata = null
  cachedB64.userdata = ''
  step1Error.value = ''
  await runImportPreview('step1')
}

async function onGsFileChange(file: UploadFile) {
  importFiles.gamesave = file.raw || null
  cachedB64.gamesave = ''
  step2Error.value = ''
  if (importFiles.gamesave) {
    await runImportPreview('step2')
  }
}

function onGsExceed(files: File[]) {
  const raw = files[0] as UploadRawFile | undefined
  if (!raw || !gsUploadRef.value) return
  gsUploadRef.value.clearFiles()
  raw.uid = genFileId()
  gsUploadRef.value.handleStart(raw)
}

async function onGsFileRemove() {
  importFiles.gamesave = null
  cachedB64.gamesave = ''
  step2Error.value = ''
  await runImportPreview('step2')
}

async function onStFileChange(file: UploadFile) {
  importFiles.settings = file.raw || null
  cachedB64.settings = ''
  step2Error.value = ''
  await runImportPreview('step2')
}

function onStExceed(files: File[]) {
  const raw = files[0] as UploadRawFile | undefined
  if (!raw || !stUploadRef.value) return
  stUploadRef.value.clearFiles()
  raw.uid = genFileId()
  stUploadRef.value.handleStart(raw)
}

async function onStFileRemove() {
  importFiles.settings = null
  cachedB64.settings = ''
  step2Error.value = ''
  await runImportPreview('step2')
}

function onSourceOidInput() {
  step2Error.value = ''
  if (oidDebounceTimer) {
    clearTimeout(oidDebounceTimer)
    oidDebounceTimer = null
  }
  const val = importForm.source_object_id.trim()
  if (val === '' || LEANCLOUD_OID_RE.test(val)) {
    oidDebounceTimer = setTimeout(() => {
      void runImportPreview('step2')
    }, 300)
  }
}

async function submitImport() {
  if (!importFiles.gamesave) {
    ElMessage.warning('请先选择要导入的存档文件')
    return
  }
  if (importOidHint.value) {
    ElMessage.warning(importOidHint.value)
    return
  }
  if (importForm.mode === 'overwrite') {
    if (!importForm.target_object_id) {
      expandAdvancedOptions()
      ElMessage.warning('请选择要覆盖的目标存档')
      return
    }
    const target = store.saves.find((s) => s.object_id === importForm.target_object_id)
    try {
      await ElMessageBox.confirm(
        `确定用导入文件覆盖存档「${target?.display_name || importForm.target_object_id}」？原存档进度将被替换。`,
        '覆盖确认',
        {
          type: 'warning',
          confirmButtonText: '确认覆盖',
          cancelButtonText: '取消',
        },
      )
    } catch {
      return
    }
  }

  submitting.value = true
  try {
    const gamesave_b64 = cachedB64.gamesave || (await fileToBase64(importFiles.gamesave))
    const userdata_b64 = importFiles.userdata
      ? cachedB64.userdata || (await fileToBase64(importFiles.userdata))
      : ''
    const settings_b64 =
      importFiles.settings && previewData.value?.save_preview?.gamesave_kind !== 'bundle'
        ? cachedB64.settings || (await fileToBase64(importFiles.settings))
        : ''
    await adminApi.importSave({
      gamesave_b64,
      userdata_b64,
      settings_b64,
      source_object_id:
        previewData.value?.save_preview?.gamesave_kind === 'bundle'
          ? ''
          : importForm.source_object_id.trim(),
      display_name: importForm.display_name.trim(),
      mode: importForm.mode,
      target_object_id: importForm.target_object_id,
      activate: importForm.activate,
    })
    importVisible.value = false
    await store.refreshCore()
    void store.refreshMetadata(true).catch(() => undefined)
    ElMessage.success('存档导入成功')
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    submitting.value = false
  }
}

async function handleExport(row: SaveSummary) {
  try {
    const bundle = await adminApi.exportSave(row.object_id)
    const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `rotaeno_save_${row.short_id}_${row.object_id}.json`
    link.click()
    URL.revokeObjectURL(url)
    ElMessage.success('已导出存档 JSON')
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

async function handleDelete(row: SaveSummary) {
  try {
    await adminApi.deleteSave(row.object_id)
    await store.refreshCore()
    ElMessage.success('已删除存档')
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}
</script>

<style scoped>
.user-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.user-name {
  font-weight: 600;
  font-size: 14px;
}

.row-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.sub-text {
  font-size: 12px;
  color: var(--rotaeno-muted);
}

.form-hint {
  font-size: 12px;
  color: var(--rotaeno-muted);
  margin-left: 8px;
  line-height: 1.4;
}

.wizard-steps {
  margin-bottom: 16px;
}

.wizard-guide-alert {
  margin-bottom: 14px;
}

.wizard-guide-body {
  font-size: 12px;
  line-height: 1.55;
  margin-top: 3px;
}

.warn-note {
  margin-top: 4px;
  color: #b97c2d;
  font-weight: 500;
}

.wizard-drag-upload {
  width: 100%;
}

.wizard-drag-upload :deep(.el-upload-dragger) {
  padding: 20px 14px;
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

.preview-loading-box {
  margin-top: 12px;
  padding: 18px 14px;
  border: 1px dashed var(--rotaeno-border);
  border-radius: 8px;
  text-align: center;
  font-size: 12.5px;
  color: var(--rotaeno-muted);
}

.locator-card {
  margin-top: 14px;
  padding: 14px 16px;
  border: 1px solid var(--el-color-success-light-5);
  background: var(--el-color-success-light-9);
  border-radius: 10px;
}

.locator-card-header {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.locator-player-name {
  font-size: 14px;
  color: var(--rotaeno-text);
}

.locator-oid-row {
  margin-top: 6px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}

.locator-oid {
  font-size: 12px;
  color: var(--rotaeno-text);
}

.locator-filename-box {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--el-color-success-light-5);
}

.locator-filename-label {
  font-size: 12px;
  color: var(--rotaeno-text);
  margin-bottom: 6px;
}

.locator-filename-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.locator-filename-code {
  font-size: 12px;
  padding: 5px 8px;
  border-radius: 6px;
  background: #ffffff;
  border: 1px solid var(--el-color-success-light-5);
  color: var(--rotaeno-text);
  word-break: break-all;
}

.target-reminder-alert {
  margin-bottom: 12px;
}

.reminder-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  width: 100%;
}

.reminder-filename-code {
  font-size: 11.5px;
  padding: 2px 6px;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.85);
  word-break: break-all;
}

.save-preview-card {
  margin-top: 12px;
  padding: 12px 14px;
  border: 1px solid var(--el-color-success-light-5);
  background: var(--el-color-success-light-9);
  border-radius: 8px;
}

.save-preview-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.save-preview-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(105px, 1fr));
  gap: 10px;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--el-color-success-light-5);
}

.preview-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.preview-metric strong {
  font-size: 13.5px;
  color: var(--rotaeno-text);
}

.settings-attach-summary {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px dashed var(--el-color-success-light-5);
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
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

.wizard-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  width: 100%;
}

.footer-right-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
</style>
