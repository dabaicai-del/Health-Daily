import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import '@fontsource-variable/fraunces/index.css'
import './styles/fonts.css'
import './styles/theme.css'
import './styles/camera-fullscreen.css'
import './styles/polish.css'

// 在 React 首次绘制前锁定正式主色板，避免旧缓存属性造成首屏闪成试验配色。
document.documentElement.removeAttribute('data-palette')

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <App />
    </BrowserRouter>
  </StrictMode>,
)

/* 注册 Service Worker：只在生产构建里做，开发态不注册——
   否则 HMR 会被缓存策略干扰，改了代码看不到变化。
   失败不影响使用（断网只是打不开，不会把已加载的页面弄坏）。 */
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => undefined)
  })
}
