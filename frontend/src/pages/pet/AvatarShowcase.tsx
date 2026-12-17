import { useState } from 'react'
import type { AvatarState, AvatarStateCode, Pet as PetData } from '../../api/types'
import { AvatarSprite, type AvatarSkin } from '../../components/AvatarSprite'
import { AvatarStage3D } from '../../components/AvatarStage3D'
import { COATS, resolveCoat } from '../../components/coats'

const MOTIONS: { value: AvatarStateCode; label: string }[] = [
  { value: 'idle', label: '放松' }, { value: 'eating', label: '进食' },
  { value: 'sleeping', label: '睡觉' }, { value: 'playing', label: '玩耍' },
  { value: 'alert', label: '好奇' }, { value: 'abnormal', label: '需要关注' },
]
type Decoration = AvatarState['available_decorations'][number]
type Props = {
  pet: PetData; avatar: AvatarState; customSkin: AvatarSkin | null; hatched: string | null
  onToggleDecoration: (item: Decoration, equipped: boolean) => void
  onSelectCoat: (styleId: string) => void
}

/** 只呈现主人关心的两种形象，隐藏内部绘制方式。 */
export function AvatarShowcase({ pet, avatar, customSkin, hatched, onToggleDecoration, onSelectCoat }: Props) {
  const [renderMode, setRenderMode] = useState<'3d' | 'cartoon'>('3d')
  const [previewMotion, setPreviewMotion] = useState<AvatarStateCode | undefined>()
  return <section className="section">
    <h2 className="section-title">{pet.name}的专属形象</h2>
    <div className="card avatar-card">
      <div className="chips" style={{ marginBottom: 10 }}>
        <button className={`chip${renderMode === '3d' ? ' active' : ''}`} onClick={() => setRenderMode('3d')}>3D 形象</button>
        <button className={`chip${renderMode === 'cartoon' ? ' active' : ''}`} onClick={() => setRenderMode('cartoon')}>卡通形象</button>
      </div>
      <div className="chips" style={{ marginBottom: 10 }}>
        <span className="motion-label">看看它</span>
        {MOTIONS.map(motion => <button key={motion.value} className={`chip${previewMotion === motion.value ? ' active' : ''}`} onClick={() => setPreviewMotion(previewMotion === motion.value ? undefined : motion.value)}>{motion.label}</button>)}
      </div>
      {renderMode === '3d'
        ? <AvatarStage3D state={previewMotion ?? avatar.state} species={pet.species} size={272} />
        : <AvatarSprite state={previewMotion ?? avatar.state} species={pet.species} skin={customSkin} decorations={avatar.decorations} size={260} />}
      <div className="avatar-meta">
        <div className="avatar-state">{previewMotion ? MOTIONS.find(m => m.value === previewMotion)?.label : avatar.state_label}</div>
        <div className="avatar-numbers"><span>好感度 {avatar.affection}</span><span>积分 {avatar.points}</span></div>
        {hatched && <div className="hint">这是根据照片制作的{pet.name}专属卡通形象。</div>}
      </div>
    </div>
    <div className="card">
      <div className="coat-heading">选择{pet.species === 'dog' ? '毛色' : '花色'}</div>
      <div className="chips">{COATS[pet.species].map(coat => <button key={coat.id} className={`chip${resolveCoat(pet.species, pet.avatar_style).id === coat.id ? ' active' : ''}`} aria-pressed={resolveCoat(pet.species, pet.avatar_style).id === coat.id} onClick={() => onSelectCoat(coat.id)}>{coat.label}</button>)}</div>
    </div>
    <div className="card"><div className="chips">{avatar.available_decorations.map(item => <button key={item.item_id} className={`chip${item.equipped ? ' active' : ''}`} aria-pressed={item.equipped} onClick={() => onToggleDecoration(item, !item.equipped)}>{item.label} · {item.cost === 0 ? '免费' : item.owned ? '已拥有' : `${item.cost} 积分`}</button>)}</div></div>
  </section>
}
