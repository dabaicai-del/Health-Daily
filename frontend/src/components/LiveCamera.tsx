import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { AvatarStateCode, DetectedEvent, Species } from '../api/types'
import { CaptureError, createFrameSource, type FrameSource, type PreviewHandle } from '../capture'
import { AvatarSprite, type AvatarSkin } from './AvatarSprite'

const BEHAVIOR_LABEL: Record<string, string> = {
  drinking: '饮水',
  eating: '进食',
  active: '活动',
  low_activity: '少动',
  scratching: '抓挠',
  near_hazard: '靠近危险',
  vomiting: '呕吐',
  unknown: '未知',
}

/** 固定机位底图：16:10 客厅俯视，已裁去生成水印 */
const STILL = '/media/live-room.jpg'

/** 手机前后置。桌面只有一个镜头时 ideal 约束会回落到默认设备，不会报错。 */
type Facing = 'user' | 'environment'

function pad(n: number) {
  return n < 10 ? `0${n}` : String(n)
}

/** 当天某个时刻在 24 小时刻度上的百分比位置 */
function timePercent(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return null
  return ((d.getHours() * 60 + d.getMinutes()) / 1440) * 100
}

interface AvatarPip {
  state: AvatarStateCode
  species: Species
  decorations: string[]
  skin: AvatarSkin | null
}

interface Props {
  petName: string
  stateLabel: string
  events: DetectedEvent[]
  device?: string
  /** 全屏监控视图里的数字分身小窗；不传则只显示画面，不显示小窗 */
  avatar?: AvatarPip
}

/** 把取帧层的预览句柄贴到指定 video。全屏与普通视图共用同一个流，不重复 getUserMedia。 */
function paintVideo(video: HTMLVideoElement | null, preview: PreviewHandle | null) {
  if (!video) return
  if (!preview || preview.type === 'none') {
    video.srcObject = null
    video.removeAttribute('src')
    return
  }
  if (preview.type === 'stream') {
    video.srcObject = preview.stream
    video.removeAttribute('src')
  } else {
    video.srcObject = null
    video.src = preview.url
  }
  void video.play().catch(() => undefined)
}

/** 断开时清掉 video 引用，避免解码器占用；不关闭流本身（由 source.close 负责）。 */
function clearVideo(video: HTMLVideoElement | null) {
  if (!video) return
  video.pause()
  video.srcObject = null
  video.removeAttribute('src')
  video.load()
}

export function LiveCamera({ petName, stateLabel, events, device = '客厅 · 吸顶广角', avatar }: Props) {
  const [now, setNow] = useState(() => new Date())
  const [live, setLive] = useState(false)
  const [notice, setNotice] = useState('')
  const [pending, setPending] = useState(false)
  const [fullscreen, setFullscreen] = useState(false)
  const [facing, setFacing] = useState<Facing>('environment')
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const fsVideoRef = useRef<HTMLVideoElement | null>(null)
  const sourceRef = useRef<FrameSource | null>(null)
  const previewRef = useRef<PreviewHandle | null>(null)

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000)
    return () => window.clearInterval(timer)
  }, [])

  /** 离开页面时释放设备，避免指示灯常亮。 */
  useEffect(() => {
    return () => {
      sourceRef.current?.close()
      sourceRef.current = null
      previewRef.current = null
      clearVideo(videoRef.current)
      clearVideo(fsVideoRef.current)
    }
  }, [])

  const latest = events[0]
  const confidence = latest ? Math.round(latest.confidence * 100) : null

  const marks = useMemo(
    () =>
      events
        .map((e) => ({ id: e.event_id, left: timePercent(e.detected_at), label: BEHAVIOR_LABEL[e.behavior_code] ?? e.behavior_code }))
        .filter((m): m is { id: string; left: number; label: string } => m.left !== null),
    [events],
  )

  const date = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
  const clock = `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`

  /** 切换全屏时把同一个流贴到新的 video 上，不重新申请权限。 */
  useEffect(() => {
    const target = fullscreen ? fsVideoRef.current : videoRef.current
    if (live && previewRef.current) paintVideo(target, previewRef.current)
  }, [fullscreen, live])

  /** 全屏期间锁滚动、支持 Esc 退出；退出后恢复原滚动位置。 */
  useEffect(() => {
    if (!fullscreen) return
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setFullscreen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = previous
      window.removeEventListener('keydown', onKey)
    }
  }, [fullscreen])

  /** 打开或重新打开摄像头。切换前后置时先释放旧流，避免两个镜头同时占用。 */
  async function openCamera(targetFacing: Facing) {
    if (pending) return
    setPending(true)
    try {
      sourceRef.current?.close()
      sourceRef.current = null
      const source = createFrameSource('webcam', { facingMode: targetFacing })
      const preview = await source.open()
      sourceRef.current = source
      previewRef.current = preview
      // 切换镜头会换流：先清掉另一个 video 上可能残留的旧流引用，再贴新流
      clearVideo(fullscreen ? videoRef.current : fsVideoRef.current)
      paintVideo(fullscreen ? fsVideoRef.current : videoRef.current, preview)
      setFacing(targetFacing)
      setLive(true)
      setNotice(
        `${targetFacing === 'user' ? '前置' : '后置'}镜头已接入，画面只在本机解码，不上传`,
      )
    } catch (error) {
      // open() 中途失败也要释放，避免流泄漏导致摄像头指示灯常亮
      sourceRef.current?.close()
      sourceRef.current = null
      previewRef.current = null
      setLive(false)
      setNotice(
        error instanceof CaptureError
          ? `${error.hint || error.message}，继续使用固定机位画面`
          : '摄像头接入失败，可继续使用固定机位画面',
      )
    } finally {
      setPending(false)
    }
  }

  function disconnectCamera() {
    sourceRef.current?.close()
    sourceRef.current = null
    previewRef.current = null
    clearVideo(videoRef.current)
    clearVideo(fsVideoRef.current)
    setLive(false)
    setNotice('已切回固定机位画面')
  }

  function toggleCamera() {
    if (live) {
      disconnectCamera()
      return
    }
    void openCamera(facing)
  }

  /** 前后置切换：已接入时立刻换流；未接入时只记住选择，下次接入生效。 */
  function flipFacing() {
    const next: Facing = facing === 'user' ? 'environment' : 'user'
    setFacing(next)
    if (live) {
      void openCamera(next)
    } else {
      setNotice(`已选择${next === 'user' ? '前置' : '后置'}镜头，接入时生效`)
    }
  }

  const facingLabel = facing === 'user' ? '前置' : '后置'
  const overlay = fullscreen
    ? createPortal(
        <div className="cam-fs" role="dialog" aria-modal="true" aria-label="摄像头全屏画面">
          <div className={`cam-fs-frame${live ? ' is-live' : ''}`}>
            <img className="cam-fs-still" src={STILL} alt={`${petName}所在房间的固定机位画面`} />
            <video ref={fsVideoRef} className="cam-fs-video" muted playsInline autoPlay />

            <div className="cam-fs-grid" />
            <div className="cam-fs-scan" />
            <div className="cam-fs-vignette" />

            <div className="cam-fs-top">
              <span className={`live-cam-dot${live ? ' is-live' : ''}`} />
              <span className="cam-fs-tag">{live ? 'LIVE' : '固定机位'}</span>
              <span className="cam-fs-device">{live ? `本机 · ${facingLabel}镜头` : device}</span>
              <span className="cam-fs-clock">{clock}</span>
              <button
                type="button"
                className="cam-fs-close"
                onClick={() => setFullscreen(false)}
                aria-label="退出全屏画面"
                title="退出全屏（Esc）"
              >
                退出 ✕
              </button>
            </div>

            {/* 数字分身小窗：像视频通话里的自己，始终压在摄像头画面右上角 */}
            {avatar && (
              <div className="cam-fs-pip">
                <div className="cam-fs-pip-art">
                  <AvatarSprite
                    state={avatar.state}
                    species={avatar.species}
                    decorations={avatar.decorations}
                    skin={avatar.skin}
                    size={112}
                  />
                </div>
                <span className="cam-fs-pip-label">{petName} · 数字分身</span>
              </div>
            )}

            <div className="cam-fs-detect" aria-hidden>
              <span className="cam-fs-detect-name">{petName}</span>
              <span className="cam-fs-detect-meta">{stateLabel}{confidence !== null && ` · ${confidence}%`}</span>
              <i className="live-cam-corner tl" />
              <i className="live-cam-corner tr" />
              <i className="live-cam-corner bl" />
              <i className="live-cam-corner br" />
            </div>

            {notice && <div className="cam-fs-notice">{notice}</div>}

            <div className="cam-fs-controls">
              <button type="button" className="cam-fs-btn" onClick={flipFacing} disabled={pending} aria-label={`切换到${facing === 'user' ? '后置' : '前置'}镜头`}>
                {pending ? '切换中…' : `⇄ ${facingLabel}镜头`}
              </button>
              <button type="button" className="cam-fs-btn primary" onClick={toggleCamera} disabled={pending} aria-label={live ? '断开本机摄像头' : '接入本机摄像头'}>
                {pending ? '连接中…' : live ? '断开摄像头' : '接入摄像头'}
              </button>
            </div>
          </div>
        </div>,
        document.body,
      )
    : null

  return (
    <>
      <figure className="live-cam">
        <div className="live-cam-bar">
          <span className={`live-cam-dot${live ? ' is-live' : ''}`} />
          <span className="live-cam-tag">{live ? 'LIVE' : '实时'}</span>
          <span className="live-cam-dev">{device}</span>
          <span className="live-cam-spec">1080P · 25fps · H.265</span>
          <button
            type="button"
            className="live-cam-action"
            onClick={flipFacing}
            disabled={pending}
            title="切换手机前置 / 后置镜头，桌面只有一个镜头时回落到默认设备"
            aria-label={`切换到${facing === 'user' ? '后置' : '前置'}镜头`}
          >
            镜头 {facingLabel}
          </button>
          <button
            type="button"
            className="live-cam-action"
            onClick={() => setFullscreen(true)}
            title="全屏查看监控画面，可与数字分身小窗同屏"
            aria-label="全屏查看监控画面"
          >
            全屏
          </button>
          <button
            type="button"
            className="live-cam-action"
            onClick={toggleCamera}
            disabled={pending}
            title="用本机摄像头替换固定机位画面，画面不出本机"
            aria-label={live ? '断开本机摄像头' : '接入本机摄像头'}
          >
            {pending ? '连接中…' : live ? '断开本机摄像头' : '接入本机摄像头'}
          </button>
          <span className="live-cam-clock">
            <span className="live-cam-date">{date}</span> {clock}
          </span>
        </div>

        <div className={`live-cam-frame${live ? ' is-live' : ''}`}>
          <img className="live-cam-still" src={STILL} alt={`${petName}所在房间的摄像头画面`} />
          <video ref={videoRef} className="live-cam-video" muted playsInline autoPlay />

          <div className="live-cam-grid" />
          <div className="live-cam-scan" />
          <div className="live-cam-vignette" />

          {/* 识别框：定位宠物在画面中的位置，标签跟随当前状态 */}
          <div className="live-cam-detect" aria-hidden>
            <div className="live-cam-detect-labels">
              <span className="live-cam-detect-name">{petName}</span>
              <span className="live-cam-detect-meta">
                {stateLabel}
                {confidence !== null && ` · ${confidence}%`}
              </span>
            </div>
            <i className="live-cam-corner tl" />
            <i className="live-cam-corner tr" />
            <i className="live-cam-corner bl" />
            <i className="live-cam-corner br" />
          </div>

          <div className="live-cam-foot" aria-hidden>
            <span className="live-cam-foot-key">今日关键时刻</span>
            <div className="live-cam-track">
              {marks.map((m) => (
                <span key={m.id} className="live-cam-track-dot" style={{ left: `${m.left}%` }} title={`${m.label} · ${m.id}`} />
              ))}
              <span className="live-cam-track-now" style={{ left: `${((now.getHours() * 60 + now.getMinutes()) / 1440) * 100}%` }} />
            </div>
            <span className="live-cam-foot-count">{marks.length ? `${marks.length} 段已判定` : '今天还没有判定'}</span>
          </div>
        </div>

        <figcaption className="live-cam-caption">
          <span className="live-cam-caption-no">FIG. 00</span>
          摄像头实时画面 · 每 3 秒抽一帧做行为判定，画面只在本机解码，只上传结构与依据
          {notice && <em className="live-cam-notice">{notice}</em>}
        </figcaption>
      </figure>
      {overlay}
    </>
  )
}
