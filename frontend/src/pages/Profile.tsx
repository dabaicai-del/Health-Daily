import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Profile as ProfileData, TodayData } from '../api/types'
import { Privacy, Toast } from '../components/Common'
import { useTheme, type ThemeMode } from '../theme'

const ACTIVITY = [
  { value: 'low', label: '较少' },
  { value: 'moderate', label: '一般' },
  { value: 'high', label: '较多' },
] as const

const GOAL = [
  { value: 'lose', label: '想轻一点' },
  { value: 'maintain', label: '保持' },
  { value: 'gain', label: '想壮一点' },
] as const

const THEME_OPTIONS: { value: ThemeMode; label: string }[] = [
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
  { value: 'system', label: '跟随系统' },
]

export default function Profile() {
  const [profile, setProfile] = useState<ProfileData | null>(null)
  const [privacy, setPrivacy] = useState<TodayData['privacy'] | null>(null)
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')
  const theme = useTheme()

  useEffect(() => {
    api.profile().then(setProfile)
    api.today().then((t) => setPrivacy(t.privacy))
  }, [])

  async function save() {
    if (!profile) return
    setBusy(true)
    try {
      const next = await api.updateProfile({
        height_cm: profile.height_cm,
        weight_kg: profile.weight_kg,
        activity_level: profile.activity_level,
        goal: profile.goal,
      })
      setProfile(next)
      setToast('已保存，目标热量按档案重新算过了')
    } catch (error) {
      setToast(error instanceof Error ? error.message : '保存失败')
    } finally {
      setBusy(false)
    }
  }

  if (!profile) return <div className="empty">正在读取…</div>

  return (
    <>
      <section className="section">
        <h2 className="section-title">个人情况</h2>
        <div className="card">
          <div style={{ display: 'flex', gap: 12 }}>
            <div className="field" style={{ flex: 1 }}>
              <label>身高（cm）</label>
              <input
                className="input"
                type="number"
                value={profile.height_cm}
                onChange={(event) => setProfile({ ...profile, height_cm: Number(event.target.value) })}
              />
            </div>
            <div className="field" style={{ flex: 1 }}>
              <label>体重（kg）</label>
              <input
                className="input"
                type="number"
                value={profile.weight_kg}
                onChange={(event) => setProfile({ ...profile, weight_kg: Number(event.target.value) })}
              />
            </div>
          </div>

          <div className="field">
            <label>日常活动量</label>
            <div className="chips">
              {ACTIVITY.map((item) => (
                <button
                  key={item.value}
                  className={`chip${profile.activity_level === item.value ? ' active' : ''}`}
                  onClick={() => setProfile({ ...profile, activity_level: item.value })}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          <div className="field">
            <label>目标</label>
            <div className="chips">
              {GOAL.map((item) => (
                <button
                  key={item.value}
                  className={`chip${profile.goal === item.value ? ' active' : ''}`}
                  onClick={() => setProfile({ ...profile, goal: item.value })}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          <div className="hint">目标热量由后端按档案粗算，只用于提示松紧，不能手填。</div>
          <button className="btn-primary" style={{ width: '100%', marginTop: 14 }} onClick={save} disabled={busy}>
            {busy ? '保存中…' : `保存（当前目标 ${profile.target_kcal} kcal）`}
          </button>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">记录管理</h2>
        <div className="card">
          <div style={{ fontSize: 14 }}>数据范围</div>
          <div className="hint">
            个人情况、饮食与不适记录归你所有，可查看与删除；身体相关信息默认不对外分享。
          </div>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">外观</h2>
        <div className="card">
          <div className="chips">
            {THEME_OPTIONS.map((item) => (
              <button
                key={item.value}
                className={`chip${theme.mode === item.value ? ' active' : ''}`}
                onClick={() => theme.setMode(item.value)}
                aria-pressed={theme.mode === item.value}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="hint">
            深色是同一套玉筏 / 绛绯在低光下的对应色：纸底换成暖黑，绛绯提亮一档；强调色仍只占小面积。
          </div>
        </div>
      </section>

      {privacy && <Privacy {...privacy} />}
      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
