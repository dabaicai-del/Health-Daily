import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  // 生产构建必须显式声明数据源。缺了这一步，打包时忘设环境变量就会静默走
  // 演示数据，产物看起来正常、连的却是假数据（前端评审第 42 条）。
  // 仓库里已提交的 .env.production 提供显式值；被删掉或覆盖时在这里拦住。
  const explicit = process.env.VITE_USE_MOCK || loadEnv(mode, process.cwd(), 'VITE_').VITE_USE_MOCK
  if (mode === 'production' && !explicit) {
    throw new Error('生产构建必须显式声明 VITE_USE_MOCK（见 frontend/.env.production，默认应为 false）')
  }
  if (mode === 'production' && explicit === 'true') {
    // 显式做一份演示产物的静态包是允许的，但要在构建日志里喊出来，
    // 免得答辩包被当成已连真实接口的版本部署出去还无人察觉。
    console.warn('[build] VITE_USE_MOCK=true：本次产物使用演示数据，不要当作已连真实接口的版本部署')
  }
  return {
    plugins: [react()],
    server: {
      port: 5173,
      // 同时监听 IPv4/IPv6：巡检与取证脚本走 127.0.0.1，浏览器常走 localhost(::1)，
      // 手机同网验收也要用局域网 IP。只监听其中一种会让另两条路静默失效。
      host: true,
      watch: {
        /* 有些编辑器/工具是"写临时文件再改名"来保存的，临时目录就落在源码旁边。
           不忽略它们时，watcher 会去监听一个转瞬即逝的临时文件，Windows 上直接
           EBUSY 把整个 dev server 带崩（实测崩过一次，整个页面白屏）。 */
        ignored: ['**/.*.tmpdir/**', '**/*.tmp', '**/.~*'],
      },
      proxy: {
        '/api': {
          target: process.env.VITE_DEV_API_PROXY || 'http://127.0.0.1:8000',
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
  }
})
