import { useEffect, useState } from 'react'
import { clearResolutions } from '../taskState'
import { api } from '../api/client'
import type { AvatarState, Pet as PetData, TodayData } from '../api/types'
import { Privacy, Toast } from '../components/Common'
import type { AvatarSkin } from '../components/AvatarSprite'
import { resolveCoat } from '../components/coats'
import { AvatarShowcase } from './pet/AvatarShowcase'
import { HatchSection } from './pet/HatchSection'
import { PetProfileCard } from './pet/PetProfileCard'
import { PetSettings } from './pet/PetSettings'
import { HATCHED_IMAGE, HATCHED_KEY, SKIN_KEY } from './pet/keys'

type Decoration = AvatarState['available_decorations'][number]

/* 宠物页外壳：只负责取数与跨区块状态。
   档案 / 形象与装扮 / 姿态采集 / 设置 各自独立成组件，改动互不影响。 */
export default function Pet() {
  const [pet, setPet] = useState<PetData | null>(null)
  const [avatar, setAvatar] = useState<AvatarState | null>(null)
  const [privacy, setPrivacy] = useState<TodayData['privacy'] | null>(null)
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')
  const [hatched, setHatched] = useState<string | null>(() => {
    // 缓存里存的只是「已用照片建档」这个状态，图片路径统一由常量给出：
    // 立绘在 2026-12 从 PNG 换成 WebP，老缓存里的 .png 路径会 404。
    return localStorage.getItem(HATCHED_KEY) ? HATCHED_IMAGE : null
  })
  const [customSkin, setCustomSkin] = useState<AvatarSkin | null>(() => {
    try {
      const raw = localStorage.getItem(SKIN_KEY)
      return raw ? (JSON.parse(raw) as AvatarSkin) : null
    } catch {
      // 存档损坏就当没有专属形象，不让整页起不来
      return null
    }
  })
  const [resetting, setResetting] = useState(false)
  const [clearing, setClearing] = useState(false)
  const [resetToken, setResetToken] = useState(0)
  const [loadError, setLoadError] = useState(false)

  const load = () => {
    setLoadError(false)
    Promise.all([api.pet(), api.avatar()]).then(([nextPet, nextAvatar]) => {
      setPet(nextPet)
      setAvatar(nextAvatar)
      // 服务端是专属形象的事实来源；localStorage 只负责离线/旧版本兼容。
      // 刷新页面、清理浏览器缓存或换到桌面壳后，都不应无故变回默认皮肤。
      if (nextPet.avatar_skin_prefix) {
        const restored = { prefix: nextPet.avatar_skin_prefix, label: `${nextPet.name}的专属形象` }
        setCustomSkin(restored)
        setHatched(HATCHED_IMAGE)
        try {
          localStorage.setItem(SKIN_KEY, JSON.stringify(restored))
          localStorage.setItem(HATCHED_KEY, HATCHED_IMAGE)
        } catch {
          // 服务端已有记录，写本机缓存失败不影响当前会话恢复。
        }
      } else {
        // 服务端明确没有专属形象时同步清掉旧缓存，避免“已恢复内置形象”后刷新又复活。
        setCustomSkin(null)
        setHatched(null)
        try {
          localStorage.removeItem(SKIN_KEY)
          localStorage.removeItem(HATCHED_KEY)
        } catch {
          // 浏览器禁用存储不影响当前会话使用服务端状态。
        }
      }
      api.today().then((today) => setPrivacy(today.privacy)).catch(() => setPrivacy(null))
    }).catch(() => setLoadError(true))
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

  async function toggleDecoration(item: Decoration, equipped: boolean) {
    try {
      const next = await api.decorate(item.item_id, equipped)
      setAvatar(next)
      /* 扣了多少以后端返回的 points_spent 为准：本地 cost 只是标价，
         一旦有折扣或免费活动，两者就不再相等。 */
      if (!equipped) setToast('已取下')
      else setToast(next.points_spent > 0 ? `已花 ${next.points_spent} 积分购买并穿戴` : '已穿戴')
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

  /** 照片建档回调：只换皮肤，骨架与状态映射不动 */
  function handleHatched(skin: AvatarSkin, notice: string) {
    setCustomSkin(skin)
    // AvatarArt 兜底图仍指向内置姿态图；专属形象由 AvatarSprite 按 skin 渲染
    setHatched(HATCHED_IMAGE)
    try {
      localStorage.setItem(SKIN_KEY, JSON.stringify(skin))
      localStorage.setItem(HATCHED_KEY, HATCHED_IMAGE)
    } catch {
      // 存储写满不该让已经生成的形象回滚；本次会话仍可正常显示
      setToast('形象已生成，但本机暂存空间不足，下次打开可能需要重新生成')
      return
    }
    setToast(notice)
  }

  async function resetAvatar() {
    try {
      const next = await api.updatePet({ avatar_skin_prefix: '' })
      setPet(next)
      setHatched(null)
      setCustomSkin(null)
      try {
        localStorage.removeItem(HATCHED_KEY)
        localStorage.removeItem(SKIN_KEY)
      } catch {
        // 服务端已恢复成功，本机缓存清理失败不影响当前会话。
      }
      setToast('已恢复内置形象')
    } catch (error) {
      setToast(error instanceof Error ? error.message : '恢复失败，请稍后重试')
    }
  }

  async function clearRecords() {
    setClearing(true)
    try {
      const result = await api.clearRecords()
      // 记录一清，会话里「今天已完成/已略过」就没有依据了，必须一并作废，
      // 否则任务页还会按旧状态把按钮锁着。
      clearResolutions()
      await load()
      const { events, tasks, anomalies, reminders } = result.cleared
      const total = events + tasks + anomalies + reminders
      setToast(total > 0 ? `已删除 ${total} 条本机记录` : '本机没有需要删除的记录')
    } catch (error) {
      setToast(error instanceof Error ? error.message : '删除失败，请稍后重试')
    } finally {
      setClearing(false)
    }
  }

  async function resetDemo() {
    setResetting(true)
    try {
      await api.reset()
      clearResolutions()
      // 服务端已复位，本机这两项在此清；参考照片由 HatchSection 按 resetToken 清
      try {
        localStorage.removeItem(HATCHED_KEY)
        localStorage.removeItem(SKIN_KEY)
      } catch {
        // 浏览器禁用存储时忽略，内存状态照常复位
      }
      setHatched(null)
      setCustomSkin(null)
      setResetToken((n) => n + 1)
      await load()
      setToast('演示数据已恢复到初始状态')
    } catch (e) {
      setToast(e instanceof Error ? e.message : '重置失败')
    } finally {
      setResetting(false)
    }
  }

  if ((!pet || !avatar) && loadError) return <section className="section"><div className="card">
    <div className="empty">宠物档案暂时没能读出来。</div>
    <div className="hint" style={{ marginTop: 8 }}>请确认后端已启动，再重试一次。</div>
    <button className="btn-secondary" style={{ marginTop: 12 }} onClick={load}>重新读取</button>
  </div></section>
  if (!pet || !avatar) return <div className="empty" aria-live="polite">正在读取…</div>

  return (
    <>
      <PetProfileCard pet={pet} busy={busy} onChange={setPet} onSave={save} />

      <AvatarShowcase
        pet={pet}
        avatar={avatar}
        customSkin={customSkin}
        hatched={hatched}
        onToggleDecoration={toggleDecoration}
        onSelectCoat={selectCoat}
      />

      <HatchSection
        pet={pet}
        hatched={hatched}
        resetToken={resetToken}
        onHatched={handleHatched}
        onResetAvatar={resetAvatar}
        onToast={setToast}
      />

      <PetSettings
        resetting={resetting}
        onReset={resetDemo}
        clearing={clearing}
        onClearRecords={clearRecords}
      />

      {privacy && <Privacy {...privacy} />}
      {toast && <Toast message={toast} onDone={() => setToast('')} />}
    </>
  )
}
