import { createRouter, createWebHashHistory } from 'vue-router'
import { useAdminStore } from '@/stores/adminStore'
import SavesView from '@/views/SavesView.vue'

function sanitizeRedirect(raw: unknown): string {
  if (typeof raw === 'string' && raw.startsWith('/') && !raw.startsWith('//') && !raw.startsWith('/login')) {
    return raw
  }
  return '/saves'
}

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', redirect: '/saves' },
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true, title: '登录' },
    },
    {
      path: '/saves',
      name: 'saves',
      component: SavesView,
      meta: { scope: 'entry', title: '存档管理' },
    },
    {
      path: '/save/profile',
      name: 'save-profile',
      component: () => import('@/views/PlayerInfoView.vue'),
      meta: { scope: 'save', title: '玩家资料与装扮' },
    },
    {
      path: '/save/packs',
      name: 'save-packs',
      component: () => import('@/views/SavePacksView.vue'),
      meta: { scope: 'save', title: '存档曲包管理' },
    },
    {
      path: '/save/events',
      name: 'save-events',
      component: () => import('@/views/SaveEventsView.vue'),
      meta: { scope: 'save', title: '赛季与活动进度' },
    },
    {
      path: '/server/liveops',
      name: 'server-liveops',
      component: () => import('@/views/ServerLiveOpsView.vue'),
      meta: { scope: 'server', title: '活动与商店运营' },
    },
    {
      path: '/server/notices',
      name: 'server-notices',
      component: () => import('@/views/ServerNoticesView.vue'),
      meta: { scope: 'server', title: '公告与兑换码' },
    },
    {
      path: '/server/system',
      name: 'server-system',
      component: () => import('@/views/ServerSystemView.vue'),
      meta: { scope: 'server', title: '密钥表与系统' },
    },
    // Backward-compatible route redirects
    { path: '/player', redirect: '/save/profile' },
    { path: '/packs', redirect: '/save/packs' },
    { path: '/events', redirect: '/server/liveops' },
    { path: '/server/events', redirect: '/server/liveops' },
    { path: '/server/catalog', redirect: '/server/liveops?tab=promos' },
    { path: '/server/operations', redirect: '/server/notices' },
  ],
})

router.beforeEach(async (to) => {
  const title = to.meta?.title ? `${String(to.meta.title)} · FloriServer` : 'FloriServer · 本地服务端控制台'
  document.title = title

  const store = useAdminStore()
  const isAuthed = await store.ensureAuthChecked()

  if (to.meta?.public) {
    return isAuthed ? sanitizeRedirect(to.query.redirect) : true
  }

  if (!isAuthed) {
    const redirect = to.fullPath && to.fullPath !== '/' && to.fullPath !== '/saves' ? to.fullPath : undefined
    return {
      path: '/login',
      query: redirect ? { redirect } : undefined,
    }
  }

  return true
})

export default router
