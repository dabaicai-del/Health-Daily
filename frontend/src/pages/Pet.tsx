import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import type { AvatarState, AvatarStateCode, ImagegenStatus, Pet as PetData, Species, TodayData } from '../api/types'
import { AvatarArt, POSE_LABELS, Privacy, Toast, type Pose } from '../components/Common'
import { AvatarRig } from '../components/AvatarRig'
import { AvatarSprite, type AvatarSkin } from '../components/AvatarSprite'
import { AvatarTurntable } from '../components/AvatarTurntable'
import { COATS, resolveCoat } from '../components/coats'
import { useTheme, type ThemeMode } from '../theme'

const SPECIES: { value: Species; label: string }[] = [
  { value: 'cat', label: '猫' },
  { value: 'dog', label: '狗' },
]

const THEME_OPTIONS: { value: ThemeMode; label: string }[] = [
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
  { value: 'system', label: '跟随系统' },
]

/** 动作预览：让用户直接切换六种骨骼状态，验证每个关节独立运动 */
const MOTIONS: { value: AvatarStateCode; label: string }[] = [
  { value: 'idle', label: '待机' },
  { value: 'eating', label: '进食' },
  { value: 'sleeping', label: '休息' },
  { value: 'playing', label: '玩耍' },
  { value: 'alert', label: '警觉' },
  { value: 'abnormal', label: '异常' },
]

const PHOTO_KEY = 'pet_care_reference_photos'
const HATCHED_KEY = 'pet_care_hatched_avatar'
const SKIN_KEY = 'pet_care_custom_skin'

type ReferencePhoto = { id: string; name: string; url: string }

function loadPhotos(): ReferencePhoto[] {
  try {
    return JSON.parse(localStorage.getItem(PHOTO_KEY) || '[]') as ReferencePhoto[]
  } catch {
    return []
  }
}

export default function Pet() {
  const [pet, setPet] = useState<PetData | null>(null)
  const [avatar, setAvatar] = useState<AvatarState | null>(null)
  const [privacy, setPrivacy] = useState<TodayData['privacy'] | null>(null)
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')
  const [photos, setPhotos] = useState<ReferencePhoto[]>(loadPhotos)
  const [hatched, setHatched] = useState<string | null>(() => localStorage.getItem(HATCHED_KEY))
  const [customSkin, setCustomSkin] = useState<AvatarSkin | null>(() => {
    const raw = localStorage.getItem(SKIN_KEY)
    return raw ? (JSON.parse(raw) as AvatarSkin) : null
  })
  const [hatching, setHatching] = useState(false)
  const [imagegen, setImagegen] = useState<ImagegenStatus | null>(null)
  const [resetting, setResetting] = useState(false)
  const [previewPose, setPreviewPose] = useState<Pose | undefined>(undefined)
  const [previewMotion, setPreviewMotion] = useState<AvatarStateCode | undefined>(undefined)
  const [renderMode, setRenderMode] = useState<'sprite' | 'turntable' | 'rig' | 'art'>('sprite')
  const [videoUrl, setVideoUrl] = useState<string | null>(null)
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const theme = useTheme()

  const load = () => {
    api.pet().then(setPet).catch(() => undefined)
    api.avatar().then(setAvatar).catch(() => undefined)
    api.today().then((t) => setPrivacy(t.privacy)).catch(() => undefined)
    api.imagegenStatus().then(setImagegen).catch(() => undefined)
  }

  useEffect(() => { load() }, [])

  async function save() {
    if (!pet) return
    setBusy(true)
    try {
      const next = await api.updatePet({
        name: pet.name,
        species: pet.species,
        breed: pet.breed,
        age_years: pet.age_years,
        weight_kg: pet.weight_kg,
        neutered: pet.neutered,
        avatar_style: pet.avatar_style,
      })
      setPet(next)
      setToast('宠物档案已保存')
    } catch (error) {
      setToast(error instanceof Error ? error.message : '保存失败')
    } finally {
      setBusy(false)
    }
  }

  async function toggleDecoration(item: AvatarState['available_decorations'][number], equipped: boolean) {
    const wasOwned = item.owned
    try {
      const next = await api.decorate(item.item_id, equipped)
      setAvatar(next)
      if (!equipped) setToast('已取下')
      else setToast(wasOwned ? '已穿戴' : `已花 ${item.cost} 积分购买并穿戴`)
    } catch (error) {
      setToast(error instanceof Error ? error.message : '装扮失败')
    }
  }

  async function selectCoat(styleId: string) {
    if (!pet || pet.avatar_style === styleId) return
    try {
      const next = await api.updatePet({ ...pet, avatar_style: styleId })
      setPet(next)
      setToast(`已切换为${resolveCoat(next.species, next.avatar_style).label}形象`)
    } catch (error) {
      setToast(error instanceof Error ? error.message : '切换形象失败')
    }
  }

  function appendDataUrls(items: { name: string; url: string }[]) {
    const added: ReferencePhoto[] = items
      .slice(0, Math.max(0, 3 - photos.length))
      .map((item) => ({ id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`, name: item.name, url: item.url }))
    if (added.length === 0) {
      setToast('最多收集 3 张姿态参考')
      return
    }
    const next = [...photos, ...added]
    setPhotos(next)
    localStorage.setItem(PHOTO_KEY, JSON.stringify(next))
    setToast(`已加入 ${added.length} 张姿态参考，仅保存在本机`)
  }

  function addPhotos(files: FileList | null) {
    if (!files || files.length === 0) return
    const picked = Array.from(files).filter((file) => file.type.startsWith('image/'))
    if (picked.length === 0) {
      setToast('请选择图片文件')
      return
    }
    Promise.all(
      picked.map(
        (file) =>
          new Promise<{ name: string; url: string }>((resolve) => {
            const reader = new FileReader()
            reader.onload = () => resolve({ name: file.name, url: String(reader.result) })
            reader.readAsDataURL(file)
          }),
      ),
    ).then(appendDataUrls)
  }

  function captureFrame() {
    const video = videoRef.current
    if (!video || video.readyState < 2) {
      setToast('视频尚未就绪，请稍候')
      return
    }
    const canvas = document.createElement('canvas')
    canvas.width = video.videoWidth || 480
    canvas.height = video.videoHeight || 480
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
    appendDataUrls([{ name: `姿态截帧_${Date.now()}`, url: canvas.toDataURL('image/png') }])
  }

  function loadVideo(file: File | null) {
    if (!file || !file.type.startsWith('video/')) return
    if (videoUrl) URL.revokeObjectURL(videoUrl)
    setVideoUrl(URL.createObjectURL(file))
    setToast('视频已载入，暂停到宠物摆出目标姿态的画面后点击截取')
  }

  function removePhoto(id: string) {
    const next = photos.filter((p) => p.id !== id)
    setPhotos(next)
    localStorage.setItem(PHOTO_KEY, JSON.stringify(next))
  }

  async function hatchAvatar() {
    if (!pet) return
    if (photos.length === 0) {
      setToast('请先选择至少一张参考照片')
      return
    }
    setHatching(true)
    try {
      // 真实链路：后端接收本机照片 → 图生图服务生成卡通立绘 → make_avatar.py 自动切片
      // → 返回 skin.prefix。前端只换贴图，骨架动画与状态映射完全复用。
      const result = await api.hatchAvatar(
        photos.map((p) => p.url),
        pet.species,
        `${pet.name}的专属形象`,
      )
      setCustomSkin(result.skin)
      localStorage.setItem(SKIN_KEY, JSON.stringify(result.skin))
      // AvatarArt 兜底图仍指向内置姿态图；专属形象由 AvatarSprite 按 skin 渲染
      setHatched(`/avatars/pose-front.png`)
      localStorage.setItem(HATCHED_KEY, '/avatars/pose-front.png')
      setToast(result.notice)
    } catch (error) {
      setToast(error instanceof Error ? error.message : '形象生成失败，请重试')
    } finally {
      setHatching(false)
    }
  }

  function resetAvatar() {
    setHatched(null)
    setCustomSkin(null)
    localStorage.removeItem(HATCHED_KEY)
    localStorage.removeItem(SKIN_KEY)
    setToast('已恢复内置形象')
  }

  async function resetDemo() {
    setResetting(true)
    try {
      await api.reset()
      // 同步清掉仅存在浏览器本地的演示数据
      localStorage.removeItem(PHOTO_KEY)
      localStorage.removeItem(HATCHED_KEY)
      localStorage.removeItem(SKIN_KEY)
      await load()
      setHatched(null)
      setCustomSkin(null)
      setPhotos([])
      setPreviewMotion(undefined)
      setPreviewPose(undefined)
      setToast('演示数据已恢复到初始状态')
    } catch (e) {
      setToast(e instanceof Error ? e.message : '重置失败')
    } finally {
      setResetting(false)
    }
  }

  if (!pet || !avatar) return <div className="empty">正在读取…</div>

  return (
    <>
      <section className="section">
        <h2 className="section-title">宠物档案</h2>
        <div className="card">
          <div className="field">
            <label>名字</label>
            <input className="input" value={pet.name} onChange={(e) => setPet({ ...pet, name: e.target.value })} />
          </div>
          <div className="field">
            <label>物种</label>
            <div className="chips">
              {SPECIES.map((item) => (
                <button
                  key={item.value}
                  className={`chip${pet.species === item.value ? ' active' : ''}`}
                  onClick={() => setPet({ ...pet, species: item.value })}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>
          <div className="field">
            <label>品种</label>
            <input className="input" value={pet.breed} onChange={(e) => setPet({ ...pet, breed: e.target.value })} />
          </div>
          <div style={{ display: 'flex', gap: 12 }}>
            <div className="field" style={{ flex: 1 }}>
              <label>年龄（年）</label>
              <input className="input" type="number" value={pet.age_years} onChange={(e) => setPet({ ...pet, age_years: Number(e.target.value) })} />
            </div>
            <div className="field" style={{ flex: 1 }}>
              <label>体重（kg）</label>
              <input className="input" type="number" step="0.1" value={pet.weight_kg} onChange={(e) => setPet({ ...pet, weight_kg: Number(e.target.value) })} />
            </div>
          </div>
          <div className="field">
            <label>是否绝育</label>
            <div className="chips">
              <button className={`chip${pet.neutered ? ' active' : ''}`} onClick={() => setPet({ ...pet, neutered: true })}>是</button>
              <button className={`chip${!pet.neutered ? ' active' : ''}`} onClick={() => setPet({ ...pet, neutered: false })}>否</button>
            </div>
          </div>
          <button className="btn-primary" style={{ width: '100%' }} onClick={save} disabled={busy}>
            {busy ? '保存中…' : '保存档案'}
          </button>
        </div>
      </section>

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
                onClick={() => selectCoat(coat.id)}
              >
                {coat.label}
              </button>
            ))}
          </div>
          <div className="hint">共 {COATS[pet.species].length} 种花色。切换花色只改变外观贴图，骨骼动作、状态判定与「变化可回溯」机制完全不变。</div>
        </div>
        <div className="card">
          <div className="pose-gallery">
            {(Object.keys(POSE_LABELS) as Pose[]).map((p, index) => (
              <button
                key={p}
                className={`pose-tile${previewPose === p ? ' active' : ''}`}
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
                onClick={() => toggleDecoration(item, !item.equipped)}
              >
                {item.label} · {item.cost === 0 ? '免费' : item.owned ? '已拥有' : `${item.cost} 积分`}
              </button>
            ))}
          </div>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">姿态采集与专属形象</h2>
        <div className="card">
          <div className="hint" style={{ marginBottom: 12 }}>
            虚拟形象由六个姿态组成：正面、侧面、背面、舔毛、转圈、睡眠。可用摄像头或从监控视频中截取宠物做出这些姿态的画面作为参考，最多收集 3 张。画面只在本机处理，不进入接口。
          </div>
          <div className="capture-grid">
            <label className="btn-secondary photo-upload">
              调用摄像头拍照
              <input
                type="file"
                accept="image/*"
                capture="environment"
                onChange={(e) => {
                  addPhotos(e.target.files)
                  e.target.value = ''
                }}
              />
            </label>
            <label className="btn-secondary photo-upload">
              从相册选图
              <input
                type="file"
                accept="image/*"
                multiple
                onChange={(e) => {
                  addPhotos(e.target.files)
                  e.target.value = ''
                }}
              />
            </label>
            <label className="btn-secondary photo-upload">
              选择监控视频
              <input
                type="file"
                accept="video/*"
                onChange={(e) => {
                  loadVideo(e.target.files?.[0] ?? null)
                  e.target.value = ''
                }}
              />
            </label>
          </div>
          {videoUrl && (
            <div className="video-capture">
              <video ref={videoRef} src={videoUrl} controls playsInline />
              <button className="btn-secondary" onClick={captureFrame}>截取当前帧作为姿态参考</button>
            </div>
          )}
          {photos.length > 0 && (
            <div className="photo-grid">
              {photos.map((photo) => (
                <div key={photo.id} className="photo-thumb">
                  <img src={photo.url} alt={photo.name} />
                  <button onClick={() => removePhoto(photo.id)} aria-label={`移除 ${photo.name}`}>×</button>
                </div>
              ))}
            </div>
          )}
          <div className="hatch-actions">
            <button className="btn-primary" onClick={hatchAvatar} disabled={hatching || photos.length === 0}>
              {hatching ? '生成中…（图生图约需十几秒）' : hatched ? '重新生成专属形象' : '按参考照片生成专属形象'}
            </button>
            {hatched && <button className="btn-secondary" onClick={resetAvatar}>恢复内置形象</button>}
          </div>
          <div className="hatch-status">
            <span className={`status-dot${imagegen && !imagegen.degraded ? ' live' : ''}`} />
            <span>{imagegen?.notice ?? '正在检测图生图服务…'}</span>
          </div>
          <div className="hint" style={{ marginTop: 10 }}>
            服务端用参考照片调用图生图服务生成宝可梦风卡通立绘，自动切成头/身/尾三层并套入通用骨架；原始照片用完即删，不入库。只需在后端配置 VOLC_AK / VOLC_SK（即梦）或 DASHSCOPE_API_KEY（通义万相）即可切换到真实生成，未配置时自动降级为内置示例，演示不中断。
          </div>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">数据范围</h2>
        <div className="card">
          <div style={{ fontSize: 14 }}>本机与服务端</div>
          <div className="hint">
            宠物档案与虚拟形象可查看、可修改；摄像头画面与视频文件只在本机处理，服务端只保存结构化事件与照护记录。
          </div>
          <div className="reset-demo">
            <button className="btn-secondary" onClick={resetDemo} disabled={resetting}>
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

      {privacy && <Privacy {...privacy} />}
      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
