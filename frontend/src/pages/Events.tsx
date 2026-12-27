import { BEHAVIOR_LABEL, BEHAVIOR_OPTIONS, isManualOnly } from '../behaviors'
import { useCallback, useEffect, useRef, useState, type ChangeEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, usingMock } from '../api/client'
import type { AiStatus, BehaviorCode, BehaviorEpisode, CareAction, DetectedEvent, MediaSourcesData, SourceKind } from '../api/types'
import { Toast } from '../components/Common'
import { EmptyState } from '../components/EmptyArt'
import { ContinuousObservation } from '../components/ContinuousObservation'
import { CaptureError, createFrameSource, nativeBridge, type FrameSource } from '../capture'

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

/** 片段时间是 UTC ISO，显示要按产品时区（UTC+8）换算，否则差 8 小时。 */
const CN_CLOCK = new Intl.DateTimeFormat('zh-CN', {
  hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Shanghai',
})
function clock(iso: string): string {
  const moment = new Date(iso)
  return Number.isNaN(moment.getTime()) ? iso : CN_CLOCK.format(moment)
}

/** 4100 的展示文案：降级（没检测到食盆）要说清为什么，而不是抛一句通用「证据不足」。 */
function unreliableText(response: { reason: string; message: string }): string {
  if (response.reason === 'no_container') return '检测到没有食盆，已忽略这次进食判断。'
  if (response.reason === 'no_animal') return '没有检测到猫，已忽略本次行为判断。'
  return response.message
}

export default function Events() {
  const [sources, setSources] = useState<MediaSourcesData | null>(null)
  const [sourcesError, setSourcesError] = useState(false)
  const [actions, setActions] = useState<CareAction[]>([])
  const [event, setEvent] = useState<DetectedEvent | null>(null)
  const [history, setHistory] = useState<DetectedEvent[]>([])
  const [selectedAction, setSelectedAction] = useState<string>('')
  const [corrected, setCorrected] = useState<BehaviorCode | ''>('')
  const [unreliable, setUnreliable] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [selectedBehavior, setSelectedBehavior] = useState<BehaviorCode | ''>('')
  const [toast, setToast] = useState('')
  const [aiFrame, setAiFrame] = useState<string | null>(null)
  const [aiFrames, setAiFrames] = useState<string[]>([])
  const [aiSource, setAiSource] = useState<SourceKind>('video')
  const [aiBusy, setAiBusy] = useState(false)
  const [species, setSpecies] = useState<'cat' | 'dog'>('cat')
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null)
  const [confirmedTask, setConfirmedTask] = useState<string | null>(null)
  const [historyError, setHistoryError] = useState(false)
  const [captureBusy, setCaptureBusy] = useState(false)
  const [observing, setObserving] = useState(false)
  const [captureNotice, setCaptureNotice] = useState('')
  const [captureFailure, setCaptureFailure] = useState<CaptureError | null>(null)
  const [episodes, setEpisodes] = useState<BehaviorEpisode[] | null>(null)
  const [episodeNotice, setEpisodeNotice] = useState('')
  const mediaFileInputRef = useRef<HTMLInputElement>(null)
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
  }, [])

  useEffect(() => {
    loadSources()
    api.careActions().then((r) => setActions(r.items)).catch(() => undefined)
    api.pet().then((p) => setSpecies(p.species)).catch(() => undefined)
    api.aiStatus().then(setAiStatus).catch(() => setAiStatus(null))
    loadHistory()
    // 行为片段：只读展示。读失败按"没有片段"处理并说明，不让整页报错。
    api.episodes()
      .then((r) => { setEpisodes(r.items); setEpisodeNotice(r.notice) })
      .catch(() => { setEpisodes([]); setEpisodeNotice('行为片段读取失败，稍后可重试') })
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
      setAiFrame(null)
      setAiFrames([])
      setCaptureNotice('')
      setCaptureFailure(null)
      setEvent(null)
      setToast(`已切换到${SOURCE_LABEL[source]}`)
    } catch (error) {
      setToast(error instanceof Error ? error.message : '切换失败，请稍后重试')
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
        setUnreliable(unreliableText(response))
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
    e.currentTarget.value = ''
    setCaptureFailure(null)
    setCaptureNotice('')
    setAiSource('video')
    setAiFrame(null)
    setAiFrames([])
    if (file.type.startsWith('video/')) {
      setCaptureBusy(true)
      setCaptureNotice('正在从视频中抽取三帧画面…')
      try {
        const frames = await sampleVideo(file)
        setAiFrames(frames)
        setAiFrame(frames[1] ?? frames[0] ?? null)
        setCaptureNotice('已按开头、中间、结尾抽取 3 帧，识别将结合前后画面变化。')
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
    setCaptureFailure(null)
    if (usingMock) { setCaptureNotice('当前为演示模式，请在下方选择一种行为进行演示。'); return }
    const active = sources.active_source
    if (active === 'video') {
      mediaFileInputRef.current?.click()
      return
    }
    if (active === 'simulated') {
      setCaptureNotice('模拟来源不读取画面，请在下方演示区选择行为。')
      return
    }
    setCaptureBusy(true)
    setAiFrame(null)
    setAiFrames([])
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
        if (!selected) throw new CaptureError('no_device', '没有可用的网络摄像头', '请在桌面版中配置并启用摄像头')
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
      const failure = error instanceof CaptureError
        ? error
        : new CaptureError('unknown', '取帧失败', '检查摄像头连接后重试')
      setCaptureFailure(failure)
      setCaptureNotice(failure.message)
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
    setCorrected('')
    try {
      const response = await api.aiRecognize(aiFrames.length ? aiFrames : aiFrame, species, undefined, { source: aiSource })
      if (!response.reliable) {
        setUnreliable(unreliableText(response))
        return
      }
      const result = response.result
      setEvent(result.event)
      setSelectedAction(result.event.suggested_action_ids[0] ?? '')
      loadHistory()
    } catch (error) {
      setToast(error instanceof Error ? error.message : '识别服务暂时不可用')
    } finally {
      setAiBusy(false)
    }
  }

  const dataLabel = (id: string) => actions.find((a) => a.action_id === id)?.title ?? id

  async function confirm() {
    if (!event) return
    if (!selectedAction) {
      setToast('请先选择照护动作')
      return
    }
    setBusy(true)
    try {
      const result = await api.confirmEvent(event.event_id, selectedAction, corrected || undefined)
      setToast(`任务已生成并关联「${dataLabel(selectedAction)}」，可在今日页完成`)
      setConfirmedTask(result.task.label)
      setEvent(null)
      setCorrected('')
      await loadHistory()
    } catch (error) {
      setToast(error instanceof Error ? error.message : '确认失败，请稍后重试')
    } finally {
      setBusy(false)
    }
  }

  if (sourcesError && !sources) {
    return (
      <section className="section">
        <div className="card">
          <div className="empty">画面来源读取失败。</div>
          <div className="hint" style={{ marginTop: 8 }}>请检查网络后重试。</div>
          <button className="btn-secondary" style={{ marginTop: 12 }} onClick={loadSources}>重试</button>
        </div>
      </section>
    )
  }

  if (!sources) return <div className="empty">正在读取画面来源…</div>

  const sourceStatus = sources.active_source === 'rtsp'
    ? '桌面版可用，浏览器版需改用图片或其他摄像头'
    : sources.active_source === 'simulated'
      ? '演示模式，不读取真实画面'
      : '可从当前设备抓取画面'

  return (
    <>
      <section className="section">
        <h2 className="section-title">选择画面来源</h2>
        <div className="card">
          <p className="hint">连接摄像头只显示实时画面，不会自动开始识别。选好来源后，可手动识别一帧，也可单独开启连续观察。</p>
          <div className="chips">
            {sources.items.map((item) => (
              <button
                key={item.source}
                className={`chip${sources.active_source === item.source ? ' active' : ''}`}
                onClick={() => switchSource(item.source)}
                disabled={captureBusy || aiBusy}
                aria-pressed={sources.active_source === item.source}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="source-summary" aria-live="polite">
            <div><span>当前来源</span><strong>{SOURCE_LABEL[sources.active_source]}</strong></div>
            <div><span>当前状态</span><strong>{sourceStatus}</strong></div>
            <div><span>下一步</span><strong>{sources.active_source === 'simulated' ? '选择一个演示行为' : '到下方进行单次识别'}</strong></div>

          </div>
          {/* 演示入口收进折叠区：这条页面的主线是看真实画面，不是造事件 */}
          <details className="demo-block">
            <summary>手动记录或演示流程</summary>
            <div className="hint">仅用于无设备演示，不读取真实画面。标「仅演示」的行为系统不会自动判定。</div>
            <div className="chips" style={{ marginTop: 8 }}>
              {BEHAVIOR_OPTIONS.map((b) => (
                <button key={b.value} className={`chip${selectedBehavior === b.value ? ' active' : ''}`} onClick={() => setSelectedBehavior(b.value)} disabled={busy}>
                  {b.label}
                  {b.manualOnly && <span className="chip-tag">仅演示</span>}
                </button>
              ))}
            </div>
            {selectedBehavior && isManualOnly(selectedBehavior) && (
              <div className="hint" role="note">
                「{BEHAVIOR_LABEL[selectedBehavior]}」当前只能人工录入：系统没有这一类的识别能力，
                这里生成的事件仅用于走通流程，不代表模型判得出来。
              </div>
            )}
            <button className="btn-secondary" style={{ width: '100%' }} onClick={() => selectedBehavior && detect(selectedBehavior)} disabled={!selectedBehavior || busy}>
              {busy ? '正在生成演示事件…' : selectedBehavior ? '生成演示事件' : '请先选择行为'}
            </button>
          </details>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">行为片段</h2>
        <p className="hint" style={{ margin: '0 0 8px' }}>
          把短时间内连续的观察整理成一段，方便回看当天宠物的活动变化。
        </p>
        {episodes === null && <div className="empty">正在读取…</div>}
        {episodes !== null && episodes.length === 0 && (
          <div className="card">
            <div className="dish-meta">{episodeNotice || '今天还没有观测行。'}</div>
          </div>
        )}
        {episodes?.map((item) => (
          <div className="card task-card" key={`${item.behavior}-${item.start_at}`}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 8 }}>
              <div style={{ fontSize: 15 }}>{item.label || item.behavior}</div>
              <div className="dish-meta">
                {Math.round(item.duration)} 秒 · 置信度 {Math.round(item.confidence * 100)}%
              </div>
            </div>
            <div className="dish-meta">
              {clock(item.start_at)} – {clock(item.end_at)} · {item.trigger}
            </div>
          </div>
        ))}
      </section>

      <section className="section" id="single-observation">
        <h2 className="section-title">单次画面识别</h2>
        <div className="card">
          <div className="hint" role="note" style={{ marginBottom: 10 }}>
            {aiStatus?.recognition_notice ?? (aiStatus?.vision
              ? `当前识别方式：${aiStatus.vision_kind === 'local_baseline' ? '本机粗分类' : '画面识别'}。已验证范围有限，休息、舔毛等未覆盖行为可能被误判。`
              : '当前暂不支持画面识别；示例规则不会分析真实画面。')}
          </div>
          <div className="hint" style={{ marginTop: 10 }}>
            使用上面选定的画面来源抓取一帧，或选择本机图片／短视频。识别结果会先供你核对，确认前不会生成照护任务。
          </div>
          <div className="ai-frame-row" aria-label="单帧识别步骤">
            <button className="btn-secondary" onClick={captureFrame} disabled={captureBusy || aiBusy || observing}>
              {captureBusy ? '正在取帧…' : `从${SOURCE_LABEL[sources.active_source]}抓取`}
            </button>
            <label className="ai-frame-pick">
              {aiFrame ? '更换图片或视频' : '选择图片或视频'}
              <input id="event-frame-file" ref={mediaFileInputRef} type="file" accept="image/*,video/*" onChange={handleFrame} disabled={captureBusy || aiBusy} hidden />
            </label>
            <label className="ai-frame-pick">
              拍摄照片
              <input type="file" accept="image/*" capture="environment" onChange={handleFrame} disabled={captureBusy || aiBusy} hidden />
            </label>
            {aiFrame && <img className="ai-frame-thumb" src={aiFrame} alt="本机抓帧预览" />}
            {aiFrames.length > 1 && <span className="badge">视频 {aiFrames.length} 帧</span>}
            <button className="btn-primary" onClick={aiDetect} disabled={aiBusy || captureBusy || !aiFrame}>
              {aiBusy ? '正在识别…' : '开始识别'}
            </button>
          </div>
          {captureNotice && <div className="hint" style={{ marginTop: 8 }}>{captureNotice}</div>}

          {captureFailure && (
            <div className="capture-recovery" role="alert">
              <div>{captureFailure.hint || '检查设备后重试，或改用本机图片／视频。'}</div>
              <div className="capture-recovery-actions">
                <button type="button" onClick={() => void captureFrame()} disabled={captureBusy || aiBusy || observing}>重新取帧</button>
                <button type="button" onClick={() => mediaFileInputRef.current?.click()} disabled={captureBusy || aiBusy}>选择图片或视频</button>
                {captureFailure.code === 'permission_denied' && window.pawnews?.openCameraSettings && (
                  <button type="button" onClick={() => {
                    const showSteps = () => setCaptureNotice('在 Windows 设置 → 隐私和安全性 → 摄像头中开启访问后，再重新取帧。')
                    void window.pawnews?.openCameraSettings?.().then(({ opened }) => {
                      if (!opened) showSteps()
                    }).catch(showSteps)
                  }} disabled={captureBusy}>打开摄像头权限</button>
                )}
              </div>
            </div>
          )}

          <div className="hint" style={{ marginTop: 8 }}>
            画面不清晰时，建议更换图片后重试。
          </div>
        </div>
      </section>

      <ContinuousObservation species={species} onRunningChange={setObserving} captureBusy={captureBusy} />

      {unreliable && (
        <section className="section">
          <div className="card">
            <div style={{ fontSize: 14 }}>{unreliable}</div>
            <div className="hint">证据不足时不会生成任务。可更换画面来源重试，或在「照护」页手动选择照护任务。</div>
          </div>
        </section>
      )}

      {event && (
        <section className="section">
          <h2 className="section-title">识别结果待确认</h2>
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
                {event.ai_generated ? ' · 自动判定' : event.simulated ? ' · 演示数据' : ''}
              </div>
              <div className="dish-meta">证据编号 {event.evidence_ref}（原画面不落库）</div>
            </div>

            <div className="field" style={{ marginTop: 14 }}>
              <label className="dish-meta">如判定有误，可更正为</label>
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
                <option value="">维持原判定</option>                {BEHAVIOR_OPTIONS.map((b) => (
                  <option key={b.value} value={b.value}>{b.label}</option>
                ))}
              </select>
            </div>

            <div className="field">
              <label className="dish-meta">选择照护动作</label>
              <div className="chips">
                {event.suggested_action_ids.length === 0 && <span className="hint">当前行为没有预置照护动作，请从下方选择。</span>}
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
            <div className="hint">确认前可修改识别行为与照护任务。</div>
          </div>
        </section>
      )}

      {confirmedTask && !event && (
        <section className="section" aria-live="polite">
          <div className="card">
            <div className="evidence-trace-title">任务已生成</div>
            <div>{confirmedTask}已加入今日待办，识别结果与复核记录已保存。</div>
            <Link className="btn-primary inline-action" to="/" onClick={() => setConfirmedTask(null)}>前往今日待办</Link>
          </div>
        </section>
      )}

      <section className="section">
        <h2 className="section-title">今日识别记录</h2>
        <div className="card" style={{ padding: 0 }}>
          {historyError && <div className="empty">识别记录读取失败。<button className="text-action" onClick={loadHistory}>重新读取</button></div>}
          {!historyError && history.length === 0 && (
            <EmptyState
              kind="events"
              title="暂无识别记录"
              description="完成一次画面识别后，识别结果会按时间记录在此。"
              action={<button className="btn-secondary" onClick={() => mediaFileInputRef.current?.click()} disabled={captureBusy || aiBusy}>选择图片或视频</button>}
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
                  {item.reason}
                  {item.corrected_behavior && ` · 已更正：${BEHAVIOR_LABEL[item.original_behavior_code ?? 'unknown'] ?? item.original_behavior_code} → ${BEHAVIOR_LABEL[item.corrected_behavior] ?? item.corrected_behavior}`}
                </div>
              </div>
              <div className="dish-meta">{Math.round(item.confidence * 100)}%</div>
            </div>
          ))}
        </div>
      </section>

      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
