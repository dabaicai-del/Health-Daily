import type {
  AdoptResult,
  AiRecognizeResult,
  AiStatus,
  AnomalyNote,
  AnomalyContext,
  AnomalyDictionary,
  AnomalyResult,
  ApiEnvelope,
  AvatarState,
  BehaviorCode,
  CareActionsData,
  CareAdvice,
  ClearRecordsResult,
  PetLine,
  TaskPlan,
  CompleteResult,
  ConfirmResult,
  DecorateResult,
  DetectedEvent,
  EdgeMetricsSnapshot,
  HatchResult,
  ImagegenStatus,
  MediaSourcesData,
  Pet,
  PlanToday,
  RecommendData,
  RemoveSourceResult,
  ScheduleItem,
  ScheduleResult,
  SkipResult,
  SourceKind,
  TodayData,
  TomorrowAdjustment,
  QualityInsights,
  EpisodesData,
} from './types'
import { MockApiError, mockApi } from './mock'

/* 数据层唯一入口。页面只 import 这里，不直接碰 fetch 或 mock。

   数据源默认值按构建模式区分，避免"打包忘设环境变量就静默演示"：
   · 开发模式（npm run dev）默认本地演示数据，单跑前端也能走完整条主线；
   · 生产构建默认连真实接口，且 vite.config.ts 会断言必须显式声明；
   · 任何模式都可用 VITE_USE_MOCK 显式覆盖，dev:api 走已提交的 .env.api。 */

const RAW_USE_MOCK = import.meta.env.VITE_USE_MOCK as string | undefined
const USE_MOCK = RAW_USE_MOCK === undefined ? import.meta.env.DEV : RAW_USE_MOCK !== 'false'
/* 套壳（Capacitor）里页面不是同源提供的：origin 是 https://localhost，相对路径 /api
   会打到 WebView 自己身上。所以允许用 VITE_API_BASE 指定完整地址；
   不设时保持相对路径，浏览器与桌面壳的行为完全不变。 */
const BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/+$/, '') || '/api/v1'

export class ApiError extends Error {
  code: number
  data: unknown

  constructor(code: number, message: string, data?: unknown) {
    super(message)
    this.code = code
    this.data = data
  }
}

let token: string | null = null
let tokenPromise: Promise<string> | null = null

async function ensureToken(): Promise<string> {
  if (token) return token
  const cached = localStorage.getItem('demo_token')
  if (cached) {
    token = cached
    return token
  }
  if (!tokenPromise) {
    tokenPromise = fetch(`${BASE}/auth/demo-login`, { method: 'POST' })
      .then(async (res) => {
        let body: ApiEnvelope<{ access_token: string }>
        try {
          body = (await res.json()) as ApiEnvelope<{ access_token: string }>
        } catch {
          throw new ApiError(res.status || 502, '登录服务返回了无法识别的数据，请稍后重试')
        }
        /* 登录口被限流（429）或演示登录被关掉（4011）时，body.data 是空的。
           这里必须显式抛出，否则会以「Cannot read properties of undefined」的形式
           炸在页面里，看不出真实原因。 */
        if (!res.ok || body.code !== 0 || !body.data?.access_token) {
          throw new ApiError(body?.code || res.status, body?.message || `登录失败（HTTP ${res.status}）`)
        }
        token = body.data.access_token
        localStorage.setItem('demo_token', token)
        return token
      })
      .catch((error: unknown) => {
        if (error instanceof ApiError) throw error
        throw new ApiError(503, '暂时无法连接服务，请检查网络后重试')
      })
      .finally(() => {
        tokenPromise = null
      })
  }
  return tokenPromise
}

/** 返回完整信封，不抛业务错误，用于 4100 这类需要分支处理的场景。 */
async function requestRaw<T>(path: string, init: RequestInit = {}): Promise<ApiEnvelope<T>> {
  const send = (accessToken: string) => {
    const headers = new Headers(init.headers)
    headers.set('Authorization', `Bearer ${accessToken}`)
    if (init.body && !(init.body instanceof FormData)) {
      headers.set('Content-Type', 'application/json')
    }
    return fetch(`${BASE}${path}`, { ...init, headers })
  }

  // 网络断开、开发服务未启动或代理拒绝连接时，fetch 会直接抛 TypeError。
  // 统一转换为 ApiError，让页面沿用既有 toast/重试逻辑，而不是显示浏览器原生英文异常。
  const fetchWithMessage = async (accessToken: string): Promise<Response> => {
    try {
      return await send(accessToken)
    } catch (error) {
      if (error instanceof ApiError) throw error
      const message = error instanceof TypeError
        ? '暂时无法连接服务，请检查网络后重试'
        : '网络请求失败，请稍后重试'
      throw new ApiError(503, message, { path })
    }
  }

  let res = await fetchWithMessage(await ensureToken())
  /* 本地可能还留着旧版写死的 token（demo-jwt-token-string），而后端已经改成真 JWT。
     遇到 401 就清掉缓存重新登录一次，用户不需要手动清 localStorage。 */
  if (res.status === 401) {
    token = null
    localStorage.removeItem('demo_token')
    res = await fetchWithMessage(await ensureToken())
  }
  if (!res.ok) {
    /* 后端对 401 / 429 是「HTTP 状态码 + 统一信封」双写：状态码给机器看，
       信封里的 message 是给人看的（"请求太频繁了，58 秒后再试"）。
       只按状态码抛错会把这句话丢掉，用户只能看到干巴巴的 HTTP 429。 */
    let code = res.status
    let message = `请求失败（HTTP ${res.status}）`
    let data: unknown
    try {
      const body = (await res.json()) as ApiEnvelope<unknown>
      if (typeof body?.message === 'string' && body.message) message = body.message
      if (typeof body?.code === 'number') code = body.code
      data = body?.data
    } catch {
      // 非 JSON（反向代理的错误页等）就用上面的兜底文案
    }
    throw new ApiError(code, message, data)
  }
  try {
    return (await res.json()) as ApiEnvelope<T>
  } catch {
    throw new ApiError(502, '服务返回了无法识别的数据，请稍后重试', { path })
  }
}

/** 非 0 业务码统一抛错。 */
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const body = await requestRaw<T>(path, init)
  if (body.code !== 0) {
    throw new ApiError(body.code, body.message, body.data)
  }
  return body.data
}

export type DetectResponse =
  | { reliable: true; event: DetectedEvent }
  | { reliable: false; message: string; reason: string; downgraded_from?: string; downgraded_to?: string }

/** 4100 同样表示证据不足：VLM 判定为 unknown 或置信度过低 */
export type AiRecognizeResponse =
  | { reliable: true; result: AiRecognizeResult }
  | { reliable: false; message: string; reason: string; downgraded_from?: string; downgraded_to?: string }

// 业务日期固定按 UTC+8，与接口文档、后端 day_of()/today_str() 保持一致。
// 具体实现在 ../businessDay.ts，页面与缓存键也复用同一份，避免两套归日逻辑。
export { businessToday, businessDayOf, businessDayAfter } from '../businessDay'
import { businessToday } from '../businessDay'

export const api = {
  today(): Promise<TodayData> {
    return USE_MOCK ? mockApi.today() : request<TodayData>('/today')
  },

  pet(): Promise<Pet> {
    return USE_MOCK ? mockApi.pet() : request<Pet>('/pets/current')
  },

  updatePet(patch: Partial<Pet>): Promise<Pet> {
    if (USE_MOCK) return mockApi.updatePet(patch)
    return request<Pet>('/pets/current', { method: 'PUT', body: JSON.stringify(patch) })
  },

  avatar(): Promise<AvatarState> {
    return USE_MOCK ? mockApi.avatar() : request<AvatarState>('/avatar')
  },

  decorate(itemId: string, equipped: boolean): Promise<DecorateResult> {
    if (USE_MOCK) return mockApi.decorate(itemId, equipped)
    return request<DecorateResult>('/avatar/decorate', {
      method: 'PUT',
      body: JSON.stringify({ item_id: itemId, equipped }),
    })
  },

  /** 图生图服务状态：真实生成 or 演示降级 */
  imagegenStatus(): Promise<ImagegenStatus> {
    if (USE_MOCK) return mockApi.imagegenStatus()
    return request<ImagegenStatus>('/avatar/imagegen/status')
  },

  /** 按参考照片建档：生成专属皮肤并返回 skin，前端换皮不换骨 */
  hatchAvatar(photos: string[], species: 'cat' | 'dog', label?: string): Promise<HatchResult> {
    if (USE_MOCK) return mockApi.hatchAvatar(photos, species, label)
    return request<HatchResult>('/avatar/hatch', {
      method: 'POST',
      body: JSON.stringify({ photos, species, label }),
    })
  },

  /** 统一 AI 能力层状态：真实模型 or 规则降级 */
  aiStatus(): Promise<AiStatus> {
    if (USE_MOCK) return mockApi.aiStatus()
    return request<AiStatus>('/ai/status')
  },

  /** VLM 视觉行为识别：frame 为本机抓帧 dataURL，用完即弃不落库 */
  async aiRecognize(
    frame: string | string[] | null,
    species: 'cat' | 'dog',
    hint?: BehaviorCode,
    options: { persist?: boolean; observe?: boolean; source?: SourceKind } = {},
  ): Promise<AiRecognizeResponse> {
    if (USE_MOCK) {
      if (options.persist === false) {
        return { reliable: false, message: '当前为演示模式，暂不支持连续观察。', reason: 'mock_mode' }
      }
      try {
        return { reliable: true, result: await mockApi.aiRecognize(Array.isArray(frame) ? (frame[0] ?? null) : frame, species, hint) }
      } catch (error) {
        if (error instanceof MockApiError && error.code === 4100) {
          return {
            reliable: false,
            message: error.message,
            reason: (error.data as { reason?: string } | null)?.reason ?? 'low_confidence',
          }
        }
        throw error
      }
    }
    const body = await requestRaw<AiRecognizeResult>('/ai/recognize', {
      method: 'POST',
      body: JSON.stringify({
        ...(Array.isArray(frame) ? { frames: frame } : { frame }),
        species,
        persist: options.persist ?? true,
        observe: options.observe ?? false,
        ...(options.source ? { source: options.source } : {}),
        ...(hint ? { hint } : {}),
      }),
    })
    if (body.code === 4100) {
      return {
        reliable: false,
        message: body.message,
        ...(body.data as { reason?: string; downgraded_from?: string; downgraded_to?: string } | null),
        reason: (body.data as { reason?: string } | null)?.reason ?? 'low_confidence',
      }
    }
    if (body.code !== 0) throw new ApiError(body.code, body.message, body.data)
    return { reliable: true, result: body.data }
  },

  activityTrend(): Promise<{ hours: { hour: string; samples: number; active: number; uncertain: number }[]; notice: string }> {
    return USE_MOCK
      ? Promise.resolve({ hours: [], notice: '当前为演示模式，暂无连续观察记录。' })
      : request('/insights/activity')
  },

  /** LLM 生成的今日概括 / 照护建议 / 每日手记 */
  careAdvice(): Promise<CareAdvice> {
    return USE_MOCK ? mockApi.careAdvice() : request<CareAdvice>('/ai/care-advice')
  },

  /** LLM 写出的异常趋势叙述，只描述走势，不下诊断 */
  anomalyNote(): Promise<AnomalyNote> {
    return USE_MOCK ? mockApi.anomalyNote() : request<AnomalyNote>('/ai/anomaly-note')
  },

  /** 形象台词：一句当下的日常对白 */
  petLine(): Promise<PetLine> {
    return USE_MOCK ? mockApi.petLine() : request<PetLine>('/ai/pet-line')
  },

  /** 大模型从固定动作库挑选今日任务 */
  taskPlan(): Promise<TaskPlan> {
    return USE_MOCK ? mockApi.taskPlan() : request<TaskPlan>('/ai/task-plan')
  },

  /** 采纳一条建议任务；同一天同一动作重复采纳会返回已有任务 */
  adoptTaskPlan(actionId: string, reason?: string, detail?: string, window?: string): Promise<AdoptResult> {
    if (USE_MOCK) return mockApi.adoptTaskPlan(actionId, reason, detail, window)
    return request<AdoptResult>('/ai/task-plan/adopt', {
      method: 'POST',
      body: JSON.stringify({ action_id: actionId, reason, detail, window }),
    })
  },

  mediaSources(): Promise<MediaSourcesData> {
    return USE_MOCK ? mockApi.mediaSources() : request<MediaSourcesData>('/media/sources')
  },

  setMediaSource(source: SourceKind): Promise<{ source: SourceKind; note: string }> {
    if (USE_MOCK) return mockApi.setMediaSource(source)
    return request('/media/source', { method: 'POST', body: JSON.stringify({ source }) })
  },

  /** 停用画面来源；已激活的自动切回模拟来源 */
  removeMediaSource(source: SourceKind): Promise<RemoveSourceResult> {
    if (USE_MOCK) return mockApi.removeMediaSource(source)
    return request('/media/source', { method: 'DELETE', body: JSON.stringify({ source }) })
  },

  /** 4100 表示证据不足、不生成任务，前端展示证据卡而不是报错。 */
  async detectEvent(hint?: BehaviorCode): Promise<DetectResponse> {
    if (USE_MOCK) {
      try {
        const event = await mockApi.detectEvent(hint)
        return { reliable: true, event }
      } catch (error) {
        if (error instanceof MockApiError && error.code === 4100) {
          return {
            reliable: false,
            message: error.message,
            reason: (error.data as { reason?: string } | null)?.reason ?? 'low_confidence',
          }
        }
        throw error
      }
    }
    const body = await requestRaw<DetectedEvent>('/events/detect', {
      method: 'POST',
      body: JSON.stringify(hint ? { hint } : {}),
    })
    if (body.code === 4100) {
      return {
        reliable: false,
        message: body.message,
        ...(body.data as { reason?: string; downgraded_from?: string; downgraded_to?: string } | null),
        reason: (body.data as { reason?: string } | null)?.reason ?? 'low_confidence',
      }
    }
    if (body.code !== 0) throw new ApiError(body.code, body.message, body.data)
    return { reliable: true, event: body.data }
  },

  eventsToday(): Promise<{ date: string; items: DetectedEvent[] }> {
    return USE_MOCK ? mockApi.eventsToday() : request(`/events/today?date=${businessToday()}`)
  },

  qualityInsights(): Promise<QualityInsights> {
    return USE_MOCK ? mockApi.qualityInsights() : request<QualityInsights>('/insights/quality')
  },

  /** 当天的行为片段（只读）。没观测行时返回空列表 + notice，页面照实显示空态。 */
  episodes(): Promise<EpisodesData> {
    return USE_MOCK ? mockApi.episodes() : request<EpisodesData>(`/events/episodes?date=${businessToday()}`)
  },

  confirmEvent(
    eventId: string,
    actionId: string,
    correctedBehavior?: BehaviorCode,
  ): Promise<ConfirmResult> {
    if (USE_MOCK) return mockApi.confirmEvent(eventId, actionId, correctedBehavior)
    return request(`/events/${eventId}/confirm`, {
      method: 'POST',
      body: JSON.stringify({
        action_id: actionId,
        ...(correctedBehavior ? { corrected_behavior: correctedBehavior } : {}),
      }),
    })
  },

  recommend(): Promise<RecommendData> {
    return USE_MOCK ? mockApi.recommend() : request(`/tasks/recommend?date=${businessToday()}`)
  },

  completeTask(taskId: string, simulated = false): Promise<CompleteResult> {
    if (USE_MOCK) return mockApi.completeTask(taskId)
    return request(`/tasks/${taskId}/complete`, {
      method: 'POST',
      body: JSON.stringify({ simulated }),
    })
  },

  skipTask(taskId: string): Promise<SkipResult> {
    return USE_MOCK ? mockApi.skipTask(taskId) : request(`/tasks/${taskId}/skip`, { method: 'POST' })
  },

  careActions(params: { category?: string; species?: string; exclude?: string } = {}): Promise<CareActionsData> {
    if (USE_MOCK) return mockApi.careActions(params)
    const query = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v) query.set(k, v)
    })
    return request<CareActionsData>(`/care-actions?${query.toString()}`)
  },

  anomalyDictionary(): Promise<AnomalyDictionary> {
    return USE_MOCK ? mockApi.anomalyDictionary() : request('/anomalies/dictionary')
  },

  createAnomaly(behaviorCode: BehaviorCode, level: number, context?: AnomalyContext): Promise<AnomalyResult> {
    if (USE_MOCK) return mockApi.createAnomaly(behaviorCode, level, context)
    return request('/anomalies', {
      method: 'POST',
      body: JSON.stringify({ behavior_code: behaviorCode, level, context }),
    })
  },

  createSchedule(items: ScheduleItem[]): Promise<ScheduleResult> {
    if (USE_MOCK) return mockApi.createSchedule(items)
    return request('/schedules', {
      method: 'POST',
      body: JSON.stringify({ date: businessToday(), items }),
    })
  },

  plansToday(): Promise<PlanToday> {
    return USE_MOCK ? mockApi.plansToday() : request('/plans/today')
  },

  tomorrow(): Promise<TomorrowAdjustment> {
    return USE_MOCK ? mockApi.tomorrow() : request('/adjustments/tomorrow')
  },

  /** 端侧感知链路快照。没上报过时返回 available=false，页面据此显示空态而不是假数字。 */
  edgeMetrics(): Promise<EdgeMetricsSnapshot> {
    return USE_MOCK ? mockApi.edgeMetrics() : request('/metrics/edge')
  },

  /**
   * 把一条任务导出成 .ics，返回 Blob 由页面触发下载。
   *
   * 为什么不直接 window.open 那个地址：接口要 Authorization 头，浏览器新开标签页带不了，
   * 只会拿到 401。所以必须用带 token 的 fetch 取回二进制，再走 blob 下载。
   */
  async taskCalendar(taskId: string): Promise<Blob> {
    if (USE_MOCK) return mockApi.taskCalendar(taskId)
    const res = await fetch(`${BASE}/tasks/${encodeURIComponent(taskId)}/calendar.ics`, {
      headers: { Authorization: `Bearer ${await ensureToken()}` },
    })
    /* 后端约定"业务失败也是 HTTP 200"，只是那时信封是 JSON。
       所以按 content-type 分流：是 JSON 说明没拿到日历，按信封里的 code/message 抛错。 */
    const contentType = res.headers.get('content-type') || ''
    if (contentType.includes('json')) {
      let code = res.status
      let message = `导出失败（HTTP ${res.status}）`
      try {
        const body = (await res.json()) as ApiEnvelope<unknown>
        if (typeof body?.message === 'string' && body.message) message = body.message
        if (typeof body?.code === 'number') code = body.code
      } catch {
        // 连 JSON 都解析不出来，就用上面的兜底文案
      }
      throw new ApiError(code, message)
    }
    if (!res.ok) throw new ApiError(res.status, `导出失败（HTTP ${res.status}）`)
    return res.blob()
  },



  /** 删除本机记录，保留档案、形象与积分 */
  clearRecords(): Promise<ClearRecordsResult> {
    if (USE_MOCK) return mockApi.clearRecords()
    return request('/records', { method: 'DELETE' })
  },

  /** 演示重置：恢复初始数据，便于答辩现场反复演示 */
  reset(): Promise<{ date: string }> {
    if (USE_MOCK) return mockApi.reset()
    return request('/demo/reset', { method: 'POST' })
  },
}

export const usingMock = USE_MOCK
