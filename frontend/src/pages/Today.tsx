import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Mood, RecommendationData, TodayData, TomorrowAdjustment } from '../api/types'
import { CardImage, Privacy, Toast } from '../components/Common'

const MOODS: { value: Mood; label: string }[] = [
  { value: 'good', label: '状态不错' },
  { value: 'neutral', label: '一般' },
  { value: 'tired', label: '有点累' },
]

const VISIBILITY_LABEL: Record<string, string> = {
  checkable: '能看动作',
  countable: '只计数',
  timer_only: '只计时',
}

export default function Today() {
  const [data, setData] = useState<TodayData | null>(null)
  const [mood, setMood] = useState<Mood | null>(null)
  const [moodId, setMoodId] = useState<string | null>(null)
  const [tomorrow, setTomorrow] = useState<TomorrowAdjustment | null>(null)
  const [recommendation, setRecommendation] = useState<RecommendationData | null>(null)
  const [showOptions, setShowOptions] = useState(false)
  const [selected, setSelected] = useState<string | null>(null)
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

  async function openRecommendations() {
    if (showOptions) {
      setShowOptions(false)
      return
    }
    try {
      const result = await api.recommendations()
      setRecommendation(result)
      setShowOptions(true)
    } catch {
      setToast('选项暂时没取到，稍后再试')
    }
  }

  function chooseOption(optionId: string, label: string, cameraRequired: boolean) {
    setSelected(optionId)
    setToast(cameraRequired ? `已选「${label}」，点「跟着做」才开摄像头` : `已选「${label}」，只计时，不用开摄像头`)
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
          状态由你标记，只调整卡片与建议的语气；不改提醒条数、间隔与任何数值。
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
        <h2 className="section-title">现在适合做什么</h2>
        <div className="card">
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <div style={{ flex: 1 }}>
              <div style={{ fontSize: 15 }}>{data.next_action.label}</div>
              <div className="dish-meta">{data.next_action.reason}</div>
            </div>
            <button className="btn-primary" style={{ padding: '7px 12px' }} onClick={openRecommendations}>
              {showOptions ? '收起' : '看看选项'}
            </button>
          </div>

          {showOptions && recommendation && (
            <div style={{ marginTop: 14 }}>
              <div className="hint" style={{ marginBottom: 8 }}>
                久坐 {recommendation.sedentary_minutes} 分钟 · 先过滤（{recommendation.filters_applied.length} 条）再排序 · 只给 {recommendation.options.length} 个选项
              </div>
              {recommendation.options.map((option) => (
                <div
                  key={option.option_id}
                  className="reminder"
                  style={{ borderTop: '1px solid var(--line)' }}
                >
                  <div className="reminder-main">
                    <div className="reminder-label">
                      {option.label}
                      <span className="badge" style={{ verticalAlign: '1px' }}>
                        {VISIBILITY_LABEL[option.visibility]}
                      </span>
                    </div>
                    <div className="dish-meta">{option.reason}</div>
                  </div>
                  <button
                    className={selected === option.option_id ? 'btn-primary' : 'icon-btn'}
                    style={{ padding: '7px 12px' }}
                    onClick={() => chooseOption(option.option_id, option.label, option.camera_required)}
                  >
                    {selected === option.option_id ? '已选' : '选这个'}
                  </button>
                </div>
              ))}
              <div className="hint" style={{ marginTop: 8 }}>{recommendation.notice}</div>
            </div>
          )}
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
            {tomorrow.changes.length === 0 ? (
              <div className="empty">今天证据还不够，先不改。</div>
            ) : (
              tomorrow.changes.map((change) => (
                <div key={change.text} style={{ display: 'flex', gap: 10, padding: '5px 0' }}>
                  <span style={{ color: 'var(--accent)', fontSize: 12 }}>·</span>
                  <span style={{ fontSize: 14 }}>{change.text}</span>
                </div>
              ))
            )}
            {tomorrow.hypothesis && (
              <div className="hint" style={{ marginTop: 8 }}>
                正在验证：{tomorrow.hypothesis.statement}（第 {tomorrow.hypothesis.day_index} / {tomorrow.hypothesis.days_total} 天，一次只改一个变量）
              </div>
            )}
            <div className="hint">{tomorrow.basis}</div>
          </div>
        </section>
      )}

      <Privacy {...data.privacy} />
      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
