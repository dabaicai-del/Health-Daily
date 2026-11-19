import type {
  ApiEnvelope,
  DailyCard,
  Dish,
  DiscomfortDictionary,
  DiscomfortResult,
  MealResult,
  Mood,
  MoodResult,
  PlanToday,
  Profile,
  RecognizeData,
  TodayData,
  TomorrowAdjustment,
} from './types'

/* 本地演示数据层。
   后端没起的时候前端也能跑通整条主线；接口字段与后端保持完全一致，
   接真后端时把 VITE_USE_MOCK 去掉即可，页面代码不用改。 */

const todayStr = () => new Date().toISOString().slice(0, 10)

const CARD_POOL: Record<string, { tone: 'light' | 'neutral' | 'gentle'; illustrations: string[]; quotes: string[]; lines: string[][] }> = {
  good: {
    tone: 'light',
    illustrations: ['sunlit_room', 'green_leaves', 'town_sunrise'],
    quotes: ['今天的光挺好，慢慢来。', '状态不错的时候，多做一个选择也不累。'],
    lines: [
      ['想做的事可以先挑一件开始。', '中间记得给自己留一点空。'],
      ['顺手记一下今天吃得怎么样。', '不用刻意，记下来就好。'],
    ],
  },
  neutral: {
    tone: 'neutral',
    illustrations: ['coffee_leaves', 'orchid', 'blue_sky'],
    quotes: ['不用把每件事都安排满。', '按自己的节奏来就好。'],
    lines: [
      ['今天有几件小事，做完一件就少一件。', '记得喝口水再继续。'],
      ['坐着久了就起来走两步。', '剩下的等一会儿再说。'],
    ],
  },
  tired: {
    tone: 'gentle',
    illustrations: ['cloud', 'fog_sunset'],
    quotes: ['今天可以先放下一件事。', '累的时候，少做一点也是可以的。'],
    lines: [
      ['不用把每件事都做完。', '歇一会儿再继续。'],
      ['先把最要紧的那件做完。', '其他的留给明天。'],
    ],
  },
  default: {
    tone: 'neutral',
    illustrations: ['morning_window', 'water_cup', 'shoes', 'book_coffee'],
    quotes: ['慢一点也没关系，按自己的节奏来就好。', '今天也可以只做一件小事。'],
    lines: [
      ['今天有三件小事，做完一件就少一件。', '记得给自己留一会儿发呆的时间。'],
      ['窗外什么样？看一眼再继续。', '水杯空了就去接一杯。'],
    ],
  },
}

const dayIndex = () => new Date().getDate()

function buildCard(mood: Mood | null): DailyCard {
  const key = mood && CARD_POOL[mood] ? mood : 'default'
  const pool = CARD_POOL[key]
  const i = dayIndex()
  return {
    mood: key === 'default' ? null : (mood as Mood),
    source: key === 'default' ? 'default' : 'mood',
    illustration: pool.illustrations[i % pool.illustrations.length],
    quote: pool.quotes[i % pool.quotes.length],
    lines: pool.lines[i % pool.lines.length],
    text_enabled: true,
  }
}

const dishes: Dish[] = [
  {
    dish_id: 'd_1001', canteen: '一食堂', window: '二楼家常菜', name: '番茄炒蛋',
    aliases: ['西红柿炒蛋'], standard_portion_g: 150, kcal_per_100g: 92,
    tags: ['家常', '素食'], image_url: null, verified: true,
  },
  {
    dish_id: 'd_1002', canteen: '一食堂', window: '二楼家常菜', name: '青椒肉丝',
    aliases: [], standard_portion_g: 150, kcal_per_100g: 128,
    tags: ['家常'], image_url: null, verified: true,
  },
  {
    dish_id: 'd_1007', canteen: '一食堂', window: '主食窗口', name: '米饭',
    aliases: ['白米饭'], standard_portion_g: 200, kcal_per_100g: 116,
    tags: ['主食'], image_url: null, verified: true,
  },
]

const store = {
  profile: {
    gender: 'female',
    age: 20,
    height_cm: 165,
    weight_kg: 54,
    activity_level: 'moderate' as const,
    goal: 'maintain' as const,
    target_kcal: 1900,
    dietary_notes: ['少吃辛辣'],
    updated_at: new Date().toISOString(),
  } as Profile,
  mood: null as Mood | null,
  moodId: 'mo_3001',
  meals: [] as { meal_type: string; subtotal_kcal: number }[],
  reminders: [
    { reminder_id: 'r_8002', label: '起身活动 3 分钟', due_at: new Date(Date.now() + 30 * 60000).toISOString(), status: 'pending', source: 'discomfort', silent: false },
    { reminder_id: 'r_8003', label: '准备休息', due_at: new Date(Date.now() + 180 * 60000).toISOString(), status: 'pending', source: 'schedule', silent: false },
  ],
  discomforts: [] as { part: string; level: number; date: string }[],
  schedule: null as null | { items: any[]; meal_windows: any; has_workout: boolean },
}

const RELIEF: Record<string, { method_id: string; title: string; steps: string[]; duration_min: number }[]> = {
  waist: [{ method_id: 'relief_waist_01', title: '起身伸展', steps: ['站起来，双手扶腰', '缓慢向左右各转 10 秒', '坐下前先活动一下髋部'], duration_min: 3 }],
  eye: [{ method_id: 'relief_eye_01', title: '远眺放松', steps: ['看向六米外的地方 20 秒', '闭眼转动眼球', '把屏幕亮度调低一档'], duration_min: 2 }],
  neck: [{ method_id: 'relief_neck_01', title: '颈部放松', steps: ['下巴微收，后颈拉长', '缓慢左右转头', '肩膀向后绕两圈'], duration_min: 3 }],
  wrist: [{ method_id: 'relief_wrist_01', title: '手腕舒展', steps: ['手掌向前推，保持 10 秒', '反方向轻拉手指', '甩手放松'], duration_min: 2 }],
  other: [{ method_id: 'relief_general_01', title: '起身走动', steps: ['离开座位走一圈', '喝几口水', '深呼吸三次'], duration_min: 3 }],
}

const PART_LABELS: Record<string, string> = { waist: '腰部', eye: '眼部', neck: '颈部', wrist: '手腕', other: '其他' }

function delay<T>(data: T, ms = 180): Promise<T> {
  return new Promise((resolve) => setTimeout(() => resolve(data), ms))
}

export const mockApi = {
  today(): Promise<TodayData> {
    const total = store.meals.reduce((s, m) => s + m.subtotal_kcal, 0)
    const target = store.profile.target_kcal
    const pending = store.reminders.filter((r) => r.status === 'pending')
    return delay({
      date: todayStr(),
      headline: `今天摄入 ${total} / ${target} kcal，还有 ${pending.length} 件事待完成`,
      daily_card: buildCard(store.mood),
      kcal: { total, target, remaining: Math.max(target - total, 0), exceeded: total > target },
      discomfort_count: store.discomforts.filter((d) => d.date === todayStr()).length,
      alert: null,
      pending_reminders: pending.map((r) => ({ reminder_id: r.reminder_id, label: r.label, due_at: r.due_at })),
      next_action: { type: 'activity', label: '饭后活动 15 分钟', reason: '当日累计摄入接近目标' },
      privacy: {
        tagline: '记录留在本机，建议只是参考',
        scope: '个人情况、饮食与不适记录保留在本机；仅菜品确认存疑时使用外部识别，所传内容不含身体信息。',
        disclaimer: '热量与建议为估算和通用方法，不构成医疗诊断或治疗依据；如有持续不适请及时就医。',
      },
    })
  },

  setMood(mood: Mood): Promise<MoodResult> {
    store.mood = mood
    const card = buildCard(mood)
    return delay({
      mood_id: store.moodId,
      date: todayStr(),
      mood,
      card,
      tone: CARD_POOL[mood].tone,
      notice: '状态由本人标记，只用于调整卡片文案与提醒节奏，不作情绪判断',
    })
  },

  moodFeedback(moodId: string, fit: boolean): Promise<{ mood_id: string; fit: boolean; next_change: string }> {
    return delay({
      mood_id: moodId,
      fit,
      next_change: fit ? '已记录，继续保持这一组风格' : '下次会换一组文案和配图，档位不变',
    })
  },

  dishes(): Promise<{ items: Dish[]; page: number; page_size: number; total: number }> {
    return delay({ items: dishes, page: 1, page_size: 50, total: dishes.length })
  },

  recognize(): Promise<RecognizeData> {
    return delay({
      photo_id: 'p_5001',
      candidates: dishes.slice(0, 2).map((d, i) => ({
        dish_id: d.dish_id,
        name: d.name,
        confidence: Number((0.93 - i * 0.05).toFixed(2)),
        portion_hint: 'standard' as const,
      })),
      uncertain_areas: [],
      note: '识别结果仅用于确认菜品，热量在创建记录时由菜品表计算',
    })
  },

  createMeal(items: { dish_id: string; portion_ratio: number }[]): Promise<MealResult> {
    const out = items.map((it) => {
      const dish = dishes.find((d) => d.dish_id === it.dish_id)!
      const kcal = Math.round((dish.standard_portion_g * dish.kcal_per_100g * it.portion_ratio) / 100)
      return {
        dish_id: dish.dish_id,
        name: dish.name,
        portion_ratio: it.portion_ratio,
        kcal,
        estimated: it.portion_ratio !== 1,
        basis: it.portion_ratio !== 1 ? '份量由用户调整，按标准份量折算' : '菜品表标准份量',
      }
    })
    const subtotal = out.reduce((s, i) => s + i.kcal, 0)
    const total = store.meals.reduce((s, m) => s + m.subtotal_kcal, 0) + subtotal
    store.meals.push({ meal_type: 'lunch', subtotal_kcal: subtotal })
    return delay({
      meal_id: 'm_6001',
      date: todayStr(),
      meal_type: 'lunch',
      items: out,
      subtotal_kcal: subtotal,
      day_total_kcal: total,
      target_kcal: store.profile.target_kcal,
      suggestion: total > store.profile.target_kcal ? { type: 'activity', text: '今天摄入比目标多一些，饭后走一会儿。' } : null,
    })
  },

  discomfortDictionary(): Promise<DiscomfortDictionary> {
    return delay({
      parts: Object.entries(PART_LABELS).map(([code, label]) => ({ code, label })),
      levels: [
        { code: 1, label: '轻微', hint: '略有感觉，不影响做事' },
        { code: 2, label: '中等', hint: '比较明显，想休息一下' },
        { code: 3, label: '明显', hint: '影响正常活动' },
      ],
      notice: '仅提供通用缓解放松方法与就医提醒，不作诊断',
    })
  },

  createDiscomfort(part: string, level: number): Promise<DiscomfortResult> {
    store.discomforts.push({ part, level, date: todayStr() })
    const method = RELIEF[part][0]
    return delay({
      record_id: `dc_${7000 + store.discomforts.length}`,
      matched_methods: [method],
      reminder: {
        reminder_id: 'r_8001',
        label: `${PART_LABELS[part]}放松 ${method.duration_min} 分钟`,
        due_at: new Date(Date.now() + 3 * 60000).toISOString(),
      },
      alert: null,
      notice: '动作来自固定方法库，按部位与程度匹配，不生成解释',
    })
  },

  createSchedule(items: { type: string; title: string; start: string; end: string }[]): Promise<{ meal_windows: any; dinner_shifted: boolean; shift_reason: string | null }> {
    const hasWorkout = items.some((i) => i.type === 'workout')
    const meal_windows = {
      breakfast: { start: '07:00', end: '07:40' },
      lunch: { start: '11:30', end: '12:20' },
      dinner: hasWorkout ? { start: '17:30', end: '18:20' } : { start: '18:10', end: '18:50' },
    }
    store.schedule = { items, meal_windows, has_workout: hasWorkout }
    return delay({ meal_windows, dinner_shifted: hasWorkout, shift_reason: hasWorkout ? '当日有健身安排，晚餐窗口前移' : null })
  },

  plansToday(): Promise<PlanToday> {
    const s = store.schedule
    const segments: PlanToday['segments'] = []
    const meal_plan: PlanToday['meal_plan'] = []
    if (s) {
      s.items.forEach((i: any) =>
        segments.push({ start: i.start, end: i.end, type: i.type, title: i.title, quiet: ['class', 'exam'].includes(i.type) }),
      )
      ;(['lunch', 'dinner'] as const).forEach((mt) => {
        const w = s.meal_windows[mt]
        segments.push({ start: w.start, end: w.end, type: 'meal', title: mt === 'lunch' ? '午餐' : '晚餐', quiet: false })
        meal_plan.push({
          meal_type: mt,
          suggestion: mt === 'dinner' && s.has_workout ? '健身前吃，份量比平时略少' : '按食堂菜品表搭配一荤一素',
        })
      })
      segments.sort((a, b) => a.start.localeCompare(b.start))
    }
    return delay({ date: todayStr(), segments, meal_plan })
  },

  completeReminder(id: string): Promise<{ reminder_id: string; status: string; streak_days: number; tomorrow_change: string }> {
    const r = store.reminders.find((x) => x.reminder_id === id)
    if (r) r.status = 'done'
    return delay({ reminder_id: id, status: 'done', streak_days: 4, tomorrow_change: '明天的起身提醒间隔不变' })
  },

  skipReminder(id: string): Promise<{ reminder_id: string; status: string; tomorrow_change: string }> {
    const r = store.reminders.find((x) => x.reminder_id === id)
    if (r) r.status = 'skipped'
    return delay({ reminder_id: id, status: 'skipped', tomorrow_change: '明天这条提醒会往后放 10 分钟' })
  },

  profile(): Promise<Profile> {
    return delay(store.profile)
  },

  updateProfile(patch: Partial<Profile>): Promise<Profile> {
    store.profile = { ...store.profile, ...patch, updated_at: new Date().toISOString() }
    return delay(store.profile)
  },

  tomorrow(): Promise<TomorrowAdjustment> {
    const changes = [{ field: 'meal_plan', text: '明天午餐建议维持一荤一素，晚餐窗口仍按前移后的时间' }]
    if (store.mood === 'tired') {
      changes.push({ field: 'tone', text: '今天标记了有点累，明天的卡片与建议会用更轻的语气' })
    }
    return delay({
      date: new Date(Date.now() + 86400000).toISOString().slice(0, 10),
      changes,
      basis: '依据今日实际摄入、不适记录、情绪状态与提醒完成情况',
    })
  },
}
