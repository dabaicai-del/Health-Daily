import { useEffect, useState } from 'react'

interface PrivacyProps {
  tagline: string
  scope: string
  disclaimer: string
}

/** 页面底部固定三段式隐私说明，与 GET /today 的 privacy 字段一一对应。 */
export function Privacy({ tagline, scope, disclaimer }: PrivacyProps) {
  return (
    <div className="privacy">
      <div className="privacy-tagline">{tagline}</div>
      <div>{scope}</div>
      <div className="privacy-disclaimer">{disclaimer}</div>
    </div>
  )
}

interface ToastProps {
  message: string
  onDone: () => void
}

export function Toast({ message, onDone }: ToastProps) {
  useEffect(() => {
    const timer = setTimeout(onDone, 1800)
    return () => clearTimeout(timer)
  }, [message, onDone])

  return <div className="toast">{message}</div>
}

/** 本地图片按标识取；图还没放进来时退回纯色底，不报错。 */
export function CardImage({ id, alt }: { id: string; alt: string }) {
  const [failed, setFailed] = useState(false)

  if (failed) {
    // 配图还没放进 public/cards 时退回纯色纸底 + 极轻线稿，不用渐变，避免抢走绛绯的点缀作用
    return (
      <div className="card-media-fallback" aria-hidden="true">
        <svg width="72" height="72" viewBox="0 0 72 72" fill="none">
          <rect x="12" y="16" width="48" height="40" rx="4" stroke="currentColor" strokeWidth="1" />
          <path d="M12 38h48M36 16v40" stroke="currentColor" strokeWidth="1" />
          <circle cx="49" cy="27" r="5.5" stroke="currentColor" strokeWidth="1" />
        </svg>
      </div>
    )
  }

  return (
    <img
      src={`/cards/${id}.jpg`}
      alt={alt}
      onError={() => setFailed(true)}
      loading="lazy"
    />
  )
}
