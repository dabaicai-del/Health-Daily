/* 连通性测试的两块：stderr 归类（纯函数）与真实拉流（走 ffmpeg）。
 *
 * 跑法：`node desktop/test_probe.mjs`
 * 不需要真摄像头：归类用构造的 stderr 断言，真实拉流只验证「连不上时快速失败且给出原因」。
 */

import assert from 'node:assert/strict'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { classifyProbeFailure, probeUrl, redactCredentials } = require('./lib/probe.js')
const { findFfmpeg } = require('./lib/ffmpeg.js')

const here = path.dirname(fileURLToPath(import.meta.url))

/** 1. 认证失败优先于网络失败：两者在 stderr 里都可能出现 connection 字样 */
{
  const result = classifyProbeFailure(
    '[rtsp @ 0x1] method DESCRIBE failed: 401 Unauthorized\nConnection refused',
  )
  assert.equal(result.code, 'permission_denied', '401 应判成认证失败')
  assert.match(result.hint, /账号或密码/)
}

/** 2. 网络不通 */
{
  const result = classifyProbeFailure('[tcp @ 0x1] Connection refused')
  assert.equal(result.code, 'network')
  assert.match(result.hint, /网段/)
}

/** 3. 路径不对 */
{
  const result = classifyProbeFailure('[rtsp @ 0x1] method DESCRIBE failed: 404 Not Found')
  assert.equal(result.code, 'network')
  assert.match(result.message, /路径/)
}

/** 4. H.265 单独给一句可操作的 */
{
  const result = classifyProbeFailure('Could not find codec parameters for stream 0 (Video: hevc)')
  assert.equal(result.code, 'not_supported')
  assert.match(result.hint, /H\.264/)
}

/** 5. 空 stderr 不猜成功 */
{
  const result = classifyProbeFailure('')
  assert.equal(result.ok, undefined)
  assert.match(result.message, /没有给出报错/)
}

/** 6. 非 rtsp 地址在发子进程前就被拦下 */
{
  const result = await probeUrl({ ffmpegPath: 'ignored', url: 'http://example.com/live.m3u8' })
  assert.equal(result.ok, false)
  assert.equal(result.message, '地址不是 RTSP')
}

/** 6.5 stderr 里的账号密码必须抹掉：ffmpeg 会把完整地址打进错误信息 */
{
  const raw = '[rtsp @ 0x1] Could not open rtsp://admin:Passw0rd@192.168.1.64:554/Streaming/Channels/102'
  const clean = redactCredentials(raw)
  assert.ok(!clean.includes('Passw0rd'), `密码没被抹掉：${clean}`)
  assert.ok(!clean.includes('admin'), `用户名没被抹掉：${clean}`)
  assert.ok(clean.includes('rtsp://***@'), `脱敏后应保留结构：${clean}`)
  // 没有凭据的地址不该被改动
  const plain = 'rtsp://192.168.1.64:554/stream'
  assert.equal(redactCredentials(plain), plain)
}

/** 7. 没有 ffmpeg 时给出安装指引，而不是崩掉 */
{
  const result = await probeUrl({ ffmpegPath: null, url: 'rtsp://127.0.0.1:554/x' })
  assert.equal(result.ok, false)
  assert.equal(result.code, 'not_supported')
  assert.match(result.hint, /FFmpeg/i)
}

/** 8. 真实拉流：本机一个必然拒绝的端口，要失败并给出可读原因，且不超过自设总超时
 *
 * 这一段依赖本机有 ffmpeg（CI 的 ubuntu runner 默认没有）。缺 ffmpeg 时**跳过而不是失败**：
 * 其余 8 组覆盖的是归类与脱敏逻辑，不依赖二进制；用环境断言失败来代表"逻辑坏了"是误导。
 */
{
  const ffmpegPath = findFfmpeg(here)
  if (!ffmpegPath) {
    console.log('  · 跳过真实拉流断言：本机找不到 ffmpeg（CI 环境正常现象）')
  } else {
    const timeoutMs = 6000
    const started = Date.now()
    const result = await probeUrl({
      ffmpegPath,
      url: 'rtsp://127.0.0.1:1/nonexistent',
      seconds: 1,
      timeoutMs,
    })
    const elapsed = Date.now() - started
    assert.equal(result.ok, false, '不存在的端口不该被判成连通')
    assert.ok(['network', 'unknown'].includes(result.code), `端口拒绝应归为网络类，实际 ${result.code}`)
    // 总超时是我们自己的 timer，触发时 elapsed 必然 ≥ timeoutMs；这里只要求不无限挂着
    assert.ok(elapsed <= timeoutMs + 2000, `应在 ${timeoutMs}ms 总超时附近结束，实际 ${elapsed}ms`)
    console.log(`  · 真实拉流失败用时 ${elapsed}ms，归类 ${result.code}：${result.message}`)
  }
}

console.log('probe 全部通过（归类 5 组 + 入参 2 组 + 脱敏 1 组 + 真实拉流 1 组）')
