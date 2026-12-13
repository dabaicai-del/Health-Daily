/* 局域网预览 token 的测试：node desktop/test_media_auth.mjs
 *
 * 这些分支手点很难覆盖（要等 10 分钟过期、要构造篡改签名），
 * 但它们是"暴露到局域网时不把摄像头公开"的唯一防线。
 */
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { createMediaAuth, TTL_MS } = require('./lib/media_auth.js')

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

check('默认 TTL 是 10 分钟', () => {
  assert.equal(TTL_MS, 10 * 60 * 1000)
})

check('签出来的 token 能验过', () => {
  const auth = createMediaAuth()
  const token = auth.sign('cam-1')
  assert.equal(auth.verify('cam-1', token), true)
})

check('token 绑定了 id：换一个 id 不认', () => {
  const auth = createMediaAuth()
  const token = auth.sign('cam-1')
  assert.equal(auth.verify('cam-2', token), false)
})

check('过期后拒绝', () => {
  let clock = 1_000_000
  const auth = createMediaAuth({ ttlMs: 1000, now: () => clock })
  const token = auth.sign('cam-1')
  assert.equal(auth.verify('cam-1', token), true)
  clock += 1001
  assert.equal(auth.verify('cam-1', token), false)
})

check('过期边界：恰好等于 exp 仍有效，超过即失效', () => {
  let clock = 0
  const auth = createMediaAuth({ ttlMs: 1000, now: () => clock })
  const token = auth.sign('cam-1')
  const exp = Number(token.split('.')[0])
  clock = exp
  assert.equal(auth.verify('cam-1', token), true, '等于 exp 仍有效')
  clock = exp + 1
  assert.equal(auth.verify('cam-1', token), false, '超过 exp 失效')
  assert.equal(auth.verify('cam-1', `${exp}.x`), false, '签名被篡改')
})

check('篡改签名拒绝', () => {
  const auth = createMediaAuth()
  const [exp, signature] = auth.sign('cam-1').split('.')
  const flipped = signature.slice(0, -1) + (signature.endsWith('A') ? 'B' : 'A')
  assert.equal(auth.verify('cam-1', `${exp}.${flipped}`), false)
})

check('空 token、乱码、缺段都拒绝而不是抛异常', () => {
  const auth = createMediaAuth()
  for (const value of ['', null, undefined, 'abc', '123', '123.', '.abc', 'a.b.c']) {
    assert.equal(auth.verify('cam-1', value), false, String(value))
  }
})

check('两个进程的 token 互不通用（密钥不同）', () => {
  const one = createMediaAuth()
  const two = createMediaAuth()
  const token = one.sign('cam-1')
  assert.equal(two.verify('cam-1', token), false)
})

check('同一 id 连签两次，两次都有效', () => {
  const auth = createMediaAuth()
  const first = auth.sign('cam-1')
  const second = auth.sign('cam-1')
  assert.equal(auth.verify('cam-1', first), true)
  assert.equal(auth.verify('cam-1', second), true)
})

console.log(results.join('\n'))
console.log(`\n${results.filter((line) => line.startsWith('ok')).length} 组通过 / ${results.length} 组`)
