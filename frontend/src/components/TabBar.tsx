import { NavLink } from 'react-router-dom'
import { usingMock } from '../api/client'

const TABS = [
  { to: '/', label: '今日', end: true },
  { to: '/events', label: '事件' },
  { to: '/tasks', label: '任务' },
  { to: '/anomaly', label: '异常' },
  { to: '/schedule', label: '计划' },
  { to: '/pet', label: '宠物' },
]

export function TabBar() {
  return (
    <nav className="tabbar" aria-label="主导航">
      {TABS.map((tab) => (
        <NavLink
          key={tab.to}
          to={tab.to}
          end={tab.end}
          className={({ isActive }) => `tab${isActive ? ' active' : ''}`}
        >
          {tab.label}
        </NavLink>
      ))}
    </nav>
  )
}

export function MockNotice() {
  if (!usingMock) return null
  return (
    <div style={{ padding: '0 20px 8px', fontSize: 12, color: 'var(--text-sub)' }}>
      当前为本地演示数据，事件均为模拟。连接后端请设置 VITE_USE_MOCK=false
    </div>
  )
}
