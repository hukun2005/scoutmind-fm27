import { fileURLToPath, URL } from 'node:url'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

/**
 * Dev server proxies `/api` to the local FastAPI backend so the browser never
 * issues cross-origin requests. The proxy keeps the original path, meaning
 * `/api/v1/players` arrives at the backend unchanged.
 */
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  // 预打包体积较大的依赖，避免开发服务器在首批页面加载时才做依赖优化并触发整页重载
  // （整页重载会清空页面内状态，曾导致 e2e 在冷缓存 CI 上出现随机失败）。
  optimizeDeps: {
    include: [
      'vue',
      'vue-router',
      'pinia',
      'axios',
      'dayjs',
      'element-plus',
      'echarts/core',
      'echarts/charts',
      'echarts/components',
      'echarts/renderers',
    ],
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    // E2E 冷启动竞态修复：启动时预转换视图/组件/路由，避免首个导航触发按需编译
    // 与 Vite 依赖重载（重载会清空页面状态，曾导致治理页标题在 5 秒内找不到）。
    warmup: {
      clientFiles: [
        './src/main.ts',
        './src/App.vue',
        './src/router/**/*.ts',
        './src/views/**/*.vue',
        './src/components/**/*.vue',
        './src/stores/**/*.ts',
      ],
    },
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    chunkSizeWarningLimit: 1600,
  },
})
