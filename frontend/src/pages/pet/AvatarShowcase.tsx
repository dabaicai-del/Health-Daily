import { useState } from 'react'
import type { AvatarState, AvatarStateCode, Pet as PetData, Species } from '../../api/types'
import { AvatarArt, POSE_LABELS, type Pose } from '../../components/Common'
import { AvatarRig } from '../../components/AvatarRig'
import { AvatarSprite, type AvatarSkin } from '../../components/AvatarSprite'
import { AvatarTurntable } from '../../components/AvatarTurntable'
import { COATS, resolveCoat } from '../../components/coats'

/** 动作预览：让主人直接切换六种骨骼状态，验证每个关节独立运动 */
const MOTIONS: { value: AvatarStateCode; label: string }[] = [
  { value: 'idle', label: '待机' },
  { value: 'eating', label: '进食' },
  { value: 'sleeping', label: '休息' },
  { value: 'playing', label: '玩耍' },
  { value: 'alert', label: '警觉' },
  { value: 'abnormal', label: '异常' },
]

/** 卡通立绘内置皮肤覆盖的花色；其余花色自动切到矢量骨骼查看完整外观。 */
const SPRITE_COAT_IDS: Record<Species, string[]> = {
  cat: ['cat_orange', 'cat_calico'],
  dog: ['dog_corgi'],
}

type Decoration = AvatarState['available_decorations'][number]

type Props = {
  pet: PetData
  avatar: AvatarState
  customSkin: AvatarSkin | null
  hatched: string | null
  onToggleDecoration: (item: Decoration, equipped: boolean) => void
  onSelectCoat: (styleId: string) => void
}

/** 形象展示与装扮。骨架唯一、皮肤可换；装扮只改外观，不参与状态判定。 */
export function AvatarShowcase({ pet, avatar, customSkin, hatched, onToggleDecoration, onSelectCoat }: Props) {
  const [previewPose, setPreviewPose] = useState<Pose | undefined>(undefined)
  const [previewMotion, setPreviewMotion] = useState<AvatarStateCode | undefined>(undefined)
  const [renderMode, setRenderMode] = useState<'sprite' | 'turntable' | 'rig' | 'art'>('sprite')

  /** 花色选中后立刻可见：内置贴图没有的花色切到矢量骨骼，避免“点了没反应”。 */
  function chooseCoat(styleId: string) {
    onSelectCoat(styleId)
    if (renderMode !== 'rig' && !SPRITE_COAT_IDS[pet.species].includes(styleId)) {
      setRenderMode('rig')
    }
  }

  return (
    <section className="section">
      <h2 className="section-title">虚拟形象与装扮</h2>
      <div className="card avatar-card">
        <div className="chips" style={{ marginBottom: 10 }}>
          <button
            className={`chip${renderMode === 'sprite' ? ' active' : ''}`}
            onClick={() => { setRenderMode('sprite'); setPreviewPose(undefined) }}
          >
            卡通立绘（推荐）
          </button>
          <button
            className={`chip${renderMode === 'turntable' ? ' active' : ''}`}
            onClick={() => { setRenderMode('turntable'); setPreviewPose(undefined) }}
          >
            可转圈
          </button>
          <button
            className={`chip${renderMode === 'rig' ? ' active' : ''}`}
            onClick={() => { setRenderMode('rig'); setPreviewPose(undefined) }}
          >
            矢量骨骼
          </button>
          <button
            className={`chip${renderMode === 'art' ? ' active' : ''}`}
            onClick={() => setRenderMode('art')}
          >
            AI 姿态图
          </button>
        </div>
        {renderMode !== 'art' && renderMode !== 'turntable' && (
          <div className="chips" style={{ marginBottom: 10 }}>
            <span className="motion-label">动作预览</span>
            {MOTIONS.map((motion) => (
              <button
                key={motion.value}
                className={`chip${previewMotion === motion.value ? ' active' : ''}`}
                onClick={() => setPreviewMotion(motion.value)}
              >
                {motion.label}
              </button>
            ))}
            {previewMotion && (
              <button className="chip" onClick={() => setPreviewMotion(undefined)}>返回实时</button>
            )}
          </div>
        )}
        {renderMode === 'sprite' ? (
          <AvatarSprite
            state={previewMotion ?? avatar.state}
            species={pet.species}
            skin={customSkin}
            decorations={avatar.decorations}
            size={240}
          />
        ) : renderMode === 'turntable' ? (
          <AvatarTurntable size={240} skin={pet.species === 'dog' ? 'dog' : 'cat'} />
        ) : renderMode === 'rig' ? (
          <AvatarRig
            state={previewMotion ?? avatar.state}
            species={pet.species}
            coatId={pet.avatar_style}
            decorations={avatar.decorations}
            size={230}
          />
        ) : (
          <AvatarArt
            state={avatar.state}
            decorations={avatar.decorations}
            size={220}
            photoUrl={hatched}
            pose={previewPose}
          />
        )}
        <div className="avatar-meta">
          <div className="avatar-state">{avatar.state_label}</div>
          <div className="avatar-numbers">
            <span>好感度 {avatar.affection}</span>
            <span>积分 {avatar.points}</span>
          </div>
          <div className="hint">
            {renderMode === 'sprite'
              ? '卡通立绘 + 通用骨架：宝可梦风贴图按尾、身、头分层绑定关节，部位独立运动。换宠物只需按照片生成新贴图，骨架动作与状态映射完全复用。'
              : renderMode === 'turntable'
                ? '可转圈形象：正面 / 侧身 / 背面三张同源立绘做序列帧，拖拽或自动旋转可 360° 环视。换帧处做了压窄与淡化衔接，读起来是同一只在转身，而不是几张图轮播。'
                : renderMode === 'rig'
                ? '矢量骨骼：头、尾、耳、眼、舌各自独立运动。可用下方的花色品种切换配色。'
                : previewPose
                  ? `正在预览：${POSE_LABELS[previewPose]}姿态。点击「返回实时」回到状态驱动展示。`
                  : 'AI 姿态图：六个姿态图，待机时轮换。装扮只改变外观，不影响判定。'}
          </div>
          {renderMode === 'art' && previewPose && (
            <button className="btn-secondary" onClick={() => setPreviewPose(undefined)}>返回实时</button>
          )}
        </div>
      </div>
      <div className="card">
        <div className="coat-heading">花色品种 · {pet.species === 'dog' ? '狗' : '猫'}</div>
        <div className="chips">
          {COATS[pet.species].map((coat) => (
            <button
              key={coat.id}
              className={`chip${resolveCoat(pet.species, pet.avatar_style).id === coat.id ? ' active' : ''}`}
              aria-pressed={resolveCoat(pet.species, pet.avatar_style).id === coat.id}
              onClick={() => chooseCoat(coat.id)}
            >
              {coat.label}
            </button>
          ))}
        </div>
        <div className="hint">共 {COATS[pet.species].length} 种花色。切换花色只改变外观，骨骼动作、状态判定与「变化可回溯」机制完全不变；卡通立绘未内置的花色会自动切到矢量骨骼查看。</div>
      </div>
      <div className="card">
        <div className="pose-gallery">
          {(Object.keys(POSE_LABELS) as Pose[]).map((p, index) => (
            <button
              key={p}
              className={`pose-tile${previewPose === p ? ' active' : ''}`}
              aria-pressed={previewPose === p}
              onClick={() => setPreviewPose(p)}
            >
              <span className="pose-frame">
                <span className="pose-no">{String(index + 1).padStart(2, '0')}</span>
                <img src={`/avatars/pose-${p}.png`} alt={POSE_LABELS[p]} />
              </span>
              <span>{POSE_LABELS[p]}</span>
            </button>
          ))}
        </div>
        <div className="hint">姿态图集：从摄像头捕捉到的真实姿态参照生成，共六个姿态。点击任一姿态可预览，日常展示由状态与待机规则自动切换。</div>
      </div>
      <div className="card">
        <div className="chips">
          {avatar.available_decorations.map((item) => (
            <button
              key={item.item_id}
              className={`chip${item.equipped ? ' active' : ''}`}
              aria-pressed={item.equipped}
              onClick={() => onToggleDecoration(item, !item.equipped)}
            >
              {item.label} · {item.cost === 0 ? '免费' : item.owned ? '已拥有' : `${item.cost} 积分`}
            </button>
          ))}
        </div>
      </div>
    </section>
  )
}
