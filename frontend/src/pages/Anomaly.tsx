import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { AnomalyContext, AnomalyDictionary, AnomalyNote, AnomalyResult, BehaviorCode } from '../api/types'
import { Toast } from '../components/Common'
import { EmptyState } from '../components/EmptyArt'

const SCENES: { value: NonNullable<AnomalyContext['scene']>; label: string }[] = [
  { value: 'home', label: '在家' },
  { value: 'night', label: '夜间' },
  { value: 'after_meal', label: '进食后' },
]

const TRIGGERS: { value: NonNullable<AnomalyContext['trigger']>; label: string }[] = [
  { value: 'new_food', label: '近期换粮' },
  { value: 'environment_change', label: '环境变化' },
  { value: 'long_alone', label: '独处较久' },
]

export default function Anomaly() {
  const [dict, setDict] = useState<AnomalyDictionary | null>(null)
  const [dictError, setDictError] = useState(false)
  const [behavior, setBehavior] = useState<BehaviorCode | ''>('')
  const [level, setLevel] = useState(2)
  const [scene, setScene] = useState<NonNullable<AnomalyContext['scene']> | ''>('')
  const [trigger, setTrigger] = useState<NonNullable<AnomalyContext['trigger']> | ''>('')
  const [result, setResult] = useState<AnomalyResult | null>(null)
  const [note, setNote] = useState<AnomalyNote | null>(null)
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')

  useEffect(() => {
    api.anomalyDictionary()
      .then((d) => { setDict(d); setDictError(false) })
      .catch(() => setDictError(true))
    api.anomalyNote().then(setNote).catch(() => undefined)
  }, [])

  async function submit() {
    if (!behavior) {
      setToast('先选一种异常行为')
      return
    }
    setBusy(true)
    try {
      const context: AnomalyContext = {}
      if (scene) context.scene = scene
      if (trigger) context.trigger = trigger
      setResult(await api.createAnomaly(behavior, level, context))
      // 记录变了，趋势叙述跟着重算
      api.anomalyNote().then(setNote).catch(() => undefined)
    } catch (error) {
      setToast(error instanceof Error ? error.message : '记录失败')
    } finally {
      setBusy(false)
    }
  }

  function reset() {
    setBehavior('')
    setLevel(2)
    setScene('')
    setTrigger('')
    setResult(null)
  }

  if (dictError && !dict) {
    return (
      <section className="section">
        <div className="card">
          <div className="empty">异常行为字典没能读出来。</div>
          <div className="hint" style={{ marginTop: 8 }}>稍后重试即可，已保存的记录不会受影响。</div>
          <button
            className="btn-secondary"
            style={{ marginTop: 12 }}
            onClick={() => {
              setDictError(false)
              api.anomalyDictionary()
                .then((d) => { setDict(d); setDictError(false) })
                .catch(() => setDictError(true))
            }}
          >
            重试
          </button>
        </div>
      </section>
    )
  }

  if (!dict) return <div className="empty">正在读取…</div>

  return (
    <>
      {note && (
        <section className="section">
          <h2 className="section-title">记录走势</h2>
          <div className="card">
            {note.trend.includes('还没有异常记录') ? (
              <EmptyState
                kind="anomaly"
                title="最近还没有异常记录"
                description={`${note.advice}${note.note}`}
              />
            ) : (
              <>
                <div className="ai-journal-kicker">
                  <span>趋势叙述</span>
                  <span className="badge">{note.degraded ? '规则汇总' : '模型生成'}</span>
                </div>
                <div className="ai-journal-headline">{note.trend}</div>
                <div className="ai-journal-advice">{note.advice}</div>
                <p className="ai-journal-note">{note.note}</p>
              </>
            )}
          </div>
        </section>
      )}

      <section className="section">
        <h2 className="section-title">看到什么异常</h2>
        <div className="card">
          <div className="chips">
            {dict.behaviors.map((item) => (
              <button
                key={item.code}
                className={`chip${behavior === item.code ? ' active' : ''}`}
                onClick={() => setBehavior(item.code)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">程度与场景</h2>
        <div className="card">
          <div className="chips">
            {dict.levels.map((item) => (
              <button key={item.code} className={`chip${level === item.code ? ' active' : ''}`} onClick={() => setLevel(item.code)}>
                {item.label}
              </button>
            ))}
          </div>
          <div className="hint">{dict.levels.find((item) => item.code === level)?.hint}</div>

          <div className="field" style={{ marginTop: 14 }}>
            <label className="dish-meta">发生场景（可选）</label>
            <div className="chips">
              {SCENES.map((item) => (
                <button key={item.value} className={`chip${scene === item.value ? ' active' : ''}`} onClick={() => setScene(scene === item.value ? '' : item.value)}>
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          <div className="field">
            <label className="dish-meta">可能诱因（可选，只传结构化字段）</label>
            <div className="chips">
              {TRIGGERS.map((item) => (
                <button key={item.value} className={`chip${trigger === item.value ? ' active' : ''}`} onClick={() => setTrigger(trigger === item.value ? '' : item.value)}>
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          <button className="btn-primary" style={{ width: '100%' }} onClick={submit} disabled={busy || !behavior}>
            {busy ? '记录中…' : '记下这次'}
          </button>
          <div className="hint">{dict.notice}描述原文不上传，只保存结构化字段。</div>
        </div>
      </section>

      {result && (
        <section className="section">
          <h2 className="section-title">可以试试</h2>
          {result.matched_actions.map((action) => (
            <div className="card" key={action.action_id}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
                <div style={{ fontSize: 15, fontWeight: 500 }}>{action.title}</div>
                <div className="dish-meta">{action.duration_min} 分钟</div>
              </div>
              <ol style={{ margin: '10px 0 0', paddingLeft: 18, fontSize: 14, lineHeight: 1.9 }}>
                {action.steps.map((step) => <li key={step}>{step}</li>)}
              </ol>
            </div>
          ))}
          {result.reminder && (
            <div className="card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <div style={{ fontSize: 14 }}>{result.reminder.label}</div>
                  <div className="dish-meta">
                    {new Date(result.reminder.due_at).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })} 提醒
                  </div>
                </div>
                <span className="badge">已排进提醒</span>
              </div>
            </div>
          )}
          {result.alert && (
            <div className="card" style={{ borderColor: 'var(--warn)' }}>
              <div style={{ fontSize: 14 }}>{result.alert.text}</div>
              <div className="hint">{result.alert.reason}</div>
            </div>
          )}
          <div className="hint">{result.notice}</div>
          <button className="btn-ghost" style={{ width: '100%', marginTop: 12 }} onClick={reset}>再记一次</button>
        </section>
      )}

      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
