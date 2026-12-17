import { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Pet as PetData } from '../../api/types'
import type { AvatarSkin } from '../../components/AvatarSprite'
import { PHOTO_KEY } from './keys'

type ReferencePhoto = { id: string; name: string; url: string }

/** 参考图最长边上限。手机直出 4000px、3~8MB 的图，既会撑爆 localStorage 的 5MB 配额，
    也会顶到图生图接口 10MB / 6000px 的限制，所以入队前先缩到 1280。 */
const MAX_EDGE = 1280
const JPEG_QUALITY = 0.88

/** 读文件 → 等比缩放 → JPEG dataURL。缩图不改变"是不是同一只宠物"这个判断，只是把体积降下来。 */
function fileToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(new Error('图片读取失败'))
    reader.onload = () => {
      const img = new Image()
      img.onerror = () => reject(new Error('这不是一张能识别的图片'))
      img.onload = () => {
        const scale = Math.min(1, MAX_EDGE / Math.max(img.width, img.height))
        const canvas = document.createElement('canvas')
        canvas.width = Math.max(1, Math.round(img.width * scale))
        canvas.height = Math.max(1, Math.round(img.height * scale))
        const ctx = canvas.getContext('2d')
        if (!ctx) {
          reject(new Error('本机画布不可用'))
          return
        }
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
        resolve(canvas.toDataURL('image/jpeg', JPEG_QUALITY))
      }
      img.src = String(reader.result)
    }
    reader.readAsDataURL(file)
  })
}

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
  const [imagegenNotice, setImagegenNotice] = useState('正在检查形象制作服务…')
  const [hatching, setHatching] = useState(false)
  const [videoUrl, setVideoUrl] = useState<string | null>(null)
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const lastReset = useRef(resetToken)

  useEffect(() => {
    api.imagegenStatus().then(status => setImagegenNotice(status.degraded
      ? '形象制作服务暂不可用，生成时会使用内置形象。'
      : `${status.active === 'ark' ? '高品质图像生成服务已连接' : '图像生成服务已连接'}${status.free ? '（免费）' : '，可能产生费用'}`))
      .catch(() => setImagegenNotice('暂时无法确认形象制作服务状态。'))
  }, [])

  // blob URL 不再使用时必须回收，否则每次换视频都占着一份内存
  useEffect(() => {
    return () => {
      if (videoUrl) URL.revokeObjectURL(videoUrl)
    }
  }, [videoUrl])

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
    try {
      localStorage.setItem(PHOTO_KEY, JSON.stringify(next))
    } catch {
      // 配额满时只是"下次打开还记得"这个能力丢了，当前会话仍可继续用，不该中断流程
      onToast('本机暂存已满，照片只在本次会话有效')
      return
    }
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
      picked.map((file) =>
        fileToDataUrl(file)
          .then((url) => ({ name: file.name, url }))
          // 单张损坏不该拖垮整批，失败的那张直接跳过
          .catch(() => null),
      ),
    ).then((results) => {
      const ok = results.filter((item): item is { name: string; url: string } => item !== null)
      if (ok.length === 0) {
        onToast('这些图片都读不出来，换几张试试')
        return
      }
      if (ok.length < picked.length) onToast(`${picked.length - ok.length} 张图片无法读取，已跳过`)
      appendDataUrls(ok)
    })
  }

  function captureFrame() {
    const video = videoRef.current
    if (!video || video.readyState < 2) {
      onToast('视频尚未就绪，请稍候')
      return
    }
    const srcW = video.videoWidth || 480
    const srcH = video.videoHeight || 480
    // 截帧同样要缩：1080p 的 PNG 转 base64 能到 3MB，完全没必要
    const scale = Math.min(1, MAX_EDGE / Math.max(srcW, srcH))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(srcW * scale))
    canvas.height = Math.max(1, Math.round(srcH * scale))
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
    appendDataUrls([{ name: `姿态截帧_${Date.now()}`, url: canvas.toDataURL('image/jpeg', JPEG_QUALITY) }])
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
    try {
      localStorage.setItem(PHOTO_KEY, JSON.stringify(next))
    } catch {
      // 删除编辑本身已完成；持久化失败不该让界面回滚
      onToast('本机暂存写入失败，本次修改只在当前会话有效')
    }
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
        [photos[0].url],
        pet.species,
        `${pet.name}的专属形象`,
      )
      onHatched(result.skin, result.degraded ? '暂时无法生成专属形象，已为你使用内置形象' : '专属卡通形象已做好')
    } catch (error) {
      onToast(error instanceof Error ? error.message : '形象生成失败，请重试')
    } finally {
      setHatching(false)
    }
  }

  return (
    <section className="section">
      <h2 className="section-title">制作{pet.name}的专属卡通形象</h2>
      <div className="card">
        <div className="hint" style={{ marginBottom: 12 }}>
          选一张光线充足、能看清脸和毛色的照片，效果会更像{pet.name}。照片会在本机预览，点击制作后发送给图像服务生成卡通形象。{imagegenNotice}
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
            选择宠物照片
            <input
              type="file"
              accept="image/*"
              onChange={(e) => {
                addPhotos(e.target.files)
                e.target.value = ''
              }}
            />
          </label>
          <label className="btn-secondary photo-upload">
            从视频截取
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
            <button className="btn-secondary" onClick={captureFrame}>截取这一帧</button>
          </div>
        )}
        {photos.length > 0 && (
          <><div className="hint">{photos.length === 1 ? '将使用这张照片' : `已选 ${photos.length} 张，当前会使用第一张`}制作形象。发送前会先压缩图片；原始照片不会保存到服务端。</div>
          <div className="photo-grid">
            {photos.map((photo) => (
              <div key={photo.id} className="photo-thumb">
                <img src={photo.url} alt={photo.name} />
                <button onClick={() => removePhoto(photo.id)} aria-label={`移除 ${photo.name}`}>×</button>
              </div>
            ))}
          </div>
          </>
        )}
        <div className="hatch-actions">
          <button className="btn-primary" onClick={hatchAvatar} disabled={hatching || photos.length === 0}>
            {hatching ? '正在准备形象…' : hatched ? '重新制作专属形象' : '用照片制作专属形象'}
          </button>
          {hatched && <button className="btn-secondary" onClick={onResetAvatar}>恢复内置形象</button>}
        </div>
      </div>
    </section>
  )
}
