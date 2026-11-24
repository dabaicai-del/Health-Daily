import type { Pet as PetData, Species } from '../../api/types'

const SPECIES: { value: Species; label: string }[] = [
  { value: 'cat', label: '猫' },
  { value: 'dog', label: '狗' },
]

type Props = {
  pet: PetData
  busy: boolean
  onChange: (next: PetData) => void
  onSave: () => void
}

/** 宠物档案表单。字段以 docs/api.md 的 Pet 为准，不采集健康诊断信息。 */
export function PetProfileCard({ pet, busy, onChange, onSave }: Props) {
  return (
    <section className="section">
      <h2 className="section-title">宠物档案</h2>
      <div className="card">
        <div className="field">
          <label>名字</label>
          <input className="input" value={pet.name} onChange={(e) => onChange({ ...pet, name: e.target.value })} />
        </div>
        <div className="field">
          <label>物种</label>
          <div className="chips">
            {SPECIES.map((item) => (
              <button
                key={item.value}
                className={`chip${pet.species === item.value ? ' active' : ''}`}
                onClick={() => onChange({ ...pet, species: item.value })}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
        <div className="field">
          <label>品种</label>
          <input className="input" value={pet.breed} onChange={(e) => onChange({ ...pet, breed: e.target.value })} />
        </div>
        <div style={{ display: 'flex', gap: 12 }}>
          <div className="field" style={{ flex: 1 }}>
            <label>年龄（年）</label>
            <input
              className="input"
              type="number"
              value={pet.age_years}
              onChange={(e) => onChange({ ...pet, age_years: Number(e.target.value) })}
            />
          </div>
          <div className="field" style={{ flex: 1 }}>
            <label>体重（kg）</label>
            <input
              className="input"
              type="number"
              step="0.1"
              value={pet.weight_kg}
              onChange={(e) => onChange({ ...pet, weight_kg: Number(e.target.value) })}
            />
          </div>
        </div>
        <div className="field">
          <label>是否绝育</label>
          <div className="chips">
            <button className={`chip${pet.neutered ? ' active' : ''}`} onClick={() => onChange({ ...pet, neutered: true })}>是</button>
            <button className={`chip${!pet.neutered ? ' active' : ''}`} onClick={() => onChange({ ...pet, neutered: false })}>否</button>
          </div>
        </div>
        <button className="btn-primary" style={{ width: '100%' }} onClick={onSave} disabled={busy}>
          {busy ? '保存中…' : '保存档案'}
        </button>
      </div>
    </section>
  )
}
