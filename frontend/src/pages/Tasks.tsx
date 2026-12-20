import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import { businessToday } from '../businessDay'
import type { ActionCategory, CareAction, Task, TaskPlan, TaskPlanItem } from '../api/types'
import { Toast } from '../components/Common'
import { actionResolution, markAction, sessionVersion } from '../taskState'

/**
 * 桌面壳里弹一条系统通知；浏览器里没有这个桥，静默跳过。
 *
 * 只在「真的产生了新任务」时调用 —— 拿它做"已保存"这类提示会把系统通知用成噪音，
 * 用户很快就把通知关掉，等真正需要叫他的时候反而叫不醒。
 */
function notifyNewTask(label: string, minutes: number) {
  const bridge = window.pawnews
  if (!bridge?.notify) return
  void bridge.notify({
    title: '微光·独白 · 今日照护已安排',
    body: `${label} · 预计 ${minutes} 分钟`,
  }).catch(() => undefined)
}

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

/* 建议按业务日缓存一次：同一天来回切页不再重算；换天或重置后自动失效。 */
let planCache: { day: string; version: number; plan: TaskPlan } | null = null
let planRequest: Promise<TaskPlan> | null = null

function fetchPlan(): Promise<TaskPlan> {
  const day = businessToday()
  const version = sessionVersion()
  if (planCache?.day === day && planCache.version === version) return Promise.resolve(planCache.plan)
  if (!planRequest) {
    planRequest = api.taskPlan().then((plan) => {
      planCache = { day, version, plan }
      return plan
    }).finally(() => { planRequest = null })
  }
  return planRequest
}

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
      const [next, today] = await Promise.all([fetchPlan(), api.today()])
      setPlan(next)
      setPlanned(today.pending_tasks.map((task) => task.action_id))
      setOptions(today.pending_tasks)
      // 刷新后按服务端的今日结果回填，建议卡不会又变回「可加入」。
      today.resolved_actions.done.forEach((id) => markAction(id, 'done'))
      today.resolved_actions.skipped.forEach((id) => markAction(id, 'skipped'))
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
      const result = await api.adoptTaskPlan(item.action_id, item.reason, item.detail, item.window)
      /* 后端可能复用今天已有的任务：已完成、已略过的都不该再变回待办。
         两个分支都要按状态回填，否则界面会显示「已在待办」而实际没有。 */
      if (result.task.status === 'done') {
        markAction(item.action_id, 'done')
        setToast('今天这件已经做过了')
        return
      }
      if (result.task.status === 'skipped') {
        markAction(item.action_id, 'skipped')
        setToast('今天这件已经略过了')
        return
      }
      setPlanned((prev) => (prev.includes(item.action_id) ? prev : [...prev, item.action_id]))
      if (!result.reused) setOptions((prev) => [...prev, result.task])
      setToast(result.reused ? '这一件已经在待办里了' : '已加入今日待办')
      // 复用的旧任务不重复打扰：只有真的新增了待办才弹系统通知
      if (!result.reused) notifyNewTask(result.task.label, result.task.duration_min)
    } catch (error) {
      setToast(error instanceof Error ? error.message : '采纳失败')
    } finally {
      inFlight.current.delete(item.action_id)
      setBusyId((current) => current === item.action_id ? null : current)
    }
  }

  /**
   * 导出 .ics 并触发下载。
   *
   * 用 blob 而不是 window.open：接口要 Authorization 头，新标签页带不了 token。
   * 授权一个 URL 对象就立刻 revoke，避免长任务列表点多次后泄漏 blob。
   */
  async function downloadCalendar(task: Task) {
    try {
      const blob = await api.taskCalendar(task.task_id)
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `pawnews-${task.task_id}.ics`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(url)
      setToast('已导出日历文件，可导入手机或电脑的日历应用')
    } catch (error) {
      setToast(error instanceof Error ? error.message : '导出日历失败')
    }
  }

  async function handleTask(id: string, action: 'complete' | 'skip') {
    if (inFlight.current.has(id)) return
    inFlight.current.add(id)
    setBusyId(id)
    try {
      const task = options.find(item => item.task_id === id)
      if (action === 'complete') {
        const result = await api.completeTask(id)
        // 后端返回 verification_link，把「完成」和「这条照护验证了什么」连起来（评审第 5 条）。
        // 只展示动作库里已有的名称，不生成新结论、不冒充多日验证。
        const clue = result.verification_link && task
          ? ` · 已记录「${task.label}」的验证线索`
          : ''
        setToast(`好感度 +${result.affection_delta}，积分 +${result.points_delta}${clue}`)
      } else {
        const result = await api.skipTask(id)
        setToast(result.tomorrow_change)
      }
      if (task) {
        markAction(task.action_id, action === 'complete' ? 'done' : 'skipped')
        setPlanned(prev => prev.filter(actionId => actionId !== task.action_id))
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
        <p className="hint" style={{ margin: '0 0 4px' }}>选择一件适合今天的照护任务。</p>

        {plan?.items.map((item) => {
          const adopted = planned.includes(item.action_id)
          const resolved = actionResolution(item.action_id)
          return (
            <div className="card task-card" key={item.action_id}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 8 }}>
                <div style={{ fontSize: 15 }}>
                  <span className="plan-no">{item.priority}</span>
                  {item.title}
                </div>
                <div className="dish-meta">
                  {item.window_label ? `${item.window_label} · ` : ''}
                  {item.duration_min} 分钟 · +{item.points} 积分
                </div>
              </div>
              <div className="dish-meta">{item.reason}</div>
              {item.detail && <div className="plan-detail">{item.detail}</div>}
              {item.evidence?.length > 0 && (
                <div className="plan-evidence">
                  <span className="plan-evidence-label">今日记录</span>
                  {item.evidence.join('；')}
                </div>
              )}
              <div className="task-actions">
                {resolved
                  ? <span className={`task-state${resolved === 'done' ? ' is-done' : ''}`}>{resolved === 'done' ? '今天已完成' : '今天已略过'}</span>
                  : adopted
                    ? <span className="task-state">已加入今日待办</span>
                  : (
                    <button className="btn-primary" onClick={() => adopt(item)} disabled={adopted || busyId === item.action_id}>
                      {busyId === item.action_id ? '加入中…' : '加入今日待办'}
                    </button>
                  )}
              </div>
            </div>
          )
        })}

        {plan && plan.items.length === 0 && (
          <div className="card task-card">
            <div className="dish-meta">今日暂无新的照护建议，可直接从下方待办中选择。</div>
          </div>
        )}
      </section>

      {options.length > 0 && (
        <section className="section">
          <h2 className="section-title">今天要做的</h2>
          {options.map((task) => (
            <div className="card task-card" key={task.task_id}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 8 }}>
                <div style={{ fontSize: 15 }}>{task.label}</div>
                <div className="dish-meta">
                  {task.window_label ? `${task.window_label} · ` : ''}
                  {task.duration_min} 分钟 · +{task.points} 积分
                </div>
              </div>
              <div className="dish-meta">{task.reason}</div>
              {task.detail && <div className="task-detail">{task.detail}</div>}
              <div className="task-actions">
                <button className="icon-btn" onClick={() => void downloadCalendar(task)} disabled={busyId === task.task_id}>
                  加入日历
                </button>
                <button className="icon-btn" onClick={() => handleTask(task.task_id, 'skip')} disabled={busyId === task.task_id || busyId !== null}>略过</button>
                <button className="btn-primary" onClick={() => handleTask(task.task_id, 'complete')} disabled={busyId === task.task_id || busyId !== null}>
                  {busyId === task.task_id ? '处理中…' : '完成'}
                </button>
              </div>
            </div>
          ))}
        </section>
      )}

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
