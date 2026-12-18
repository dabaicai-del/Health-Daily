import { useEffect } from 'react'
import { Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { businessToday } from './api/client'
import { MockNotice, TabBar } from './components/TabBar'
import { ErrorBoundary } from './components/ErrorBoundary'
import { useTheme } from './theme'
import Today from './pages/Today'
import Events from './pages/Events'
import Tasks from './pages/Tasks'
import Anomaly from './pages/Anomaly'
import Schedule from './pages/Schedule'
import Pet from './pages/Pet'

function NotFound() {
  return (
    <section className="section">
      <div className="card">
        <h2 className="section-title">没有这一页</h2>
        <div className="hint" style={{ marginTop: 10 }}>地址不在照护手记里，回到今日继续。</div>
        <button className="btn-primary" style={{ width: '100%', marginTop: 14 }} onClick={() => window.location.assign('/')}>
          回到今日
        </button>
      </div>
    </section>
  )
}

export default function App() {
  useTheme()
  const location = useLocation()
  const navigate = useNavigate()

  /* 托盘菜单里的「今日任务」由桌面壳发 app:navigate。浏览器里没有这个桥，
     判空后直接跳过 —— 同一套页面代码要能在两种宿主里都跑。 */
  useEffect(() => {
    const bridge = window.pawnews
    if (!bridge?.onNavigate) return
    return bridge.onNavigate((target) => navigate(target))
  }, [navigate])

  return (
    <div className="app">
      <header className="app-header">
        <h1 className="app-title">
          <span className="issue-mark">Pawlogue · 每天多懂它一点</span>
          微光·独白<span className="brand-subtitle">照护手记</span>
        </h1>
        <div className="app-date">
          {new Date(`${businessToday()}T00:00:00Z`).toLocaleDateString('zh-CN', {
            timeZone: 'UTC', month: 'long', day: 'numeric', weekday: 'long',
          })}
        </div>
        <div className="masthead-mark" aria-hidden="true">
          <svg viewBox="0 0 64 12">
            <path d="M0 6h20M44 6h20" />
            <path d="M32 1.5 36.5 6 32 10.5 27.5 6Z" />
            <circle cx="32" cy="6" r="1.1" />
          </svg>
        </div>
      </header>
      <MockNotice />
      {/* 导航放在主内容之前：桌面端要粘在顶部，粘性定位按 DOM 顺序生效。
          移动端仍由 CSS 固定到底部，视觉位置不随 DOM 顺序变化。 */}
      <TabBar />
      {/* key 随路由变化：每次换页重新挂载，供 CSS 进入动画使用 */}
      <main className="page" key={location.pathname}>
        <ErrorBoundary>
          <Routes location={location}>
            <Route path="/" element={<Today />} />
            <Route path="/events" element={<Events />} />
            <Route path="/tasks" element={<Tasks />} />
            <Route path="/anomaly" element={<Anomaly />} />
            <Route path="/schedule" element={<Schedule />} />
            <Route path="/pet" element={<Pet />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </ErrorBoundary>
      </main>
    </div>
  )
}
