<template>
  <div v-loading="loadingDefaults">
    <div class="sub-card" style="margin-bottom: 16px">
      <div class="sub-card-head">
        <div>
          <div class="sub-card-title">生成 ProxyPin 请求重写配置</div>
          <div class="sub-card-desc">
            读取服务端模板文件
            <code class="mono inline-code">tools/{{ defaults?.filename || 'proxypin-rewrites.config' }}</code>，
            将其中所有重定向规则的 IP 与端口替换为你填写的地址，生成可直接导入 ProxyPin 的配置文件。
          </div>
        </div>
        <el-tag
          v-if="defaults"
          size="small"
          :type="defaults.template_available ? 'success' : 'danger'"
          effect="light"
        >
          {{
            defaults.template_available
              ? `模板已就绪 · ${defaults.rules_count} 条规则`
              : '未找到模板文件'
          }}
        </el-tag>
      </div>

      <el-alert
        v-if="defaults && !defaults.template_available"
        type="error"
        :closable="false"
        show-icon
        title="未检测到模板文件 tools/proxypin-rewrites.config，请确认该文件存在于服务端目录。"
        style="margin-bottom: 14px"
      />

      <el-form label-width="110px" size="default" class="rewrite-form" @submit.prevent="handleGenerate">
        <el-form-item label="服务端 IP">
          <div class="ip-input-group">
            <el-input
              v-model="serverIp"
              class="mono ip-input"
              placeholder="例如 192.168.1.100 或 127.0.0.1"
              clearable
              @keyup.enter="handleGenerate"
            />
            <div v-if="quickHosts.length > 0" class="quick-hosts">
              <span class="muted-txt">快捷填入：</span>
              <el-tag
                v-for="ip in quickHosts"
                :key="ip"
                size="small"
                :type="serverIp.trim() === ip ? 'primary' : 'info'"
                :effect="serverIp.trim() === ip ? 'dark' : 'plain'"
                class="quick-host-tag mono"
                @click="serverIp = ip"
              >
                {{ ip }}
              </el-tag>
            </div>
          </div>
        </el-form-item>

        <el-form-item label="服务端口">
          <div class="inline-row">
            <el-input-number v-model="port" :min="1" :max="65535" :controls="true" />
            <span v-if="defaults?.template_host" class="muted-txt">
              模板原目标：<span class="mono">{{ defaults.template_host }}:{{ defaults.template_port ?? 8080 }}</span>
            </span>
          </div>
        </el-form-item>

        <el-form-item>
          <div class="inline-row">
            <el-button
              type="primary"
              :loading="generating"
              :disabled="!defaults?.template_available"
              @click="handleGenerate"
            >
              生成配置
            </el-button>
            <el-button
              type="success"
              plain
              :loading="downloading"
              :disabled="!defaults?.template_available"
              @click="handleDownload"
            >
              下载配置文件
            </el-button>
            <el-button :disabled="!result" @click="handleCopy">复制 JSON</el-button>
          </div>
        </el-form-item>
      </el-form>
    </div>

    <div v-if="result" class="sub-card">
      <div class="sub-card-head">
        <div>
          <div class="sub-card-title">生成结果</div>
          <div class="sub-card-desc">
            已替换 <strong class="mono">{{ result.replaced_count }}</strong> 条重定向规则，目标地址为
            <code class="mono inline-code">http://{{ formattedTargetHost }}:{{ result.port }}/*</code>
          </div>
        </div>
        <div class="inline-row">
          <el-switch
            v-model="prettyPreview"
            active-text="格式化预览"
            inactive-text="原始单行"
            size="small"
          />
        </div>
      </div>

      <el-input
        :model-value="previewText"
        type="textarea"
        :rows="prettyPreview ? 12 : 5"
        readonly
        class="mono"
      />

      <el-collapse style="margin-top: 12px">
        <el-collapse-item :title="`规则明细预览 (${ruleRows.length} 条)`" name="rules">
          <el-table :data="ruleRows" stripe size="small" style="width: 100%">
            <el-table-column label="规则名称" prop="name" min-width="180" />
            <el-table-column label="匹配源地址" min-width="240" show-overflow-tooltip>
              <template #default="{ row }">
                <span class="mono">{{ row.url }}</span>
              </template>
            </el-table-column>
            <el-table-column label="重写目标地址" min-width="240" show-overflow-tooltip>
              <template #default="{ row }">
                <span class="mono target-url">{{ row.redirectUrl }}</span>
              </template>
            </el-table-column>
          </el-table>
        </el-collapse-item>
      </el-collapse>

      <div class="usage-tip">
        <strong>导入方法：</strong>下载 <span class="mono">{{ result.filename }}</span> 后，打开 ProxyPin →
        <strong>请求重写</strong> → <strong>导入</strong>，选择该文件即可。
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  adminApi,
  type ProxyPinRewriteDefaults,
  type ProxyPinRewriteResult,
} from '@/api/admin'

const loadingDefaults = ref(false)
const generating = ref(false)
const downloading = ref(false)
const prettyPreview = ref(false)

const defaults = ref<ProxyPinRewriteDefaults | null>(null)
const serverIp = ref('')
const port = ref(8080)
const result = ref<ProxyPinRewriteResult | null>(null)

const quickHosts = computed(() => {
  const list: string[] = []
  for (const ip of defaults.value?.lan_ips || []) {
    if (ip && !list.includes(ip)) list.push(ip)
  }
  if (!list.includes('127.0.0.1')) {
    list.push('127.0.0.1')
  }
  return list
})

const formattedTargetHost = computed(() => {
  if (!result.value) return ''
  const host = result.value.server_ip
  return host.includes(':') && !host.startsWith('[') ? `[${host}]` : host
})

const previewText = computed(() => {
  if (!result.value) return ''
  if (prettyPreview.value) {
    return JSON.stringify(result.value.rules, null, 2)
  }
  return result.value.content
})

const ruleRows = computed(() => {
  if (!result.value) return []
  return result.value.rules.map((rule) => ({
    name: rule.name,
    url: rule.url,
    redirectUrl: rule.items?.[0]?.values?.redirectUrl || '',
  }))
})

async function loadDefaults() {
  loadingDefaults.value = true
  try {
    const info = await adminApi.getProxyPinRewriteDefaults()
    defaults.value = info
    if (!serverIp.value) {
      serverIp.value = info.suggested_host || ''
    }
    if (info.active_port) {
      port.value = info.active_port
    }
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    loadingDefaults.value = false
  }
}

async function generateConfig(): Promise<ProxyPinRewriteResult | null> {
  const trimmedIp = serverIp.value.trim()
  if (!trimmedIp) {
    ElMessage.warning('请先填写服务端 IP')
    return null
  }
  const res = await adminApi.generateProxyPinRewrite({
    server_ip: trimmedIp,
    port: port.value,
  })
  result.value = res
  serverIp.value = res.server_ip
  port.value = res.port
  return res
}

async function handleGenerate() {
  generating.value = true
  try {
    const res = await generateConfig()
    if (res) {
      ElMessage.success(`已生成 ${res.filename}（替换 ${res.replaced_count} 条规则）`)
    }
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    generating.value = false
  }
}

function triggerDownload(filename: string, content: string) {
  const blob = new Blob([content], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}

async function handleDownload() {
  downloading.value = true
  try {
    const trimmedIp = serverIp.value.trim()
    const canReuse =
      result.value &&
      result.value.server_ip === trimmedIp &&
      result.value.port === port.value
    const target = canReuse ? result.value : await generateConfig()
    if (target) {
      triggerDownload(target.filename, target.content)
      ElMessage.success(`已开始下载 ${target.filename}`)
    }
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    downloading.value = false
  }
}

async function handleCopy() {
  if (!result.value) return
  try {
    await navigator.clipboard.writeText(result.value.content)
    ElMessage.success('已复制配置内容到剪贴板')
  } catch {
    ElMessage.warning('当前浏览器不支持自动复制，请手动从文本框复制')
  }
}

onMounted(() => {
  void loadDefaults()
})
</script>

<style scoped>
.rewrite-form {
  max-width: 680px;
}

.ip-input-group {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ip-input {
  max-width: 360px;
}

.quick-hosts {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.quick-host-tag {
  cursor: pointer;
  user-select: none;
}

.inline-code {
  background: var(--rotaeno-primary-soft);
  color: var(--rotaeno-primary-dark);
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 11.5px;
}

.target-url {
  color: var(--rotaeno-primary-dark);
}

.usage-tip {
  margin-top: 12px;
  padding: 10px 12px;
  border: 1px solid var(--rotaeno-border);
  border-radius: 8px;
  font-size: 12.5px;
  color: var(--rotaeno-muted);
  line-height: 1.5;
}
</style>
