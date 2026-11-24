import { Route, Routes } from 'react-router-dom'
import { businessToday } from './api/client'
import { MockNotice, TabBar } from './components/TabBar'
import { useTheme } from './theme'
import Today from './pages/Today'
import Events from './pages/Events'
import Tasks from './pages/Tasks'
import Anomaly from './pages/Anomaly'
import Schedule from './pages/Schedule'
import Pet from './pages/Pet'

export default function App() {
  useTheme()

  return (
    <div className="app">
      <header className="app-header">
        <h1 className="app-title">
          <span className="issue-mark">PET CARE NOTES · 远程照护手记</span>
          照护手记
        </h1>
        <div className="app-date">
          {new Date(`${businessToday()}T00:00:00Z`).toLocaleDateString('zh-CN', {
            timeZone: 'UTC', month: 'long', day: 'numeric', weekday: 'long',
          })}
        </div>
      </header>
      <MockNotice />
      <main className="page">
        <Routes>
          <Route path="/" element={<Today />} />
          <Route path="/events" element={<Events />} />
          <Route path="/tasks" element={<Tasks />} />
          <Route path="/anomaly" element={<Anomaly />} />
          <Route path="/schedule" element={<Schedule />} />
          <Route path="/pet" element={<Pet />} />
        </Routes>
      </main>
      <TabBar />
    </div>
  )
}
