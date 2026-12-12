import { useEffect } from 'react'
import type { AvatarStateCode, Species } from '../api/types'

/**
 * 3D 渲染立绘：六种状态各一张按统一比例尺对齐的透明图，切换时淡入。
 *
 * 为什么不用运行时 3D：序列帧在低端机与旧浏览器上更稳，初始化成本也低；
 * 这些图是离线渲染后压成 WebP 的，单张 40~80KB，六态合计不到 0.8MB。
 * 与 AvatarSprite 的关系：那个是"可切片换皮、可叠加装扮"的骨架形象，
 * 这个是"更好看但暂不支持装扮"的高质感展示。有装扮或专属皮肤时由调用方回退。
 */
const STATE_LABEL: Record<AvatarStateCode, string> = {
  idle: '安静',
  eating: '进食中',
  sleeping: '休息中',
  playing: '玩耍中',
  alert: '警觉',
  abnormal: '需要关注',
}

const STATES: AvatarStateCode[] = ['idle', 'eating', 'sleeping', 'playing', 'alert', 'abnormal']

function src(species: Species, state: AvatarStateCode) {
  return `/avatars/stage3d/${species}-${state}.webp`
}

interface AvatarStage3DProps {
  state: AvatarStateCode
  species?: Species
  size?: number
}

export function AvatarStage3D({ state, species = 'cat', size = 240 }: AvatarStage3DProps) {
  // 其余五态提前取回来，切换时不会先白一下再出图
  useEffect(() => {
    for (const s of STATES) {
      if (s === state) continue
      const img = new Image()
      img.src = src(species, s)
    }
  }, [species, state])

  return (
    <div
      className={`stage3d st-${state}`}
      style={{ width: size, height: size }}
      role="img"
      aria-label={`${species === 'dog' ? '狗' : '猫'}的 3D 形象，状态：${STATE_LABEL[state]}`}
    >
      <div className="stage3d-shadow" aria-hidden="true" />
      {/* key 让换状态时重新挂载，触发一次淡入 */}
      <img key={state} className="stage3d-frame" src={src(species, state)} alt="" draggable={false} />
      {state === 'sleeping' && <div className="stage3d-zzz" aria-hidden="true">z z z</div>}
    </div>
  )
}
