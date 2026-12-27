import { BEHAVIOR_LABEL } from '../behaviors'
import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { AvatarStateCode, DetectedEvent, Species } from '../api/types'
import {
  CaptureError,
  createFrameSource,
  listCameras,
  nativeBridge,
  type FrameSource,
  type NativeSourceDescriptor,
  type PreviewHandle,
} from '../capture'
import { AddCameraForm } from './AddCameraForm'
import { AvatarSprite, type AvatarSkin } from './AvatarSprite'

/** 固定机位底图：16:10 客厅俯视，已裁去生成水印 */
const STILL = '/media/live-room.jpg'

/** 来源选择里代表本机摄像头的那一项；其余项的值是 sources.json 里的来源 id */
const WEBCAM = '__webcam__'

/** 手机前后置。桌面只有一个镜头时 ideal 约束会回落到默认设备，不会报错。 */
type Facing = 'user' | 'environment'

/** 当前接入的画面。`preview` 的形态决定用 <video> 还是 <img> 播放。 */
interface Live {
  kind: 'webcam' | 'rtsp'
  /** 设备条上显示的来源描述，实时态必须能看出画面从哪来 */
  label: string
  preview: PreviewHandle
}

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
  events: DetectedEvent[]
  /** 全屏监控视图里的数字分身小窗；不传则只显示画面，不显示小窗 */
  avatar?: AvatarPip
}

/**
 * 把 MediaStream 贴到 <video>。**只处理 stream 形态**。
 *
 * 这里踩过一次坑：MJPEG 预览给的是 `{type:'url'}`，早期版本把它赋给 `video.src`，
 * 结果页面一直是黑的 —— <video> 不解 multipart/x-mixed-replace。URL 形态必须用 <img>，
 * 所以下面按 preview.type 决定渲染哪个元素，而不是都塞进 <video>。
 */
function paintStream(video: HTMLVideoElement | null, preview: PreviewHandle | null) {
  if (!video) return
  if (!preview || preview.type !== 'stream') {
    video.srcObject = null
    return
  }
  video.srcObject = preview.stream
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

export function LiveCamera({ petName, events, avatar }: Props) {
  const [now, setNow] = useState(() => new Date())
  const [live, setLive] = useState<Live | null>(null)
  const [notice, setNotice] = useState('')
  const [noticeCode, setNoticeCode] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)
  const [pending, setPending] = useState(false)
  const [fullscreen, setFullscreen] = useState(false)
  const [facing, setFacing] = useState<Facing>('environment')
  const [cameras, setCameras] = useState<NativeSourceDescriptor[]>([])
  const [choice, setChoice] = useState<string>(WEBCAM)
  const [adding, setAdding] = useState(false)
  const [refreshToken, setRefreshToken] = useState(0)
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const fsVideoRef = useRef<HTMLVideoElement | null>(null)
  const sourceRef = useRef<FrameSource | null>(null)

  const bridge = nativeBridge()
  const canAddCamera = Boolean(bridge?.addSource)

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000)
    return () => window.clearInterval(timer)
  }, [])

  /** 桌面壳里登记的网络摄像头。浏览器里 listCameras() 返回空数组，不报错。 */
  useEffect(() => {
    let cancelled = false
    void listCameras().then((items) => {
      if (!cancelled) setCameras(items)
    })
    return () => {
      cancelled = true
    }
  }, [refreshToken])

  /** 离开页面时释放设备，避免指示灯常亮。 */
  useEffect(() => {
    return () => {
      sourceRef.current?.close()
      sourceRef.current = null
      clearVideo(videoRef.current)
      clearVideo(fsVideoRef.current)
    }
  }, [])

  const marks = useMemo(
    () =>
      events
        .map((e) => ({ id: e.event_id, left: timePercent(e.detected_at), label: BEHAVIOR_LABEL[e.behavior_code] }))
        .filter((m): m is { id: string; left: number; label: string } => m.left !== null),
    [events],
  )

  const date = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
  const clock = `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`
  const facingLabel = facing === 'user' ? '前置' : '后置'
  const cameraById = useMemo(
    () => new Map(cameras.map((camera) => [camera.id, camera])),
    [cameras],
  )

  /** 切换全屏时把同一路流贴到新的 video 上，不重新申请权限。 */
  useEffect(() => {
    const target = fullscreen ? fsVideoRef.current : videoRef.current
    paintStream(target, live?.preview ?? null)
    const other = fullscreen ? videoRef.current : fsVideoRef.current
    if (other) clearVideo(other)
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

  /** 打开选定的来源。切换来源时先释放旧流，避免两路同时占设备。 */
  async function openSource(id: string, nextFacing = facing) {
    if (pending) return
    const camera = cameraById.get(id)
    if (camera && !camera.available) {
      setFailed(true)
      setNoticeCode('network')
      setNotice(`${camera.label} 当前不可用：${camera.reason || '原因未知'}`)
      return
    }
    setPending(true)
    try {
      sourceRef.current?.close()
      sourceRef.current = null
      const isWebcam = id === WEBCAM
      const source = isWebcam
        ? createFrameSource('webcam', { facingMode: nextFacing })
        : createFrameSource('rtsp', { sourceId: id })
      sourceRef.current = source
      const preview = await source.open()
      if (sourceRef.current !== source) {
        source.close()
        return
      }
      setLive({
        kind: isWebcam ? 'webcam' : 'rtsp',
        label: isWebcam
          ? '本机摄像头'
          : `网络摄像头 · ${camera?.label ?? id}`,
        preview,
      })
      setFailed(false)
      setNotice('')
      setNoticeCode(null)
    } catch (error) {
      // open() 中途失败也要释放，避免流泄漏导致摄像头指示灯常亮
      sourceRef.current?.close()
      sourceRef.current = null
      setLive(null)
      setFailed(true)
      setNoticeCode(error instanceof CaptureError ? error.code : 'unknown')
      setNotice(
        error instanceof CaptureError && error.hint
          ? `${error.message}，${error.hint}`
          : '没有可用的画面来源，可以先看示例画面',
      )
    } finally {
      setPending(false)
    }
  }

  function disconnectSource() {
    sourceRef.current?.close()
    sourceRef.current = null
    clearVideo(videoRef.current)
    clearVideo(fsVideoRef.current)
    setLive(null)
    setFailed(false)
    setNotice('')
    setNoticeCode(null)
  }

  function retrySource() {
    setNotice('')
    setNoticeCode(null)
    void openSource(choice)
  }

  function openCameraSettings() {
    const showSteps = () => setNotice('在 Windows 设置 → 隐私和安全性 → 摄像头中允许桌面应用访问，然后重试。')
    void window.pawnews?.openCameraSettings?.().then(({ opened }) => {
      if (!opened) showSteps()
    }).catch(showSteps)
  }

  function toggleSource() {
    if (live) {
      disconnectSource()
      return
    }
    void openSource(choice)
  }

  /** 前后置切换：已接入时立刻换流；未接入时只记住选择，下次接入生效。 */
  function flipFacing() {
    const next: Facing = facing === 'user' ? 'environment' : 'user'
    setFacing(next)
    if (live?.kind === 'webcam') {
      setLive(null)
      void openSource(WEBCAM, next)
    } else {
      setNotice(`已选择${next === 'user' ? '前置' : '后置'}镜头，接入时生效`)
    }
  }

  const previewKind: PreviewHandle['type'] = live?.preview.type ?? 'none'
  const liveLabel = live?.label ?? ''

  const fullscreenOverlay = fullscreen
    ? createPortal(
        <div className="cam-fs" role="dialog" aria-modal="true" aria-label="摄像头全屏画面">
          <div className={`cam-fs-frame${live ? ' is-live' : ''}`}>
            <img className="cam-fs-still" src={STILL} alt={`${petName}所在房间的示例画面`} />
            {previewKind === 'stream' && (
              <video ref={fsVideoRef} className="cam-fs-video" muted playsInline autoPlay />
            )}
            {previewKind === 'url' && (
              <img className="cam-fs-video" src={(live?.preview as { url: string }).url} alt="网络摄像头实时画面" />
            )}

            <div className="cam-fs-grid" />
            <div className="cam-fs-scan" />
            <div className="cam-fs-vignette" />

            <div className="cam-fs-top">
              <span className={`live-cam-dot${live ? ' is-live' : ''}`} />
              <span className="cam-fs-tag">{live ? 'LIVE' : '示例画面'}</span>
              <span className="cam-fs-device">{live ? liveLabel : '未接入摄像头'}</span>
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

            {notice && <div className="cam-fs-notice">{notice}</div>}
            {!live && <p className="cam-fs-hint">接入摄像头后，这里显示房间的实时画面</p>}
            <div className="cam-fs-controls">
              {live?.kind === 'webcam' && (
                <button type="button" className="cam-fs-btn" onClick={flipFacing} disabled={pending} aria-label={`切换到${facing === 'user' ? '后置' : '前置'}镜头`}>
                  {pending ? '切换中…' : `⇄ ${facingLabel}镜头`}
                </button>
              )}
              <button type="button" className="cam-fs-btn primary" onClick={toggleSource} disabled={pending} aria-label={live ? '断开摄像头' : '接入摄像头'}>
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
        <div className={`live-cam-bar${live ? ' is-live' : ''}`}>
          <span className={`live-cam-dot${live ? ' is-live' : ''}`} />
          {live && <span className="live-cam-tag">LIVE</span>}
          <span className="live-cam-dev">{live ? liveLabel : '未接入摄像头'}</span>
          <div className="live-cam-actions">
            {!live && cameras.length > 0 && (
              <select
                className="live-cam-select"
                aria-label="画面来源"
                value={choice}
                onChange={(event) => {
                  const value = event.target.value
                  setChoice(value)
                  // 选到不可用的来源时当场说明原因，而不是等用户点了接入才失败
                  const picked = cameraById.get(value)
                  setFailed(Boolean(picked && !picked.available))
                  setNoticeCode(picked && !picked.available ? 'network' : null)
                  setNotice(
                    picked && !picked.available
                      ? `${picked.label} 当前不可用：${picked.reason || '原因未知'}`
                      : '',
                  )
                }}
                disabled={pending}
              >
                <option value={WEBCAM}>本机摄像头</option>
                {cameras.map((camera) => (
                  <option key={camera.id} value={camera.id}>
                    {camera.label}
                    {camera.available ? '' : '（不可用）'}
                  </option>
                ))}
              </select>
            )}
            {live?.kind === 'webcam' && (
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
            )}
            <button
              type="button"
              className="live-cam-action"
              onClick={() => setFullscreen(true)}
              title="全屏查看监控画面，可与数字分身小窗同屏"
              aria-label="全屏查看监控画面"
            >
              全屏
            </button>
            {canAddCamera && !live && (
              <button
                type="button"
                className="live-cam-action"
                onClick={() => setAdding((open) => !open)}
                aria-expanded={adding}
                title="添加网络摄像头：填写 RTSP 地址，测通后保存到本机配置"
              >
                {adding ? '收起添加' : '添加摄像头'}
              </button>
            )}
            <button
              type="button"
              className="live-cam-action"
              onClick={toggleSource}
              disabled={pending}
              aria-label={live ? '断开摄像头' : '接入摄像头'}
            >
              {pending ? '处理中…' : live ? '断开摄像头' : '接入摄像头'}
            </button>
          </div>
          <span className="live-cam-clock">
            <span className="live-cam-date">{date}</span> {clock}
          </span>
        </div>

        <div className={`live-cam-frame${live ? ' is-live' : ''}`}>
          <img className="live-cam-still" src={STILL} alt={`${petName}所在房间的示例画面`} />
          {previewKind === 'stream' && (
            <video ref={videoRef} className="live-cam-video" muted playsInline autoPlay />
          )}
          {previewKind === 'url' && (
            <img
              className="live-cam-video"
              src={(live?.preview as { url: string }).url}
              alt={`${liveLabel}的实时画面`}
            />
          )}

          <div className="live-cam-grid" />
          <div className="live-cam-scan" />
          <div className="live-cam-vignette" />

          {/* 没接入摄像头时，画面是示例图：明确标注非实时，并给出一条接入路径 */}
          {!live && (
            <>
              <span className="live-cam-badge">示例画面 · 非实时</span>
              <button
                type="button"
                className="live-cam-cta"
                onClick={toggleSource}
                disabled={pending}
              >
                {pending ? '正在打开…' : failed ? '重试接入摄像头' : '接入摄像头看实时画面'}
              </button>
            </>
          )}

          {/* 这里不放识别框。示例画面既不是实时流、也没有真的做过检测，
              画一个框（哪怕标「示意位置」）都会让人读成「系统认出它了」，
              与实时态「没有跟踪就不画坐标」是同一条原则。位置信息交给
              下方的关键时刻时间轴，那条是按真实事件时间画的。 */}
        </div>

        <div className="live-cam-foot" aria-hidden>
          <span className="live-cam-foot-key">今日关键时刻</span>
          <div className="live-cam-track">
            {marks.map((m) => (
              <span key={m.id} className="live-cam-track-dot" style={{ left: `${m.left}%` }} title={`${m.label} · ${m.id}`} />
            ))}
            <span className="live-cam-track-now" style={{ left: `${((now.getHours() * 60 + now.getMinutes()) / 1440) * 100}%` }} />
          </div>
          <span className="live-cam-foot-count">{marks.length ? `${marks.length} 段已判定` : '今日暂无判定'}</span>
        </div>

        <figcaption className="live-cam-caption">
          <span className="live-cam-caption-no">FIG. 00</span>
          {notice
            ? <em className="live-cam-notice">{failed ? '摄像头尚未接入' : notice}</em>
            : live
              ? (live.kind === 'webcam'
                  ? '镜头已连接 · 画面只在本机解码 · 识别请在观察页手动开始'
                  : '网络摄像头已连接 · 画面不上传 · 识别请在观察页手动开始')
              : '接入摄像头后，这里显示房间的实时画面'}
        </figcaption>
        {failed && (
          <div className="live-cam-recovery" role="alert">
            <strong>{notice || '摄像头暂时没有接入'}</strong>
            <div className="live-cam-recovery-actions">
              <button type="button" onClick={retrySource} disabled={pending}>重新尝试</button>
              {noticeCode === 'permission_denied' && window.pawnews?.openCameraSettings && (
                <button type="button" onClick={openCameraSettings} disabled={pending}>打开摄像头权限</button>
              )}
              {noticeCode === 'network' && canAddCamera && (
                <button type="button" onClick={() => setAdding(true)} disabled={pending}>检查网络摄像头设置</button>
              )}
              <a href="/events#single-observation">改用图片或视频</a>
            </div>
          </div>
        )}
      </figure>

      {adding && canAddCamera && (
        <AddCameraForm
          onAdded={() => {
            setAdding(false)
            setRefreshToken((token) => token + 1)
            setNotice('摄像头已保存到本机配置，在来源里选择它即可接入')
          }}
          onClose={() => setAdding(false)}
        />
      )}
      {fullscreenOverlay}
    </>
  )
}
