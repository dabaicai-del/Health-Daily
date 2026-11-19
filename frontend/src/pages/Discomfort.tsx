import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { DiscomfortDictionary, DiscomfortResult } from '../api/types'
import { Toast } from '../components/Common'


export default function Discomfort() {
  const [dict, setDict] = useState<DiscomfortDictionary | null>(null)
  const [part, setPart] = useState<string>('')
  const [level, setLevel] = useState<number>(2)
  const [result, setResult] = useState<DiscomfortResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')

  useEffect(() => {
    api.discomfortDictionary().then(setDict)
  }, [])

  async function submit() {
    if (!part) return
    setBusy(true)
    try {
      const res = await api.createDiscomfort(part, level)
      setResult(res)
    } catch (error) {
      setToast(error instanceof Error ? error.message : '记录失败')
    } finally {
      setBusy(false)
    }
  }

  function reset() {
    setPart('')
    setLevel(2)
    setResult(null)
  }

  if (!dict) return <div className="empty">正在读取…</div>

  return (
    <>
      <section className="section">
        <h2 className="section-title">哪里不舒服</h2>
        <div className="card">
          <div className="chips">
            {dict.parts.map((p) => (
              <button
                key={p.code}
                className={`chip${part === p.code ? ' active' : ''}`}
                onClick={() => setPart(p.code)}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">到什么程度</h2>
        <div className="card">
          <div className="chips">
            {dict.levels.map((l) => (
              <button
                key={l.code}
                className={`chip${level === l.code ? ' active' : ''}`}
                onClick={() => setLevel(l.code)}
              >
                {l.label}
              </button>
            ))}
          </div>
          <div className="hint">{dict.levels.find((l) => l.code === level)?.hint}</div>
          <button className="btn-primary" style={{ width: '100%', marginTop: 14 }} onClick={submit} disabled={busy || !part}>
            {busy ? '记录中…' : '记下这次'}
          </button>
          {!part && <div className="hint">先选上面一处不舒服的地方。</div>}
        </div>
      </section>

      {result && (
        <section className="section">
          <h2 className="section-title">可以试试</h2>
          {result.matched_methods.map((method) => (
            <div className="card" key={method.method_id}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
                <div style={{ fontSize: 15, fontWeight: 500 }}>{method.title}</div>
                <div className="dish-meta">{method.duration_min} 分钟</div>
              </div>
              <ol style={{ margin: '10px 0 0', paddingLeft: 18, fontSize: 14, lineHeight: 1.9 }}>
                {method.steps.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ol>
            </div>
          ))}

          {result.reminder && (
            <div className="card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <div style={{ fontSize: 14 }}>{result.reminder.label}</div>
                  <div className="dish-meta">
                    {new Date(result.reminder.due_at).toLocaleTimeString('zh-CN', {
                      hour: '2-digit',
                      minute: '2-digit',
                    })}{' '}
                    提醒
                  </div>
                </div>
                <span className="badge">已排进待办</span>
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
          <button className="btn-ghost" style={{ width: '100%', marginTop: 12 }} onClick={reset}>
            再记一次
          </button>
        </section>
      )}

      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
