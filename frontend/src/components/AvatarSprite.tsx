import type { AvatarStateCode, Species } from '../api/types'
import { useEffect, useState } from 'react'

/**
 * 骨架优先的贴图形象。
 *
 * 架构（换皮不换骨）：
 *   · 骨架 = 本组件 + CSS 里的 sp-* 关节关键帧，与任何图片无关，全站只有一套。
 *   · 皮肤 = 三张互斥羽化的透明贴图（head/body/tail），由 scripts/make_avatar.py
 *     从任意合规立绘（1024²、正面坐姿、纯白底）自动切出。
 *   · 内置皮肤为宝可梦风卡通形象（pokemon-cat / pokemon-dog）；
 *     用户上传照片后生成的专属形象，只要切片落进同一目录，传入 skin 即可替换，
 *     骨架动作、六种状态映射、装扮逻辑完全不用改。
 */
const STATE_LABEL: Record<AvatarStateCode, string> = {
  idle: '安静',
  eating: '进食中',
  sleeping: '休息中',
  playing: '玩耍中',
  alert: '警觉',
  abnormal: '需要关注',
}

/** 一套皮肤 = rig 目录下同一前缀的三张切片 */
export interface AvatarSkin {
  /** 文件名前缀，如 pokemon-cat，对应 pokemon-cat-{head,body,tail}.webp */
  prefix: string
  /** 展示名，如「橘白 · 团子」 */
  label?: string
  /**
   * 尾巴旋转轴心（相对 1024 画布）。必须落在尾巴与身体连接的根部，
   * 否则尾巴会绕着远处的点扫过，出现与身体断连的缝隙。
   * 不同皮肤尾巴方位不同（左/右），所以轴心跟着皮肤走，不写死在 CSS 里。
   */
  tailOrigin?: string
}

/** 内置皮肤表：按物种取默认宝可梦风形象 */
export const BUILTIN_SKINS: Record<Species, AvatarSkin> = {
  cat: { prefix: 'pokemon-cat', label: '橘白团子', tailOrigin: '72% 62%' },
  dog: { prefix: 'pokemon-dog', label: '柯基', tailOrigin: '70% 58%' },
}

/**
 * 已知皮肤的尾巴轴心表。
 * 孵化的专属形象由后端返回 prefix，未必带 tailOrigin，
 * 这里按前缀兜底，保证换皮后尾巴轴心不会落到错误位置。
 */
const KNOWN_TAIL_ORIGIN: Record<string, string> = {
  'pokemon-cat': '72% 62%',
  'pokemon-calico': '68% 64%',
  'pokemon-dog': '70% 58%',
}

interface AvatarSpriteProps {
  state: AvatarStateCode
  species?: Species
  decorations?: string[]
  size?: number
  /** 自定义皮肤（用户照片孵化所得）；不传则用该物种的内置皮肤 */
  skin?: AvatarSkin | null
}

/** 装扮叠加层：基于 1024 画布坐标，叠在贴图之上。
 *  与皮肤解耦——只画皮肤里没有的物件。宝可梦风内置/孵化皮肤均为裸宠，
 *  故围巾、铃铛、帽子、垫子都可以叠加。 */
function SpriteDecor({ decorations }: { decorations: string[] }) {
  if (decorations.length === 0) return null
  return (
    <svg className="sprite-decor" viewBox="0 0 1024 1024" aria-hidden="true">
      {decorations.includes('mat_window') && (
        <ellipse cx="512" cy="958" rx="330" ry="34" fill="#c8b8a0" opacity="0.55" />
      )}
      {decorations.includes('scarf_red') && (
        <g>
          <path d="M320 640 Q512 712 704 640 L716 692 Q512 768 308 692 Z"
            fill="#d6424a" stroke="#9c2a30" strokeWidth="5" />
          <path d="M692 684 Q732 704 724 772 L674 760 Q680 712 656 696 Z"
            fill="#c9373f" stroke="#9c2a30" strokeWidth="5" />
        </g>
      )}
      {decorations.includes('bell_gold') && (
        <g>
          <path d="M470 690 Q512 736 554 690" fill="none" stroke="#8a6a2e" strokeWidth="8" />
          <circle cx="512" cy="734" r="22" fill="#e8b73e" stroke="#a67c1e" strokeWidth="4" />
          <path d="M503 734 h18 M512 744 v8" stroke="#8a6412" strokeWidth="3.5" strokeLinecap="round" />
        </g>
      )}
      {decorations.includes('hat_wool') && (
        <g>
          <path d="M300 108 Q310 -30 512 -30 Q714 -30 724 108 Z"
            fill="#6c8fb5" stroke="#3f5f80" strokeWidth="6" />
          <path d="M288 104 Q512 138 736 104 L736 140 Q512 174 288 140 Z"
            fill="#5a7ea6" stroke="#3f5f80" strokeWidth="6" />
          <circle cx="512" cy="-34" r="26" fill="#eef3f9" stroke="#b9c8d8" strokeWidth="4" />
        </g>
      )}
    </svg>
  )
}

/** 异常态：柔和眼窝阴影 + 接近毛色的上眼睑，压住上半只眼，保留一点睁眼感。 */
function SpriteTiredFace({ tone }: { tone: string }) {
  return (
    <svg className="sprite-tired-face" viewBox="0 0 1024 1024" aria-hidden="true">
      <defs>
        <filter id="sprite-tired-blur" x="-30%" y="-30%" width="160%" height="160%">
          <feGaussianBlur stdDeviation="20" />
        </filter>
        <filter id="sprite-lid-soft" x="-20%" y="-20%" width="140%" height="140%">
          <feGaussianBlur stdDeviation="3" />
        </filter>
      </defs>
      <g filter="url(#sprite-tired-blur)" fill="#4a2f1e" opacity="0.22">
        <ellipse cx="350" cy="348" rx="108" ry="58" />
        <ellipse cx="674" cy="348" rx="108" ry="58" />
      </g>
      <g filter="url(#sprite-lid-soft)" fill={tone} opacity="0.86">
        <path d="M290 382 A75 82 0 0 1 440 382 L440 404 L290 404 Z" />
        <path d="M599 382 A75 82 0 0 1 749 382 L749 404 L599 404 Z" />
      </g>
      <g fill="none" stroke="#4a2f1e" strokeLinecap="round">
        <path d="M290 404 Q365 420 440 404" strokeWidth="4" opacity="0.34" />
        <path d="M599 404 Q674 420 749 404" strokeWidth="4" opacity="0.34" />
        <path d="M298 478 Q350 494 402 478" strokeWidth="3.5" opacity="0.2" />
        <path d="M622 478 Q674 494 726 478" strokeWidth="3.5" opacity="0.2" />
      </g>
    </svg>
  )
}

/** 玩耍态的逗猫棒：悬在画面上方，不随猫的跳跃一起动，读起来像有人在外面逗。 */
function SpritePlayTeaser() {
  return (
    <svg className="sprite-teaser" viewBox="0 0 120 120" aria-hidden="true">
      <g fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round">
        <path d="M106 8 84 54" strokeWidth="2" />
        <path d="M84 54c-5 8-10 13-18 18" strokeWidth="1" strokeDasharray="2 3" />
        <path d="M66 72c-7-5-14 1-11 9 3 7 12 6 15-1Z" strokeWidth="1.2" fill="currentColor" fillOpacity="0.18" />
        <path d="M61 73l-5 3M63 77l-5 3M65 81l-4 2" strokeWidth="0.8" opacity="0.55" />
        <circle cx="110" cy="5" r="3" fill="currentColor" stroke="none" />
      </g>
    </svg>
  )
}

export function AvatarSprite({ state, species = 'cat', decorations = [], size = 240, skin }: AvatarSpriteProps) {
  const [gesture, setGesture] = useState('')
  useEffect(() => {
    if (!gesture) return
    const timer = window.setTimeout(() => setGesture(''), 4200)
    return () => window.clearTimeout(timer)
  }, [gesture])
  // 皮肤只决定"长什么样"，骨架与状态由 props 决定，两者互不影响。
  const activeSkin = skin ?? BUILTIN_SKINS[species]
  const prefix = activeSkin.prefix
  const label = activeSkin.label ?? (species === 'dog' ? '柯基' : '橘猫')
  const tailOrigin = activeSkin.tailOrigin ?? KNOWN_TAIL_ORIGIN[prefix]
  return (
    <div
      className={`avatar-sprite sp-${state} sprite-${species} companion-${gesture}`}
      style={{ width: size, height: size }}
      role="img"
      aria-label={`${label}的卡通形象，状态：${STATE_LABEL[state]}`}
    >
      <div className="sprite-scene">
        <div className="sprite-shadow" aria-hidden="true" />
        <div className="sprite-stage">
          {/* 图层顺序（后→前）：尾 → 身 → 头；三张贴图共享 1024 画布与关节轴心 */}
          <img
            className="sprite-layer sp-tail"
            src={`/avatars/rig/${prefix}-tail.webp`}
            alt=""
            draggable={false}
            style={tailOrigin ? { transformOrigin: tailOrigin } : undefined}
          />
          <img className="sprite-layer sp-body" src={`/avatars/rig/${prefix}-body.webp`} alt="" draggable={false} />
          <img className="sprite-layer sp-head" src={`/avatars/rig/${prefix}-head.webp`} alt="" draggable={false} />
          {state === 'abnormal' && species === 'cat' && prefix.startsWith('pokemon-') && (
            <SpriteTiredFace tone={prefix === 'pokemon-calico' ? '#ded0b8' : '#c99a6c'} />
          )}
          <SpriteDecor decorations={decorations} />
          {state === 'sleeping' && <div className="sprite-zzz">z z z</div>}
          {state === 'eating' && (
            <div className="sprite-bowl" aria-hidden="true">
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
          {(state === 'alert' || state === 'abnormal') && (
            <>
              <div className={`sprite-ring is-${state}`} />
              <div className={`sprite-state-mark is-${state}`} aria-hidden="true">!</div>
            </>
          )}
          {state === 'playing' && <div className="sprite-spark" aria-hidden="true">✦ ✧</div>}
        </div>
        {state === 'playing' && species === 'cat' && <SpritePlayTeaser />}
      </div>
      <div className="rig-badge">{label} · {STATE_LABEL[state]}</div>
      <div className="companion-actions" role="group" aria-label="和虚拟伙伴互动">
        <button type="button" onClick={() => setGesture('groom')}>理理毛</button>
        <button type="button" onClick={() => setGesture('stretch')}>伸懒腰</button>
        <button type="button" onClick={() => setGesture('play')}>逗逗它</button>
      </div>
      {gesture && <span className="companion-response" role="status">{gesture === 'groom' ? '毛发已整理好。' : gesture === 'stretch' ? '伸个懒腰，稍后继续陪你。' : '已收到，陪你待一会儿。'} · 虚拟互动</span>}
    </div>
  )
}
