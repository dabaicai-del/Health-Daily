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
  const nameInvalid = pet.name.trim().length === 0 || pet.name.length > 20
  const breedInvalid = pet.breed.length > 40
  const ageInvalid = !Number.isFinite(pet.age_years) || pet.age_years < 0 || pet.age_years > 40
  const weightInvalid = !Number.isFinite(pet.weight_kg) || pet.weight_kg <= 0 || pet.weight_kg > 200
  const invalid = nameInvalid || breedInvalid || ageInvalid || weightInvalid

  return (
    <section className="section">
      <h2 className="section-title">宠物档案</h2>
      <div className="card">
        <div className="field">
          <label htmlFor="pet-name">名字</label>
          <input
            id="pet-name"
            className="input"
            value={pet.name}
            maxLength={20}
            aria-invalid={nameInvalid}
            onChange={(e) => onChange({ ...pet, name: e.target.value })}
          />
          {nameInvalid && <div className="hint">名字不能为空，最多 20 个字</div>}
        </div>
        <div className="field">
          <label>物种</label>
          <div className="chips">
            {SPECIES.map((item) => (
              <button
                key={item.value}
                className={`chip${pet.species === item.value ? ' active' : ''}`}
                aria-pressed={pet.species === item.value}
                onClick={() => onChange({ ...pet, species: item.value })}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
        <div className="field">
          <label htmlFor="pet-breed">品种</label>
          <input
            id="pet-breed"
            className="input"
            value={pet.breed}
            maxLength={40}
            aria-invalid={breedInvalid}
            onChange={(e) => onChange({ ...pet, breed: e.target.value })}
          />
          {breedInvalid && <div className="hint">品种最多 40 个字</div>}
        </div>
        <div style={{ display: 'flex', gap: 12 }}>
          <div className="field" style={{ flex: 1 }}>
            <label htmlFor="pet-age">年龄（年）</label>
            <input
              id="pet-age"
              className="input"
              type="number"
              min={0}
              max={40}
              step={1}
              value={pet.age_years}
              aria-invalid={ageInvalid}
              onChange={(e) => onChange({ ...pet, age_years: e.target.value === '' ? 0 : Number(e.target.value) })}
            />
            {ageInvalid && <div className="hint">年龄需在 0–40 之间</div>}
          </div>
          <div className="field" style={{ flex: 1 }}>
            <label htmlFor="pet-weight">体重（kg）</label>
            <input
              id="pet-weight"
              className="input"
              type="number"
              min={0}
              max={200}
              step="0.1"
              value={pet.weight_kg}
              aria-invalid={weightInvalid}
              onChange={(e) => onChange({ ...pet, weight_kg: e.target.value === '' ? 0 : Number(e.target.value) })}
            />
            {weightInvalid && <div className="hint">体重需在 0–200 kg 之间</div>}
          </div>
        </div>
        <div className="field">
          <label>是否绝育</label>
          <div className="chips">
            <button className={`chip${pet.neutered ? ' active' : ''}`} aria-pressed={pet.neutered} onClick={() => onChange({ ...pet, neutered: true })}>是</button>
            <button className={`chip${!pet.neutered ? ' active' : ''}`} aria-pressed={!pet.neutered} onClick={() => onChange({ ...pet, neutered: false })}>否</button>
          </div>
        </div>
        <button className="btn-primary" style={{ width: '100%' }} onClick={onSave} disabled={busy || invalid}>
          {busy ? '保存中…' : invalid ? '请修正上方标出的字段' : '保存档案'}
        </button>
      </div>
    </section>
  )
}
