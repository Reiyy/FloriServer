import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import {
  adminApi,
  type HealthOverview,
  type MetadataOverview,
  type SaveSummary,
  type SystemOverview,
} from '@/api/admin'
import { setActiveLevelCurve } from '@/utils/level'

export const useAdminStore = defineStore('admin', () => {
  const authenticated = ref(false)
  const authChecked = ref(false)
  const saves = ref<SaveSummary[]>([])
  const activeSaveId = ref<string | null>(null)
  const strictActiveSaveSession = ref(false)
  const metadata = ref<MetadataOverview | null>(null)
  const systemInfo = ref<SystemOverview | null>(null)
  const healthInfo = ref<HealthOverview | null>(null)
  const connectionOk = ref(true)
  const loading = ref(false)
  const metadataLoading = ref(false)
  const hasUnsavedChanges = ref(false)
  const unsavedSourceLabel = ref('')
  const refreshTick = ref(0)

  let authCheckInflight: Promise<boolean> | null = null
  let metadataInflight: Promise<void> | null = null
  let metadataSeq = 0

  const activeSave = computed<SaveSummary | null>(() => {
    return saves.value.find((s) => s.object_id === activeSaveId.value) ?? saves.value[0] ?? null
  })

  async function refreshSaves() {
    loading.value = true
    try {
      const res = await adminApi.listSaves()
      saves.value = res.items
      activeSaveId.value = res.active_save_id ?? res.items[0]?.object_id ?? null
      strictActiveSaveSession.value = res.strict_active_save_session
      connectionOk.value = true
    } catch (err) {
      connectionOk.value = false
      throw err
    } finally {
      loading.value = false
    }
  }

  async function refreshSystem() {
    systemInfo.value = await adminApi.getSystem()
  }

  async function refreshHealth() {
    try {
      healthInfo.value = await adminApi.getHealth()
      connectionOk.value = true
    } catch (err) {
      connectionOk.value = false
      throw err
    }
  }

  async function refreshMetadata(force = true): Promise<void> {
    if (!force && metadata.value) return
    if (!force && metadataInflight) return metadataInflight
    metadataLoading.value = true
    const seq = ++metadataSeq
    const task = (async () => {
      try {
        const meta = await adminApi.getMetadata()
        metadata.value = meta
        setActiveLevelCurve(meta.level_curve)
      } finally {
        if (seq === metadataSeq) {
          metadataLoading.value = false
          metadataInflight = null
        }
      }
    })()
    metadataInflight = task
    return task
  }

  async function ensureMetadata(): Promise<void> {
    return refreshMetadata(false)
  }

  async function refreshCore(options?: { includeMetadata?: boolean }) {
    const tasks: Promise<unknown>[] = [refreshSaves(), refreshSystem(), refreshHealth()]
    if (options?.includeMetadata) {
      tasks.push(refreshMetadata(true))
    }
    const results = await Promise.allSettled(tasks)
    const firstRejected = results.find((r): r is PromiseRejectedResult => r.status === 'rejected')
    if (firstRejected) {
      throw firstRejected.reason
    }
  }

  async function reloadPageAndCore() {
    await refreshCore({ includeMetadata: true })
    refreshTick.value += 1
  }

  async function initApp() {
    void ensureMetadata().catch(() => undefined)
    await refreshCore({ includeMetadata: false })
  }

  async function activateSave(objectId: string) {
    await adminApi.activateSave(objectId)
    await refreshCore({ includeMetadata: false })
  }

  async function setStrictSessionMode(enabled: boolean) {
    const res = await adminApi.updateSaveSettings(enabled)
    strictActiveSaveSession.value = res.strict_active_save_session
  }

  function clearSessionState() {
    authenticated.value = false
    saves.value = []
    activeSaveId.value = null
    strictActiveSaveSession.value = false
    metadata.value = null
    systemInfo.value = null
    healthInfo.value = null
    hasUnsavedChanges.value = false
    unsavedSourceLabel.value = ''
    metadataInflight = null
  }

  async function ensureAuthChecked(force = false): Promise<boolean> {
    if (!force && authChecked.value) return authenticated.value
    if (!force && authCheckInflight) return authCheckInflight
    const task = (async () => {
      try {
        const res = await adminApi.getAuthStatus()
        authenticated.value = Boolean(res.authenticated)
        connectionOk.value = true
      } catch {
        authenticated.value = false
        connectionOk.value = false
      } finally {
        authChecked.value = true
        authCheckInflight = null
      }
      return authenticated.value
    })()
    authCheckInflight = task
    return task
  }

  async function login(password: string): Promise<void> {
    await adminApi.login(password)
    authenticated.value = true
    authChecked.value = true
    connectionOk.value = true
  }

  async function logout(): Promise<void> {
    try {
      await adminApi.logout()
    } catch {
      // Clear local session regardless of network errors
    } finally {
      authChecked.value = true
      clearSessionState()
    }
  }

  function handleUnauthorized() {
    authChecked.value = true
    clearSessionState()
  }

  function setUnsavedChanges(dirty: boolean, label = '') {
    hasUnsavedChanges.value = dirty
    unsavedSourceLabel.value = dirty ? label : ''
  }

  return {
    authenticated,
    authChecked,
    saves,
    activeSaveId,
    activeSave,
    strictActiveSaveSession,
    metadata,
    systemInfo,
    healthInfo,
    connectionOk,
    loading,
    metadataLoading,
    hasUnsavedChanges,
    unsavedSourceLabel,
    refreshTick,
    ensureAuthChecked,
    login,
    logout,
    handleUnauthorized,
    refreshCore,
    reloadPageAndCore,
    initApp,
    refreshSaves,
    refreshSystem,
    refreshHealth,
    refreshMetadata,
    ensureMetadata,
    activateSave,
    setStrictSessionMode,
    setUnsavedChanges,
  }
})
