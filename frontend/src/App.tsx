import { Route, Routes } from 'react-router-dom'
import { MockNotice, TabBar } from './components/TabBar'
import { useTheme } from './theme'
import Today from './pages/Today'
import Capture from './pages/Capture'
import Dishes from './pages/Dishes'
import Discomfort from './pages/Discomfort'
import Schedule from './pages/Schedule'
import Profile from './pages/Profile'

export default function App() {
  // 外观统一在这里生效，「我的」页只负责改用户的选择
  useTheme()

  return (
    <div className="app">
      <header className="app-header">
        <h1 className="app-title">健康日常管理</h1>
        <div className="app-date">{new Date().toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' })}</div>
      </header>
      <MockNotice />
      <main className="page">
        <Routes>
          <Route path="/" element={<Today />} />
          <Route path="/capture" element={<Capture />} />
          <Route path="/dishes" element={<Dishes />} />
          <Route path="/discomfort" element={<Discomfort />} />
          <Route path="/schedule" element={<Schedule />} />
          <Route path="/profile" element={<Profile />} />
        </Routes>
      </main>
      <TabBar />
    </div>
  )
}
