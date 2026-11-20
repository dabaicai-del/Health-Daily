export interface ApiEnvelope<T> {
  code: number
  message: string
  data: T
}

export type Mood = 'good' | 'neutral' | 'tired'
export type Visibility = 'checkable' | 'countable' | 'timer_only'
export type WatchMode = 'none' | 'focus' | 'form' | 'meal'

export interface DailyCard {
  mood: Mood | null
  source: 'mood' | 'default'
  illustration: string
  quote: string
  lines: string[]
  text_enabled: boolean
}

export interface TodayData {
  date: string
  headline: string
  daily_card: DailyCard
  kcal: { total: number; target: number; remaining: number; exceeded: boolean }
  discomfort_count: number
  alert: null | { type: string; text: string; reason: string }
  pending_reminders: { reminder_id: string; label: string; due_at: string }[]
  next_action: { type: string; label: string; reason: string; entry?: 'recommendations' }
  privacy: { tagline: string; scope: string; disclaimer: string }
}

export interface MoodResult {
  mood_id: string
  date: string
  mood: Mood
  card: DailyCard
  tone: 'light' | 'neutral' | 'gentle'
  notice: string
}

export interface Dish {
  dish_id: string
  canteen: string
  window: string
  name: string
  aliases: string[]
  standard_portion_g: number
  kcal_per_100g: number
  tags: string[]
  image_url: string | null
  verified: boolean
}

export interface Candidate {
  dish_id: string
  name: string
  confidence: number
  portion_hint: 'less' | 'standard' | 'more'
}

export interface RecognizeData {
  photo_id: string
  candidates: Candidate[]
  uncertain_areas: { area_id: string; reason: string; hint: string }[]
  note: string
}

export interface MealResult {
  meal_id: string
  date: string
  meal_type: string
  items: {
    dish_id: string
    name: string
    portion_ratio: number
    kcal: number
    estimated: boolean
    basis: string
  }[]
  subtotal_kcal: number
  day_total_kcal: number
  target_kcal: number
  suggestion: null | { type: string; text: string }
}

export interface MealSummary {
  date: string
  total_kcal: number
  target_kcal: number
  remaining_kcal: number
  by_meal: Record<string, number>
  estimated_ratio: number
  exceeded: boolean
  exceeded_by_kcal: number
  intensity_band: 'none' | 'light' | 'moderate' | 'ease_off'
  suggestion: null | { type: string; text: string }
}

export interface DiscomfortDictionary {
  parts: { code: string; label: string }[]
  levels: { code: number; label: string; hint: string }[]
  notice: string
}

/** 固定动作库条目，7.3 GET /relief-methods 与 7.2 matched_methods 共用。 */
export interface ReliefMethod {
  method_id: string
  title: string
  reason?: string
  steps: string[]
  duration_min: number
  category?: 'relief' | 'activity'
  parts?: string[]
  impact?: 'low' | 'medium' | 'high'
  space?: 'standing' | 'mat' | 'wall'
  visibility?: Visibility
  checkable?: boolean
  pose_key?: string | null
  demo?: string | null
  suitable_levels?: number[]
  avoid_when?: string[]
}

export interface DiscomfortResult {
  record_id: string
  matched_methods: ReliefMethod[]
  reminder: { reminder_id: string; label: string; due_at: string } | null
  alert: null | { type: string; text: string; reason: string }
  activity_entry: {
    label: string
    hint: string
    filters: { part: string; avoid: string[] }
  }
  notice: string
}

/** 8.2 watch：后端只下发默认模式，是否真的开启由前端本机按 segment_id 记住。 */
export interface WatchConfig {
  mode: WatchMode
  enabled: boolean
  requires_consent: boolean
}

export interface PlanSegment {
  segment_id: string
  start: string
  end: string
  type: string
  title: string
  quiet: boolean
  watch: WatchConfig
  workout_id?: string
  routine?: { pose_key: string; sets: number; target_sec: number }[]
}

export interface PlanToday {
  date: string
  segments: PlanSegment[]
  meal_plan: { meal_type: string; suggestion: string }[]
}

export interface Profile {
  gender: string
  age: number
  height_cm: number
  weight_kg: number
  activity_level: 'low' | 'moderate' | 'high'
  goal: 'lose' | 'maintain' | 'gain'
  target_kcal: number
  dietary_notes: string[]
  updated_at: string
}

/** 9.3 一次只保留一个待验证变量（N-of-1）。 */
export interface Hypothesis {
  hypothesis_id: string
  category: 'behavior' | 'action' | 'diet' | 'time'
  variable: string
  statement: string
  start_date: string
  day_index: number
  days_total: number
  status: 'observing' | 'confirmed' | 'rejected'
  next_candidate: string
}

export interface TomorrowAdjustment {
  date: string
  changes: { field: string; text: string }[]
  hypothesis: Hypothesis | null
  basis: string
}

/** 9.4 推荐在前：给 2–3 个选项，但不打开摄像头。 */
export interface RecommendationOption {
  option_id: string
  method_id: string
  label: string
  duration_min: number
  visibility: Visibility
  camera_required: boolean
  impact: 'low' | 'medium' | 'high'
  reason: string
}

export interface RecommendationData {
  date: string
  intensity_band: 'none' | 'light' | 'moderate' | 'ease_off'
  sedentary_minutes: number
  filters_applied: string[]
  options: RecommendationOption[]
  notice: string
}

/** 8.10 一组动作的判定写回，返回一句人话而不是分数。 */
export interface WorkoutSetResult {
  set_id: string
  pose_key: string
  unclear: boolean
  summary: string
  tags: string[]
  hypothesis_link: null | { category: string; variable: string }
}

export interface ReliefMethodsData {
  items: ReliefMethod[]
  total: number
}
