import { useEffect, useMemo, useRef, useState } from 'react'
import type { DetectedEvent } from '../api/types'
import { CaptureError, createFrameSource, type FrameSource } from '../capture'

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

function pad(n: number) {
  return n < 10 ? `0${n}` : String(n)
}

/** 当天某个时刻在 24 小时刻度上的百分比位置 */
function timePercent(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return null
  return ((d.getHours() * 60 + d.getMinutes()) / 1440) * 100
}

interface Props {
  petName: string
  stateLabel: string
  events: DetectedEvent[]
  device?: string
}

export function LiveCamera({ petName, stateLabel, events, device = '客厅 · 吸顶广角' }: Props) {
  const [now, setNow] = useState(() => new Date())
  const [live, setLive] = useState(false)
  const [notice, setNotice] = useState('')
  const [pending, setPending] = useState(false)
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const sourceRef = useRef<FrameSource | null>(null)

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000)
    return () => window.clearInterval(timer)
  }, [])

  // 离开页面时释放设备，避免指示灯常亮
  useEffect(() => {
    return () => {
      sourceRef.current?.close()
      sourceRef.current = null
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

  async function connectCamera() {
    if (live) {
      sourceRef.current?.close()
      sourceRef.current = null
      if (videoRef.current) {
        videoRef.current.srcObject = null
        videoRef.current.removeAttribute('src')
      }
      setLive(false)
      setNotice('已切回固定机位画面')
      return
    }
    setPending(true)
    try {
      // 取帧层统一入口：以后换成 RTSP 或大疆设备，只改这里的 kind，页面其余部分不动
      const source = createFrameSource('webcam')
      const preview = await source.open()
      sourceRef.current = source
      if (videoRef.current) {
        if (preview.type === 'stream') {
          videoRef.current.srcObject = preview.stream
        } else if (preview.type === 'url') {
          videoRef.current.srcObject = null
          videoRef.current.src = preview.url
        }
        await videoRef.current.play().catch(() => undefined)
      }
      setLive(true)
      setNotice('已接入本机摄像头，画面只在本机解码，不上传')
    } catch (error) {
      sourceRef.current?.close()
      sourceRef.current = null
      setNotice(
        error instanceof CaptureError
          ? `${error.hint || error.message}，继续使用固定机位画面`
          : '没有拿到摄像头权限，继续使用固定机位画面',
      )
    } finally {
      setPending(false)
    }
  }

  return (
    <figure className="live-cam">
      <div className="live-cam-bar">
        <span className={`live-cam-dot${live ? ' is-live' : ''}`} />
        <span className="live-cam-tag">{live ? 'LIVE' : '实时'}</span>
        <span className="live-cam-dev">{device}</span>
        <span className="live-cam-spec">1080P · 25fps · H.265</span>
        <button
          className="live-cam-action"
          onClick={connectCamera}
          disabled={pending}
          title="用本机摄像头替换固定机位画面，画面不出本机"
        >
          {pending ? '连接中…' : live ? '断开本机摄像头' : '接入本机摄像头'}
        </button>
        <span className="live-cam-clock">
          <span className="live-cam-date">{date}</span> {clock}
        </span>
      </div>

      <div className={`live-cam-frame${live ? ' is-live' : ''}`}>
        <img className="live-cam-still" src={STILL} alt={`${petName}所在房间的摄像头画面`} />
        <video ref={videoRef} className="live-cam-video" muted playsInline />

        <div className="live-cam-grid" />
        <div className="live-cam-scan" />
        <div className="live-cam-vignette" />

        {/* 识别框：定位宠物在画面中的位置，标签跟随当前状态 */}
        <div className="live-cam-detect">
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

        <div className="live-cam-foot">
          <span className="live-cam-foot-key">今日关键时刻</span>
          <div className="live-cam-track" aria-hidden>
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
  )
}
