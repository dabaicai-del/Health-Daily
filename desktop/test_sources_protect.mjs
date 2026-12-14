/* RTSP 凭据加密的测试：node desktop/test_sources_protect.mjs
 *
 * 用假的 protect 实现（base64 翻转）来验行为，不依赖 Electron：
 * 加密落盘、读取解密、旧明文迁移、密钥不可用时降级、解密失败不崩。
 */
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

const require = createRequire(import.meta.url)
const { SourceRegistry } = require('./lib/sources.js')

function fakeProtect(available = true) {
  return {
    available: () => available,
    encrypt: (text) => Buffer.from(text, 'utf8').toString('base64'),
    decrypt: (encoded) => Buffer.from(encoded, 'base64').toString('utf8'),
  }
}

function tempFile() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'pawnews-src-'))
  return path.join(dir, 'sources.json')
}

const results = []
function check(name, fn) {
  try {
    fn()
    results.push(`ok   ${name}`)
  } catch (error) {
    results.push(`FAIL ${name}: ${error.message}`)
    process.exitCode = 1
  }
}

const URL = 'rtsp://admin:pa%40ss@192.168.1.64:554/Streaming/Channels/101'

check('有 protect：写盘的是密文，没有明文 url', () => {
  const file = tempFile()
  const registry = new SourceRegistry({ filePath: file, ffmpegAvailable: true, protect: fakeProtect() })
  registry.add({ id: 'cam1', label: '客厅', url: URL })
  const raw = fs.readFileSync(file, 'utf8')
  const entry = JSON.parse(raw).sources.find((s) => s.id === 'cam1')
  assert.equal(entry.url, undefined)
  assert.ok(entry.urlEncrypted)
  assert.ok(!raw.includes('pa%40ss'), '明文密码不应出现在文件里')
})

check('读回来能解密成原地址', () => {
  const file = tempFile()
  const registry = new SourceRegistry({ filePath: file, ffmpegAvailable: true, protect: fakeProtect() })
  registry.add({ id: 'cam1', label: '客厅', url: URL })
  const found = registry.resolve('cam1')
  assert.equal(found.url, URL)
  // 模板里那条 living-room 是空的，[0] 不是 cam1；按 id 找
  const cam = registry.list().find((item) => item.id === 'cam1')
  assert.equal(cam.available, true)
})

check('没有 protect：退回明文（仍可用）', () => {
  const file = tempFile()
  const registry = new SourceRegistry({ filePath: file, ffmpegAvailable: true, protect: null })
  registry.add({ id: 'cam1', label: '客厅', url: URL })
  const raw = fs.readFileSync(file, 'utf8')
  const entry = JSON.parse(raw).sources.find((s) => s.id === 'cam1')
  assert.equal(entry.url, URL)
  assert.equal(registry.resolve('cam1').url, URL)
})

check('protect.available=false 时退回明文', () => {
  const file = tempFile()
  const registry = new SourceRegistry({
    filePath: file, ffmpegAvailable: true, protect: fakeProtect(false),
  })
  registry.add({ id: 'cam1', label: '客厅', url: URL })
  const raw = fs.readFileSync(file, 'utf8')
  assert.ok(raw.includes(URL))
})

check('旧明文条目在下次写入时被迁移成密文', () => {
  const file = tempFile()
  fs.writeFileSync(file, JSON.stringify({
    sources: [{ id: 'old', kind: 'rtsp', label: '旧', url: URL, enabled: true }],
  }))
  const registry = new SourceRegistry({ filePath: file, ffmpegAvailable: true, protect: fakeProtect() })
  registry.add({ id: 'cam1', label: '客厅', url: URL })
  const raw = fs.readFileSync(file, 'utf8')
  assert.ok(!raw.includes('pa%40ss'), '旧明文密码也应被加密')
  const entry = JSON.parse(raw).sources.find((s) => s.id === 'old')
  assert.ok(entry.urlEncrypted)
})

check('解密失败时 list 给出原因，resolve 拒绝，不抛未捕获异常', () => {
  const file = tempFile()
  fs.writeFileSync(file, JSON.stringify({
    sources: [{ id: 'cam1', kind: 'rtsp', label: '客厅', urlEncrypted: 'QzE=', enabled: true }],
  }))
  const broken = {
    available: () => true,
    encrypt: (text) => text,
    decrypt: () => { throw new Error('keyring unavailable') },
  }
  const registry = new SourceRegistry({ filePath: file, ffmpegAvailable: true, protect: broken })
  const item = registry.list()[0]
  assert.equal(item.available, false)
  assert.ok(item.reason && item.reason.includes('无法解密'))
  assert.throws(() => registry.resolve('cam1'))
})

check('protect 可用但没有密钥时，_canProtect 为 false 且不崩', () => {
  const file = tempFile()
  const registry = new SourceRegistry({
    filePath: file,
    ffmpegAvailable: true,
    protect: { available: () => { throw new Error('no keyring') }, encrypt: () => '', decrypt: () => '' },
  })
  registry.add({ id: 'cam1', label: '客厅', url: URL })
  assert.equal(registry.resolve('cam1').url, URL)
})

console.log(results.join('\n'))
console.log(`\n${results.filter((line) => line.startsWith('ok')).length} 组通过 / ${results.length} 组`)
