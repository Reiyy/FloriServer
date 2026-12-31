<template>
  <div v-loading="loading">
    <div class="page-header">
      <div>
        <h2 class="page-title">密钥表与系统</h2>
        <p class="page-subtitle">维护本地曲包密钥数据表、ProxyPin 请求重写配置、多存档会话策略与服务端基础参数。</p>
      </div>
      <div class="header-actions" v-if="activeTab === 'packs'">
        <el-button @click="$router.push('/save/packs')">前往当前存档曲包管理</el-button>
      </div>
    </div>

    <div class="card-panel">
      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <el-tab-pane :label="`曲包密钥数据表 (${serverPacksCount})`" name="packs">
          <ServerPackPoolPanel :packs-overview="packsOverview" @refresh="loadAll" />
        </el-tab-pane>

        <el-tab-pane label="ProxyPin 重写配置" name="proxypin" lazy>
          <ProxyPinRewriteTool />
        </el-tab-pane>

        <el-tab-pane label="系统设置与调试" name="settings" lazy>
          <SystemSettingsPanel :all-configs="allConfigs" @refresh="loadAll" />
        </el-tab-pane>
      </el-tabs>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { adminApi, type PacksOverview } from '@/api/admin'
import ServerPackPoolPanel from '@/components/system/ServerPackPoolPanel.vue'
import ProxyPinRewriteTool from '@/components/system/ProxyPinRewriteTool.vue'
import SystemSettingsPanel from '@/components/system/SystemSettingsPanel.vue'
import { useAdminStore } from '@/stores/adminStore'

const route = useRoute()
const router = useRouter()
const store = useAdminStore()

const loading = ref(false)
type SystemTab = 'packs' | 'proxypin' | 'settings'
function resolveTab(raw: unknown): SystemTab {
  if (raw === 'settings') return 'settings'
  if (raw === 'proxypin') return 'proxypin'
  return 'packs'
}

const activeTab = ref<SystemTab>(resolveTab(route.query.tab))

const packsOverview = ref<PacksOverview | null>(null)
const allConfigs = ref<Record<string, unknown>>({})

const serverPacksCount = computed(
  () => (packsOverview.value?.items || []).filter((item) => item.in_server_catalog).length,
)

function onTabChange(tab: string | number) {
  const next = resolveTab(String(tab))
  if (route.query.tab !== next) {
    router.replace({ path: '/server/system', query: { tab: next } })
  }
}

async function loadAll() {
  loading.value = true
  try {
    const [, pk, cfgs] = await Promise.all([
      store.refreshCore(),
      adminApi.listPacks(),
      adminApi.listConfigs(),
    ])
    packsOverview.value = pk
    allConfigs.value = cfgs
  } catch (err) {
    ElMessage.error((err as Error).message)
  } finally {
    loading.value = false
  }
}

watch(
  () => route.query.tab,
  (val) => {
    const next = resolveTab(val)
    if (activeTab.value !== next) activeTab.value = next
  },
)

watch(
  () => store.refreshTick,
  () => {
    loadAll()
  },
)

onMounted(() => {
  loadAll()
})
</script>
