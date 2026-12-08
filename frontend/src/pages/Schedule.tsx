import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { ObserveMode, PlanToday, ScheduleItem } from '../api/types'
import { Toast } from '../components/Common'

const PRESETS: ScheduleItem[] = [
  { type: 'away', title: '主人外出', start: '09:00', end: '18:00' },
  { type: 'alone', title: '宠物独处', start: '13:00', end: '17:00' },
  { type: 'return', title: '回家照护', start: '18:30', end: '19:00' },
  { type: 'care', title: '早间照护', start: '07:00', end: '07:30' },
  { type: 'sleep', title: '夜间休息', start: '22:00', end: '06:00' },
]

const OBSERVE_LABEL: Record<ObserveMode, string> = {
  none: '不采集',
  observe: '按段授权',
  care: '照护确认',
}

export default function Schedule() {
  const [items, setItems] = useState<ScheduleItem[]>([])
  const [plan, setPlan] = useState<PlanToday | null>(null)
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')
  const [loadError, setLoadError] = useState(false)

  const loadPlan = () => {
    setLoadError(false)
    api.plansToday().then(setPlan).catch(() => setLoadError(true))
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
    if (items.length === 0) {
      setToast('先选一项安排')
      return
    }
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
        <h2 className="section-title">导入今日安排</h2>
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
          <div className="hint">
            每段类型决定该段是否采集画面：外出与独处段默认按段授权，照护段用于确认任务，夜间休息段静默且不开启采集。
          </div>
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
                      <span className="badge">{OBSERVE_LABEL[segment.observe.mode]}</span>
                      {segment.observe.requires_consent && <span className="badge warn">需授权</span>}
                    </div>
                  </div>
                ))}
              </div>
            )}
            <div className="hint" style={{ marginTop: 10 }}>
              后端只下发每段的默认模式，是否开启由本机按段记住。视频流不上传；仅在你主动使用 AI 识别时提交当前单帧。
            </div>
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
            <div className="hint">窗口按日常作息预填，可修改；不按时完成也不扣好感度。</div>
          </div>
        </section>
      )}

      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
