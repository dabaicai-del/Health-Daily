'use strict'
/* 桌面版内置的本地服务：静态文件 + /api 反向代理 + MJPEG 预览通道。
 *
 * 为什么不直接 loadFile(dist/index.html)：
 *   1. file:// 下 vite 产物的 /assets 绝对路径会解析到盘符根，白屏；
 *   2. file:// 不是安全上下文，getUserMedia 受限，摄像头会拿不到。
 * 起一个 127.0.0.1 的 HTTP 服务同时解决这两点，且与 npm run dev 的
 * 环境（localhost + /api 代理）完全一致，前端一行不用改。
 */

const http = require('node:http')
const fs = require('node:fs')
const path = require('node:path')

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.map': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.gif': 'image/gif',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
  '.mp4': 'video/mp4',
  '.webm': 'video/webm',
  '.mp3': 'audio/mpeg',
  '.wav': 'audio/wav',
  '.txt': 'text/plain; charset=utf-8',
  '.md': 'text/markdown; charset=utf-8',
  '.wasm': 'application/wasm',
}

function sendJson(res, status, body) {
  const payload = JSON.stringify(body)
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': Buffer.byteLength(payload),
    'cache-control': 'no-store',
  })
  res.end(payload)
}

/** 只允许 distDir 内的文件，挡掉 ../ 穿越。 */
function resolveInside(root, urlPath) {
  const clean = decodeURIComponent(urlPath.split('?')[0].split('#')[0])
  const target = path.resolve(root, '.' + (clean.startsWith('/') ? clean : '/' + clean))
  const rootWithSep = root.endsWith(path.sep) ? root : root + path.sep
  if (target !== root && !target.startsWith(rootWithSep)) return null
  return target
}

function serveFile(req, res, filePath) {
  let stat
  try {
    stat = fs.statSync(filePath)
  } catch {
    return false
  }
  if (!stat.isFile()) return false
  const ext = path.extname(filePath).toLowerCase()
  const type = MIME[ext] || 'application/octet-stream'
  const isHashedAsset = /[\\/]assets[\\/]/.test(filePath)
  res.writeHead(200, {
    'content-type': type,
    'content-length': stat.size,
    'cache-control': isHashedAsset ? 'public, max-age=31536000, immutable' : 'no-cache',
    // 桌面版只加载本地资源，CSP 收紧到 127.0.0.1 与本机后端
    'content-security-policy': [
      "default-src 'self'",
      "img-src 'self' data: blob: http://127.0.0.1:* http://localhost:*",
      "media-src 'self' data: blob: http://127.0.0.1:* http://localhost:*",
      "connect-src 'self' data: blob: http://127.0.0.1:* http://localhost:*",
      "font-src 'self' data:",
      "style-src 'self' 'unsafe-inline'",
      "script-src 'self'",
    ].join('; '),
  })
  if (req.method === 'HEAD') return res.end(), true
  fs.createReadStream(filePath).pipe(res)
  return true
}

function proxyApi(req, res, apiBase) {
  const target = new URL(req.url, apiBase)
  const headers = { ...req.headers, host: target.host }
  const upstream = http.request(
    target,
    { method: req.method, headers, timeout: 60000 },
    (up) => {
      res.writeHead(up.statusCode || 502, up.headers)
      up.pipe(res)
    },
  )
  upstream.on('timeout', () => upstream.destroy(new Error('timeout')))
  upstream.on('error', (err) => {
    if (res.headersSent) return res.destroy()
    sendJson(res, 502, {
      code: 5020,
      message: '后端未启动或无法连接',
      detail: String(err && err.message ? err.message : err),
      data: null,
    })
  })
  req.pipe(upstream)
}

/**
 * @param {object} options
 * @param {string} options.distDir 前端构建产物目录
 * @param {string} options.apiBase 后端地址，默认 http://127.0.0.1:8000
 * @param {{ open(id: string, res: import('node:http').ServerResponse): boolean }} options.previews MJPEG 预览注册表
 * @param {string} [options.host] 绑定地址，默认只绑回环
 * @param {{ verify(id: string, token: string): boolean } | null} [options.mediaAuth] 预览鉴权
 */
function createAppServer({
  distDir,
  apiBase = 'http://127.0.0.1:8000',
  previews,
  host = '127.0.0.1',
  mediaAuth = null,
}) {
  const root = path.resolve(distDir)
  const indexPath = path.join(root, 'index.html')

  const server = http.createServer((req, res) => {
    const url = req.url || '/'

    if (url.startsWith('/api/') || url === '/api') {
      return proxyApi(req, res, apiBase)
    }

    const previewMatch = /^\/preview\/([^/?#]+)/.exec(url)
    if (previewMatch) {
      const id = decodeURIComponent(previewMatch[1])
      /* 预览通道等于"把摄像头画面交给请求方"。绑回环时只有本机能连，
         一旦绑到局域网就必须验签 —— 否则同一个 Wi-Fi 下谁都能看。 */
      if (mediaAuth) {
        const parsed = new URL(url, 'http://127.0.0.1')
        const token = parsed.searchParams.get('token') || req.headers['x-media-token'] || ''
        if (!mediaAuth.verify(id, token)) {
          return sendJson(res, 403, {
            code: 4030,
            message: '预览地址已失效，请回到应用里重新打开画面',
            data: null,
          })
        }
      }
      if (previews && previews.open(id, res)) return
      return sendJson(res, 404, { code: 4040, message: '预览通道未打开', data: null })
    }

    if (req.method !== 'GET' && req.method !== 'HEAD') {
      return sendJson(res, 405, { code: 4050, message: 'Method Not Allowed', data: null })
    }

    const filePath = resolveInside(root, url)
    if (filePath && serveFile(req, res, filePath)) return

    // SPA 回退：深链接一律交还给前端路由
    if (serveFile(req, res, indexPath)) return
    sendJson(res, 500, { code: 5000, message: '前端产物缺失，请先 npm run build', data: null })
  })

  return new Promise((resolve, reject) => {
    server.once('error', reject)
    server.listen(0, host, () => {
      const { port } = server.address()
      resolve({
        port,
        host,
        url: `http://${host === '0.0.0.0' ? '127.0.0.1' : host}:${port}/`,
        server,
        close: () => new Promise((done) => server.close(() => done())),
      })
    })
  })
}

module.exports = { createAppServer }
