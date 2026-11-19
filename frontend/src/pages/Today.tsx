import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Mood, TodayData, TomorrowAdjustment } from '../api/types'
import { CardImage, Privacy, Toast } from '../components/Common'

const MOODS: { value: Mood; label: string }[] = [
  { value: 'good', label: '状态不错' },
  { value: 'neutral', label: '一般' },
  { value: 'tired', label: '有点累' },
]

export default function Today() {
  const [data, setData] = useState<TodayData | null>(null)
  const [mood, setMood] = useState<Mood | null>(null)
  const [moodId, setMoodId] = useState<string | null>(null)
  const [tomorrow, setTomorrow] = useState<TomorrowAdjustment | null>(null)
  const [toast, setToast] = useState('')
  const [saving, setSaving] = useState(false)

  const load = useCallback(async () => {
    const today = await api.today()
    setData(today)
    setMood(today.daily_card.mood)
  }, [])

  useEffect(() => {
    load()
    api.tomorrow().then(setTomorrow).catch(() => undefined)
  }, [load])

  async function pickMood(next: Mood) {
    if (saving) return
    setSaving(true)
    try {
      const result = await api.setMood(next)
      setMood(next)
      setMoodId(result.mood_id)
      setData((prev) => (prev ? { ...prev, daily_card: result.card } : prev))
      setToast(`已记为「${MOODS.find((m) => m.value === next)?.label}」，今天的卡片换了一组`)
      api.tomorrow().then(setTomorrow).catch(() => undefined)
    } catch (error) {
      setToast(error instanceof Error ? error.message : '记录失败，稍后再试')
    } finally {
      setSaving(false)
    }
  }

  async function feedback(fit: boolean) {
    if (!moodId) {
      setToast('先标记一次状态，再给反馈')
      return
    }
    try {
      const result = await api.moodFeedback(moodId, fit)
      setToast(result.next_change)
    } catch {
      setToast('反馈未提交，稍后再试')
    }
  }

  async function handleReminder(id: string, action: 'complete' | 'skip') {
    try {
      const result =
        action === 'complete' ? await api.completeReminder(id) : await api.skipReminder(id)
      setData((prev) =>
        prev
          ? { ...prev, pending_reminders: prev.pending_reminders.filter((r) => r.reminder_id !== id) }
          : prev,
      )
      setToast(result.tomorrow_change)
    } catch {
      setToast('操作失败，稍后再试')
    }
  }

  if (!data) {
    return <div className="empty">正在读取今天的数据…</div>
  }

  const card = data.daily_card
  const percent = Math.min((data.kcal.total / data.kcal.target) * 100, 100)

  return (
    <>
      <section className="section">
        <div className="card daily-card">
          <div className="daily-card-media">
            <CardImage id={card.illustration} alt="每日卡片配图" />
          </div>
          {card.text_enabled && (
            <div className="daily-card-body">
              <div className="daily-card-quote">{card.quote}</div>
              <div className="daily-card-lines">
                {card.lines.map((line) => (
                  <div key={line}>{line}</div>
                ))}
              </div>
            </div>
          )}
          <div className="daily-card-foot">
            <div className="mood-picker">
              {MOODS.map((item) => (
                <button
                  key={item.value}
                  className={`mood-btn${mood === item.value ? ' active' : ''}`}
                  onClick={() => pickMood(item.value)}
                  disabled={saving}
                >
                  {item.label}
                </button>
              ))}
            </div>
            {mood && (
              <button className="icon-btn" onClick={() => feedback(false)} title="换一组文案">
                不太像
              </button>
            )}
          </div>
        </div>
        <div className="hint" style={{ marginTop: 8 }}>
          状态由你标记，只调整卡片与建议的语气，不参与任何数值判断。
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">今天摄入</h2>
        <div className="card">
          <div className="kcal-top">
            <span className="kcal-number">{data.kcal.total}</span>
            <span className="kcal-unit">/ {data.kcal.target} kcal</span>
            <span className="kcal-target">
              {data.kcal.exceeded ? '超出目标' : `还剩 ${data.kcal.remaining}`}
            </span>
          </div>
          <div className="progress">
            <div
              className={`progress-bar${data.kcal.exceeded ? ' over' : ''}`}
              style={{ width: `${percent}%` }}
            />
          </div>
          <div className="meal-grid">
            <div className="meal-cell">
              目标
              <b>{data.kcal.target}</b>
            </div>
            <div className="meal-cell">
              已摄入
              <b>{data.kcal.total}</b>
            </div>
            <div className="meal-cell">
              剩余
              <b>{data.kcal.remaining}</b>
            </div>
            <div className="meal-cell">
              不适记录
              <b>{data.discomfort_count}</b>
            </div>
          </div>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">下一件小事</h2>
        <div className="card">
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <div style={{ flex: 1 }}>
              <div style={{ fontSize: 15 }}>{data.next_action.label}</div>
              <div className="dish-meta">{data.next_action.reason}</div>
            </div>
            <span className="badge">马上能做完</span>
          </div>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">待办提醒</h2>
        <div className="card" style={{ padding: 0 }}>
          {data.pending_reminders.length === 0 ? (
            <div className="empty">今天没有待办，挺好。</div>
          ) : (
            data.pending_reminders.map((item) => (
              <div className="reminder" key={item.reminder_id}>
                <div className="reminder-main">
                  <div className="reminder-label">{item.label}</div>
                  <div className="reminder-time">
                    {new Date(item.due_at).toLocaleTimeString('zh-CN', {
                      hour: '2-digit',
                      minute: '2-digit',
                    })}
                  </div>
                </div>
                <button className="icon-btn" onClick={() => handleReminder(item.reminder_id, 'skip')}>
                  略过
                </button>
                <button className="btn-primary" style={{ padding: '7px 12px' }} onClick={() => handleReminder(item.reminder_id, 'complete')}>
                  完成
                </button>
              </div>
            ))
          )}
        </div>
      </section>

      {tomorrow && (
        <section className="section">
          <h2 className="section-title">明天会怎么变</h2>
          <div className="card">
            {tomorrow.changes.map((change) => (
              <div key={change.text} style={{ display: 'flex', gap: 10, padding: '5px 0' }}>
                <span style={{ color: 'var(--accent)', fontSize: 12 }}>·</span>
                <span style={{ fontSize: 14 }}>{change.text}</span>
              </div>
            ))}
            <div className="hint">{tomorrow.basis}</div>
          </div>
        </section>
      )}

      <Privacy {...data.privacy} />
      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
