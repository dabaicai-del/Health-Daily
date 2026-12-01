import { useEffect, useRef } from 'react'
import type { AvatarStateCode, Species } from '../api/types'
import { resolveCoat, type CoatPreset } from './coats'

/** 分层骨骼形象：每个部位独立绑定 transform-origin，做真正的骨骼动画。
    花色（皮肤）由 coat 参数驱动，骨骼动作完全复用；
    正式美术可替换为 AI 生成的分层贴图（Spine / Live2D 思路），骨架与花纹层不变。 */
const STATE_LABEL: Record<AvatarStateCode, string> = {
  idle: '安静',
  eating: '进食中',
  sleeping: '休息中',
  playing: '玩耍中',
  alert: '警觉',
  abnormal: '需要关注',
}

interface AvatarRigProps {
  state: AvatarStateCode
  species?: Species
  coatId?: string | null
  decorations?: string[]
  size?: number
}

export function AvatarRig({ state, species = 'cat', coatId, decorations = [], size = 240 }: AvatarRigProps) {
  const isDog = species === 'dog'
  const coat = resolveCoat(species, coatId)
  const prefix = `${species}_${coat.id}`
  const boxRef = useRef<HTMLDivElement | null>(null)

  /* 视线跟随：指针移动时只挪瞳仁，不动眼白与高光。
     用 CSS 变量 + rAF 而不是 setState —— 这只 SVG 有几十个节点，
     每帧重渲染会把呼吸/摆尾的动画一起拖卡。
     睡眠时由 CSS 把偏移清零，不让它闭着眼还在追鼠标。 */
  useEffect(() => {
    const box = boxRef.current
    if (!box) return
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    let frame = 0
    let nx = 0
    let ny = 0
    const apply = () => {
      frame = 0
      box.style.setProperty('--gaze-x', `${(nx * 3).toFixed(2)}px`)
      box.style.setProperty('--gaze-y', `${(ny * 2.6).toFixed(2)}px`)
    }
    const onMove = (event: PointerEvent) => {
      const rect = box.getBoundingClientRect()
      if (!rect.width) return
      // 以「眼睛所在高度」为原点，否则从上往下看时眼球会一直往下坠
      const dx = event.clientX - (rect.left + rect.width / 2)
      const dy = event.clientY - (rect.top + rect.height * 0.4)
      const dist = Math.hypot(dx, dy) || 1
      // 越远偏得越多，但封顶 1；贴太近时按距离衰减，避免抖动
      const k = Math.min(1, dist / (rect.width * 0.8))
      nx = (dx / dist) * k
      ny = (dy / dist) * k
      if (!frame) frame = requestAnimationFrame(apply)
    }
    window.addEventListener('pointermove', onMove, { passive: true })
    return () => {
      window.removeEventListener('pointermove', onMove)
      if (frame) cancelAnimationFrame(frame)
    }
  }, [])

  return (
    <div className={`avatar-rig rig-${state}`} ref={boxRef} style={{ width: size, height: size }}>
      <svg viewBox="0 0 320 320" width="100%" height="100%" role="img"
        aria-label={`${isDog ? '狗' : '猫'}（${coat.label}）的虚拟形象，状态：${STATE_LABEL[state]}`}>
        <defs>
          <linearGradient id={`${prefix}Fur`} x1="0" y1="0" x2="0.25" y2="1">
            <stop offset="0%" stopColor={coat.fur[0]} />
            <stop offset="55%" stopColor={coat.fur[1]} />
            <stop offset="100%" stopColor={coat.fur[2]} />
          </linearGradient>
          <linearGradient id={`${prefix}White`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={coat.belly[0]} />
            <stop offset="100%" stopColor={coat.belly[1]} />
          </linearGradient>
          <radialGradient id={`${prefix}Eye`} cx="38%" cy="30%" r="72%">
            <stop offset="0%" stopColor={coat.eye[0]} />
            <stop offset="65%" stopColor={coat.eye[0]} />
            <stop offset="100%" stopColor={coat.eye[1]} />
          </radialGradient>
          <linearGradient id={`${prefix}Ear`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={coat.earInner} />
            <stop offset="100%" stopColor={coat.mark} />
          </linearGradient>
          {/* 柔光与底部阴影：给平涂形象加一点体积，不改变花色 */}
          <radialGradient id={`${prefix}Light`} cx="32%" cy="20%" r="78%">
            <stop offset="0%" stopColor="#fff" stopOpacity="0.3" />
            <stop offset="52%" stopColor="#fff" stopOpacity="0.08" />
            <stop offset="100%" stopColor="#fff" stopOpacity="0" />
          </radialGradient>
          <linearGradient id={`${prefix}Shade`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#000" stopOpacity="0" />
            <stop offset="100%" stopColor="#000" stopOpacity="0.13" />
          </linearGradient>
        </defs>

        {isDog
          ? <DogBody prefix={prefix} coat={coat} decorations={decorations} state={state} />
          : <CatBody prefix={prefix} coat={coat} decorations={decorations} state={state} />}
        {!isDog && state === 'playing' && <PlayTeaser />}
      </svg>
      {state === 'sleeping' && <div className="rig-zzz" aria-hidden="true">z z z</div>}
      {state === 'eating' && (
        <div className="rig-bowl" aria-hidden="true">
          <svg viewBox="0 0 40 30">
            <path d="M4 12h32l-4 13H8Z" fill="currentColor" opacity=".16" />
            <path d="M4 12h32l-4 13H8Z" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
            <path d="M11 12c0-6 18-6 18 0" fill="none" stroke="currentColor" strokeWidth="2" />
            <circle cx="16" cy="8" r="2" fill="currentColor" />
            <circle cx="21" cy="6" r="1.6" fill="currentColor" />
            <circle cx="26" cy="9" r="1.8" fill="currentColor" />
          </svg>
        </div>
      )}
      {state === 'playing' && <div className="rig-spark" aria-hidden="true">✦ ✧</div>}
      {(state === 'alert' || state === 'abnormal') && (
        <>
          <div className={`rig-state-ring is-${state}`} aria-hidden="true" />
          <div className={`rig-state-mark is-${state}`} aria-hidden="true">!</div>
        </>
      )}
      <div className="rig-badge">{coat.label} · {STATE_LABEL[state]}</div>
    </div>
  )
}

/* ——————————————————————— 花纹层：跟随所属部位运动 ——————————————————————— */

/** 身体花纹（叠在 rig-body 内，随呼吸起伏） */
function BodyMarks({ coat }: { coat: CoatPreset }) {
  const m = coat.mark
  switch (coat.pattern) {
    case 'tabby':
      return (
        <g className="rig-mark" fill="none" stroke={m} strokeWidth="5" strokeLinecap="round" opacity="0.62">
          <path d="M96 178 q14 5 26 0 M100 200 q14 5 26 0 M98 222 q13 5 24 0" />
          <path d="M224 178 q-14 5 -26 0 M220 200 q-14 5 -26 0 M222 222 q-13 5 -24 0" />
          <path d="M142 176 q6 10 0 18 M178 176 q-6 10 0 18" strokeWidth="4" />
        </g>
      )
    case 'tuxedo':
      return (
        <g className="rig-mark">
          <path d="M160 150 C 122 168, 116 232, 160 292 C 150 250, 148 196, 160 150 Z" fill={m} opacity="0.9" />
          <path d="M196 186 q16 30 2 66 q-16 -22 -2 -66 Z" fill={m} opacity="0.85" />
        </g>
      )
    case 'calico':
      return (
        <g className="rig-mark">
          <path d="M100 172 q26 -14 44 6 q-14 24 -40 12 Z" fill={m} opacity="0.9" />
          <path d="M204 200 q28 -6 26 22 q-22 14 -34 -6 Z" fill={coat.mark2} opacity="0.88" />
          <path d="M112 236 q18 -8 26 10 q-16 12 -28 -2 Z" fill={coat.mark2} opacity="0.85" />
          <path d="M202 158 q16 -4 20 12 q-14 8 -22 -4 Z" fill={m} opacity="0.85" />
        </g>
      )
    case 'siamese':
      return (
        <g className="rig-mark">
          <path d="M160 152 C 132 172, 126 232, 160 288 C 178 236, 176 186, 160 152 Z" fill={m} opacity="0.28" />
        </g>
      )
    case 'spots':
      return (
        <g className="rig-mark" fill={m} opacity="0.9">
          <circle cx="112" cy="180" r="12" /><circle cx="204" cy="172" r="9" />
          <circle cx="214" cy="216" r="13" /><circle cx="116" cy="234" r="10" />
          <circle cx="176" cy="254" r="8" /><circle cx="140" cy="206" r="6" />
        </g>
      )
    case 'golden':
      return (
        <g className="rig-mark" fill="none" stroke={m} strokeWidth="3" strokeLinecap="round" opacity="0.4">
          <path d="M98 190 q8 8 0 16 M222 190 q-8 8 0 16 M106 236 q8 8 0 16 M214 236 q-8 8 0 16" />
        </g>
      )
    case 'husky':
      return (
        <g className="rig-mark">
          <path d="M160 152 C 134 170, 128 232, 160 288 C 146 240, 146 192, 160 152 Z" fill={m} opacity="0.35" />
        </g>
      )
    default: // corgi / shiba：靠基础白胸表现，无需额外花纹
      return null
  }
}

/** 头部花纹（叠在 rig-head 内，随头部转动） */
function HeadMarks({ coat, isDog }: { coat: CoatPreset; isDog: boolean }) {
  const m = coat.mark
  const eyeY = isDog ? 124 : 124
  switch (coat.pattern) {
    case 'tabby':
      return (
        <g className="rig-mark" fill="none" stroke={m} strokeWidth="4.5" strokeLinecap="round" opacity="0.72">
          <path d="M158 70 l-4 22 M146 74 l-6 20 M172 74 l6 20" />
          <path d="M118 108 q10 -6 18 -2 M202 108 q-10 -6 -18 -2" />
          <path d="M128 152 q10 4 18 0 M192 152 q-10 4 -18 0" strokeWidth="3" />
        </g>
      )
    case 'tuxedo':
      return (
        <g className="rig-mark">
          <path d="M160 66 C 128 72, 112 96, 118 122 C 138 106, 182 106, 202 122 C 208 96, 192 72, 160 66 Z" fill={m} opacity="0.92" />
          <path d="M214 118 q14 22 -2 44 q-14 -18 2 -44 Z" fill={m} opacity="0.85" />
        </g>
      )
    case 'calico':
      return (
        <g className="rig-mark">
          <path d="M112 82 q22 -10 34 8 q-18 16 -36 2 Z" fill={m} opacity="0.9" />
          <path d="M198 92 q20 -6 24 14 q-20 10 -28 -6 Z" fill={coat.mark2} opacity="0.88" />
        </g>
      )
    case 'siamese':
      return (
        <g className="rig-mark">
          {/* 重点色面罩：眼周到口套的深色区域 */}
          <ellipse cx="160" cy="140" rx="46" ry="34" fill={m} opacity="0.42" />
          <path d="M118 108 q12 -8 22 -2 q-8 12 -20 10 Z M202 108 q-12 -8 -22 -2 q8 12 20 10 Z" fill={m} opacity="0.5" />
        </g>
      )
    case 'husky':
      return (
        <g className="rig-mark">
          {/* 对称面部花纹：额头白条 + 眼周深色 + 眉点 */}
          <path d="M160 64 C 150 84, 150 104, 160 116 C 170 104, 170 84, 160 64 Z" fill={coat.belly[0]} opacity="0.95" />
          <path d="M118 108 q14 -10 26 -2 q-10 18 -26 8 Z M202 108 q-14 -10 -26 -2 q10 18 26 8 Z" fill={m} opacity="0.88" />
          <ellipse cx={134} cy={eyeY - 26} rx="7" ry="5" fill={coat.belly[0]} opacity="0.9" />
          <ellipse cx={186} cy={eyeY - 26} rx="7" ry="5" fill={coat.belly[0]} opacity="0.9" />
        </g>
      )
    case 'shiba':
      return (
        <g className="rig-mark">
          {/* 柴犬豆豆眉：加大、提亮，并加一圈极淡的暖色边，避免和白额纹糊在一起 */}
          <ellipse cx="130" cy="101" rx="12" ry="8" fill={coat.belly[0]} stroke={coat.mark} strokeOpacity="0.28" strokeWidth="1.2" />
          <ellipse cx="190" cy="101" rx="12" ry="8" fill={coat.belly[0]} stroke={coat.mark} strokeOpacity="0.28" strokeWidth="1.2" />
          <ellipse cx="127" cy="98" rx="5" ry="2.6" fill="#fffdf4" opacity="0.75" />
          <ellipse cx="187" cy="98" rx="5" ry="2.6" fill="#fffdf4" opacity="0.75" />
          <path d="M114 140 q18 -12 34 -4 q-16 14 -34 4 Z M206 140 q-18 -12 -34 -4 q16 14 34 4 Z" fill={coat.belly[0]} opacity="0.85" />
        </g>
      )
    case 'spots':
      return (
        <g className="rig-mark" fill={m} opacity="0.9">
          <circle cx="128" cy="90" r="9" /><circle cx="196" cy="98" r="7" />
          <path d="M204 132 q16 -2 18 14 q-16 6 -20 -8 Z" />
        </g>
      )
    case 'golden':
      return (
        <g className="rig-mark" fill="none" stroke={m} strokeWidth="3" strokeLinecap="round" opacity="0.35">
          <path d="M112 96 q8 6 0 12 M208 96 q-8 6 0 12" />
        </g>
      )
    default: // corgi
      return (
        <g className="rig-mark">
          <path d="M160 78 C 150 96, 150 116, 160 128 C 170 116, 170 96, 160 78 Z" fill={coat.belly[0]} opacity="0.85" />
        </g>
      )
  }
}

/** 尾巴花纹（叠在 rig-tail 内，随尾巴摆动） */
function TailMarks({ coat }: { coat: CoatPreset }) {
  const m = coat.mark
  switch (coat.pattern) {
    case 'tabby':
      return (
        <g className="rig-mark" fill="none" stroke={m} strokeWidth="4" strokeLinecap="round" opacity="0.6">
          <path d="M244 244 l10 -8 M258 232 l10 -8 M270 214 l8 -10" />
        </g>
      )
    case 'calico':
      return <ellipse className="rig-mark" cx="264" cy="204" rx="10" ry="12" fill={m} opacity="0.85" />
    case 'siamese':
      return <path className="rig-mark" d="M232 178 C 250 172, 268 186, 272 202 C 258 196, 242 190, 232 178 Z" fill={m} opacity="0.8" />
    case 'spots':
      return (
        <g className="rig-mark" fill={m} opacity="0.9">
          <circle cx="248" cy="252" r="6" /><circle cx="268" cy="226" r="5" />
        </g>
      )
    default:
      return null
  }
}

/** 细节层：胡须、腮红、肉垫（不单独绑定关节，随所属部位运动） */
function Details({ coat, isDog }: { coat: CoatPreset; isDog: boolean }) {
  const w = coat.line
  return (
    <g className="rig-mark" opacity="0.85">
      {/* 腮红 */}
      <ellipse cx="116" cy="142" rx="11" ry="6" fill="#e98a96" opacity="0.28" />
      <ellipse cx="204" cy="142" rx="11" ry="6" fill="#e98a96" opacity="0.28" />
      {/* 胡须 */}
      <path d="M116 150 L74 142 M116 156 L72 158 M204 150 L246 142 M204 156 L248 158"
        stroke={w} strokeWidth="1.6" strokeLinecap="round" fill="none" />
      {/* 眉点（猫更明显） */}
      {!isDog && (
        <path d="M122 106 q10 -5 18 0 M180 106 q10 -5 18 0" stroke={w} strokeWidth="1.4" strokeLinecap="round" fill="none" opacity="0.4" />
      )}
    </g>
  )
}

/** 颈饰：围巾与铃铛，绑定在身体组，随呼吸起伏 */
function NeckDecor({ decorations }: { decorations: string[] }) {
  const showScarf = decorations.includes('scarf_red')
  const showBell = decorations.includes('bell_gold')
  if (!showScarf && !showBell) return null
  return (
    <g>
      {showScarf && (
        <g>
          <path d="M124 168 q36 22 72 0 l4 16 q-40 26 -80 0 Z" fill="#d6424a" stroke="#9c2a30" strokeWidth="1.5" />
          <path d="M190 182 q14 10 10 30 l-14 -4 q2 -14 -4 -22 Z" fill="#c9373f" stroke="#9c2a30" strokeWidth="1.5" />
        </g>
      )}
      {showBell && (
        <g>
          <path d="M138 172 q22 14 44 0" fill="none" stroke="#8a6a2e" strokeWidth="3" />
          <circle cx="160" cy="186" r="9" fill="#e8b73e" stroke="#a67c1e" strokeWidth="1.5" />
          <path d="M156 186 h8 M160 190 v3" stroke="#8a6412" strokeWidth="1.4" strokeLinecap="round" />
        </g>
      )}
    </g>
  )
}

/** 帽子：绑定在头部组，随头部转动 */
function HatDecor({ decorations }: { decorations: string[] }) {
  if (!decorations.includes('hat_wool')) return null
  return (
    <g>
      <path d="M120 92 q4 -54 40 -54 q36 0 40 54 Z" fill="#6c8fb5" stroke="#3f5f80" strokeWidth="2" />
      <path d="M116 92 q44 14 88 0 l0 12 q-44 14 -88 0 Z" fill="#5a7ea6" stroke="#3f5f80" strokeWidth="2" />
      <circle cx="160" cy="34" r="11" fill="#e8eef5" stroke="#b9c8d8" strokeWidth="1.5" />
    </g>
  )
}

/** 垫子：垫在身体下方 */
function MatDecor({ decorations }: { decorations: string[] }) {
  if (!decorations.includes('mat_window')) return null
  return <ellipse cx="160" cy="292" rx="96" ry="16" fill="#c8b8a0" opacity="0.9" />
}

/** 进食张嘴：比默认嘴型大一圈，舌头常驻，避免只有动画帧才看得到。 */
function EatingMouth({ line }: { line: string }) {
  return (
    <g className="rig-open-mouth">
      <ellipse cx="160" cy="166" rx="18" ry="13" fill="#673039" stroke={line} strokeWidth="2" />
      <ellipse cx="160" cy="171" rx="12" ry="8" fill="#f098a8" stroke="#c96f80" strokeWidth="1.2" />
      <path d="M160 168 v6" stroke="#c96f80" strokeWidth="1" opacity="0.65" />
      <ellipse cx="155" cy="168" rx="3" ry="2" fill="#fff" opacity="0.2" />
    </g>
  )
}

/** 玩耍态：一根悬在右上的逗猫棒，猫抬爪去够；只是表现层，不参与状态判定。 */
function PlayTeaser() {
  return (
    <g className="rig-play-teaser" aria-hidden="true">
      <path d="M312 18 280 84" stroke="currentColor" strokeWidth="2" strokeLinecap="round" fill="none" />
      <path d="M280 84 C 274 94, 268 100, 258 106" stroke="currentColor" strokeWidth="1" strokeDasharray="2 3" fill="none" />
      <path d="M258 106 C 250 100, 242 108, 248 117 C 253 123, 261 120, 262 112 Z"
        fill="currentColor" opacity="0.2" stroke="currentColor" strokeWidth="1.1" strokeLinejoin="round" />
      <path d="M252 108 l-5 3M254 111 l-5 4M256 115 l-4 3" stroke="currentColor" strokeWidth="0.8" opacity="0.55" fill="none" />
      <circle cx="318" cy="14" r="3" fill="currentColor" />
    </g>
  )
}

/* ——————————————————————— 狗：按品种给不同的耳型、体型、吻长与尾量 ——————————————————————— */
type DogBreed = 'corgi' | 'shiba' | 'golden' | 'husky' | 'spots'
const DOG_LOOKS: Record<DogBreed, { ears: 'prick' | 'flop'; body: string; tail: string; muzzle: [number, number] }> = {
  corgi: { ears: 'prick', body: 'translate(0 8) scale(1.06 0.92)', tail: 'translate(220 252) scale(0.78) translate(-220 -252)', muzzle: [42, 25] },
  shiba: { ears: 'prick', body: 'translate(0 2) scale(0.97 1.03)', tail: 'translate(220 252) scale(0.9) translate(-220 -252)', muzzle: [34, 24] },
  golden: { ears: 'flop', body: 'scale(1.03 1.04)', tail: 'translate(220 252) scale(1.1) translate(-220 -252)', muzzle: [40, 30] },
  husky: { ears: 'prick', body: 'scale(1 1)', tail: 'translate(220 252) scale(1.05) translate(-220 -252)', muzzle: [36, 27] },
  spots: { ears: 'flop', body: 'translate(0 2) scale(0.95 1.04)', tail: 'translate(220 252) scale(0.92) translate(-220 -252)', muzzle: [40, 28] },
}

/* ——————————————————————— 狗：柯基式垂耳、长吻、上卷尾 ——————————————————————— */
function DogBody({ prefix, coat, decorations, state }: { prefix: string; coat: CoatPreset; decorations: string[]; state: AvatarStateCode }) {
  const fur = `url(#${prefix}Fur)`
  const white = `url(#${prefix}White)`
  const eye = `url(#${prefix}Eye)`
  const ear = `url(#${prefix}Ear)`
  const light = `url(#${prefix}Light)`
  const shade = `url(#${prefix}Shade)`
  const line = coat.line
  const breed = (coat.id.startsWith('dog_') ? coat.id.slice(4) : 'corgi') as DogBreed
  const look = DOG_LOOKS[breed] ?? DOG_LOOKS.corgi
  return (
    <g className="rig-all">
      <ellipse cx="160" cy="296" rx="86" ry="12" fill="#000" opacity="0.07" />
      <MatDecor decorations={decorations} />
      <g transform={look.body}>

      {/* 尾巴：尾根在右下，整条绕尾根摆动 */}
      <g className="rig-bone rig-tail">
       <g transform={look.tail}>
        <path d="M218 252 C 262 268, 286 232, 268 196 C 256 172, 232 174, 230 194"
          fill="none" stroke={line} strokeWidth="27" strokeLinecap="round" />
        <path d="M218 252 C 262 268, 286 232, 268 196 C 256 172, 232 174, 230 194"
          fill="none" stroke={fur} strokeWidth="22" strokeLinecap="round" />
        <path d="M230 194 C 232 174, 256 172, 268 196"
          fill="none" stroke={white} strokeWidth="22" strokeLinecap="round" />
        <TailMarks coat={coat} />
       </g>
      </g>

      {/* 身体：呼吸起伏 */}
      <g className="rig-bone rig-body">
        <ellipse cx="160" cy="210" rx="82" ry="92" fill={fur} stroke={line} strokeWidth="2.4" />
        <path d="M160 152 C 124 172, 116 234, 160 292 C 204 234, 196 172, 160 152 Z" fill={white} />
        <ellipse cx="160" cy="210" rx="82" ry="92" fill={shade} />
        <path d="M126 186 q12 12 34 12 q22 0 34 -12 M136 208 q8 9 24 9 q16 0 24 -9"
          fill="none" stroke={line} strokeWidth="1.2" strokeLinecap="round" opacity="0.18" />
        <g fill="none" stroke={line} strokeWidth="1" strokeLinecap="round" opacity="0.14">
          <path d="M102 204 q-7 8 0 16 M108 228 q-6 7 0 13 M218 204 q7 8 0 16 M212 228 q6 7 0 13" />
        </g>
        <BodyMarks coat={coat} />
        <NeckDecor decorations={decorations} />
        {/* 前爪 */}
        <g className="rig-bone rig-paw">
          <ellipse cx="133" cy="286" rx="25" ry="17" fill={white} stroke={line} strokeWidth="2.2" />
          <ellipse cx="187" cy="286" rx="25" ry="17" fill={white} stroke={line} strokeWidth="2.2" />
          {/* 肉垫 */}
          <ellipse cx="133" cy="288" rx="9" ry="6" fill="#e39aa6" opacity="0.7" />
          <ellipse cx="187" cy="288" rx="9" ry="6" fill="#e39aa6" opacity="0.7" />
          <path d="M133 279 v10 M121 281 l2 8 M145 281 l-2 8 M187 279 v10 M175 281 l2 8 M199 281 l-2 8"
            stroke="#c7a680" strokeWidth="1.6" strokeLinecap="round" fill="none" />
        </g>
      </g>

      {/* 头：颈部为轴转动 */}
      <g className="rig-bone rig-head">
        {/* 耳型：柯基 / 柴犬 / 哈士奇立耳，金毛 / 斑点垂耳 */}
        {look.ears === 'prick' ? (
          <>
            <g className="rig-bone rig-ear rig-ear-l">
              <path d="M110 98 L101 44 Q99 34 109 41 L150 82 Z" fill={fur} stroke={line} strokeWidth="2.5" strokeLinejoin="round" />
              <path d="M116 86 L109 56 L138 80 Z" fill={ear} />
            </g>
            <g className="rig-bone rig-ear rig-ear-r">
              <path d="M210 98 L219 44 Q221 34 211 41 L170 82 Z" fill={fur} stroke={line} strokeWidth="2.5" strokeLinejoin="round" />
              <path d="M204 86 L211 56 L182 80 Z" fill={ear} />
            </g>
          </>
        ) : (
          <>
            <g className="rig-bone rig-ear rig-ear-l rig-ear-flop">
              <path d="M110 96 C 80 92, 66 122, 76 158 C 82 178, 104 176, 112 156 C 118 138, 120 112, 110 96 Z"
                fill={fur} stroke={line} strokeWidth="2.5" strokeLinejoin="round" />
              <path d="M104 106 C 86 106, 78 128, 84 150" fill="none" stroke={ear} strokeWidth="7" strokeLinecap="round" />
            </g>
            <g className="rig-bone rig-ear rig-ear-r rig-ear-flop">
              <path d="M210 96 C 240 92, 254 122, 244 158 C 238 178, 216 176, 208 156 C 202 138, 200 112, 210 96 Z"
                fill={fur} stroke={line} strokeWidth="2.5" strokeLinejoin="round" />
              <path d="M216 106 C 234 106, 242 128, 236 150" fill="none" stroke={ear} strokeWidth="7" strokeLinecap="round" />
            </g>
          </>
        )}

        {/* 脸与长吻 */}
        <path d="M98 150 q-10 6 -12 15 q9 0 15 -7 Z" fill={fur} stroke={line} strokeWidth="1.8" strokeLinejoin="round" />
        <path d="M222 150 q10 6 12 15 q-9 0 -15 -7 Z" fill={fur} stroke={line} strokeWidth="1.8" strokeLinejoin="round" />
        <ellipse cx="160" cy="126" rx="68" ry="60" fill={fur} stroke={line} strokeWidth="2.4" />
        <ellipse cx="160" cy="126" rx="68" ry="60" fill={light} />
        <path d="M148 70 q4 -8 8 0 M156 68 q4 -8 8 0 M164 70 q4 -8 8 0"
          fill="none" stroke={line} strokeWidth="1.6" strokeLinecap="round" opacity="0.22" />
        <path d="M160 78 C 138 84, 128 104, 130 122 C 134 112, 146 106, 160 106 C 174 106, 186 112, 190 122 C 192 104, 182 84, 160 78 Z"
          fill={white} opacity="0.9" />
        <ellipse cx="160" cy="150" rx={look.muzzle[0]} ry={look.muzzle[1]} fill={white} />
        <ellipse cx="160" cy="144" rx={look.muzzle[0] - 8} ry={look.muzzle[1] * 0.48} fill={light} opacity="0.8" />
        <HeadMarks coat={coat} isDog />
        <Details coat={coat} isDog />
        <g fill={line} opacity="0.18">
          <circle cx="130" cy="152" r="1.2" /><circle cx="124" cy="158" r="1.1" /><circle cx="136" cy="160" r="1" />
          <circle cx="190" cy="152" r="1.2" /><circle cx="196" cy="158" r="1.1" /><circle cx="184" cy="160" r="1" />
        </g>

        {/* 眼睛：整组缩放实现眨眼；瞳仁单独成组做视线跟随 */}
        <g className="rig-bone rig-eyes">
          <ellipse cx="137" cy="124" rx="15" ry="18" fill="#3b2a18" stroke={line} strokeWidth="1.6" />
          <ellipse cx="183" cy="124" rx="15" ry="18" fill="#3b2a18" stroke={line} strokeWidth="1.6" />
          <ellipse cx="137" cy="124" rx="12.5" ry="15.5" fill={eye} />
          <ellipse cx="183" cy="124" rx="12.5" ry="15.5" fill={eye} />
          <g className="rig-gaze">
            <ellipse cx="137" cy="127" rx="5" ry="9" fill="#21170c" />
            <ellipse cx="183" cy="127" rx="5" ry="9" fill="#21170c" />
          </g>
          <circle cx="132" cy="118" r="5" fill="#fff" opacity="0.95" />
          <circle cx="178" cy="118" r="5" fill="#fff" opacity="0.95" />
          <circle cx="142" cy="131" r="2" fill="#fff" opacity="0.7" />
          <circle cx="188" cy="131" r="2" fill="#fff" opacity="0.7" />
        </g>

        {/* 鼻子、嘴 */}
        <ellipse cx="160" cy="143" rx="13" ry="9" fill="#4a3428" />
        <ellipse cx="156" cy="141" rx="3.5" ry="2.5" fill="#fff" opacity="0.35" />
        {state === 'eating' ? (
          <EatingMouth line={line} />
        ) : state === 'abnormal' ? (
          <path d="M151 164 Q160 155 169 164" fill="none" stroke={line} strokeWidth="2" strokeLinecap="round" />
        ) : (
          <>
            <path d="M160 152 v6 M160 158 q-8 8 -16 2 M160 158 q8 8 16 2" fill="none" stroke={line} strokeWidth="2" strokeLinecap="round" />
            <g className="rig-bone rig-tongue">
              <ellipse cx="160" cy="170" rx="11" ry="9" fill="#f098a8" stroke="#c96f80" strokeWidth="1.2" />
              <path d="M160 166 v8" stroke="#c96f80" strokeWidth="1" opacity="0.7" />
            </g>
          </>
        )}
        <HatDecor decorations={decorations} />
      </g>
      </g>
    </g>
  )
}

/* ——————————————————————— 猫：尖耳、圆脸、卷曲尾尖 ——————————————————————— */
function CatBody({ prefix, coat, decorations, state }: { prefix: string; coat: CoatPreset; decorations: string[]; state: AvatarStateCode }) {
  const fur = `url(#${prefix}Fur)`
  const white = `url(#${prefix}White)`
  const eye = `url(#${prefix}Eye)`
  const ear = `url(#${prefix}Ear)`
  const light = `url(#${prefix}Light)`
  const shade = `url(#${prefix}Shade)`
  const line = coat.line
  return (
    <g className="rig-all">
      <ellipse cx="160" cy="296" rx="86" ry="12" fill="#000" opacity="0.07" />
      <MatDecor decorations={decorations} />

      <g className="rig-bone rig-tail">
        <path d="M220 256 C 268 272, 292 236, 274 198 C 263 174, 240 176, 238 196"
          fill="none" stroke={line} strokeWidth="27" strokeLinecap="round" />
        <path d="M220 256 C 268 272, 292 236, 274 198 C 263 174, 240 176, 238 196"
          fill="none" stroke={fur} strokeWidth="22" strokeLinecap="round" />
        <path d="M238 196 C 240 176, 263 174, 274 198"
          fill="none" stroke={white} strokeWidth="22" strokeLinecap="round" />
        <TailMarks coat={coat} />
      </g>

      <g className="rig-bone rig-body">
        <ellipse cx="160" cy="208" rx="80" ry="94" fill={fur} stroke={line} strokeWidth="2.4" />
        <path d="M160 150 C 128 168, 120 232, 160 292 C 200 232, 192 168, 160 150 Z" fill={white} />
        <ellipse cx="160" cy="208" rx="80" ry="94" fill={shade} />
        <path d="M128 182 q10 12 32 12 q22 0 32 -12 M136 202 q8 9 24 9 q16 0 24 -9"
          fill="none" stroke={line} strokeWidth="1.2" strokeLinecap="round" opacity="0.18" />
        <g fill="none" stroke={line} strokeWidth="1" strokeLinecap="round" opacity="0.14">
          <path d="M104 200 q-7 8 0 16 M110 224 q-6 7 0 13 M216 200 q7 8 0 16 M210 224 q6 7 0 13" />
        </g>
        <BodyMarks coat={coat} />
        <NeckDecor decorations={decorations} />
        <g className="rig-bone rig-paw">
          <ellipse cx="133" cy="286" rx="25" ry="17" fill={white} stroke={line} strokeWidth="2.2" />
          <ellipse cx="187" cy="286" rx="25" ry="17" fill={white} stroke={line} strokeWidth="2.2" />
          <ellipse cx="133" cy="288" rx="9" ry="6" fill="#e39aa6" opacity="0.7" />
          <ellipse cx="187" cy="288" rx="9" ry="6" fill="#e39aa6" opacity="0.7" />
          <path d="M133 279 v10 M121 281 l2 8 M145 281 l-2 8 M187 279 v10 M175 281 l2 8 M199 281 l-2 8"
            stroke="#cbb08a" strokeWidth="1.6" strokeLinecap="round" fill="none" />
        </g>
      </g>

      <g className="rig-bone rig-head">
        <g className="rig-bone rig-ear rig-ear-l">
          <path d="M106 94 L102 42 Q101 34 109 39 L148 76 Z" fill={fur} stroke={line} strokeWidth="2.5" strokeLinejoin="round" />
          <path d="M113 84 L110 53 L137 78 Z" fill={ear} />
        </g>
        <g className="rig-bone rig-ear rig-ear-r">
          <path d="M214 94 L218 42 Q219 34 211 39 L172 76 Z" fill={fur} stroke={line} strokeWidth="2.5" strokeLinejoin="round" />
          <path d="M207 84 L210 53 L183 78 Z" fill={ear} />
        </g>

        <path d="M97 142 q-10 5 -11 14 q9 -1 14 -7 Z" fill={fur} stroke={line} strokeWidth="1.8" strokeLinejoin="round" />
        <path d="M223 142 q10 5 11 14 q-9 -1 -14 -7 Z" fill={fur} stroke={line} strokeWidth="1.8" strokeLinejoin="round" />
        <ellipse cx="160" cy="124" rx="69" ry="62" fill={fur} stroke={line} strokeWidth="2.4" />
        <ellipse cx="160" cy="124" rx="69" ry="62" fill={light} />
        <path d="M148 66 q4 -9 8 0 M156 64 q4 -9 8 0 M164 66 q4 -9 8 0"
          fill="none" stroke={line} strokeWidth="1.6" strokeLinecap="round" opacity="0.25" />
        <ellipse cx="160" cy="147" rx="45" ry="33" fill={white} />
        <HeadMarks coat={coat} isDog={false} />
        <Details coat={coat} isDog={false} />
        <g fill={line} opacity="0.2">
          <circle cx="124" cy="150" r="1.2" /><circle cx="118" cy="156" r="1.1" /><circle cx="130" cy="159" r="1" />
          <circle cx="196" cy="150" r="1.2" /><circle cx="202" cy="156" r="1.1" /><circle cx="190" cy="159" r="1" />
        </g>

        <g className="rig-bone rig-eyes">
          <ellipse cx="136" cy="124" rx="16" ry="20" fill="#3b2a18" stroke={line} strokeWidth="1.6" />
          <ellipse cx="184" cy="124" rx="16" ry="20" fill="#3b2a18" stroke={line} strokeWidth="1.6" />
          <ellipse cx="136" cy="124" rx="13.5" ry="17.5" fill={eye} />
          <ellipse cx="184" cy="124" rx="13.5" ry="17.5" fill={eye} />
          <g className="rig-gaze">
            <ellipse cx="136" cy="127" rx="5" ry="10" fill="#21170c" />
            <ellipse cx="184" cy="127" rx="5" ry="10" fill="#21170c" />
          </g>
          <circle cx="131" cy="117" r="5" fill="#fff" opacity="0.95" />
          <circle cx="179" cy="117" r="5" fill="#fff" opacity="0.95" />
          <circle cx="141" cy="131" r="2.2" fill="#fff" opacity="0.7" />
          <circle cx="189" cy="131" r="2.2" fill="#fff" opacity="0.7" />
        </g>

        <path d="M152 148 Q160 144 168 148 Q168 154 160 158 Q152 154 152 148 Z" fill="#e88596" stroke={line} strokeWidth="1.5" />
        <ellipse cx="157" cy="149" rx="2.5" ry="1.5" fill="#fff" opacity="0.4" />
        {state === 'eating' ? (
          <EatingMouth line={line} />
        ) : state === 'abnormal' ? (
          <path d="M151 164 Q160 155 169 164" fill="none" stroke={line} strokeWidth="2" strokeLinecap="round" />
        ) : (
          <>
            <path d="M160 158 Q160 166 152 166 M160 158 Q160 166 168 166" fill="none" stroke={line} strokeWidth="2" strokeLinecap="round" />
            <g className="rig-bone rig-tongue">
              <ellipse cx="160" cy="174" rx="10" ry="8" fill="#f098a8" stroke="#c96f80" strokeWidth="1.2" />
              <path d="M160 170 v8" stroke="#c96f80" strokeWidth="1" opacity="0.7" />
            </g>
          </>
        )}
        <HatDecor decorations={decorations} />
      </g>
    </g>
  )
}
