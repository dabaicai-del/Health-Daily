import { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { ImagegenStatus, Pet as PetData } from '../../api/types'
import type { AvatarSkin } from '../../components/AvatarSprite'
import { PHOTO_KEY } from './keys'

type ReferencePhoto = { id: string; name: string; url: string }

function loadPhotos(): ReferencePhoto[] {
  try {
    return JSON.parse(localStorage.getItem(PHOTO_KEY) || '[]') as ReferencePhoto[]
  } catch {
    return []
  }
}

type Props = {
  pet: PetData
  hatched: string | null
  /** 父层重置演示后 +1，本组件据此清空本机参考图 */
  resetToken: number
  onHatched: (skin: AvatarSkin, notice: string) => void
  onResetAvatar: () => void
  onToast: (message: string) => void
}

/** 姿态采集与专属形象。三种取图入口：摄像头 / 相册 / 监控视频截帧，画面只在本机处理。 */
export function HatchSection({ pet, hatched, resetToken, onHatched, onResetAvatar, onToast }: Props) {
  const [photos, setPhotos] = useState<ReferencePhoto[]>(loadPhotos)
  const [hatching, setHatching] = useState(false)
  const [imagegen, setImagegen] = useState<ImagegenStatus | null>(null)
  const [videoUrl, setVideoUrl] = useState<string | null>(null)
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const lastReset = useRef(resetToken)

  useEffect(() => {
    api.imagegenStatus().then(setImagegen).catch(() => undefined)
  }, [])

  useEffect(() => {
    if (resetToken === lastReset.current) return
    lastReset.current = resetToken
    setPhotos([])
    setVideoUrl(null)
    localStorage.removeItem(PHOTO_KEY)
  }, [resetToken])

  function appendDataUrls(items: { name: string; url: string }[]) {
    const added: ReferencePhoto[] = items
      .slice(0, Math.max(0, 3 - photos.length))
      .map((item) => ({ id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`, name: item.name, url: item.url }))
    if (added.length === 0) {
      onToast('最多收集 3 张姿态参考')
      return
    }
    const next = [...photos, ...added]
    setPhotos(next)
    localStorage.setItem(PHOTO_KEY, JSON.stringify(next))
    onToast(`已加入 ${added.length} 张姿态参考，仅保存在本机`)
  }

  function addPhotos(files: FileList | null) {
    if (!files || files.length === 0) return
    const picked = Array.from(files).filter((file) => file.type.startsWith('image/'))
    if (picked.length === 0) {
      onToast('请选择图片文件')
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
      onToast('视频尚未就绪，请稍候')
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
    onToast('视频已载入，暂停到宠物摆出目标姿态的画面后点击截取')
  }

  function removePhoto(id: string) {
    const next = photos.filter((p) => p.id !== id)
    setPhotos(next)
    localStorage.setItem(PHOTO_KEY, JSON.stringify(next))
  }

  async function hatchAvatar() {
    if (photos.length === 0) {
      onToast('请先选择至少一张参考照片')
      return
    }
    setHatching(true)
    try {
      // 真实链路：后端接收本机照片 → 图生图服务生成卡通立绘 → 自动切片 → 返回 skin.prefix。
      // 前端只换贴图，骨架动画与状态映射完全复用。
      const result = await api.hatchAvatar(
        photos.map((p) => p.url),
        pet.species,
        `${pet.name}的专属形象`,
      )
      onHatched(result.skin, result.notice)
    } catch (error) {
      onToast(error instanceof Error ? error.message : '形象生成失败，请重试')
    } finally {
      setHatching(false)
    }
  }

  return (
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
          {hatched && <button className="btn-secondary" onClick={onResetAvatar}>恢复内置形象</button>}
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
  )
}
