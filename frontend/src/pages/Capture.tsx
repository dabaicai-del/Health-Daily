import { useRef, useState } from 'react'
import { ApiError, api } from '../api/client'
import type { Candidate, MealResult } from '../api/types'
import { Toast } from '../components/Common'

const MEAL_LABEL: Record<string, string> = { breakfast: '早餐', lunch: '午餐', dinner: '晚餐', snack: '加餐' }

export default function Capture() {
  const fileRef = useRef<HTMLInputElement>(null)
  const [candidates, setCandidates] = useState<Candidate[] | null>(null)
  const [selected, setSelected] = useState<Record<string, number>>({})
  const [photoId, setPhotoId] = useState<string | undefined>()
  const [unreliable, setUnreliable] = useState<string | null>(null)
  const [result, setResult] = useState<MealResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')

  async function recognize(file?: File) {
    setBusy(true)
    setUnreliable(null)
    setResult(null)
    try {
      const response = await api.recognize(file)
      if (!response.reliable) {
        setCandidates(null)
        setUnreliable(response.message)
        return
      }
      setCandidates(response.data.candidates)
      setPhotoId(response.data.photo_id)
      setSelected(Object.fromEntries(response.data.candidates.map((c) => [c.dish_id, 1])))
    } catch (error) {
      const message = error instanceof ApiError ? error.message : '识别服务暂时不可用'
      setToast(message)
    } finally {
      setBusy(false)
    }
  }

  async function confirm() {
    if (!candidates) return
    const items = candidates
      .filter((c) => selected[c.dish_id] !== undefined)
      .map((c) => ({ dish_id: c.dish_id, portion_ratio: selected[c.dish_id] }))
    if (items.length === 0) {
      setToast('至少勾选一道菜')
      return
    }
    setBusy(true)
    try {
      const meal = await api.createMeal(items, photoId)
      setResult(meal)
      setCandidates(null)
    } catch (error) {
      setToast(error instanceof Error ? error.message : '记录失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <section className="section">
        <h2 className="section-title">拍一下这顿饭</h2>
        <div className="card">
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            style={{ display: 'none' }}
            onChange={(event) => {
              const file = event.target.files?.[0]
              if (file) recognize(file)
            }}
          />
          <button className="btn-primary" style={{ width: '100%' }} onClick={() => fileRef.current?.click()} disabled={busy}>
            {busy ? '识别中…' : '选择照片并识别'}
          </button>
          <button
            className="btn-ghost"
            style={{ width: '100%', marginTop: 8 }}
            onClick={() => recognize()}
            disabled={busy}
          >
            没有照片，直接从菜品表点选
          </button>
          <div className="hint">识别只返回候选菜品，不直接给热量；数值在确认后由菜品表算出。</div>
        </div>
      </section>

      {unreliable && (
        <section className="section">
          <div className="card">
            <div style={{ fontSize: 14 }}>{unreliable}</div>
            <div className="hint">这张照片没有给出数值。可以从菜品表点选，或者重新拍一张。</div>
            <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
              <button className="btn-ghost" onClick={() => recognize()}>
                改为从菜品表点选
              </button>
              <button className="btn-ghost" onClick={() => setUnreliable(null)}>
                重新拍
              </button>
            </div>
          </div>
        </section>
      )}

      {candidates && (
        <section className="section">
          <h2 className="section-title">认出来了，你定</h2>
          <div className="card">
            {candidates.map((c) => (
              <div className="dish-row" key={c.dish_id}>
                <input
                  type="checkbox"
                  checked={selected[c.dish_id] !== undefined}
                  onChange={(event) =>
                    setSelected((prev) => {
                      const next = { ...prev }
                      if (event.target.checked) next[c.dish_id] = 1
                      else delete next[c.dish_id]
                      return next
                    })
                  }
                />
                <div style={{ flex: 1 }}>
                  <div className="dish-name">
                    {c.name}
                    <span className="badge">{Math.round(c.confidence * 100)}%</span>
                  </div>
                  <div className="dish-meta">份量按标准份，可调整</div>
                </div>
                <select
                  className="select"
                  style={{ width: 88 }}
                  value={selected[c.dish_id] ?? 1}
                  disabled={selected[c.dish_id] === undefined}
                  onChange={(event) =>
                    setSelected((prev) => ({ ...prev, [c.dish_id]: Number(event.target.value) }))
                  }
                >
                  <option value={0.5}>半份</option>
                  <option value={1}>标准</option>
                  <option value={1.5}>一份半</option>
                </select>
              </div>
            ))}
            <button className="btn-primary" style={{ width: '100%', marginTop: 12 }} onClick={confirm} disabled={busy}>
              确认这顿
            </button>
          </div>
        </section>
      )}

      {result && (
        <section className="section">
          <h2 className="section-title">这一顿</h2>
          <div className="card">
            <div className="kcal-top">
              <span className="kcal-number">{result.subtotal_kcal}</span>
              <span className="kcal-unit">kcal</span>
              <span className="kcal-target">今天累计 {result.day_total_kcal}</span>
            </div>
            <div style={{ marginTop: 10 }}>
              {result.items.map((item) => (
                <div key={item.dish_id} style={{ display: 'flex', justifyContent: 'space-between', padding: '5px 0', fontSize: 14 }}>
                  <span>
                    {item.name}
                    {item.estimated && <span className="badge warn">估算</span>}
                  </span>
                  <span style={{ fontVariantNumeric: 'tabular-nums' }}>{item.kcal}</span>
                </div>
              ))}
            </div>
            {result.items.some((i) => i.estimated) && (
              <div className="hint">「估算」指份量按你调整的比例折算，菜品本身来自菜品表。</div>
            )}
            {result.suggestion && <div className="hint">{result.suggestion.text}</div>}
          </div>
        </section>
      )}

      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
