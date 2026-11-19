export interface ApiEnvelope<T> {
  code: number
  message: string
  data: T
}

export type Mood = 'good' | 'neutral' | 'tired'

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
  next_action: { type: string; label: string; reason: string }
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

export interface DiscomfortDictionary {
  parts: { code: string; label: string }[]
  levels: { code: number; label: string; hint: string }[]
  notice: string
}

export interface DiscomfortResult {
  record_id: string
  matched_methods: {
    method_id: string
    title: string
    steps: string[]
    duration_min: number
  }[]
  reminder: { reminder_id: string; label: string; due_at: string } | null
  alert: null | { type: string; text: string; reason: string }
  notice: string
}

export interface PlanToday {
  date: string
  segments: {
    start: string
    end: string
    type: string
    title: string
    quiet: boolean
  }[]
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

export interface TomorrowAdjustment {
  date: string
  changes: { field: string; text: string }[]
  basis: string
}
