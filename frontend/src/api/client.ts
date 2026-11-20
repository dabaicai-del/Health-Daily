import type {
  ApiEnvelope,
  Dish,
  DiscomfortDictionary,
  DiscomfortResult,
  MealResult,
  MealSummary,
  Mood,
  MoodResult,
  PlanToday,
  Profile,
  RecognizeData,
  RecommendationData,
  ReliefMethodsData,
  TodayData,
  TomorrowAdjustment,
  WorkoutSetResult,
} from './types'
import { mockApi } from './mock'

/* 数据层入口。页面只 import 这里，不直接碰 fetch 或 mock。

   默认走本地演示数据，单跑前端就能看完整界面；
   要连真后端，在 frontend/.env.local 里写 VITE_USE_MOCK=false。 */

const USE_MOCK = (import.meta.env.VITE_USE_MOCK ?? 'true') !== 'false'
const BASE = '/api/v1'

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
  // 多个页面同时首屏请求时，只发一次登录
  if (!tokenPromise) {
    tokenPromise = fetch(`${BASE}/auth/demo-login`, { method: 'POST' })
      .then((res) => res.json())
      .then((body: ApiEnvelope<{ access_token: string }>) => {
        token = body.data.access_token
        localStorage.setItem('demo_token', token)
        return token
      })
      .finally(() => {
        tokenPromise = null
      })
  }
  return tokenPromise
}

/** 发请求并返回完整信封，不抛业务错误。用于 4100 这类需要分支处理的场景。 */
async function requestRaw<T>(path: string, init: RequestInit = {}): Promise<ApiEnvelope<T>> {
  const accessToken = await ensureToken()
  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${accessToken}`)
  if (init.body && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }

  const res = await fetch(`${BASE}${path}`, { ...init, headers })
  if (!res.ok) {
    throw new ApiError(res.status, `请求失败（HTTP ${res.status}）`)
  }
  return (await res.json()) as ApiEnvelope<T>
}

/** 发请求，非 0 业务码统一抛错。 */
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const body = await requestRaw<T>(path, init)
  if (body.code !== 0) {
    throw new ApiError(body.code, body.message, body.data)
  }
  return body.data
}

export type RecognizeResponse =
  | { reliable: true; data: RecognizeData }
  | { reliable: false; message: string; reason: string }

export interface DiscomfortContext {
  trigger?: 'carrying' | 'long_sitting' | 'screen' | 'workout' | 'unknown'
  scene?: 'after_class' | 'dorm' | 'study' | 'night' | 'unknown'
}

export interface WorkoutSetPayload {
  pose_key: string
  duration_sec: number
  tags?: string[]
  confidence: number
  simulated?: boolean
}

export const api = {
  today(): Promise<TodayData> {
    return USE_MOCK ? mockApi.today() : request<TodayData>('/today')
  },

  setMood(mood: Mood): Promise<MoodResult> {
    return USE_MOCK
      ? mockApi.setMood(mood)
      : request<MoodResult>('/moods', {
          method: 'POST',
          body: JSON.stringify({ mood, date: new Date().toISOString().slice(0, 10) }),
        })
  },

  moodFeedback(moodId: string, fit: boolean) {
    return USE_MOCK
      ? mockApi.moodFeedback(moodId, fit)
      : request<{ mood_id: string; fit: boolean; next_change: string }>(`/moods/${moodId}/feedback`, {
          method: 'POST',
          body: JSON.stringify({ fit }),
        })
  },

  dishes(): Promise<{ items: Dish[]; total: number }> {
    return USE_MOCK ? mockApi.dishes() : request<{ items: Dish[]; total: number }>('/dishes')
  },

  /** 识别接口的 4100 不是故障，而是「不给数值」，这里单独转成可分支的结果。 */
  async recognize(file?: File): Promise<RecognizeResponse> {
    if (USE_MOCK) {
      const data = await mockApi.recognize()
      return { reliable: true, data }
    }

    const form = new FormData()
    if (file) form.append('image', file)

    const body = await requestRaw<RecognizeData>('/meals/recognize', {
      method: 'POST',
      body: form,
    })

    if (body.code === 4100) {
      return {
        reliable: false,
        message: body.message,
        reason: (body.data as { reason?: string } | null)?.reason ?? 'low_quality',
      }
    }
    if (body.code !== 0) {
      throw new ApiError(body.code, body.message, body.data)
    }
    return { reliable: true, data: body.data }
  },

  createMeal(items: { dish_id: string; portion_ratio: number }[], photoId?: string): Promise<MealResult> {
    if (USE_MOCK) return mockApi.createMeal(items)
    return request<MealResult>('/meals', {
      method: 'POST',
      body: JSON.stringify({
        date: new Date().toISOString().slice(0, 10),
        meal_type: 'lunch',
        photo_id: photoId,
        items: items.map((i) => ({ ...i, source: 'photo' })),
      }),
    })
  },

  mealSummary(): Promise<MealSummary> {
    if (USE_MOCK) return mockApi.mealSummary()
    return request<MealSummary>(`/meals/summary?date=${new Date().toISOString().slice(0, 10)}`)
  },

  discomfortDictionary(): Promise<DiscomfortDictionary> {
    return USE_MOCK ? mockApi.discomfortDictionary() : request<DiscomfortDictionary>('/discomfort/dictionary')
  },

  /** context 是前端本机从自述里提取的结构化三元组，原文不上传。 */
  createDiscomfort(part: string, level: number, context?: DiscomfortContext): Promise<DiscomfortResult> {
    if (USE_MOCK) return mockApi.createDiscomfort(part, level, context)
    return request<DiscomfortResult>('/discomforts', {
      method: 'POST',
      body: JSON.stringify({ date: new Date().toISOString().slice(0, 10), part, level, context }),
    })
  },

  reliefMethods(params: { part?: string; category?: string; exclude?: string } = {}): Promise<ReliefMethodsData> {
    if (USE_MOCK) return mockApi.reliefMethods(params)
    const query = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => { if (v) query.set(k, v) })
    return request<ReliefMethodsData>(`/relief-methods?${query.toString()}`)
  },

  /** 第③步：给 2–3 个选项，但绝不在这里打开摄像头。 */
  recommendations(part?: string): Promise<RecommendationData> {
    if (USE_MOCK) return mockApi.recommendations(part)
    const query = new URLSearchParams({ date: new Date().toISOString().slice(0, 10) })
    if (part) query.set('part', part)
    return request<RecommendationData>(`/recommendations/now?${query.toString()}`)
  },

  /** 第④步：一组做完写回判定；看不清时后端返回「这一组没看清」。 */
  submitWorkoutSet(workoutId: string, payload: WorkoutSetPayload): Promise<WorkoutSetResult> {
    if (USE_MOCK) return mockApi.submitWorkoutSet(payload)
    return request<WorkoutSetResult>(`/workouts/${workoutId}/sets`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  createSchedule(items: { type: string; title: string; start: string; end: string; routine?: { pose_key: string; sets: number; target_sec: number }[] }[]) {
    if (USE_MOCK) return mockApi.createSchedule(items)
    return request<{ meal_windows: unknown; dinner_shifted: boolean; shift_reason: string | null }>('/schedules', {
      method: 'POST',
      body: JSON.stringify({ date: new Date().toISOString().slice(0, 10), items }),
    })
  },

  plansToday(): Promise<PlanToday> {
    return USE_MOCK ? mockApi.plansToday() : request<PlanToday>('/plans/today')
  },

  completeReminder(id: string) {
    if (USE_MOCK) return mockApi.completeReminder(id)
    return request<{ reminder_id: string; status: string; streak_days: number; tomorrow_change: string }>(
      `/reminders/${id}/complete`,
      { method: 'POST', body: JSON.stringify({ completed_at: new Date().toISOString() }) },
    )
  },

  skipReminder(id: string) {
    if (USE_MOCK) return mockApi.skipReminder(id)
    return request<{ reminder_id: string; status: string; tomorrow_change: string }>(
      `/reminders/${id}/skip`,
      { method: 'POST' },
    )
  },

  profile(): Promise<Profile> {
    return USE_MOCK ? mockApi.profile() : request<Profile>('/profile')
  },

  updateProfile(patch: Partial<Profile>): Promise<Profile> {
    if (USE_MOCK) return mockApi.updateProfile(patch)
    return request<Profile>('/profile', { method: 'PUT', body: JSON.stringify(patch) })
  },

  tomorrow(): Promise<TomorrowAdjustment> {
    return USE_MOCK ? mockApi.tomorrow() : request<TomorrowAdjustment>('/adjustments/tomorrow')
  },
}

export const usingMock = USE_MOCK
