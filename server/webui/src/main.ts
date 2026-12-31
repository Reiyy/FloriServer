import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus, { ElMessage } from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import {
  ArrowDown,
  ArrowUp,
  Bell,
  Calendar,
  Check,
  Collection,
  CopyDocument,
  Delete,
  Download,
  Edit,
  FolderOpened,
  Key,
  Lock,
  Menu,
  MoreFilled,
  Plus,
  QuestionFilled,
  Refresh,
  Search,
  Setting,
  Shop,
  SwitchButton,
  Ticket,
  Timer,
  Top,
  Upload,
  User,
  Warning,
} from '@element-plus/icons-vue'

import App from './App.vue'
import { setUnauthorizedHandler } from './api/admin'
import router from './router'
import { useAdminStore } from './stores/adminStore'
import './styles/main.css'

const app = createApp(App)

const usedIcons = {
  ArrowDown,
  ArrowUp,
  Bell,
  Calendar,
  Check,
  Collection,
  CopyDocument,
  Delete,
  Download,
  Edit,
  FolderOpened,
  Key,
  Lock,
  Menu,
  MoreFilled,
  Plus,
  QuestionFilled,
  Refresh,
  Search,
  Setting,
  Shop,
  SwitchButton,
  Ticket,
  Timer,
  Top,
  Upload,
  User,
  Warning,
}

for (const [key, component] of Object.entries(usedIcons)) {
  app.component(key, component)
}

const pinia = createPinia()
app.use(pinia)
app.use(router)
app.use(ElementPlus, { locale: zhCn })

let lastAuthNoticeAt = 0
setUnauthorizedHandler(() => {
  const store = useAdminStore(pinia)
  const wasAuthed = store.authenticated
  store.handleUnauthorized()
  const curRoute = router.currentRoute.value
  if (curRoute.path !== '/login') {
    if (wasAuthed && Date.now() - lastAuthNoticeAt > 2000) {
      lastAuthNoticeAt = Date.now()
      ElMessage.warning('登录状态已失效，请重新输入管理密码')
    }
    const redirect = curRoute.fullPath && curRoute.fullPath !== '/' && curRoute.fullPath !== '/saves'
      ? curRoute.fullPath
      : undefined
    void router.replace({
      path: '/login',
      query: redirect ? { redirect } : undefined,
    })
  }
})

app.mount('#app')
