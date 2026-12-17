import { useEffect, useSyncExternalStore } from 'react'

/* 外观模式：浅色 / 深色 / 跟随系统。

   深色不是另做一套配色，而是象牙纸 / 墨绿 / 绛绯在低光下的对应色：
   背景换成深墨绿纸，文字换成米白，绛绯提亮一档保证在深底上可读。
   具体色值只写在 theme.css 的 :root[data-theme='dark'] 里。

   这里只维护「用户选了什么」，真正上色靠 html[data-theme]。 */

export type ThemeMode = 'light' | 'dark' | 'system'
export type ResolvedTheme = 'light' | 'dark'

const KEY = 'theme'
const listeners = new Set<() => void>()
const media =
  typeof window !== 'undefined' ? window.matchMedia('(prefers-color-scheme: dark)') : null

function readStored(): ThemeMode {
  const raw = typeof localStorage !== 'undefined' ? localStorage.getItem(KEY) : null
  return raw === 'light' || raw === 'dark' || raw === 'system' ? raw : 'system'
}

let mode: ThemeMode = readStored()

export function resolveTheme(next: ThemeMode = mode): ResolvedTheme {
  if (next === 'system') return media?.matches ? 'dark' : 'light'
  return next
}

function paint() {
  const resolved = resolveTheme()
  const root = document.documentElement
  // 产品正式版只使用 A 主色板（象牙纸 / 深墨绿 / 绛绯）。
  // 清掉早期试色可能留下的 data-palette，避免不同电脑显示成 B/C 方案。
  root.removeAttribute('data-palette')
  root.dataset.theme = resolved
  root.style.colorScheme = resolved
  paintBrowserChrome(resolved)
}

/** 状态栏颜色不是 CSS 变量，换主题时单独同步；favicon 使用固定的品牌图标。 */
function paintBrowserChrome(resolved: ResolvedTheme) {
  const bg = resolved === 'dark' ? '#12201b' : '#1c332b'
  const meta = document.getElementById('theme-color') as HTMLMetaElement | null
  if (meta) meta.content = bg
}

export function setThemeMode(next: ThemeMode) {
  mode = next
  localStorage.setItem(KEY, next)
  paint()
  listeners.forEach((fn) => fn())
}

function subscribe(fn: () => void) {
  listeners.add(fn)
  return () => {
    listeners.delete(fn)
  }
}

/** 根组件挂一次；「我的」页也用同一个 hook 读当前选择。 */
export function useTheme() {
  const current = useSyncExternalStore(
    subscribe,
    () => mode,
    () => mode,
  )

  useEffect(() => {
    paint()
  }, [current])

  // 选择「跟随系统」时，系统切换深浅要立刻反映
  useEffect(() => {
    if (!media) return
    const onChange = () => {
      if (mode !== 'system') return
      paint()
      listeners.forEach((fn) => fn())
    }
    media.addEventListener('change', onChange)
    return () => media.removeEventListener('change', onChange)
  }, [])

  return { mode: current, resolved: resolveTheme(current), setMode: setThemeMode }
}
