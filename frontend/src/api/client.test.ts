/* 真实接口路径（VITE_USE_MOCK=false）的错误映射。
 *
 * 这一层是「后端怎么说」到「用户看到什么」的翻译层，线上最容易出问题：
 * 后端把 401/429 写成「HTTP 状态码 + 统一信封」双写，信封里的 message 才是给人看的话；
 * 只按状态码抛错，用户就只剩「请求失败（HTTP 429）」这种干巴巴的提示。
 * 这些分支用手点很难复现，用 fetch 桩才测得干净。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

/** 每次重新求值模块级的 USE_MOCK，否则第一次 import 的结果会被缓存下来。 */
async function loadClient() {
  vi.resetModules()
  return import('./client')
}

function jsonResponse(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

function textResponse(status: number, text: string) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => {
      throw new SyntaxError('Unexpected token < in JSON')
    },
    text: async () => text,
  } as unknown as Response
}

describe('真实接口模式的错误映射', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_USE_MOCK', 'false')
    // 有缓存 token 时不会先打登录接口，用例里 fetch 的调用次数才好数。
    localStorage.setItem('demo_token', 'cached-token')
  })

  it('429 时把信封里的中文提示透出去，而不是只暴露 HTTP 状态码', async () => {
    const message = '请求过于频繁，请 12 秒后重试'
    globalThis.fetch = vi.fn(async () => jsonResponse(429, { code: 4290, message, data: null })) as unknown as typeof fetch
    const { api } = await loadClient()

    await expect(api.today()).rejects.toMatchObject({ code: 4290, message })
  })

  it('反向代理返回 HTML 错误页时，给的是可读的兜底文案', async () => {
    globalThis.fetch = vi.fn(async () => textResponse(502, '<html>502 Bad Gateway</html>')) as unknown as typeof fetch
    const { api } = await loadClient()

    await expect(api.today()).rejects.toMatchObject({ code: 502, message: '请求失败（HTTP 502）' })
  })

  it('连不上后端（fetch 抛 TypeError）时提示检查后端，而不是抛英文异常', async () => {
    globalThis.fetch = vi.fn(async () => {
      throw new TypeError('Failed to fetch')
    }) as unknown as typeof fetch
    const { api } = await loadClient()

    await expect(api.today()).rejects.toMatchObject({
      code: 503,
      message: '暂时无法连接服务，请检查后端是否启动后重试',
    })
  })

  it('旧 token 失效（401）时清缓存、重新登录并重发一次，用户不用手动清 localStorage', async () => {
    const calls: string[] = []
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      calls.push(url)
      if (url.endsWith('/auth/demo-login')) {
        return jsonResponse(200, { code: 0, message: 'ok', data: { access_token: 'fresh-token' } })
      }
      // 第一次带旧 token 被拒，第二次带新 token 成功
      const reused = calls.filter((u) => u.includes('/today')).length
      if (reused === 1) return jsonResponse(401, { code: 4010, message: '登录状态已失效', data: null })
      return jsonResponse(200, { code: 0, message: 'ok', data: { tasks: [], pending_tasks: [] } })
    }) as unknown as typeof fetch
    const { api } = await loadClient()

    await expect(api.today()).resolves.toBeTruthy()
    expect(localStorage.getItem('demo_token')).toBe('fresh-token')
    expect(calls.filter((u) => u.includes('/today'))).toHaveLength(2)
  })

  it('4100 表示证据不足：返回不可信结果交给页面展示依据，而不是抛错', async () => {
    globalThis.fetch = vi.fn(async () =>
      jsonResponse(200, { code: 4100, message: '证据不足，未生成照护任务', data: { reason: 'low_confidence' } }),
    ) as unknown as typeof fetch
    const { api } = await loadClient()

    const response = await api.detectEvent('eating')
    expect(response).toMatchObject({
      reliable: false,
      message: '证据不足，未生成照护任务',
      reason: 'low_confidence',
    })
  })

  it('识别门控的 4100 保留 no_container 原因供界面降级说明', async () => {
    globalThis.fetch = vi.fn(async () =>
      jsonResponse(200, {
        code: 4100,
        message: '没有检测到食盆，进食判定已降级',
        data: { reason: 'no_container', downgraded_from: 'eating', downgraded_to: 'none' },
      }),
    ) as unknown as typeof fetch
    const { api } = await loadClient()

    const response = await api.aiRecognize('data:image/jpeg;base64,YQ==', 'cat')
    expect(response).toMatchObject({
      reliable: false,
      reason: 'no_container',
      downgraded_from: 'eating',
      downgraded_to: 'none',
    })
  })

  it('没有视觉模型时 4101 走抛错，提示语是后端给的那句', async () => {
    globalThis.fetch = vi.fn(async () =>
      jsonResponse(200, { code: 4101, message: '当前没有可用的视觉模型', data: null }),
    ) as unknown as typeof fetch
    const { api } = await loadClient()

    await expect(api.detectEvent()).rejects.toMatchObject({ code: 4101, message: '当前没有可用的视觉模型' })
  })

  it('导出日历时拿到 text/calendar 就返回 Blob', async () => {
    const blob = new Blob(['BEGIN:VCALENDAR'], { type: 'text/calendar' })
    globalThis.fetch = vi.fn(async () => ({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'text/calendar; charset=utf-8' }),
      blob: async () => blob,
    }) as unknown as Response) as unknown as typeof fetch
    const { api } = await loadClient()

    expect(await api.taskCalendar('tk_1')).toBe(blob)
  })

  it('任务不存在时后端回 HTTP 200 + JSON 信封，要按信封的 code 报错而不是下载坏文件', async () => {
    globalThis.fetch = vi.fn(async () => ({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json; charset=utf-8' }),
      json: async () => ({ code: 4004, message: '找不到该任务', data: null }),
    }) as unknown as Response) as unknown as typeof fetch
    const { api } = await loadClient()

    await expect(api.taskCalendar('tk_404')).rejects.toMatchObject({
      code: 4004,
      message: '找不到该任务',
    })
  })
})
