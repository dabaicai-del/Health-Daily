'use strict'

/**
 * 局域网预览的短 token。
 *
 * 为什么需要：`/preview/:id` 会把摄像头画面（可能带着 RTSP 凭据换来的流）直接吐给请求方。
 * 桌面版默认只绑 127.0.0.1，别人连不上；一旦用 `PAWNEWS_MEDIA_HOST` 暴露到局域网，
 * 没有 token 就等于把摄像头公开。这里签一个 10 分钟有效的 HMAC，页面打开预览时带上，
 * 过期就拒 —— 而不是靠"地址猜不到"。
 *
 * 为什么用 HMAC 而不是随机串表：不需要在内存里维护会话表，进程重启即全部失效，
 * 也不会因为忘记清理而留下永久有效的地址。
 */

const crypto = require('node:crypto')

const TTL_MS = 10 * 60 * 1000

/**
 * @param {{ ttlMs?: number, now?: () => number }} [options]
 */
function createMediaAuth({ ttlMs = TTL_MS, now = () => Date.now() } = {}) {
  // 进程级随机密钥：重启后旧 token 全部失效，不需要额外的吊销逻辑
  const secret = crypto.randomBytes(32)

  const mac = (id, exp) =>
    crypto.createHmac('sha256', secret).update(`${id}.${exp}`).digest('base64url')

  return {
    ttlMs,
    /** 给一个预览 id 签 token，返回 `exp.mac` */
    sign(id) {
      const exp = now() + ttlMs
      return `${exp}.${mac(id, exp)}`
    },
    /** 校验 token 是否属于这个 id、且没过期 */
    verify(id, token) {
      const [expRaw, signature] = String(token || '').split('.')
      const exp = Number(expRaw)
      if (!Number.isFinite(exp) || !signature) return false
      if (exp < now()) return false
      const expected = mac(id, exp)
      // 长度不同时 timingSafeEqual 会抛异常，先挡掉
      if (expected.length !== signature.length) return false
      return crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(signature))
    },
  }
}

module.exports = { createMediaAuth, TTL_MS }
