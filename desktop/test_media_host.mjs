/* 预览绑定范围的测试：node desktop/test_media_host.mjs
 *
 * 这是"暴露到局域网"的唯一决策点。绑错了就是把摄像头公开给同网段。
 */
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { resolveMediaHost, firstLanAddress, buildPreviewUrl } = require('./lib/media_host.js')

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

check('默认只绑回环', () => {
  const result = resolveMediaHost('', '192.168.1.20')
  assert.equal(result.host, '127.0.0.1')
  assert.equal(result.lan, false)
})

check('未设置也回环', () => {
  assert.equal(resolveMediaHost(undefined, '192.168.1.20').host, '127.0.0.1')
})

check('显式回环地址仍是回环', () => {
  for (const value of ['127.0.0.1', 'localhost', '::1']) {
    const result = resolveMediaHost(value, '192.168.1.20')
    assert.equal(result.host, '127.0.0.1', value)
    assert.equal(result.lan, false, value)
  }
})

check('lan 解析到局域网地址', () => {
  const result = resolveMediaHost('lan', '192.168.1.20')
  assert.equal(result.host, '0.0.0.0')
  assert.equal(result.lan, true)
  assert.equal(result.address, '192.168.1.20')
})

check('0.0.0.0 与 lan 等价', () => {
  const result = resolveMediaHost('0.0.0.0', '10.0.0.5')
  assert.equal(result.host, '0.0.0.0')
  assert.equal(result.address, '10.0.0.5')
})

check('没有局域网地址时退回只绑本机（不绑 0.0.0.0）', () => {
  const result = resolveMediaHost('lan', null)
  assert.equal(result.host, '127.0.0.1')
  assert.equal(result.lan, false)
  assert.ok(result.note)
})

check('显式指定具体 IP 时绑定它', () => {
  const result = resolveMediaHost('192.168.1.99', '192.168.1.20')
  assert.equal(result.host, '192.168.1.99')
  assert.equal(result.lan, true)
  assert.equal(result.address, '192.168.1.99')
})

check('firstLanAddress 跳过回环，取第一个 IPv4', () => {
  const address = firstLanAddress({
    lo: [{ family: 'IPv4', internal: true, address: '127.0.0.1' }],
    eth: [
      { family: 'IPv6', internal: false, address: 'fe80::1' },
      { family: 'IPv4', internal: false, address: '192.168.1.20' },
    ],
  })
  assert.equal(address, '192.168.1.20')
})

check('firstLanAddress 只有回环时返回 null', () => {
  const address = firstLanAddress({
    lo: [{ family: 'IPv4', internal: true, address: '127.0.0.1' }],
  })
  assert.equal(address, null)
})

check('预览地址：回环 + token 拼接', () => {
  const url = buildPreviewUrl({ id: 'cam1', port: 8080, host: '127.0.0.1', token: 'a.b' })
  assert.equal(url, 'http://127.0.0.1:8080/preview/cam1?token=a.b')
})

check('预览地址：局域网主机与 ID 编码', () => {
  const url = buildPreviewUrl({ id: '客厅 摄像头', port: 9000, host: '192.168.1.20', token: 'x+y' })
  assert.ok(url.startsWith('http://192.168.1.20:9000/preview/'))
  assert.ok(url.includes(encodeURIComponent('客厅 摄像头')))
  assert.ok(url.includes(encodeURIComponent('x+y')))
})

check('预览地址：没有 token 时不拼问号', () => {
  assert.equal(
    buildPreviewUrl({ id: 'cam1', port: 8080, token: '' }),
    'http://127.0.0.1:8080/preview/cam1',
  )
})

console.log(results.join('\n'))
console.log(`\n${results.filter((line) => line.startsWith('ok')).length} 组通过 / ${results.length} 组`)
