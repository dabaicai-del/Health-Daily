import assert from 'node:assert/strict'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { fail, ok, probeBackend, registerIpcHandler } = require('./lib/main_helpers.js')

assert.deepEqual(ok({ ready: true }), { ok: true, value: { ready: true } })
assert.deepEqual(fail(Object.assign(new Error('offline'), { code: 'network', hint: 'retry' })), {
  ok: false,
  error: { code: 'network', message: 'offline', hint: 'retry' },
})
assert.deepEqual(fail('broken'), {
  ok: false,
  error: { code: 'unknown', message: 'broken', hint: '' },
})

const handlers = new Map()
registerIpcHandler({ handle: (channel, handler) => handlers.set(channel, handler) }, 'test:ok', async () => 42)
registerIpcHandler({ handle: (channel, handler) => handlers.set(channel, handler) }, 'test:fail', async () => {
  throw Object.assign(new Error('bad source'), { code: 'invalid', hint: 'check it' })
})
assert.deepEqual(await handlers.get('test:ok')(), { ok: true, value: 42 })
assert.deepEqual(await handlers.get('test:fail')(), {
  ok: false,
  error: { code: 'invalid', message: 'bad source', hint: 'check it' },
})

const fakeHttp = {
  get(url, options, callback) {
    assert.equal(url, 'http://localhost:8000/api/v1/health')
    assert.equal(options.timeout, 100)
    const request = {
      listeners: {},
      on(name, handler) { this.listeners[name] = handler; return this },
      destroy() { this.destroyed = true },
    }
    queueMicrotask(() => callback({ statusCode: 200, resume() {} }))
    return request
  },
}
assert.equal(await probeBackend(fakeHttp, 'http://localhost:8000', 100), true)
assert.equal(await probeBackend({ get: () => { throw new Error('bad URL') } }, 'invalid'), false)

console.log('main helper tests passed')
