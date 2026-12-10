import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { PlanToday, ScheduleItem } from '../api/types'
import { Toast } from '../components/Common'

const PRESETS: ScheduleItem[] = [
  { type: 'away', title: '主人外出', start: '09:00', end: '18:00' },
  { type: 'alone', title: '宠物独处', start: '13:00', end: '17:00' },
  { type: 'return', title: '回家照护', start: '18:30', end: '19:00' },
  { type: 'care', title: '早间照护', start: '07:00', end: '07:30' },
  { type: 'sleep', title: '夜间休息', start: '22:00', end: '06:00' },
]

export default function Schedule() {
  const [items, setItems] = useState<ScheduleItem[]>([{ type: 'care', title: '', start: '18:00', end: '18:30' }])
  const [plan, setPlan] = useState<PlanToday | null>(null)
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')
  const [loadError, setLoadError] = useState(false)
  const [errors, setErrors] = useState<Record<string, string>>({})

  const loadPlan = () => {
    setLoadError(false)
    api.plansToday().then(value => {
      setPlan(value)
      setItems(value.segments.map(({ type, title, start, end }) => ({ type: type as ScheduleItem['type'], title, start, end })))
    }).catch(() => setLoadError(true))
  }

  useEffect(() => { loadPlan() }, [])

  function toggle(preset: ScheduleItem) {
    setItems((prev) =>
      prev.some((i) => i.title === preset.title)
        ? prev.filter((i) => i.title !== preset.title)
        : [...prev, preset],
    )
  }

  async function submit() {
    const nextErrors: Record<string, string> = {}
    if (!items.length) { setToast('请添加一项安排'); return }
    items.forEach((item, index) => {
      if (!item.title.trim()) nextErrors[`${index}-title`] = '请填写安排'
      if (!item.start) nextErrors[`${index}-start`] = '请选择开始时间'
      if (!item.end) nextErrors[`${index}-end`] = '请选择结束时间'
      if (item.start && item.end) {
        const minutes = (time: string) => { const [hour, minute] = time.split(':').map(Number); return hour * 60 + minute }
        const start = minutes(item.start)
        let end = minutes(item.end)
        if (end < start) end += 24 * 60
        if (end === start) nextErrors[`${index}-end`] = '结束时间不能与开始时间相同'
      }
    })
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length) return
    if (!window.confirm('提交后将覆盖今天已有的全部安排，继续吗？')) return
    setBusy(true)
    try {
      await api.createSchedule(items)
      setPlan(await api.plansToday())
      setToast('已按安排排出今天的观察时段')
    } catch (error) {
      setToast(error instanceof Error ? error.message : '生成失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <section className="section">
        <h2 className="section-title">今天，你怎么安排？</h2>
        <div className="card">
          <div className="schedule-editor">
          {items.map((item, index) => <div className="schedule-entry" key={index}>
            <label>安排<input value={item.title} maxLength={80} placeholder="比如：下班回家陪团子玩一会儿" onChange={event => setItems(previous => previous.map((entry, position) => position === index ? { ...entry, title: event.target.value } : entry))} />{errors[`${index}-title`] && <span role="alert">{errors[`${index}-title`]}</span>}</label>
            <label>类型<select value={item.type} onChange={event => setItems(previous => previous.map((entry, position) => position === index ? { ...entry, type: event.target.value as ScheduleItem['type'] } : entry))}>
              <option value="care">照护陪伴</option><option value="away">主人外出</option><option value="alone">宠物独处</option><option value="return">回家</option><option value="sleep">休息</option><option value="other">其他安排</option>
            </select></label>
            <label>开始<input type="time" value={item.start} onChange={event => setItems(previous => previous.map((entry, position) => position === index ? { ...entry, start: event.target.value } : entry))} required />{errors[`${index}-start`] && <span role="alert">{errors[`${index}-start`]}</span>}</label>
            <label>结束<input type="time" value={item.end} onChange={event => setItems(previous => previous.map((entry, position) => position === index ? { ...entry, end: event.target.value } : entry))} required />{errors[`${index}-end`] && <span role="alert">{errors[`${index}-end`]}</span>}</label>
            <button className="btn-ghost" onClick={() => setItems(previous => previous.filter((_, position) => position !== index))} aria-label={`删除第 ${index + 1} 项安排`}>移除</button>
          </div>)}
          <button className="btn-secondary" onClick={() => setItems(previous => [...previous, { type: 'care', title: '', start: '18:00', end: '18:30' }])}>＋ 添加一项安排</button>
          </div>
          <details><summary>也可以从常见安排开始</summary>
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
          </details>
          <button className="btn-primary" style={{ width: '100%', marginTop: 14 }} onClick={submit} disabled={busy}>
            {busy ? '生成中…' : '生成今天的计划'}
          </button>
        </div>
      </section>

      {loadError && !plan && (
        <section className="section"><div className="card">
          <div className="empty">今天的计划暂时没能读出来。</div>
          <div className="hint" style={{ marginTop: 8 }}>已有安排不会丢失，可以重新读取。</div>
          <button className="btn-secondary" style={{ marginTop: 12 }} onClick={loadPlan}>重新读取</button>
        </div></section>
      )}

      {plan && (
        <section className="section">
          <h2 className="section-title">今天的时间轴</h2>
          <div className="card">
            {plan.segments.length === 0 ? (
              <div className="empty">还没有安排。</div>
            ) : (
              <div className="timeline">
                {plan.segments.map((segment) => (
                  <div className="timeline-item" key={segment.segment_id}>
                    <div className="timeline-time">{segment.start} – {segment.end}</div>
                    <div className="timeline-title">
                      {segment.title}
                      {segment.quiet && <span className="badge">静默</span>}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      {plan && (
        <section className="section">
          <h2 className="section-title">照护窗口</h2>
          <div className="card">
            <div style={{ padding: '6px 0', fontSize: 14 }}>
              <span style={{ color: 'var(--text-sub)', marginRight: 8 }}>早间</span>
              {plan.care_windows.morning.start} – {plan.care_windows.morning.end}
            </div>
            <div style={{ padding: '6px 0', fontSize: 14 }}>
              <span style={{ color: 'var(--text-sub)', marginRight: 8 }}>晚间</span>
              {plan.care_windows.evening.start} – {plan.care_windows.evening.end}
            </div>
            <div className="hint">不按时完成也不扣好感度。</div>
          </div>
        </section>
      )}

      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
