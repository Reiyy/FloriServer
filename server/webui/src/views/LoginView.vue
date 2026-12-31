<template>
  <div class="login-page" :style="pageBgStyle">
    <div class="login-scrim" aria-hidden="true" />

    <main class="login-stage">
      <section class="glass-card" aria-label="FloriServer 管理控制台登录">
        <div class="card-main">
          <div class="brand-header">
            <img :src="appIconUrl" alt="FloriServer" class="brand-badge" />
            <div class="brand-copy">
              <h1 class="project-name">FloriServer</h1>
            </div>
          </div>

          <form class="login-form" @submit.prevent="handleSubmit">
            <div class="field-label">访问密码</div>

            <el-input
              ref="passwordInputRef"
              v-model="password"
              type="password"
              size="large"
              show-password
              autocomplete="current-password"
              placeholder="请输入管理密码"
              class="glass-input"
              :disabled="submitting"
              @input="errorMessage = ''"
            >
              <template #prefix>
                <el-icon class="input-icon"><Lock /></el-icon>
              </template>
            </el-input>

            <transition name="fade-slide">
              <div v-if="errorMessage" class="login-error" role="alert">
                <el-icon><Warning /></el-icon>
                <span>{{ errorMessage }}</span>
              </div>
            </transition>

            <el-button
              type="primary"
              size="large"
              native-type="submit"
              class="login-submit-btn"
              :loading="submitting"
            >
              {{ submitting ? '正在验证...' : '进入控制台' }}
            </el-button>
          </form>
        </div>

        <div class="card-footer-hint">
          <span>密码可在服务端启动配置文件 <code class="mono">config.json</code> 中定义</span>
        </div>
      </section>
    </main>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { InputInstance } from 'element-plus'
import { useAdminStore } from '@/stores/adminStore'
import appIconUrl from '@/assets/app-icon.png'
import loginBgUrl from '@/assets/login-bg.jpeg'

const route = useRoute()
const router = useRouter()
const store = useAdminStore()

const password = ref('')
const submitting = ref(false)
const errorMessage = ref('')
const passwordInputRef = ref<InputInstance>()

const pageBgStyle = computed(() => ({
  backgroundImage: `url("${loginBgUrl}")`,
}))

function resolveSafeRedirect(): string {
  const raw = route.query.redirect
  if (typeof raw === 'string' && raw.startsWith('/') && !raw.startsWith('//') && !raw.startsWith('/login')) {
    return raw
  }
  return '/saves'
}

async function handleSubmit() {
  const candidate = password.value
  if (!candidate.trim()) {
    errorMessage.value = '请输入管理密码'
    passwordInputRef.value?.focus()
    return
  }

  submitting.value = true
  errorMessage.value = ''
  try {
    await store.login(candidate)
    await router.replace(resolveSafeRedirect())
  } catch (err) {
    errorMessage.value = (err as Error).message || '密码验证失败'
    passwordInputRef.value?.focus()
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  passwordInputRef.value?.focus()
})
</script>

<style scoped>
.login-page {
  position: relative;
  min-height: 100vh;
  min-height: 100dvh;
  width: 100%;
  background-color: #dcefe9;
  background-size: cover;
  background-position: 80% center;
  background-repeat: no-repeat;
  overflow: hidden;
  display: flex;
  align-items: stretch;
}

.login-scrim {
  position: absolute;
  inset: 0;
  background: linear-gradient(
    90deg,
    rgba(255, 255, 255, 0.16) 0%,
    rgba(255, 255, 255, 0.04) 40%,
    rgba(255, 255, 255, 0) 65%
  );
  pointer-events: none;
}

.login-stage {
  position: relative;
  z-index: 1;
  width: 100%;
  min-height: 100vh;
  min-height: 100dvh;
  padding: 0;
  display: flex;
  justify-content: flex-start;
  align-items: stretch;
}

.glass-card {
  width: calc(100% / 3);
  min-width: 340px;
  min-height: 100vh;
  min-height: 100dvh;
  padding: 40px clamp(28px, 4vw, 56px) 28px;
  border-radius: 0;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  background: rgba(255, 255, 255, 0.78);
  backdrop-filter: blur(22px) saturate(140%);
  -webkit-backdrop-filter: blur(22px) saturate(140%);
  border: none;
  border-right: 1px solid rgba(255, 255, 255, 0.85);
  box-shadow: 12px 0 36px rgba(24, 48, 40, 0.1);
  color: #1f3347;
}

.card-main {
  margin: auto;
  width: 100%;
  max-width: 420px;
  padding: 24px 0;
}

.brand-header {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-bottom: 28px;
}

.brand-badge {
  width: 48px;
  height: 48px;
  border-radius: 13px;
  object-fit: cover;
  flex: none;
  border: 1px solid rgba(255, 255, 255, 0.88);
  box-shadow: 0 8px 20px rgba(15, 23, 42, 0.12);
}

.brand-copy {
  min-width: 0;
}

.project-name {
  margin: 0;
  font-size: 28px;
  font-weight: 800;
  letter-spacing: -0.02em;
  line-height: 1.15;
  color: #1e354d;
  text-shadow: 0 1px 2px rgba(255, 255, 255, 0.55);
}

.login-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.field-label {
  font-size: 13px;
  font-weight: 600;
  color: #334155;
  margin-bottom: -4px;
}

.glass-input :deep(.el-input__wrapper) {
  background: rgba(255, 255, 255, 0.8);
  border: 1px solid rgba(15, 23, 42, 0.12);
  box-shadow: none !important;
  border-radius: 12px;
  padding: 4px 14px;
  height: 46px;
  transition: background-color 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;
}

.glass-input :deep(.el-input__wrapper:hover) {
  background: rgba(255, 255, 255, 0.94);
  border-color: rgba(85, 152, 204, 0.45);
}

.glass-input :deep(.el-input__wrapper.is-focus) {
  background: #ffffff;
  border-color: #5598cc;
  box-shadow: 0 0 0 3px rgba(85, 152, 204, 0.2) !important;
}

.glass-input :deep(.el-input__inner) {
  color: #21374d;
  font-size: 15px;
  caret-color: #4f92c8;
}

.glass-input :deep(.el-input__inner::placeholder) {
  color: #94a3b8;
}

.glass-input :deep(.el-input__suffix-inner),
.glass-input :deep(.el-input__icon),
.input-icon {
  color: #64748b;
}

.login-error {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 12px;
  border-radius: 10px;
  background: rgba(254, 226, 226, 0.9);
  border: 1px solid rgba(248, 113, 113, 0.55);
  color: #b91c1c;
  font-size: 12.5px;
  line-height: 1.4;
}

.login-submit-btn {
  width: 100%;
  height: 46px;
  margin-top: 4px;
  border: none;
  border-radius: 12px;
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0.03em;
  background: #5598cc;
  box-shadow: 0 4px 12px rgba(85, 152, 204, 0.25);
  transition: background-color 0.15s ease, transform 0.15s ease, box-shadow 0.2s ease;
}

.login-submit-btn:hover {
  background: #4686b8;
  box-shadow: 0 6px 16px rgba(85, 152, 204, 0.32);
}

.login-submit-btn:active {
  transform: translateY(1px);
}

.card-footer-hint {
  margin-top: 0;
  padding-top: 18px;
  border-top: 1px solid rgba(33, 55, 77, 0.09);
  font-size: 12px;
  color: #4b657d;
  text-align: center;
}

.card-footer-hint code {
  padding: 1px 6px;
  border-radius: 5px;
  background: rgba(85, 152, 204, 0.12);
  color: #3c78a8;
  font-size: 11.5px;
}

.fade-slide-enter-active,
.fade-slide-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}

.fade-slide-enter-from,
.fade-slide-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

@media (max-width: 768px) {
  .login-page {
    background-position: 82% center;
  }

  .login-stage {
    padding: 0;
  }

  .glass-card {
    width: 100%;
    min-width: 0;
    max-width: 100%;
    padding: 32px 24px 24px;
    border-right: none;
  }

  .project-name {
    font-size: 24px;
  }
}
</style>
