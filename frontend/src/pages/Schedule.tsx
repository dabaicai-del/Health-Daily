import { useState } from 'react'
import { api } from '../api/client'
import type { PlanToday } from '../api/types'
import { Toast } from '../components/Common'

const PRESETS = [
  { type: 'class', title: '上午两节课', start: '08:00', end: '10:00' },
  { type: 'study', title: '自习', start: '14:00', end: '16:00' },
  { type: 'workout', title: '健身', start: '19:00', end: '20:00' },
]

export default function Schedule() {
  const [items, setItems] = useState<typeof PRESETS>([])
  const [plan, setPlan] = useState<PlanToday | null>(null)
  const [shifted, setShifted] = useState(false)
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')

  function toggle(preset: (typeof PRESETS)[number]) {
    setItems((prev) =>
      prev.some((i) => i.title === preset.title)
        ? prev.filter((i) => i.title !== preset.title)
        : [...prev, preset],
    )
  }

  async function submit() {
    if (items.length === 0) {
      setToast('先选一项安排')
      return
    }
    setBusy(true)
    try {
      const res = await api.createSchedule(items)
      setShifted(res.dinner_shifted)
      const today = await api.plansToday()
      setPlan(today)
      setToast(res.shift_reason ?? '已按安排排出一天')
    } catch (error) {
      setToast(error instanceof Error ? error.message : '生成失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <section className="section">
        <h2 className="section-title">导入近期安排</h2>
        <div className="card">
          <div className="chips">
            {PRESETS.map((preset) => (
              <button
                key={preset.title}
                className={`chip${items.some((i) => i.title === preset.title) ? ' active' : ''}`}
                onClick={() => toggle(preset)}
              >
                {preset.title} {preset.start}
              </button>
            ))}
          </div>
          <div className="hint">选中的时段会排进当天时间轴；上课与考试时段只静默提醒。</div>
          <button className="btn-primary" style={{ width: '100%', marginTop: 14 }} onClick={submit} disabled={busy}>
            {busy ? '生成中…' : '生成今天的计划'}
          </button>
        </div>
      </section>

      {plan && (
        <section className="section">
          <h2 className="section-title">今天的时间轴</h2>
          <div className="card">
            {plan.segments.length === 0 ? (
              <div className="empty">还没有安排。</div>
            ) : (
              <div className="timeline">
                {plan.segments.map((segment) => (
                  <div className="timeline-item" key={`${segment.start}-${segment.title}`}>
                    <div className="timeline-time">
                      {segment.start} – {segment.end}
                    </div>
                    <div className="timeline-title">
                      {segment.title}
                      {segment.quiet && <span className="badge">静默</span>}
                      {segment.type === 'meal' && shifted && segment.title === '晚餐' && (
                        <span className="badge warn">已前移</span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      {plan && plan.meal_plan.length > 0 && (
        <section className="section">
          <h2 className="section-title">今天怎么吃</h2>
          <div className="card">
            {plan.meal_plan.map((meal) => (
              <div key={meal.meal_type} style={{ padding: '6px 0', fontSize: 14 }}>
                <span style={{ color: 'var(--text-sub)', marginRight: 8 }}>
                  {meal.meal_type === 'lunch' ? '午餐' : '晚餐'}
                </span>
                {meal.suggestion}
              </div>
            ))}
          </div>
        </section>
      )}

      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
