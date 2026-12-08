import { useTheme, type ThemeMode } from '../../theme'

const THEME_OPTIONS: { value: ThemeMode; label: string }[] = [
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
  { value: 'system', label: '跟随系统' },
]

type Props = {
  resetting: boolean
  onReset: () => void
}

/** 数据范围与外观。重置是答辩现场反复演示的命门，改动需谨慎。 */
export function PetSettings({ resetting, onReset }: Props) {
  const theme = useTheme()

  function confirmReset() {
    if (resetting) return
    if (window.confirm('将恢复初始档案、积分、任务和演示形象，确定继续吗？')) onReset()
  }

  return (
    <>
      <section className="section">
        <h2 className="section-title">数据范围</h2>
        <div className="card">
          <div style={{ fontSize: 14 }}>本机与服务端</div>
          <div className="hint">
            宠物档案与虚拟形象可查看、可修改；不会上传整段视频。启用云端视觉识别或形象生成时，只提交你主动选择的单帧或参考图，用完即弃、不写入照护记录。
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
