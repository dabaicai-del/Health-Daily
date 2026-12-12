import { useCallback, useEffect, useRef, useState } from 'react'

/**
 * 可转圈的形象：多角度立绘做序列帧，拖拽 / 惯性 / 自动旋转。
 *
 * 为什么是序列帧而不是真 3D：
 *   · 真 3D 要 image-to-3D 出 glTF 再用 Three.js 渲染，风格会从「手绘立绘」掉到
 *     「塑料模型」，而且当前没有稳定可用的 3D 生成通道；
 *   · 序列帧复用同一只角色的多角度立绘，画风与骨架形象一致，零渲染开销。
 *
 * 帧序（顺时针）：0° 正面 → 90° 右侧 → 180° 背面 → 270° 右侧镜像（即左侧）。
 * 四帧之间用短交叉淡化衔接，并在换帧瞬间做一次极轻的横向挤压——
 * 真实物体转到「接近侧棱」时投影会变窄，这一下压窄能掩盖两帧轮廓差，
 * 让大脑把它读成同一个物体的转动，而不是四张图在轮播。
 */
export type TurntableSkin = {
  id: string
  label: string
  frames: [string, string, string] // front / side(90°) / back
}

export const TURNTABLE_SKINS: Record<string, TurntableSkin> = {
  cat: {
    id: 'cat',
    label: '橘白猫',
    frames: [
      '/avatars/rig/turntable-cat-front.webp',
      '/avatars/rig/turntable-cat-side.webp',
      '/avatars/rig/turntable-cat-back.webp',
    ],
  },
  dog: {
    id: 'dog',
    label: '柯基',
    frames: [
      '/avatars/rig/turntable-dog-front.webp',
      '/avatars/rig/turntable-dog-side.webp',
      '/avatars/rig/turntable-dog-back.webp',
    ],
  },
  /* 3D 渲染立绘：同一只角色的正/侧/背三视图，毛绒质感与体积感接近实拍玩具。
     与上面的手绘立绘并存，旧皮肤保留，出问题可直接切回。 */
  cat3d: {
    id: 'cat3d',
    label: '橘猫 · 3D',
    frames: [
      '/avatars/rig/stage3d-cat-front.webp',
      '/avatars/rig/stage3d-cat-side.webp',
      '/avatars/rig/stage3d-cat-back.webp',
    ],
  },
  dog3d: {
    id: 'dog3d',
    label: '柯基 · 3D',
    frames: [
      '/avatars/rig/stage3d-dog-front.webp',
      '/avatars/rig/stage3d-dog-side.webp',
      '/avatars/rig/stage3d-dog-back.webp',
    ],
  },
}

const FADE = 0.42 // 每个 90° 区间的最后 42% 做交叉淡化
const SPIN_SPEED = 0.09 // 自动旋转：度/毫秒

export function AvatarTurntable({
  size = 260,
  skin = 'cat',
}: {
  size?: number
  skin?: keyof typeof TURNTABLE_SKINS
}) {
  const sk = TURNTABLE_SKINS[skin] ?? TURNTABLE_SKINS.cat
  const frames = [
    { src: sk.frames[0], flip: false, label: '正面' },
    { src: sk.frames[1], flip: false, label: '右侧' },
    { src: sk.frames[2], flip: false, label: '背面' },
    { src: sk.frames[1], flip: true, label: '左侧' },
  ]

  const [angle, setAngle] = useState(0)
  const [dragging, setDragging] = useState(false)
  const [spinning, setSpinning] = useState(false)
  const dragStart = useRef(0)
  const angleStart = useRef(0)
  const lastMove = useRef({ x: 0, t: 0 })
  const velocity = useRef(0) // 度/毫秒，松手后的惯性

  const normalized = ((angle % 360) + 360) % 360
  const index = Math.floor(normalized / 90) % 4
  const t = (normalized % 90) / 90
  const current = frames[index]
  const next = frames[(index + 1) % 4]
  // 只在接近下一帧时开始淡化，减少两张差异大的立绘长时间重叠成鬼影
  const blend = t > 1 - FADE ? (t - (1 - FADE)) / FADE : 0

  const onPointerDown = useCallback(
    (e: React.PointerEvent) => {
      setSpinning(false)
      setDragging(true)
      dragStart.current = e.clientX
      angleStart.current = angle
      lastMove.current = { x: e.clientX, t: performance.now() }
      velocity.current = 0
      ;(e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId)
    },
    [angle],
  )

  const onPointerMove = useCallback(
    (e: React.PointerEvent) => {
      if (!dragging) return
      const now = performance.now()
      const dx = e.clientX - lastMove.current.x
      const dt = Math.max(1, now - lastMove.current.t)
      // 位移换算成角度，同时记录角速度用于惯性
      velocity.current = velocity.current * 0.6 + ((dx * 0.9) / dt) * 0.4
      lastMove.current = { x: e.clientX, t: now }
      setAngle(angleStart.current + (e.clientX - dragStart.current) * 0.9)
    },
    [dragging],
  )

  const onPointerUp = useCallback(() => {
    setDragging(false)
    // 甩一下的惯性：角速度衰减到停，期间还能继续拖拽接管
    const v0 = velocity.current
    velocity.current = 0
    if (Math.abs(v0) < 0.02) return
    let raf = 0
    let prev = performance.now()
    let v = v0 * 16
    const glide = (now: number) => {
      const dt = Math.min(48, now - prev)
      prev = now
      v *= Math.pow(0.92, dt / 16)
      setAngle((a) => a + v * dt * 0.06)
      if (Math.abs(v) > 0.6) raf = requestAnimationFrame(glide)
    }
    raf = requestAnimationFrame(glide)
  }, [])

  useEffect(() => {
    if (!spinning) return
    let raf = 0
    let last = performance.now()
    const tick = (now: number) => {
      const dt = Math.min(64, now - last)
      last = now
      setAngle((prev) => prev + dt * SPIN_SPEED)
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [spinning])

  // 转身时重心会左右轻微偏移，配合阴影让画面「有体积」而不是纸片平移
  const phase = (normalized / 180) * Math.PI
  const sway = Math.sin(phase) * size * 0.03
  const shadowShift = Math.sin(phase) * size * 0.045
  // 换帧瞬间横向压窄 3%，模拟侧棱投影变窄
  const squeeze = 1 - 0.03 * Math.sin(Math.min(1, blend) * Math.PI)

  return (
    <div className="turntable" style={{ width: size, height: size }}>
      <div
        className={`turntable-stage${dragging ? ' is-dragging' : ''}`}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        role="img"
        aria-label={`可旋转查看的卡通形象，当前角度 ${Math.round(normalized)} 度，${current.label}`}
      >
        <div className="turntable-shadow" style={{ transform: `translateX(${shadowShift}px)` }} />
        {[current, next].map((frame, i) => (
          <img
            key={`${frame.src}-${frame.flip}-${i}`}
            className="turntable-frame"
            src={frame.src}
            alt=""
            draggable={false}
            style={{
              opacity: i === 0 ? 1 - blend : blend,
              transform: `translateX(${sway}px) scale(${squeeze}, 1) scaleX(${frame.flip ? -1 : 1})`,
            }}
          />
        ))}
      </div>
      <div className="turntable-hud">
        <span>{Math.round(normalized)}°</span>
        <button className="turntable-btn" onClick={() => setSpinning((v) => !v)}>
          {spinning ? '停下' : '转一圈'}
        </button>
      </div>
      <div className="turntable-hint">按住左右拖动可转身，松手会带着惯性继续转</div>
    </div>
  )
}
