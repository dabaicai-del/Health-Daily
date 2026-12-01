import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import type { CareAdvice, DetectedEvent, PetLine, TodayData, TomorrowAdjustment } from '../api/types'
import { AvatarSprite, type AvatarSkin } from '../components/AvatarSprite'
import { LiveCamera } from '../components/LiveCamera'
import { Privacy, Toast } from '../components/Common'
import { EmptyState } from '../components/EmptyArt'

const SOURCE_LABEL: Record<string, string> = { dji: '大疆摄像头', video: '本地视频', simulated: '模拟事件' }
const SKIN_KEY = 'pet_care_custom_skin'

function loadCustomSkin(): AvatarSkin | null {
  try {
    const raw = localStorage.getItem(SKIN_KEY)
    return raw ? (JSON.parse(raw) as AvatarSkin) : null
  } catch {
    return null
  }
}

export default function Today() {
  const [data, setData] = useState<TodayData | null>(null)
  const [events, setEvents] = useState<DetectedEvent[]>([])
  const [tomorrow, setTomorrow] = useState<TomorrowAdjustment | null>(null)
  const [advice, setAdvice] = useState<CareAdvice | null>(null)
  const [line, setLine] = useState<PetLine | null>(null)
  const [expanded, setExpanded] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [toast, setToast] = useState('')
  const [customSkin] = useState<AvatarSkin | null>(loadCustomSkin)
  const [loadError, setLoadError] = useState(false)

  const load = useCallback(async () => {
    setLoadError(false)
    try {
      const today = await api.today()
      setData(today)
      const [list, adjustment, careAdvice, petLine] = await Promise.allSettled([
        api.eventsToday(), api.tomorrow(), api.careAdvice(), api.petLine(),
      ])
      setEvents(list.status === 'fulfilled' ? list.value.items : [])
      setTomorrow(adjustment.status === 'fulfilled' ? adjustment.value : null)
      setAdvice(careAdvice.status === 'fulfilled' ? careAdvice.value : null)
      setLine(petLine.status === 'fulfilled' ? petLine.value : null)
    } catch (error) {
      setLoadError(true)
      throw error
    }
  }, [])

  useEffect(() => {
    load().catch(() => setToast('读取数据失败，请稍后再试'))
  }, [load])

  async function handleTask(taskId: string, action: 'complete' | 'skip') {
    setBusyId(taskId)
    try {
      if (action === 'complete') {
        const result = await api.completeTask(taskId)
        setToast(`好感度 +${result.affection_delta}，积分 +${result.points_delta}`)
      } else {
        const result = await api.skipTask(taskId)
        setToast(result.tomorrow_change)
      }
      await load()
    } catch (error) {
      setToast(error instanceof Error ? error.message : '操作失败')
    } finally {
      setBusyId(null)
    }
  }

  if (!data && loadError) return (
    <section className="section">
      <div className="card">
        <div className="empty">今天的数据暂时没能读出来。</div>
        <div className="hint" style={{ marginTop: 8 }}>可能是后端还在启动，也可能是网络短暂中断。</div>
        <button className="btn-secondary" style={{ marginTop: 12 }} onClick={() => load().catch(() => setToast('重试失败，请检查后端'))}>重新读取</button>
      </div>
    </section>
  )
  if (!data) return <div className="empty" aria-live="polite">正在读取今天的数据…</div>

  const avatar = data.avatar
  const affectionPercent = Math.max(0, Math.min(100, avatar.affection))

  return (
    <>
      {/* 首屏第一眼：摄像头实景。先看见它，再看到它的数字分身。
          全屏时把当前状态与皮肤传进去，数字分身作为小窗叠在画面角上。 */}
      <LiveCamera
        petName={data.pet.name}
        stateLabel={avatar.state_label}
        events={events}
        avatar={{
          state: avatar.state,
          species: data.pet.species,
          decorations: avatar.decorations,
          skin: customSkin,
        }}
      />

      {/* 杂志封面：编辑编号 + 超大衬线标题 + 立绘破格主视觉 + 大数字数据 */}
      <section className="cover-hero">
        <div className="cover-copy">
          <div className="cover-kicker">No. 001&nbsp;&nbsp;/&nbsp;&nbsp;今日档案 · 数字分身</div>
          <h2 className="cover-title">
            {data.pet.name}今天<br />
            <span className="cover-title-accent">还好吗</span>
          </h2>
          <p className="cover-lede">
            一面摄像头，读懂它独自在家的每一段日常。
            所有判断都写明依据，形象的变化有据可查。
          </p>
          <div className="cover-meta">
            <div className="cover-stat">
              <b>{avatar.affection}</b><span>好感度</span>
            </div>
            <div className="cover-stat">
              <b>{avatar.points}</b><span>积分</span>
            </div>
            <div className="cover-stat">
              <b>{avatar.level}</b><span>等级</span>
            </div>
          </div>
          <div className="progress" aria-label={`好感度 ${avatar.affection}%`}>
            <div className="progress-bar" style={{ width: `${affectionPercent}%` }} />
          </div>
          <div className="cover-state">
            <span className="cover-state-dot" />当前状态 · {avatar.state_label}
          </div>
          {line && (
            <div className="pet-line">
              「{line.line}」
              <span className="pet-line-from">{data.pet.name}</span>
            </div>
          )}
        </div>
        <figure className="cover-stage">
          <AvatarSprite
            state={avatar.state}
            species={data.pet.species}
            decorations={avatar.decorations}
            skin={customSkin}
            size={260}
          />
          <figcaption className="fig-caption">FIG. 01 — 实时状态驱动的虚拟形象</figcaption>
        </figure>
      </section>

      {avatar.last_change && (
        <div className="cover-trace">
          <span className="cover-trace-tag">变化有据</span>
          <span>{avatar.last_change.basis}</span>
          <span className="cover-trace-ref">任务 {avatar.last_change.task_id}</span>
        </div>
      )}

      <section className="section">
        <h2 className="section-title">现在的照护任务</h2>
        <div className="lead-card">
          <span className="lead-no">01</span>
          <div>
            <div className="lead-title">{data.next_action.label}</div>
            <div className="dish-meta">{data.next_action.reason}</div>
            <div className="hint">今日事件 {data.event_count} 条 · 待办 {data.pending_tasks.length} 项</div>
          </div>
        </div>

        {data.pending_tasks.length === 0 && (
          <div className="card empty-state-card">
            <EmptyState
              kind="tasks"
              title="今天没有待办"
              description="可以到「事件」页触发一次识别，或在「任务」页挑一项。"
            />
          </div>
        )}

        {data.pending_tasks.map((task, index) => {
          const source = task.source_event_id
            ? events.find((e) => e.event_id === task.source_event_id)
            : undefined
          return (
            <div className="card task-card" key={task.task_id}>
              <div className="task-head">
                <span className="task-no">{String(index + 2).padStart(2, '0')}</span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div className="task-title">{task.label}</div>
                  <div className="dish-meta">{task.reason}</div>
                </div>
                <div className="task-points">+{task.points}<small>积分</small></div>
              </div>
              <div className="chips" style={{ marginTop: 10 }}>
                <span className="badge">{task.visibility === 'checkable' ? '可判定' : '仅计时'}</span>
                <span className="badge">{task.duration_min} 分钟</span>
                {task.source_event_id && <span className="badge">来自事件 {task.source_event_id}</span>}
                {task.simulated && <span className="badge warn">演示数据</span>}
              </div>
              {task.source_event_id && (
                <button className="btn-ghost" style={{ marginTop: 10, width: '100%' }} onClick={() => setExpanded(expanded === task.task_id ? null : task.task_id)}>
                  {expanded === task.task_id ? '收起依据 ↑' : '查看判定依据 ↓'}
                </button>
              )}
              {expanded === task.task_id && (
                <div className="evidence-trace" style={{ marginTop: 8 }}>
                  {source ? (
                    <>
                      <div className="evidence-trace-title">行为判定依据</div>
                      <div>{source.reason}</div>
                      <div className="dish-meta">
                        置信度 {Math.round(source.confidence * 100)}% · 分档 {source.bucket} · 来源 {SOURCE_LABEL[source.source] ?? source.source}
                      </div>
                      <div className="dish-meta">本机证据标识 {source.evidence_ref}（原画面不上传）</div>
                    </>
                  ) : (
                    <div>该任务由主人手动选择，没有关联事件。</div>
                  )}
                </div>
              )}
              <div className="task-actions">
                <button className="icon-btn" onClick={() => handleTask(task.task_id, 'skip')} disabled={busyId === task.task_id}>
                  略过
                </button>
                <button className="btn-primary" onClick={() => handleTask(task.task_id, 'complete')} disabled={busyId === task.task_id}>
                  {busyId === task.task_id ? '处理中…' : '完成照护'}
                </button>
              </div>
            </div>
          )
        })}
      </section>

      {tomorrow && (
        <section className="section">
          <h2 className="section-title">明天只改这一处</h2>
          <div className="card tomorrow-card">
            <span className="tomorrow-mark">↑</span>
            {tomorrow.changes.map((change) => (
              <div key={change.text} className="tomorrow-line">{change.text}</div>
            ))}
            {tomorrow.hypothesis && (
              <div className="hint" style={{ marginTop: 10 }}>
                正在验证：{tomorrow.hypothesis.statement}（第 {tomorrow.hypothesis.day_index} / {tomorrow.hypothesis.days_total} 天，一次只改一个变量）
              </div>
            )}
            <div className="hint">{tomorrow.verification}</div>
          </div>
        </section>
      )}

      {advice && (
        <section className="section">
          <h2 className="section-title">今日照护手记</h2>
          <div className="card ai-journal">
            <div className="ai-journal-kicker">
              每日收口
              <span className={`badge${advice.degraded ? '' : ' warn'}`}>
                {advice.degraded ? '规则文案' : '大模型生成'}
              </span>
            </div>
            <div className="ai-journal-headline">{advice.headline}</div>
            <div className="ai-journal-advice">{advice.advice}</div>
            <p className="ai-journal-note">{advice.note}</p>
            <div className="hint" style={{ marginTop: 10 }}>{advice.notice}</div>
          </div>
        </section>
      )}

      <Privacy {...data.privacy} />
      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
