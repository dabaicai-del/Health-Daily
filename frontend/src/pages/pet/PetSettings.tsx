import { useTheme, type ThemeMode } from '../../theme'

const THEME_OPTIONS: { value: ThemeMode; label: string }[] = [
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
  { value: 'system', label: '跟随系统' },
]

type Props = {
  resetting: boolean
  onReset: () => void
  clearing: boolean
  onClearRecords: () => void
}

/** 数据范围与外观。重置是答辩现场反复演示的命门，改动需谨慎。 */
export function PetSettings({ resetting, onReset, clearing, onClearRecords }: Props) {
  const theme = useTheme()

  function confirmReset() {
    if (resetting) return
    if (window.confirm('将恢复初始档案、积分、任务和演示形象，确定继续吗？')) onReset()
  }

  function confirmClear() {
    if (clearing) return
    // 与 demo/reset 的区别要讲清楚：清记录不动养成进度，否则用户不敢点。
    if (window.confirm('将删除本机的行为记录、任务与异常记录，宠物档案、形象和积分会保留。确定继续吗？')) {
      onClearRecords()
    }
  }

  return (
    <>
      <section className="section">
        <h2 className="section-title">数据范围</h2>
        <div className="card">
          <div style={{ fontSize: 14 }}>本机与服务端</div>
          <div className="hint">
            你可以修改宠物档案和形象，也可以删除本机记录或重置演示数据。
          </div>
          <div className="reset-demo">
            <button className="btn-secondary" onClick={confirmClear} disabled={clearing}>
              {clearing ? '删除中…' : '删除本机记录'}
            </button>
            <span className="hint">清空行为记录、任务与异常，保留档案、形象与积分。</span>
          </div>
          <div className="reset-demo">
            <button className="btn-secondary" onClick={confirmReset} disabled={resetting}>
              {resetting ? '重置中…' : '重置演示数据'}
            </button>
            <span className="hint">恢复初始档案、积分与任务，便于反复演示，无需重启服务。</span>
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
          <div className="hint">深色是同一套象牙纸 / 墨绿在低光下的对应色，绛绯强调色仍只占小面积。</div>
        </div>
      </section>
    </>
  )
}
