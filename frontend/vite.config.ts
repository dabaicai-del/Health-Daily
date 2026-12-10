import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  test: {
    // 组件测试需要 DOM；原有的纯逻辑测试在 jsdom 下同样能跑，不必分两套环境。
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    restoreMocks: true,
    // 组件测试不加载真实样式：版式与字体不影响行为断言，加载它们只会拖慢并制造噪声。
    css: false,
  },
})
