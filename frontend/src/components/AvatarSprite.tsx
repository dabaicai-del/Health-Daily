import type { AvatarStateCode, Species } from '../api/types'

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
  /** 文件名前缀，如 pokemon-cat，对应 pokemon-cat-{head,body,tail}.png */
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

export function AvatarSprite({ state, species = 'cat', decorations = [], size = 240, skin }: AvatarSpriteProps) {
  // 皮肤只决定"长什么样"，骨架与状态由 props 决定，两者互不影响。
  const activeSkin = skin ?? BUILTIN_SKINS[species]
  const prefix = activeSkin.prefix
  const label = activeSkin.label ?? (species === 'dog' ? '柯基' : '橘猫')
  const tailOrigin = activeSkin.tailOrigin ?? KNOWN_TAIL_ORIGIN[prefix]
  return (
    <div
      className={`avatar-sprite sp-${state} sprite-${species}`}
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
            src={`/avatars/rig/${prefix}-tail.png`}
            alt=""
            draggable={false}
            style={tailOrigin ? { transformOrigin: tailOrigin } : undefined}
          />
          <img className="sprite-layer sp-body" src={`/avatars/rig/${prefix}-body.png`} alt="" draggable={false} />
          <img className="sprite-layer sp-head" src={`/avatars/rig/${prefix}-head.png`} alt="" draggable={false} />
          <SpriteDecor decorations={decorations} />
          {state === 'sleeping' && <div className="sprite-zzz">z z z</div>}
          {(state === 'alert' || state === 'abnormal') && <div className="sprite-ring" />}
          {state === 'playing' && <div className="sprite-spark" aria-hidden="true">✦ ✧</div>}
        </div>
      </div>
      <div className="rig-badge">{label} · {STATE_LABEL[state]}</div>
    </div>
  )
}
