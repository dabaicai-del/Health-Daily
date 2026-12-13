import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { AvatarStateCode } from '../api/types'

interface PrivacyProps {
  tagline: string
  scope: string
  disclaimer: string
}

/** 页面底部固定三段式隐私说明，与 GET /today 的 privacy 字段一一对应。 */
export function Privacy({ tagline, scope, disclaimer }: PrivacyProps) {
  return (
    <div className="privacy">
      <div className="privacy-tagline">{tagline}</div>
      <div>{scope}</div>
      <div className="privacy-disclaimer">{disclaimer}</div>
    </div>
  )
}

interface ToastProps {
  message: string
  onDone: () => void
}

export function Toast({ message, onDone }: ToastProps) {
  const duration = Math.max(2600, Math.min(7000, 1200 + message.length * 55))
  useEffect(() => {
    const timer = setTimeout(onDone, duration)
    return () => clearTimeout(timer)
  }, [duration, onDone])

  /* 必须 portal 到 body。
     `.page` 有进场动画 `transform: translateY(...)` 且 fill-mode: both，
     动画结束后那个 transform 仍然生效 —— 于是页面里的 position: fixed 元素
     会以 `.page` 为包含块而不是视口。实测提示被放到距顶 1878px 的位置，
     在 760px 高的窗口里根本看不见，只有滚到页面最底部才偶尔露出来。
     挂到 body 上，fixed 才真的贴着视口。 */
  return createPortal(
    <div className="toast" role="status" aria-live="polite">
      <span>{message}</span>
      <button type="button" className="toast-close" onClick={onDone} aria-label="关闭提示">×</button>
    </div>,
    document.body,
  )
}

/** 姿态图集：正面/侧面/背面/舔毛/转圈/睡眠。
    形象由摄像头捕捉到的真实姿态参考生成，日常以静态立绘呈现，
    仅在用户不操作时轮换待机姿态，不做实时物理仿真。 */
const POSE_FILES = {
  front: '/avatars/pose-front.webp',
  side: '/avatars/pose-side.webp',
  back: '/avatars/pose-back.webp',
  groom: '/avatars/pose-groom.webp',
  turn: '/avatars/pose-turn.webp',
  sleep: '/avatars/pose-sleep.webp',
} as const

export type Pose = keyof typeof POSE_FILES

export const POSE_LABELS: Record<Pose, string> = {
  front: '正面', side: '侧面', back: '背面', groom: '舔毛', turn: '转圈', sleep: '睡眠',
}

const IDLE_POSES: Pose[] = ['groom', 'turn', 'side', 'back']
const IDLE_AFTER_MS = 7000
const IDLE_STEP_MS = 2800

const STATE_BADGE: Record<AvatarStateCode, string> = {
  idle: '安静', eating: '进食中', sleeping: '休息中', playing: '玩耍中', alert: '警觉', abnormal: '需要关注',
}

interface AvatarArtProps {
  state: AvatarStateCode
  size?: number
  decorations?: string[]
  photoUrl?: string | null
  /** 外部指定姿态时覆盖自动轮换，用于姿态图集预览。 */
  pose?: Pose
}

export function AvatarArt({ state, size = 220, decorations = [], photoUrl, pose: fixedPose }: AvatarArtProps) {
  const [idlePoseIndex, setIdlePoseIndex] = useState(0)
  const [isIdle, setIsIdle] = useState(false)
  const lastActivity = useRef(Date.now())

  useEffect(() => {
    const markActivity = () => {
      lastActivity.current = Date.now()
      setIsIdle(false)
    }
    const events: (keyof WindowEventMap)[] = ['pointermove', 'pointerdown', 'keydown', 'scroll', 'touchstart']
    events.forEach((e) => window.addEventListener(e, markActivity, { passive: true }))
    const watcher = window.setInterval(() => {
      if (Date.now() - lastActivity.current >= IDLE_AFTER_MS) setIsIdle(true)
    }, 1000)
    return () => {
      events.forEach((e) => window.removeEventListener(e, markActivity))
      window.clearInterval(watcher)
    }
  }, [])

  useEffect(() => {
    if (!isIdle || fixedPose) return
    const timer = window.setInterval(() => {
      setIdlePoseIndex((i) => i + 1)
    }, IDLE_STEP_MS)
    return () => window.clearInterval(timer)
  }, [isIdle, fixedPose])

  const statePose: Pose | null =
    state === 'sleeping' ? 'sleep' :
    state === 'playing' ? 'turn' :
    null

  const pose = fixedPose ?? statePose ?? (isIdle ? IDLE_POSES[idlePoseIndex % IDLE_POSES.length] : 'front')
  const src = photoUrl && pose === 'front' ? photoUrl : POSE_FILES[pose]

  const sleeping = state === 'sleeping'
  const alert = state === 'alert'
  const abnormal = state === 'abnormal'
  const showBlink = pose === 'front' && !sleeping

  return (
    <div className={`avatar-stage state-${state}`}>
      <div className="hatched-stage">
        {/* key={pose} 让每次姿态切换重新挂载，触发淡入；图片自身做呼吸与状态动画，两层互不覆盖 */}
        <div className="avatar-pose-wrap" key={pose}>
          <img
            className={`avatar-hatched-img avatar-live state-${state} pose-${pose}`}
            src={src}
            alt={`专属虚拟形象，姿态：${POSE_LABELS[pose]}，状态：${STATE_BADGE[state]}`}
            draggable={false}
          />
          {showBlink && (
            <>
              <div className="avatar-blink avatar-blink-left" />
              <div className="avatar-blink avatar-blink-right" />
            </>
          )}
        </div>
        {decorations.length > 0 && <div className="hatched-deco-label">已装扮 {decorations.length} 件</div>}
        {alert && <div className="hatched-alert-ring" />}
        {abnormal && <div className="hatched-alert-ring dashed" />}
        {sleeping && <div className="hatched-zzz">z z z</div>}
        <div className="hatched-state-badge">{STATE_BADGE[state]}</div>
        <div className="hatched-pose-badge">{POSE_LABELS[pose]}</div>
      </div>
    </div>
  )
}
