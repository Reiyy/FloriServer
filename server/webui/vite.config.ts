import { existsSync, readFileSync } from 'fs'
import { resolve } from 'path'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

function resolveDevApiTarget(): string {
  if (process.env.VITE_API_TARGET) return process.env.VITE_API_TARGET
  try {
    const cfgPath = resolve(__dirname, '../config.json')
    if (existsSync(cfgPath)) {
      const cfg = JSON.parse(readFileSync(cfgPath, 'utf-8')) as { host?: string; port?: number }
      const port = Number(cfg.port) || 8080
      const rawHost = String(cfg.host || '').trim()
      const host = !rawHost || rawHost === '0.0.0.0' || rawHost === '::' ? '127.0.0.1' : rawHost
      return `http://${host}:${port}`
    }
  } catch {
    // Ignore malformed local config and fall back to default
  }
  return 'http://127.0.0.1:8080'
}

const devApiTarget = resolveDevApiTarget()

export default defineConfig({
  base: '/admin/',
  plugins: [vue()],
  resolve: {
    alias: {
      '@': resolve(__dirname, 'src'),
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/admin/api': {
        target: devApiTarget,
        changeOrigin: true,
      },
      '/admin/icons': {
        target: devApiTarget,
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: resolve(__dirname, '../app/static/webui'),
    emptyOutDir: true,
    rollupOptions: {
      output: {
        manualChunks(id) {
          const normalized = id.replace(/\\/g, '/')
          if (!normalized.includes('/node_modules/')) return
          if (normalized.includes('/element-plus/') || normalized.includes('/@element-plus/')) {
            return 'vendor-element'
          }
          if (
            normalized.includes('/node_modules/vue/') ||
            normalized.includes('/node_modules/@vue/') ||
            normalized.includes('/node_modules/vue-router/') ||
            normalized.includes('/node_modules/pinia/')
          ) {
            return 'vendor-vue'
          }
          return 'vendor'
        },
      },
    },
  },
})
