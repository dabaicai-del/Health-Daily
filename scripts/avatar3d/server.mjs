/* 离线渲染用的本地静态服务：托管 render.html，并把 /three/* 映射到 node_modules/three。
   只监听 127.0.0.1，随 build 脚本一起起停。 */
import http from 'node:http'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const THREE_DIR = path.resolve(HERE, '../../frontend/node_modules/three')
const PORT = Number(process.env.AVATAR_PORT || 8011)

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.wasm': 'application/wasm',
}

export function startServer() {
  const server = http.createServer((req, res) => {
    const url = new URL(req.url || '/', 'http://127.0.0.1')
    let rel = decodeURIComponent(url.pathname)
    if (rel === '/') rel = '/render.html'
    const base = rel.startsWith('/three/') ? THREE_DIR : HERE
    const file = path.join(base, rel.replace(/^\/three\//, '').replace(/^\//, ''))
    if (!file.startsWith(base)) {
      res.writeHead(403).end('forbidden')
      return
    }
    fs.readFile(file, (err, buf) => {
      if (err) {
        res.writeHead(404).end('not found')
        return
      }
      res.writeHead(200, { 'Content-Type': MIME[path.extname(file)] || 'application/octet-stream' })
      res.end(buf)
    })
  })
  return new Promise((resolve) => {
    server.listen(PORT, '127.0.0.1', () => resolve(server))
  })
}

if (import.meta.url === `file://${process.argv[1]}`.replace(/\\/g, '/') || process.argv[1]?.endsWith('server.mjs')) {
  startServer().then(() => console.log(`avatar3d server on http://127.0.0.1:${PORT}`))
}
