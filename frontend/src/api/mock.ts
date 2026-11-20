import type {
  DailyCard,
  Dish,
  DiscomfortDictionary,
  DiscomfortResult,
  Hypothesis,
  MealResult,
  MealSummary,
  Mood,
  MoodResult,
  PlanToday,
  Profile,
  RecommendationData,
  RecognizeData,
  ReliefMethod,
  ReliefMethodsData,
  TodayData,
  TomorrowAdjustment,
  WatchConfig,
  WorkoutSetResult,
} from './types'

/* 本地演示数据层。
   后端没起的时候前端也能跑通整条主线；接口字段与《接口文档_健康日常管理》一致，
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
  setCounter: 2000,
}

/* 固定动作库：一个 method_id 永远对应同一个动作与同一套判定规则，
   这是三日验证能成立的前提（变量必须稳定）。 */
const RELIEF: Record<string, ReliefMethod[]> = {
  waist: [
    {
      method_id: 'relief_waist_03', title: '仰卧抱膝',
      reason: '搬东西之后腰容易紧，这个先放松，不用出力',
      steps: ['平躺，双腿屈起', '双手抱膝靠近胸口', '保持 20 秒，缓慢放下'],
      duration_min: 3, category: 'relief', parts: ['腰背'], impact: 'low', space: 'mat',
      visibility: 'checkable', checkable: true, pose_key: 'knee_to_chest',
      demo: 'relief_waist_03', suitable_levels: [1, 2], avoid_when: [],
    },
    {
      method_id: 'relief_waist_01', title: '起身伸展',
      steps: ['站起来，双手扶腰', '缓慢向左右各转 10 秒', '坐下前先活动一下髋部'],
      duration_min: 3, category: 'relief', parts: ['腰背'], impact: 'low', space: 'standing',
      visibility: 'timer_only', checkable: false, pose_key: null, demo: null,
      suitable_levels: [1, 2], avoid_when: [],
    },
  ],
  eye: [
    {
      method_id: 'relief_eye_01', title: '远眺放松',
      steps: ['看向六米外的地方 20 秒', '闭眼转动眼球', '把屏幕亮度调低一档'],
      duration_min: 2, category: 'relief', parts: ['颈肩'], impact: 'low', space: 'standing',
      visibility: 'timer_only', checkable: false, pose_key: null, demo: null,
      suitable_levels: [1, 2, 3], avoid_when: [],
    },
  ],
  neck: [
    {
      method_id: 'relief_neck_01', title: '颈部放松',
      steps: ['下巴微收，后颈拉长', '缓慢左右转头', '肩膀向后绕两圈'],
      duration_min: 3, category: 'relief', parts: ['颈肩'], impact: 'low', space: 'standing',
      visibility: 'timer_only', checkable: false, pose_key: null, demo: null,
      suitable_levels: [1, 2], avoid_when: [],
    },
  ],
  wrist: [
    {
      method_id: 'relief_wrist_01', title: '手腕舒展',
      steps: ['手掌向前推，保持 10 秒', '反方向轻拉手指', '甩手放松'],
      duration_min: 2, category: 'relief', parts: ['上肢'], impact: 'low', space: 'standing',
      visibility: 'timer_only', checkable: false, pose_key: null, demo: null,
      suitable_levels: [1, 2, 3], avoid_when: [],
    },
  ],
  other: [
    {
      method_id: 'relief_general_01', title: '起身走动',
      steps: ['离开座位走一圈', '喝几口水', '深呼吸三次'],
      duration_min: 3, category: 'relief', parts: ['全身'], impact: 'low', space: 'standing',
      visibility: 'timer_only', checkable: false, pose_key: null, demo: null,
      suitable_levels: [1, 2, 3], avoid_when: [],
    },
  ],
}

const ACTIVITY_METHODS: ReliefMethod[] = [
  {
    method_id: 'act_wall_squat', title: '靠墙静蹲', steps: ['背靠墙，脚向前一步', '缓慢下蹲到舒适角度', '保持 30 秒'],
    duration_min: 3, category: 'activity', parts: ['下肢'], impact: 'low', space: 'wall',
    visibility: 'checkable', checkable: true, pose_key: 'wall_squat', demo: null,
    suitable_levels: [1, 2, 3], avoid_when: ['bend'],
  },
  {
    method_id: 'act_cat_cow', title: '猫牛式', steps: ['四点跪姿', '吸气塌腰抬头', '呼气拱背低头'],
    duration_min: 3, category: 'activity', parts: ['腰背'], impact: 'low', space: 'mat',
    visibility: 'checkable', checkable: true, pose_key: 'cat_cow', demo: 'act_cat_cow',
    suitable_levels: [1, 2], avoid_when: [],
  },
  {
    method_id: 'act_walk', title: '走两圈', steps: ['离开座位', '慢慢走两圈', '回来喝口水'],
    duration_min: 3, category: 'activity', parts: ['全身'], impact: 'low', space: 'standing',
    visibility: 'timer_only', checkable: false, pose_key: null, demo: null,
    suitable_levels: [1, 2, 3], avoid_when: [],
  },
  {
    method_id: 'act_plank', title: '平板支撑', steps: ['俯卧，前臂撑地', '髋部与肩保持一条直线', '自然呼吸'],
    duration_min: 3, category: 'activity', parts: ['核心'], impact: 'medium', space: 'mat',
    visibility: 'checkable', checkable: true, pose_key: 'plank', demo: 'act_plank',
    suitable_levels: [1, 2], avoid_when: [],
  },
]

const PART_LABELS: Record<string, string> = { waist: '腰部', eye: '眼部', neck: '颈部', wrist: '手腕', other: '其他' }

const VISIBILITY_LABEL: Record<string, string> = {
  checkable: '能看动作',
  countable: '只计数',
  timer_only: '只计时',
}

function watchFor(type: string): WatchConfig {
  if (type === 'study' || type === 'work') return { mode: 'focus', enabled: false, requires_consent: true }
  if (type === 'workout') return { mode: 'form', enabled: false, requires_consent: true }
  if (type === 'meal') return { mode: 'meal', enabled: false, requires_consent: false }
  return { mode: 'none', enabled: false, requires_consent: false }
}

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
      next_action: {
        type: 'recommendation',
        label: '看看现在适合做什么',
        reason: '按今天的热量、久坐与不适，给 2–3 个能马上做完的选项',
        entry: 'recommendations',
      },
      privacy: {
        tagline: '记录留在本机，建议只是参考',
        scope: '个人情况、饮食与不适记录，以及摄像头画面与姿态原始读数保留在本机；仅菜品确认存疑时使用外部识别，所传内容不含身体信息。',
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
      notice: '状态由本人标记，只用于调整卡片文案与语气，不改提醒规则，不作情绪判断',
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

  mealSummary(): Promise<MealSummary> {
    const by_meal: Record<string, number> = { breakfast: 0, lunch: 0, dinner: 0, snack: 0 }
    store.meals.forEach((m) => { by_meal[m.meal_type] = (by_meal[m.meal_type] ?? 0) + m.subtotal_kcal })
    const total = Object.values(by_meal).reduce((s, v) => s + v, 0)
    const target = store.profile.target_kcal
    const exceededBy = Math.max(total - target, 0)
    const band = exceededBy > 800 ? 'ease_off' : exceededBy >= 200 ? 'moderate' : exceededBy > 0 ? 'light' : 'none'
    return delay({
      date: todayStr(), total_kcal: total, target_kcal: target,
      remaining_kcal: Math.max(target - total, 0), by_meal,
      estimated_ratio: 0.33, exceeded: exceededBy > 0,
      exceeded_by_kcal: exceededBy, intensity_band: band,
      suggestion: exceededBy > 0 ? { type: 'activity', text: '今天摄入比目标多一些，饭后走一会儿。' } : null,
    } as MealSummary)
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

  createDiscomfort(
    part: string,
    level: number,
    context?: { trigger?: string; scene?: string },
  ): Promise<DiscomfortResult> {
    store.discomforts.push({ part, level, date: todayStr() })
    const pool = RELIEF[part] ?? RELIEF.other
    const method: ReliefMethod = { ...pool[0] }
    // 表达层只依据结构化三元组改写 reason；自述原文不进请求。
    if (context?.trigger === 'carrying') {
      method.reason = '搬东西之后腰容易紧，这个先放松，不用出力'
    } else if (!method.reason) {
      method.reason = `${PART_LABELS[part]}记了一次，先做个不用出力的`
    }
    return delay({
      record_id: `dc_${7000 + store.discomforts.length}`,
      matched_methods: [method],
      reminder: {
        reminder_id: 'r_8001',
        label: `${PART_LABELS[part]}放松 ${method.duration_min} 分钟`,
        due_at: new Date(Date.now() + 3 * 60000).toISOString(),
      },
      alert: null,
      activity_entry: {
        label: '想活动一下？',
        hint: '三分钟，不弯腰的',
        filters: { part, avoid: ['bend', 'jump'] },
      },
      notice: '动作来自固定方法库，表达层只负责挑选与措辞；不生成新动作，不解释病因',
    })
  },

  reliefMethods(params: { part?: string; category?: string; exclude?: string } = {}): Promise<ReliefMethodsData> {
    let items: ReliefMethod[] = params.category === 'activity'
      ? [...ACTIVITY_METHODS]
      : Object.values(RELIEF).flat().concat(ACTIVITY_METHODS)
    if (params.part) {
      const label = PART_LABELS[params.part]
      items = items.filter((m) => m.parts?.some((p) => p.includes(label?.replace('部', '') ?? '@@')) || m.parts?.includes('全身'))
    }
    if (params.exclude) {
      const excluded = params.exclude.split(',')
      items = items.filter((m) => !excluded.includes(m.method_id))
    }
    return delay({ items, total: items.length })
  },

  recommendations(part?: string): Promise<RecommendationData> {
    const filters = ['after_22_not_high_impact']
    if (part) filters.unshift(part, 'avoid_bend')
    const candidates = part
      ? ACTIVITY_METHODS.filter((m) => !m.avoid_when?.includes('bend') && m.impact === 'low').slice(0, 3)
      : ACTIVITY_METHODS.slice(0, 3)
    return delay({
      date: todayStr(),
      intensity_band: 'moderate',
      sedentary_minutes: 95,
      filters_applied: filters,
      options: candidates.map((m, i) => ({
        option_id: `op_0${i + 1}`,
        method_id: m.method_id,
        label: `${m.title} ${m.duration_min} 分钟`,
        duration_min: m.duration_min,
        visibility: m.visibility ?? 'timer_only',
        camera_required: (m.visibility ?? 'timer_only') !== 'timer_only',
        impact: m.impact ?? 'low',
        reason: m.visibility === 'timer_only' ? '不想开摄像头就选这个，只计时' : `坐了 95 分钟，先动一动，${VISIBILITY_LABEL[m.visibility ?? 'timer_only']}`,
      })),
      notice: '挑一个再做；不开摄像头也能完成，功能不缺失。',
    })
  },

  submitWorkoutSet(payload: {
    pose_key: string
    duration_sec: number
    tags?: string[]
    confidence: number
    simulated?: boolean
  }): Promise<WorkoutSetResult> {
    store.setCounter += 1
    const unclear = payload.confidence < 0.6
    const tags = unclear ? [] : payload.tags ?? []
    return delay({
      set_id: `st_${store.setCounter}`,
      pose_key: payload.pose_key,
      unclear,
      summary: unclear
        ? '这一组没看清'
        : `这一组 ${payload.duration_sec} 秒${tags.length ? `，记下 ${tags.join('、')}` : '，动作保持得不错'}。`,
      tags,
      hypothesis_link: unclear ? null : { category: 'action', variable: tags[0] ?? payload.pose_key },
    })
  },

  createSchedule(items: { type: string; title: string; start: string; end: string; routine?: any }[]): Promise<{ meal_windows: any; dinner_shifted: boolean; shift_reason: string | null }> {
    const hasWorkout = items.some((i) => i.type === 'workout')
    const meal_windows = {
      breakfast: { start: '07:00', end: '07:40' },
      lunch: { start: '11:30', end: '12:20' },
      dinner: hasWorkout ? { start: '17:30', end: '18:20' } : { start: '18:10', end: '18:50' },
    }
    store.schedule = { items, meal_windows, has_workout: hasWorkout }
    return delay({ meal_windows, dinner_shifted: hasWorkout, shift_reason: hasWorkout ? '当日有身体活动时段，晚餐窗口前移' : null })
  },

  plansToday(): Promise<PlanToday> {
    const s = store.schedule
    const segments: PlanToday['segments'] = []
    const meal_plan: PlanToday['meal_plan'] = []
    if (s) {
      s.items.forEach((i: any, idx: number) =>
        segments.push({
          segment_id: `sg_${String(idx + 1).padStart(2, '0')}`,
          start: i.start, end: i.end, type: i.type, title: i.title,
          quiet: ['class', 'exam'].includes(i.type),
          watch: watchFor(i.type),
          ...(i.type === 'workout'
            ? { workout_id: 'wo_9001', routine: i.routine ?? [{ pose_key: 'plank', sets: 3, target_sec: 40 }] }
            : {}),
        }),
      )
      ;(['lunch', 'dinner'] as const).forEach((mt, idx) => {
        const w = s.meal_windows[mt]
        segments.push({
          segment_id: `sg_${String(s.items.length + idx + 1).padStart(2, '0')}`,
          start: w.start, end: w.end, type: 'meal', title: mt === 'lunch' ? '午餐' : '晚餐',
          quiet: false, watch: watchFor('meal'),
        })
        meal_plan.push({
          meal_type: mt,
          suggestion: mt === 'dinner' && s.has_workout ? '身体活动前吃，份量比平时略少' : '按食堂菜品表搭配一荤一素',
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
    const hypothesis: Hypothesis = {
      hypothesis_id: 'hy_4001',
      category: 'action',
      variable: 'hip_sag',
      statement: '腰酸更可能与平板支撑塌腰有关',
      start_date: todayStr(),
      day_index: 1,
      days_total: 3,
      status: 'observing',
      next_candidate: 'behavior',
    }
    return delay({
      date: new Date(Date.now() + 86400000).toISOString().slice(0, 10),
      changes: [
        { field: 'action_form', text: '因为今天三组平板支撑都有髋部下沉，明天三组都撑直线，别的不用改。' },
      ],
      hypothesis,
      basis: '依据今日摄入分档、久坐档位、不适部位与动作组判定结果；一次只保留一个待验证变量',
    })
  },
}
