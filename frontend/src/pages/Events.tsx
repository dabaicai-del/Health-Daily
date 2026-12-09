import { useCallback, useEffect, useRef, useState, type ChangeEvent } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { AiStatus, BehaviorCode, CareAction, DetectedEvent, MediaSourcesData, QualityInsights, SourceKind } from '../api/types'
import { Toast } from '../components/Common'
import { EmptyState } from '../components/EmptyArt'
import { ContinuousObservation } from '../components/ContinuousObservation'
import { CaptureError, createFrameSource, nativeBridge, type FrameSource } from '../capture'

const BEHAVIOR_OPTIONS: { value: BehaviorCode; label: string }[] = [
  { value: 'drinking', label: '饮水' },
  { value: 'eating', label: '进食' },
  { value: 'active', label: '活动中' },
  { value: 'low_activity', label: '活动减少' },
  { value: 'scratching', label: '频繁挠抓' },
  { value: 'near_hazard', label: '靠近危险区' },
  { value: 'vomiting', label: '疑似呕吐' },
]

const BEHAVIOR_LABEL: Record<string, string> = Object.fromEntries(
  BEHAVIOR_OPTIONS.map((b) => [b.value, b.label]),
)
const SOURCE_LABEL: Record<SourceKind, string> = {
  dji: '大疆摄像头', camera: '本机摄像头', rtsp: '网络摄像头', video: '本地视频', simulated: '模拟事件',
}
const BUCKET_LABEL: Record<string, string> = {
  normal: '常规', watch: '需关注', alert: '需立即处理',
}
const CORRECTED_ACTIONS: Partial<Record<BehaviorCode, string[]>> = {
  drinking: ['care_water_refresh'], eating: ['care_feed'], active: ['care_play'],
  low_activity: ['care_play', 'care_observe'], scratching: ['care_groom', 'care_observe'],
  near_hazard: ['care_window_check'], vomiting: ['care_observe'],
}

export default function Events() {
  const [sources, setSources] = useState<MediaSourcesData | null>(null)
  const [sourcesError, setSourcesError] = useState(false)
  const [actions, setActions] = useState<CareAction[]>([])
  const [event, setEvent] = useState<DetectedEvent | null>(null)
  const [history, setHistory] = useState<DetectedEvent[]>([])
  const [quality, setQuality] = useState<QualityInsights | null>(null)
  const [selectedAction, setSelectedAction] = useState<string>('')
  const [corrected, setCorrected] = useState<BehaviorCode | ''>('')
  const [unreliable, setUnreliable] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null)
  const [aiFrame, setAiFrame] = useState<string | null>(null)
  const [aiFrames, setAiFrames] = useState<string[]>([])
  const [aiSource, setAiSource] = useState<SourceKind>('video')
  const [aiNotice, setAiNotice] = useState('')
  const [aiBusy, setAiBusy] = useState(false)
  const [species, setSpecies] = useState<'cat' | 'dog'>('cat')
  const [confirmedTask, setConfirmedTask] = useState<string | null>(null)
  const [historyError, setHistoryError] = useState(false)
  const [captureBusy, setCaptureBusy] = useState(false)
  const [observing, setObserving] = useState(false)
  const [captureNotice, setCaptureNotice] = useState('')
  const captureRef = useRef<FrameSource | null>(null)

  const loadSources = useCallback(() => {
    api.mediaSources()
      .then((s) => { setSources(s); setSourcesError(false) })
      .catch(() => setSourcesError(true))
  }, [])

  const loadHistory = useCallback(() => {
    setHistoryError(false)
    api.eventsToday()
      .then((r) => setHistory(r.items))
      .catch(() => setHistoryError(true))
    api.qualityInsights().then(setQuality).catch(() => setQuality(null))
  }, [])

  useEffect(() => {
    loadSources()
    api.careActions().then((r) => setActions(r.items)).catch(() => undefined)
    api.aiStatus().then(setAiStatus).catch(() => undefined)
    api.pet().then((p) => setSpecies(p.species)).catch(() => undefined)
    loadHistory()
  }, [loadSources, loadHistory])

  useEffect(() => () => {
    captureRef.current?.close()
    captureRef.current = null
  }, [])

  async function switchSource(source: SourceKind) {
    try {
      await api.setMediaSource(source)
      const next = await api.mediaSources()
      setSources(next)
      setEvent(null)
      setToast(`已切换到${SOURCE_LABEL[source]}：${next.items.find((s) => s.source === source)?.note ?? ''}`)
    } catch (error) {
      setToast(error instanceof Error ? error.message : '切换失败')
    }
  }

  async function detect(hint?: BehaviorCode) {
    setBusy(true)
    setUnreliable(null)
    setEvent(null)
    setCorrected('')
    try {
      const response = await api.detectEvent(hint)
      if (!response.reliable) {
        setUnreliable(response.message)
        return
      }
      setEvent(response.event)
      setSelectedAction(response.event.suggested_action_ids[0] ?? '')
      loadHistory()
    } catch (error) {
      setToast(error instanceof Error ? error.message : '识别服务暂时不可用')
    } finally {
      setBusy(false)
    }
  }

  async function sampleVideo(file: File): Promise<string[]> {
    const url = URL.createObjectURL(file)
    const video = document.createElement('video')
    video.muted = true
    video.playsInline = true
    video.preload = 'metadata'
    video.style.cssText = 'position:fixed;left:-9999px;width:1px;height:1px;opacity:0;pointer-events:none;'
    document.body.appendChild(video)
    try {
      await new Promise<void>((resolve, reject) => {
        const timeout = window.setTimeout(() => reject(new Error('视频读取超时，请换一个文件')), 15000)
        video.onloadedmetadata = () => { window.clearTimeout(timeout); resolve() }
        video.onerror = () => { window.clearTimeout(timeout); reject(new Error('视频读取失败')) }
        video.src = url
      })
      const duration = Number.isFinite(video.duration) ? video.duration : 0
      if (!duration) throw new Error('视频时长无效')
      const times = [duration * 0.15, duration * 0.5, duration * 0.85]
      const frames: string[] = []
      for (const time of times) {
        await new Promise<void>((resolve, reject) => {
          const timeout = window.setTimeout(() => reject(new Error('视频解码超时，请换一个文件')), 15000)
          video.onseeked = () => { window.clearTimeout(timeout); resolve() }
          video.onerror = () => { window.clearTimeout(timeout); reject(new Error('视频定位失败')) }
          video.currentTime = Math.min(time, Math.max(0, duration - 0.05))
        })
        if (!video.videoWidth || !video.videoHeight) throw new Error('视频没有可用画面')
        const scale = Math.min(1, 960 / Math.max(video.videoWidth, video.videoHeight))
        const canvas = document.createElement('canvas')
        canvas.width = Math.max(1, Math.round(video.videoWidth * scale))
        canvas.height = Math.max(1, Math.round(video.videoHeight * scale))
        const context = canvas.getContext('2d')
        if (!context) throw new Error('当前环境无法抽取视频画面')
        context.drawImage(video, 0, 0, canvas.width, canvas.height)
        frames.push(canvas.toDataURL('image/jpeg', 0.82))
      }
      return frames
    } finally {
      URL.revokeObjectURL(url)
      video.removeAttribute('src')
      video.load()
      video.remove()
    }
  }

  async function handleFrame(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file) return
    setAiSource('video')
    setAiFrame(null)
    setAiFrames([])
    if (file.type.startsWith('video/')) {
      setCaptureBusy(true)
      setCaptureNotice('正在从视频抽取三张连续帧…')
      try {
        const frames = await sampleVideo(file)
        setAiFrames(frames)
        setAiFrame(frames[1] ?? frames[0] ?? null)
        setCaptureNotice('已从视频开头、中间、结尾抽取 3 帧，将结合前后变化识别。')
      } catch (error) {
        setCaptureNotice(error instanceof Error ? error.message : '视频抽帧失败')
      } finally {
        setCaptureBusy(false)
      }
      return
    }
    const reader = new FileReader()
    reader.onload = () => {
      const image = new Image()
      image.onload = () => {
        const scale = Math.min(1, 960 / Math.max(image.naturalWidth, image.naturalHeight))
        const canvas = document.createElement('canvas')
        canvas.width = Math.max(1, Math.round(image.naturalWidth * scale))
        canvas.height = Math.max(1, Math.round(image.naturalHeight * scale))
        const context = canvas.getContext('2d')
        if (!context) { setCaptureNotice('当前环境无法读取图片'); return }
        context.drawImage(image, 0, 0, canvas.width, canvas.height)
        const next = canvas.toDataURL('image/jpeg', 0.82)
        setAiFrame(next)
        setAiFrames([next])
      }
      image.onerror = () => setCaptureNotice('图片解码失败，请改用 JPG 或 PNG')
      image.src = typeof reader.result === 'string' ? reader.result : ''
    }
    reader.onerror = () => setCaptureNotice('文件读取失败，请重新选择')
    reader.readAsDataURL(file)
  }

  async function captureFrame() {
    if (!sources) return
    const active = sources.active_source
    if (active === 'video') {
      document.getElementById('event-frame-file')?.click()
      return
    }
    if (active === 'simulated') {
      setCaptureNotice('模拟来源不需要画面，可直接使用上方演示行为。')
      return
    }
    setCaptureBusy(true)
    setCaptureNotice('正在连接并等待画面…')
    captureRef.current?.close()
    captureRef.current = null
    try {
      let source: FrameSource
      if (active === 'rtsp') {
        const bridge = nativeBridge()
        if (!bridge) throw new CaptureError('not_supported', '浏览器不能直接读取 RTSP', '请使用桌面版并配置网络摄像头')
        const candidates = await bridge.listSources()
        const selected = candidates.find((item) => item.kind === 'rtsp' && item.available)
        if (!selected) throw new CaptureError('no_device', '没有可用的 RTSP 来源', '请在 desktop/sources.json 中配置并启用摄像头')
        source = createFrameSource('rtsp', { sourceId: selected.id })
      } else {
        source = createFrameSource('webcam', { facingMode: 'environment' })
      }
      captureRef.current = source
      await source.open()
      let frame = null
      for (let attempt = 0; attempt < 5; attempt += 1) {
        try {
          frame = await source.grab()
          break
        } catch (error) {
          if (!(error instanceof CaptureError) || error.code !== 'busy' || attempt === 4) throw error
          await new Promise((resolve) => window.setTimeout(resolve, 250))
        }
      }
      if (!frame) throw new CaptureError('busy', '画面尚未就绪', '稍后再试一次')
      setAiFrame(frame.dataUrl)
      setAiSource(active)
      setAiFrames([frame.dataUrl])
      setCaptureNotice(`已从${SOURCE_LABEL[active]}抓取 ${frame.width}×${frame.height} 单帧，可开始识别。`)
    } catch (error) {
      setCaptureNotice(error instanceof CaptureError ? (error.hint || error.message) : '取帧失败，请检查设备后重试。')
    } finally {
      captureRef.current?.close()
      captureRef.current = null
      setCaptureBusy(false)
    }
  }

  async function aiDetect() {
    if (!aiFrame) {
      setCaptureNotice('请先抓取画面，或选择本机图片／视频。')
      return
    }
    setAiBusy(true)
    setUnreliable(null)
    setEvent(null)
    setAiNotice('')
    setCorrected('')
    try {
      const response = await api.aiRecognize(aiFrames.length ? aiFrames : aiFrame, species, undefined, { source: aiSource })
      if (!response.reliable) {
        setUnreliable(response.message)
        return
      }
      const result = response.result
      setEvent(result.event)
      setSelectedAction(result.event.suggested_action_ids[0] ?? '')
      setAiNotice(result.notice)
      loadHistory()
    } catch (error) {
      setToast(error instanceof Error ? error.message : 'AI 识别服务暂时不可用')
    } finally {
      setAiBusy(false)
    }
  }

  const dataLabel = (id: string) => actions.find((a) => a.action_id === id)?.title ?? id

  async function confirm() {
    if (!event) return
    if (!selectedAction) {
      setToast('先选一个照护动作')
      return
    }
    setBusy(true)
    try {
      const result = await api.confirmEvent(event.event_id, selectedAction, corrected || undefined)
      setToast(`已生成任务并挂到「${dataLabel(selectedAction)}」，到今日页完成`)
      setConfirmedTask(result.task.label)
      setEvent(null)
      setCorrected('')
      await loadHistory()
    } catch (error) {
      setToast(error instanceof Error ? error.message : '确认失败')
    } finally {
      setBusy(false)
    }
  }

  if (sourcesError && !sources) {
    return (
      <section className="section">
        <div className="card">
          <div className="empty">画面来源没能读出来。</div>
          <div className="hint" style={{ marginTop: 8 }}>确认后端已启动后重试。</div>
          <button className="btn-secondary" style={{ marginTop: 12 }} onClick={loadSources}>重试</button>
        </div>
      </section>
    )
  }

  if (!sources) return <div className="empty">正在读取画面来源…</div>

  const activeSource = sources.items.find((item) => item.source === sources.active_source)
  const sourceStatus = sources.active_source === 'rtsp'
    ? '桌面版可用，浏览器版需改用图片或其他摄像头'
    : sources.active_source === 'simulated'
      ? '演示模式，不读取真实画面'
      : '可从当前设备抓取画面'

  return (
    <>
      <ContinuousObservation species={species} onRunningChange={setObserving} />
      <section className="section">
        <h2 className="section-title">画面来源</h2>
        <div className="card">
          <div className="chips">
            {sources.items.map((item) => (
              <button
                key={item.source}
                className={`chip${sources.active_source === item.source ? ' active' : ''}`}
                onClick={() => switchSource(item.source)}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="source-summary" aria-live="polite">
            <div><span>当前来源</span><strong>{SOURCE_LABEL[sources.active_source]}</strong></div>
            <div><span>当前状态</span><strong>{sourceStatus}</strong></div>
            <div><span>下一步</span><strong>{sources.active_source === 'simulated' ? '选择一个演示行为' : '抓取一帧，或选择本机图片'}</strong></div>
            {activeSource?.note && <p>{activeSource.note}</p>}
          </div>
          <button className="btn-primary" style={{ width: '100%', marginTop: 14 }} onClick={() => detect()} disabled={busy}>
            {busy ? '生成演示事件中…' : '生成一次演示事件'}
          </button>
          <div className="hint">这一组只用于无设备演示，不读取摄像头画面：</div>
          <div className="chips" style={{ marginTop: 8 }}>
            {BEHAVIOR_OPTIONS.map((b) => (
              <button key={b.value} className="chip" onClick={() => detect(b.value)} disabled={busy}>
                {b.label}
              </button>
            ))}
          </div>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">AI 视觉行为识别</h2>
        <div className="card">
          <div className="hatch-status">
            <span className={`status-dot${aiStatus && !aiStatus.degraded ? ' live' : ''}`} />
            {aiStatus?.notice ?? '正在读取 AI 服务状态…'}
          </div>
          <div className="hint" style={{ marginTop: 10 }}>
            抓取一帧，或选择本机图片／视频；视频抽取 3 帧。识别时图片会发送至所配置的云模型服务，本项目不保存原图。
          </div>
          <div className="ai-frame-row" aria-label="AI 单帧识别步骤">
            <button className="btn-secondary" onClick={captureFrame} disabled={captureBusy || observing}>
              {captureBusy ? '正在取帧…' : `1. 从${SOURCE_LABEL[sources.active_source]}抓取`}
            </button>
            <label className="ai-frame-pick">
              {aiFrame ? '2. 已选画面 · 点击更换' : '2. 选择图片或视频'}
              <input id="event-frame-file" type="file" accept="image/*,video/*" onChange={handleFrame} disabled={captureBusy || aiBusy} hidden />
            </label>
            <label className="ai-frame-pick">
              手机拍一张
              <input type="file" accept="image/*" capture="environment" onChange={handleFrame} disabled={captureBusy || aiBusy} hidden />
            </label>
            {aiFrame && <img className="ai-frame-thumb" src={aiFrame} alt="本机抓帧预览" />}
            {aiFrames.length > 1 && <span className="badge">视频 {aiFrames.length} 帧</span>}
            <button className="btn-primary" onClick={aiDetect} disabled={aiBusy || captureBusy || !aiFrame}>
              {aiBusy ? '模型判定中…' : '3. 用 AI 识别画面'}
            </button>
          </div>
          {captureNotice && <div className="hint" style={{ marginTop: 8 }}>{captureNotice}</div>}
          {aiNotice && <div className="ai-note">{aiNotice}</div>}
          <div className="hint" style={{ marginTop: 8 }}>
            模型只描述可见动作，不推断病因、不下诊断；判定为「看不清」或置信度过低时按证据不足处理，不生成任务。
          </div>
        </div>
      </section>

      {unreliable && (
        <section className="section">
          <div className="card">
            <div style={{ fontSize: 14 }}>{unreliable}</div>
            <div className="hint">证据不足时不生成任务，也不会弹错误。可换一个来源重试，或到「任务」页手动挑一项。</div>
          </div>
        </section>
      )}

      {event && (
        <section className="section">
          <h2 className="section-title">识别到一件事，请你定</h2>
          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
              <div style={{ fontSize: 15, fontWeight: 500 }}>{BEHAVIOR_LABEL[event.behavior_code] ?? event.behavior_code}</div>
              <div className={`badge${event.bucket === 'alert' ? ' warn' : ''}`}>{BUCKET_LABEL[event.bucket]}</div>
            </div>
            <div className="evidence-trace">
              <div className="evidence-trace-title">依据</div>
              <div>{event.reason}</div>
              <div className="dish-meta">
                置信度 {Math.round(event.confidence * 100)}% · 来源 {SOURCE_LABEL[event.source]}
                {event.ai_generated ? ' · AI 判定' : event.simulated ? ' · 演示数据' : ''}
              </div>
              <div className="dish-meta">证据编号 {event.evidence_ref}（原画面不落库）</div>
            </div>

            <div className="field" style={{ marginTop: 14 }}>
              <label className="dish-meta">如果判定不对，可以纠正</label>
              <select
                className="select"
                value={corrected}
                onChange={(e) => {
                  const next = e.target.value as BehaviorCode | ''
                  setCorrected(next)
                  const recommended = next ? (CORRECTED_ACTIONS[next] ?? []) : event.suggested_action_ids
                  setSelectedAction(actions.find((a) => recommended.includes(a.action_id))?.action_id ?? '')
                }}
              >
                <option value="">维持原判定</option>
                {BEHAVIOR_OPTIONS.map((b) => (
                  <option key={b.value} value={b.value}>{b.label}</option>
                ))}
              </select>
            </div>

            <div className="field">
              <label className="dish-meta">挑一个照护动作</label>
              <div className="chips">
                {event.suggested_action_ids.length === 0 && <span className="hint">当前行为没有固定映射，请从下方选。</span>}
                {((corrected ? (CORRECTED_ACTIONS[corrected] ?? []) : event.suggested_action_ids).length > 0
                  ? actions.filter((a) => (corrected ? (CORRECTED_ACTIONS[corrected] ?? []) : event.suggested_action_ids).includes(a.action_id))
                  : actions
                ).map((a) => (
                  <button
                    key={a.action_id}
                    className={`chip${selectedAction === a.action_id ? ' active' : ''}`}
                    onClick={() => setSelectedAction(a.action_id)}
                  >
                    {a.title}
                  </button>
                ))}
              </div>
            </div>
            <button className="btn-primary" style={{ width: '100%' }} onClick={confirm} disabled={busy}>
              确认并生成任务
            </button>
            <div className="hint">动作来自固定库，不由模型现场生成；纠正记录会进入证据链。</div>
          </div>
        </section>
      )}

      {confirmedTask && !event && (
        <section className="section" aria-live="polite">
          <div className="card">
            <div className="evidence-trace-title">任务已经准备好</div>
            <div>{confirmedTask}已加入今天的待办，识别结果和复核记录也已保存。</div>
            <Link className="btn-primary inline-action" to="/" onClick={() => setConfirmedTask(null)}>去完成照护</Link>
          </div>
        </section>
      )}

      <section className="section">
        <h2 className="section-title">今日事件</h2>
        <div className="card" style={{ padding: 0 }}>
          {historyError && <div className="empty">事件记录读取失败。<button className="text-action" onClick={loadHistory}>重新读取</button></div>}
          {!historyError && history.length === 0 && (
            <EmptyState
              kind="events"
              title="还没有事件"
              description="触发一次行为识别，今天看到的动作会按时间收进这里。"
            />
          )}
          {history.map((item) => (
            <div className="reminder" key={item.event_id}>
              <div className="reminder-main">
                <div className="reminder-label">
                  {BEHAVIOR_LABEL[item.behavior_code] ?? item.behavior_code}
                  <span className={`badge${item.bucket === 'alert' ? ' warn' : ''}`}>{BUCKET_LABEL[item.bucket]}</span>
                </div>
                <div className="dish-meta">
                  {item.reason}{item.ai_generated && ' · AI 判定'}
                  {item.corrected_behavior && ` · 主人纠正：${BEHAVIOR_LABEL[item.original_behavior_code ?? 'unknown'] ?? item.original_behavior_code} → ${BEHAVIOR_LABEL[item.corrected_behavior] ?? item.corrected_behavior}`}
                </div>
              </div>
              <div className="dish-meta">{Math.round(item.confidence * 100)}%</div>
            </div>
          ))}
        </div>
      </section>

      {quality && (
        <section className="section">
          <h2 className="section-title">识别质量与产品价值</h2>
          <div className="card">
            <div className="chips">
              <span className="badge">样本 {quality.sample_size}</span>
              <span className="badge">真实 AI {quality.ai_sample_size}</span>
              <span className="badge">规则/演示 {quality.simulated_sample_size}</span>
              <span className="badge">已复核 {quality.reviewed_count}</span>
              <span className="badge">纠正 {quality.corrected_count}</span>
            </div>
            <div className="cover-meta" style={{ marginTop: 14 }}>
              <div className="cover-stat"><b>{quality.calibrated_accuracy == null ? '—' : `${Math.round(quality.calibrated_accuracy * 100)}%`}</b><span>复核代理准确率</span></div>
              <div className="cover-stat"><b>{quality.correction_rate == null ? '—' : `${Math.round(quality.correction_rate * 100)}%`}</b><span>主人纠正率</span></div>
              <div className="cover-stat"><b>{quality.average_confidence == null ? '—' : `${Math.round(quality.average_confidence * 100)}%`}</b><span>AI 平均置信度</span></div>
            </div>
            <div className="hint" style={{ marginTop: 10 }}>{quality.notice}</div>
            {Object.keys(quality.correction_pairs).length > 0 && (
              <div className="hint" style={{ marginTop: 8 }}>
                纠正方向：{Object.entries(quality.correction_pairs).map(([pair, count]) => {
                  const [from, to] = pair.split('->')
                  return `${BEHAVIOR_LABEL[from] ?? from} → ${BEHAVIOR_LABEL[to] ?? to} ${count} 次`
                }).join('；')}
              </div>
            )}
            <div className="evidence-trace" style={{ marginTop: 14 }}>
              <div className="evidence-trace-title">和普通摄像头的区别</div>
              <div>普通摄像头提供画面与回放；爪讯把画面整理成带依据的事件，允许主人纠正，并把确认结果连到照护任务。</div>
              <div className="dish-meta" style={{ marginTop: 6 }}>当前可行动事件 {quality.comparison.pawnews.actionable_events} 条 · 已具备回溯链路 {quality.comparison.pawnews.traceability ? '是' : '待产生事件'}</div>
            </div>
          </div>
        </section>
      )}

      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
