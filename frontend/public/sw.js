/* PWA 离线兜底：缓存应用外壳（HTML/JS/CSS/图标），断网时仍能打开页面。
 *
 * 为什么需要：`docs/assessment.md` 里把"断网打不开"列为已知风险。
 * 答辩现场网络不可靠，至少要能打开界面、看到上一次加载的页面。
 *
 * 不做的事：
 * - 不缓存 /api：数据必须实时，缓存响应会让用户看到过期的任务与事件。
 * - 不做后台同步：没有队列，断网时的操作直接失败（前端已有 toast 提示）。
 */

const CACHE_VERSION = 3
const CACHE = `pawnews-shell-v${CACHE_VERSION}`
const SHELL = [
  '/', '/index.html', '/manifest.webmanifest',
  '/pwa-192.png', '/pwa-512.png',
  '/favicon.ico', '/favicon-48.png', '/favicon-32.png', '/favicon-16.png', '/apple-touch-icon.png',
]

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const { request } = event
  if (request.method !== 'GET') return

  const url = new URL(request.url)
  if (url.origin !== self.location.origin) return
  // 接口不缓存：宁可失败并让页面提示，也不要让用户看到过期数据
  if (url.pathname.startsWith('/api')) return

  // 导航请求：网络优先，断网回退到缓存的外壳（单页应用只有一份 index.html）
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then((response) => {
          const copy = response.clone()
          caches.open(CACHE).then((cache) => cache.put('/index.html', copy)).catch(() => {})
          return response
        })
        .catch(() => caches.match('/index.html').then((hit) => hit || Response.error())),
    )
    return
  }

  // 静态资源：缓存优先，命中后后台刷新
  event.respondWith(
    caches.match(request).then((hit) => {
      const network = fetch(request)
        .then((response) => {
          if (response && response.ok) {
            const copy = response.clone()
            caches.open(CACHE).then((cache) => cache.put(request, copy)).catch(() => {})
          }
          return response
        })
        .catch(() => hit || Response.error())
      return hit || network
    }),
  )
})
