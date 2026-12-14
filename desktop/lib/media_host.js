'use strict'

/**
 * 决定预览服务绑哪个地址。
 *
 * 默认只绑回环：`/preview/:id` 会把摄像头画面交给请求方，绑到局域网等于对同网段公开。
 * 要对外时必须由用户显式给 `PAWNEWS_MEDIA_HOST`，并且找不到局域网地址就退回只绑本机 ——
 * 绑了 0.0.0.0 却给前端一个连不上的地址，比不开放更难查。
 *
 * 抽成纯函数是为了能测：这里是"暴露范围"的唯一决策点，main.js 里原本没有测试覆盖。
 */

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1'])

function firstLanAddress(interfaces = require('node:os').networkInterfaces()) {
  for (const name of Object.keys(interfaces)) {
    for (const item of interfaces[name] || []) {
      if (item.family === 'IPv4' && !item.internal) return item.address
    }
  }
  return null
}

function resolveMediaHost(raw, lanAddress = firstLanAddress()) {
  const wanted = String(raw || '').trim()
  if (!wanted || LOOPBACK_HOSTS.has(wanted)) return { host: '127.0.0.1', lan: false }
  if (wanted === '0.0.0.0' || wanted === 'lan') {
    if (!lanAddress) return { host: '127.0.0.1', lan: false, note: '没找到局域网地址，仍只绑定本机' }
    return { host: '0.0.0.0', lan: true, address: lanAddress }
  }
  return { host: wanted, lan: !LOOPBACK_HOSTS.has(wanted), address: wanted }
}

/**
 * 预览地址：局域网模式用本机局域网 IP，并带签名 token。
 * id 与 token 都要 encodeURIComponent —— 摄像头 id 可以是用户起的名字（中文/空格）。
 */
function buildPreviewUrl({ id, port, host = '127.0.0.1', token = '' }) {
  const base = `http://${host}:${port}/preview/${encodeURIComponent(id)}`
  return token ? `${base}?token=${encodeURIComponent(token)}` : base
}

module.exports = { firstLanAddress, resolveMediaHost, buildPreviewUrl, LOOPBACK_HOSTS }
