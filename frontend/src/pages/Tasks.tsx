import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import type { ActionCategory, CareAction, Task, TaskPlan, TaskPlanItem } from '../api/types'
import { Toast } from '../components/Common'

const CATEGORIES: { value: ActionCategory | ''; label: string }[] = [
  { value: '', label: '全部' },
  { value: 'hydrate', label: '饮水' },
  { value: 'feed', label: '进食' },
  { value: 'play', label: '陪伴' },
  { value: 'groom', label: '清洁' },
  { value: 'litter', label: '如厕' },
  { value: 'safety', label: '安全' },
  { value: 'rest', label: '休息' },
]

const CATEGORY_LABEL: Record<string, string> = Object.fromEntries(
  CATEGORIES.filter((c) => c.value).map((c) => [c.value, c.label]),
)

export default function Tasks() {
  const [category, setCategory] = useState<ActionCategory | ''>('')
  const [actions, setActions] = useState<CareAction[] | null>(null)
  const [plan, setPlan] = useState<TaskPlan | null>(null)
  const [planned, setPlanned] = useState<string[]>([])
  const [options, setOptions] = useState<Task[]>([])
  const [expanded, setExpanded] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [planBusy, setPlanBusy] = useState(false)
  const [toast, setToast] = useState('')
  const inFlight = useRef(new Set<string>())

  useEffect(() => {
    api.careActions().then((r) => setActions(r.items)).catch(() => setToast('动作库读取失败'))
  }, [])

  useEffect(() => {
    loadPlan()
  }, [])

  async function loadPlan() {
    setPlanBusy(true)
    try {
      const [next, today] = await Promise.all([api.taskPlan(), api.today()])
      setPlan(next)
      setPlanned(today.pending_tasks.map((task) => task.action_id))
      setOptions(today.pending_tasks)
      setExpanded(null)
    } catch (error) {
      setToast(error instanceof Error ? error.message : '生成建议失败，请稍后重试')
    } finally {
      setPlanBusy(false)
    }
  }

  async function adopt(item: TaskPlanItem) {
    if (inFlight.current.has(item.action_id)) return
    inFlight.current.add(item.action_id)
    setBusyId(item.action_id)
    try {
      const result = await api.adoptTaskPlan(item.action_id, item.reason)
      setPlanned((prev) => (prev.includes(item.action_id) ? prev : [...prev, item.action_id]))
      if (!result.reused) setOptions((prev) => [...prev, result.task])
      setToast(result.reused ? '这一件已经在待办里了' : '已加入今日待办')
    } catch (error) {
      setToast(error instanceof Error ? error.message : '采纳失败')
    } finally {
      inFlight.current.delete(item.action_id)
      setBusyId((current) => current === item.action_id ? null : current)
    }
  }

  async function handleTask(id: string, action: 'complete' | 'skip') {
    if (inFlight.current.has(id)) return
    inFlight.current.add(id)
    setBusyId(id)
    try {
      if (action === 'complete') {
        const result = await api.completeTask(id)
        setToast(`好感度 +${result.affection_delta}，积分 +${result.points_delta}`)
      } else {
        const result = await api.skipTask(id)
        setToast(result.tomorrow_change)
      }
      setOptions((prev) => prev.filter((t) => t.task_id !== id))
    } catch (error) {
      setToast(error instanceof Error ? error.message : '操作失败')
    } finally {
      inFlight.current.delete(id)
      setBusyId(null)
    }
  }

  return (
    <>
      <section className="section">
        <h2 className="section-title">今日建议</h2>
        <div className="card">
          <div className="ai-journal-kicker">
            <span>任务编排</span>
            <span className="badge">{plan?.degraded ? '规则匹配' : '模型挑选'}</span>
          </div>
          <div className="hint">
            由模型从固定动作库中挑选。动作标题、时长与积分一律取自库内定义，模型只决定「先做哪一件、为什么」。
          </div>
          <button className="btn-ghost" style={{ width: '100%', marginTop: 12 }} onClick={loadPlan} disabled={planBusy}>
            {planBusy ? '挑选中…' : '重新挑选'}
          </button>
          {plan && <div className="hint" style={{ marginTop: 8 }}>{plan.notice}</div>}
        </div>

        {plan?.items.map((item) => {
          const adopted = planned.includes(item.action_id)
          return (
            <div className="card task-card" key={item.action_id}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 8 }}>
                <div style={{ fontSize: 15 }}>
                  <span className="plan-no">{item.priority}</span>
                  {item.title}
                </div>
                <div className="dish-meta">{item.duration_min} 分钟 · +{item.points} 积分</div>
              </div>
              <div className="dish-meta">{item.reason}</div>
              <div className="task-actions">
                <button className="btn-primary" onClick={() => adopt(item)} disabled={adopted || busyId === item.action_id}>
                  {adopted ? '已在待办' : busyId === item.action_id ? '加入中…' : '加入今日待办'}
                </button>
              </div>
            </div>
          )
        })}

        {options.map((task) => (
          <div className="card task-card" key={task.task_id}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 8 }}>
              <div style={{ fontSize: 15 }}>{task.label}</div>
              <div className="dish-meta">{task.duration_min} 分钟 · +{task.points} 积分</div>
            </div>
            <div className="dish-meta">{task.reason}</div>
            <div className="task-actions">
              <button className="icon-btn" onClick={() => handleTask(task.task_id, 'skip')} disabled={busyId === task.task_id || busyId !== null}>略过</button>
              <button className="btn-primary" onClick={() => handleTask(task.task_id, 'complete')} disabled={busyId === task.task_id || busyId !== null}>
                {busyId === task.task_id ? '处理中…' : '完成'}
              </button>
            </div>
          </div>
        ))}
      </section>

      <section className="section">
        <h2 className="section-title">固定照护动作库</h2>
        <div className="card">
          <div className="chips">
            {CATEGORIES.map((item) => (
              <button
                key={item.value}
                className={`chip${category === item.value ? ' active' : ''}`}
                onClick={() => setCategory(item.value)}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="hint">一个动作标识永远对应同一套步骤与积分，不由模型现场生成，便于三日验证时固定变量。</div>
        </div>

        <div className="card" style={{ padding: 0 }}>
          {!actions && <div className="empty">正在读取…</div>}
          {actions?.filter((a) => !category || a.category === category).map((action) => (
            <div className="dish-row" key={action.action_id} style={{ padding: '12px 16px', display: 'block' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
                <div className="dish-name">
                  {action.title}
                  <span className="badge">{CATEGORY_LABEL[action.category] ?? action.category}</span>
                </div>
                <div className="dish-meta">{action.duration_min} 分钟 · +{action.points}</div>
              </div>
              <button
                className="btn-ghost"
                style={{ width: '100%', marginTop: 8 }}
                onClick={() => setExpanded(expanded === action.action_id ? null : action.action_id)}
              >
                {expanded === action.action_id ? '收起步骤' : '查看步骤'}
              </button>
              {expanded === action.action_id && (
                <ol style={{ margin: '10px 0 0', paddingLeft: 18, fontSize: 14, lineHeight: 1.9 }}>
                  {action.steps.map((step) => <li key={step}>{step}</li>)}
                </ol>
              )}
            </div>
          ))}
        </div>
      </section>

      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
