/* 预览通道的鉴权测试：node desktop/test_preview_auth.mjs
 *
 * 直接起一个真实的 HTTP 服务来打，而不是只测 token 函数 —— 要验的是"请求路径上
 * 到底有没有拦住"，那才是暴露到局域网时真正起作用的一段。
 */

import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'

const require = createRequire(import.meta.url)
const { createAppServer } = require('./lib/server.js')
const { createMediaAuth } = require('./lib/media_auth.js')

// CI 的桌面壳任务不构建前端；这里自建一个最小产物目录，
// 让“静态资源不受预览鉴权影响”只依赖当前测试，而不是碰巧有 dist。
const DIST = fs.mkdtempSync(path.join(os.tmpdir(), 'pawnews-preview-auth-'))
fs.writeFileSync(path.join(DIST, 'index.html'), '<!doctype html><title>preview auth</title>')

function get(port, pathname) {
  return new Promise((resolve, reject) => {
    const req = http.get(
      { host: '127.0.0.1', port, path: pathname, headers: { 'x-media-token': '' } },
      (res) => {
        let body = ''
        res.on('data', (chunk) => { body += chunk })
        res.on('end', () => resolve({ status: res.statusCode, body }))
      },
    )
    req.on('error', reject)
  })
}

const results = []
function check(name, fn) {
  return Promise.resolve(fn()).then(
    () => results.push(`ok   ${name}`),
    (error) => { results.push(`FAIL ${name}: ${error.message}`); process.exitCode = 1 },
  )
}

// previews.open 永远返回 false：我们只想看"鉴权是否放行"，不看推流本身
const appServer = await createAppServer({
  distDir: DIST,
  previews: { open: () => false },
  mediaAuth: createMediaAuth(),
})

try {
  await check('没有 token：403', async () => {
    const res = await get(appServer.port, '/preview/cam1')
    assert.equal(res.status, 403)
    assert.match(res.body, /4030/)
  })

  await check('token 绑定了 id：拿 cam1 的 token 访问 cam2 也 403', async () => {
    const { createMediaAuth: factory } = require('./lib/media_auth.js')
    const auth = factory()
    const token = auth.sign('cam1')
    const res = await get(appServer.port, `/preview/cam2?token=${encodeURIComponent(token)}`)
    assert.equal(res.status, 403)
  })

  await check('有效 token：通过鉴权（预览不存在则是 404 而不是 403）', async () => {
    const auth = createMediaAuth()
    const token = auth.sign('cam1')
    const app = await createAppServer({ distDir: DIST, previews: { open: () => false }, mediaAuth: auth })
    try {
      const res = await get(app.port, `/preview/cam1?token=${encodeURIComponent(token)}`)
      assert.equal(res.status, 404)
      assert.match(res.body, /4040/)
    } finally {
      await app.close()
    }
  })

  await check('静态资源不受影响（没有 token 也能拿首页）', async () => {
    const res = await get(appServer.port, '/index.html')
    assert.equal(res.status, 200)
  })

  await check('默认只绑回环', async () => {
    assert.equal(appServer.host, '127.0.0.1')
  })
} finally {
  await appServer.close()
  fs.rmSync(DIST, { recursive: true, force: true })
}

console.log(results.join('\n'))
console.log(`\n${results.filter((line) => line.startsWith('ok')).length} 组通过 / ${results.length} 组`)
