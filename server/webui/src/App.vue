<template>
  <router-view v-if="isLoginRoute" />

  <el-container v-else-if="store.authChecked && store.authenticated" class="layout-root">
    <el-aside width="232px" class="sidebar desktop-only">
      <div class="brand">
        <img :src="appIconUrl" alt="FloriServer" class="brand-logo" />
        <div>
          <div class="brand-title">FloriServer</div>
          <div class="brand-sub">本地服务端控制台</div>
        </div>
      </div>

      <el-menu :default-active="activeMenu" class="nav-menu" router>
        <el-menu-item index="/saves">
          <el-icon><FolderOpened /></el-icon>
          <span>存档管理</span>
        </el-menu-item>

        <div class="nav-group-label">当前激活存档</div>
        <el-menu-item index="/save/profile">
          <el-icon><User /></el-icon>
          <span>玩家资料与装扮</span>
        </el-menu-item>
        <el-menu-item index="/save/packs">
          <el-icon><Collection /></el-icon>
          <span>存档曲包管理</span>
        </el-menu-item>
        <el-menu-item index="/save/events">
          <el-icon><Calendar /></el-icon>
          <span>赛季与活动进度</span>
        </el-menu-item>

        <div class="nav-group-label">服务端全局</div>
        <el-menu-item index="/server/liveops">
          <el-icon><Timer /></el-icon>
          <span>活动与商店运营</span>
        </el-menu-item>
        <el-menu-item index="/server/notices">
          <el-icon><Bell /></el-icon>
          <span>公告与兑换码</span>
        </el-menu-item>
        <el-menu-item index="/server/system">
          <el-icon><Setting /></el-icon>
          <span>密钥表与系统</span>
        </el-menu-item>
      </el-menu>

      <div class="sidebar-footer">
        <div class="footer-row">
          <span>连接状态</span>
          <el-tag size="small" :type="store.connectionOk ? 'success' : 'danger'" effect="dark">
            {{ store.connectionOk ? '在线' : '离线' }}
          </el-tag>
        </div>
        <div class="footer-row" v-if="store.systemInfo">
          <span>存档数量</span>
          <span class="mono">{{ store.saves.length }}</span>
        </div>
        <div class="footer-row" v-if="store.systemInfo?.server_version">
          <span>服务端版本</span>
          <span class="mono">v{{ store.systemInfo.server_version }}</span>
        </div>
        <el-button class="help-entry-btn" size="small" plain @click="helpOpen = true">
          <el-icon><QuestionFilled /></el-icon>
          <span>使用指南</span>
        </el-button>
        <el-button class="help-entry-btn logout-entry-btn" size="small" plain @click="handleLogout">
          <el-icon><SwitchButton /></el-icon>
          <span>退出登录</span>
        </el-button>
      </div>
    </el-aside>

    <el-drawer v-model="mobileNavOpen" direction="ltr" size="250px" :with-header="false" class="mobile-nav-drawer">
      <div class="drawer-nav-wrap">
        <div class="brand">
          <img :src="appIconUrl" alt="FloriServer" class="brand-logo" />
          <div>
            <div class="brand-title">FloriServer</div>
            <div class="brand-sub">本地服务端控制台</div>
          </div>
        </div>
        <el-menu :default-active="activeMenu" class="nav-menu" router @select="mobileNavOpen = false">
          <el-menu-item index="/saves">
            <el-icon><FolderOpened /></el-icon>
            <span>存档管理</span>
          </el-menu-item>
          <div class="nav-group-label">当前激活存档</div>
          <el-menu-item index="/save/profile">
            <el-icon><User /></el-icon>
            <span>玩家资料与装扮</span>
          </el-menu-item>
          <el-menu-item index="/save/packs">
            <el-icon><Collection /></el-icon>
            <span>存档曲包授权</span>
          </el-menu-item>
          <el-menu-item index="/save/events">
            <el-icon><Calendar /></el-icon>
            <span>赛季与活动进度</span>
          </el-menu-item>
          <div class="nav-group-label">服务端全局</div>
          <el-menu-item index="/server/liveops">
            <el-icon><Timer /></el-icon>
            <span>活动与商店运营</span>
          </el-menu-item>
          <el-menu-item index="/server/notices">
            <el-icon><Bell /></el-icon>
            <span>公告与兑换码</span>
          </el-menu-item>
          <el-menu-item index="/server/system">
            <el-icon><Setting /></el-icon>
            <span>曲库密钥与系统</span>
          </el-menu-item>
        </el-menu>
        <div class="sidebar-footer">
          <div class="footer-row" v-if="store.systemInfo?.server_version">
            <span>服务端版本</span>
            <span class="mono">v{{ store.systemInfo.server_version }}</span>
          </div>
          <el-button
            class="help-entry-btn"
            size="small"
            plain
            @click="() => { mobileNavOpen = false; helpOpen = true }"
          >
            <el-icon><QuestionFilled /></el-icon>
            <span>使用指南</span>
          </el-button>
          <el-button
            class="help-entry-btn logout-entry-btn"
            size="small"
            plain
            @click="() => { mobileNavOpen = false; handleLogout() }"
          >
            <el-icon><SwitchButton /></el-icon>
            <span>退出登录</span>
          </el-button>
        </div>
      </div>
    </el-drawer>

    <el-container class="main-shell">
      <el-header height="auto" class="topbar">
        <div class="topbar-left">
          <el-button class="mobile-menu-btn" size="small" plain @click="mobileNavOpen = true">
            <el-icon><Menu /></el-icon>
          </el-button>

          <template v-if="pageScope === 'server'">
            <el-tag type="primary" effect="dark" round>服务端全局</el-tag>
            <span class="scope-hint">修改对全部存档生效</span>
          </template>

          <template v-else-if="store.activeSave">
            <el-tag type="success" effect="dark" round>当前激活存档</el-tag>
            <span class="active-name">{{ store.activeSave.display_name }}</span>
            <span class="active-meta mono">ID: {{ formatSaveId(store.activeSave.short_id) }}</span>
          </template>

          <el-tag v-else type="warning">暂无激活存档</el-tag>

          <el-tag
            v-if="store.healthInfo && store.healthInfo.virtual_clock.mode !== 'realtime'"
            :type="clockModeTagType"
            effect="plain"
            style="cursor: pointer"
            @click="$router.push('/server/liveops')"
          >
            虚拟时钟：{{ clockModeLabel }}
          </el-tag>
        </div>

        <div class="topbar-actions">
          <el-select
            v-model="selectedSaveId"
            placeholder="切换激活存档"
            size="small"
            style="width: 205px"
            @change="onQuickSwitch"
          >
            <el-option
              v-for="s in store.saves"
              :key="s.object_id"
              :label="`${s.display_name} (${formatSaveId(s.short_id)})`"
              :value="s.object_id"
            />
          </el-select>
          <el-button size="small" :loading="store.loading" @click="reloadAll">
            <el-icon><Refresh /></el-icon>
            <span>刷新</span>
          </el-button>
        </div>
      </el-header>

      <el-main class="main-body">
        <router-view />
      </el-main>
    </el-container>

    <el-drawer v-model="helpOpen" title="控制台使用指南" size="460px">
      <div class="help-content">
        <section class="help-sec">
          <h4>1. 手机端文件提取路径</h4>
          <p class="help-p">安卓根目录：<code class="mono">/sdcard/Android/data/&lt;包名&gt;/files/</code></p>
          <ul class="help-ul">
            <li><strong>官服包名：</strong><code class="mono">com.xd.rotaeno.tapcn</code></li>
            <li><strong>共存版包名：</strong><code class="mono">com.xd.rotaeno.tapcnlocal</code></li>
            <li><strong>曲包密钥缓存 (Settings)：</strong><code class="mono">a5c8fd3f090460f36640d4189b452a73cf47d14de7cd4a4648867d3248662956</code>（官服购入新曲包后联网进一次大厅即可生成）</li>
            <li><strong>账号辅助文件 (.userdata)：</strong><code class="mono">RotaenoLC/.userdata</code>（含源账号 ID，用于自动解密）</li>
            <li><strong>加密存档 (GameSave)：</strong>64 位十六进制文件名，导入时附带 <code class="mono">.userdata</code> 或 <code class="mono">Settings</code> 即可自动解密</li>
          </ul>
          <p class="help-note">若导入的是本控制台导出的 JSON 备份文件，直接选择导入即可，无需附加其他文件。</p>
        </section>

        <section class="help-sec">
          <h4>2. 虚拟时钟与活动说明</h4>
          <ul class="help-ul">
            <li>修改虚拟时钟（相对偏移或窗口循环）后，需<strong>重进一次游戏</strong>刷新大厅活动。</li>
            <li><strong>缺资源活动：</strong>{{ store.metadata?.game_version || '2.99.0' }} 客户端仅内置近期与复刻活动素材，缺资源活动默认隐藏，开启后大厅可能缺图。</li>
          </ul>
        </section>

        <section class="help-sec">
          <h4>3. 切换存档策略</h4>
          <ul class="help-ul">
            <li><strong>兼容模式（默认）：</strong>切换激活存档后，在游戏设置退出登录并重登即可拉取新存档。</li>
            <li><strong>强制接管：</strong>旧存档会话立即失效，促使游戏端自动重登到当前激活存档。</li>
          </ul>
        </section>

        <section class="help-sec">
          <h4>4. 完整文档位置</h4>
          <ul class="help-ul mono">
            <li>server/docs/WEBUI_GUIDE.md</li>
            <li>server/docs/EXTRACT_ITEM_KEYS.md</li>
          </ul>
        </section>
      </div>
    </el-drawer>
  </el-container>

  <div v-else class="auth-boot-screen">
    <div class="auth-boot-card">
      <img :src="appIconUrl" alt="FloriServer" class="brand-logo" />
      <span>正在检查登录状态...</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useAdminStore } from '@/stores/adminStore'
import { formatSaveId } from '@/utils/save'
import appIconUrl from '@/assets/app-icon.png'

const route = useRoute()
const router = useRouter()
const store = useAdminStore()
const mobileNavOpen = ref(false)
const helpOpen = ref(false)
const selectedSaveId = ref<string>('')
const initializedForSession = ref(false)

const isLoginRoute = computed(() => Boolean(route.meta.public))
const activeMenu = computed(() => route.path)
const pageScope = computed(() => String(route.meta.scope || 'entry'))

watch(
  () => store.activeSaveId,
  (val) => {
    selectedSaveId.value = val || ''
  },
  { immediate: true },
)

const clockModeLabel = computed(() => {
  const mode = store.healthInfo?.virtual_clock.mode
  if (mode === 'offset') return '相对偏移'
  if (mode === 'loop') return '窗口循环'
  return '实时同步'
})

const clockModeTagType = computed<'success' | 'primary' | 'warning'>(() => {
  const mode = store.healthInfo?.virtual_clock.mode
  if (mode === 'loop') return 'primary'
  if (mode === 'offset') return 'warning'
  return 'success'
})

async function reloadAll() {
  try {
    await store.reloadPageAndCore()
    ElMessage.success('已刷新')
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}

async function onQuickSwitch(objectId: string) {
  const prevId = store.activeSaveId || ''
  if (!objectId || objectId === prevId) return
  if (store.hasUnsavedChanges) {
    const label = store.unsavedSourceLabel || '当前页面'
    try {
      await ElMessageBox.confirm(
        `「${label}」有未保存的修改，切换存档将放弃这些改动，确定切换吗？`,
        '未保存提醒',
        {
          type: 'warning',
          confirmButtonText: '放弃并切换',
          cancelButtonText: '取消',
        },
      )
      store.setUnsavedChanges(false)
    } catch {
      selectedSaveId.value = prevId
      return
    }
  }
  try {
    await store.activateSave(objectId)
    ElMessage.success('已切换当前激活存档')
  } catch (err) {
    selectedSaveId.value = prevId
    ElMessage.error((err as Error).message)
  }
}

async function handleLogout() {
  if (store.hasUnsavedChanges) {
    const label = store.unsavedSourceLabel || '当前页面'
    try {
      await ElMessageBox.confirm(
        `「${label}」有未保存的修改，退出登录将放弃这些改动，确定退出吗？`,
        '未保存提醒',
        {
          type: 'warning',
          confirmButtonText: '放弃并退出',
          cancelButtonText: '取消',
        },
      )
    } catch {
      return
    }
  }
  await store.logout()
  await router.replace('/login')
  ElMessage.success('已退出登录')
}

watch(
  () => store.authChecked && store.authenticated && !isLoginRoute.value,
  async (ready) => {
    if (!ready) {
      if (!store.authenticated) {
        initializedForSession.value = false
      }
      return
    }
    if (initializedForSession.value) return
    initializedForSession.value = true
    try {
      await store.initApp()
    } catch (err) {
      ElMessage.error((err as Error).message)
    }
  },
  { immediate: true },
)
</script>

<style scoped>
.layout-root {
  height: 100vh;
}

.sidebar {
  background: #eef5fc;
  color: #2c4660;
  display: flex;
  flex-direction: column;
  border-right: 1px solid #dce8f4;
}

.drawer-nav-wrap {
  height: 100%;
  background: #eef5fc;
  color: #2c4660;
  display: flex;
  flex-direction: column;
}

.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 18px 16px;
  border-bottom: 1px solid rgba(85, 152, 204, 0.14);
}

.brand-logo {
  width: 38px;
  height: 38px;
  border-radius: 10px;
  object-fit: cover;
  flex: none;
  border: 1px solid #ffffff;
  box-shadow: 0 2px 8px rgba(85, 152, 204, 0.14);
}

.brand-title {
  font-weight: 700;
  font-size: 15px;
  color: #1f3952;
}

.brand-sub {
  font-size: 12px;
  color: #5d7d99;
}

.nav-menu {
  flex: 1;
  overflow-y: auto;
  border-right: none;
  background: transparent;
  padding: 10px 8px;
}

.nav-group-label {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: #6f8fad;
  padding: 12px 12px 6px;
}

.nav-menu :deep(.el-menu-item) {
  color: #36526e;
  border-radius: 8px;
  margin-bottom: 4px;
  height: 40px;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.nav-menu :deep(.el-menu-item:hover) {
  background: rgba(85, 152, 204, 0.12);
  color: #244b70;
}

.nav-menu :deep(.el-menu-item.is-active) {
  background: #5598cc;
  color: #ffffff;
  font-weight: 600;
}

.sidebar-footer {
  padding: 14px 16px;
  border-top: 1px solid rgba(85, 152, 204, 0.14);
  font-size: 12px;
  color: #56728d;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.footer-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.help-entry-btn {
  margin-top: 2px;
  width: 100%;
  background: #ffffff;
  border-color: #d3e2ef;
  color: #36526e;
  border-radius: 8px;
}

.help-entry-btn:hover {
  background: #ffffff;
  border-color: #5598cc;
  color: #3c78a8;
}

.logout-entry-btn {
  margin-left: 0 !important;
}

.logout-entry-btn:hover {
  background: #fdf1f2;
  border-color: #f5b6bc;
  color: #c24b56;
}

.auth-boot-screen {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #ffffff;
  color: #36526e;
}

.auth-boot-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 20px;
  border-radius: 10px;
  background: #ffffff;
  border: 1px solid var(--rotaeno-border);
  font-size: 14px;
}

.main-shell {
  min-width: 0;
  height: 100vh;
  background: #ffffff;
}

.topbar {
  background: #ffffff;
  border-bottom: 1px solid var(--rotaeno-border);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  padding: 12px 20px;
  min-height: 60px;
  height: auto !important;
}

.topbar-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 13px;
}

.active-name {
  font-weight: 700;
  font-size: 15px;
  color: var(--rotaeno-text);
}

.active-meta {
  color: #436889;
  background: #eaf4fc;
  padding: 2px 8px;
  border-radius: 6px;
  font-size: 12px;
}

.scope-hint {
  font-size: 13px;
  color: var(--rotaeno-muted);
}

.topbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.main-body {
  padding: 20px;
  overflow-y: auto;
}

.mobile-menu-btn {
  display: none;
}

.help-content {
  display: flex;
  flex-direction: column;
  gap: 18px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--rotaeno-text);
}

.help-sec h4 {
  margin: 0 0 8px;
  font-size: 14px;
  font-weight: 700;
  color: var(--rotaeno-text);
}

.help-p {
  margin: 0 0 6px;
}

.help-ul {
  margin: 0;
  padding-left: 18px;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.help-ul code,
.help-p code {
  background: var(--rotaeno-primary-soft);
  color: var(--rotaeno-primary-dark);
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 11.5px;
  word-break: break-all;
}

.help-note {
  margin: 8px 0 0;
  padding: 8px 10px;
  background: var(--rotaeno-surface-soft);
  border: 1px solid var(--rotaeno-border);
  border-radius: 8px;
  color: var(--rotaeno-muted);
  font-size: 12px;
}

@media (max-width: 960px) {
  .desktop-only {
    display: none !important;
  }

  .mobile-menu-btn {
    display: inline-flex;
  }

  .main-body {
    padding: 14px;
  }
}
</style>
