import { NavLink } from 'react-router-dom'
import { usingMock } from '../api/client'

const TABS = [
  { to: '/', label: '今日', end: true },
  { to: '/events', label: '观察' },
  { to: '/tasks', label: '照护' },
  { to: '/anomaly', label: '记录' },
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
          {/* 文字包一层：选中态的下划线要贴合**字宽**，而不是项目盒子的宽度。
              直接画在 .tab 上会因为左右内边距而比字宽出一截，看起来像没对齐。 */}
          <span className="tab-label">{tab.label}</span>
        </NavLink>
      ))}
    </nav>
  )
}

export function MockNotice() {
  if (!usingMock) return null
  return (
    <div style={{ padding: '0 20px 8px', fontSize: 12, color: 'var(--text-sub)' }}>
      当前显示演示数据
    </div>
  )
}
