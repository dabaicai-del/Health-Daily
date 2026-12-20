import { BEHAVIOR_LABEL } from '../behaviors'
import { businessDayAfter, businessDayOf, businessToday } from '../businessDay'
import type {
  AdoptResult,
  AiRecognizeResult,
  AiStatus,
  AnomalyContext,
  AnomalyDictionary,
  AnomalyResult,
  AvatarState,
  BehaviorCode,
  CareAction,
  CareActionsData,
  AnomalyNote,
  CareAdvice,
  ClearRecordsResult,
  CompleteResult,
  ConfirmResult,
  DecorateResult,
  DetectedEvent,
  EdgeMetricsSnapshot,
  HatchResult,
  ImagegenStatus,
  MediaSourcesData,
  Pet,
  PetLine,
  PlanToday,
  RecommendData,
  RemoveSourceResult,
  ScheduleItem,
  ScheduleResult,
  SkipResult,
  SourceKind,
  TaskPlan,
  Task,
  TodayData,
  TomorrowAdjustment,
} from './types'

/* 本地演示数据层。字段与《接口文档_宠物照护助手》一致，
   接真后端时把 VITE_USE_MOCK 设为 false，页面代码不用改。 */

export class MockApiError extends Error {
  code: number
  data: unknown

  constructor(code: number, message: string, data?: unknown) {
    super(message)
    this.code = code
    this.data = data
  }
}

// 与后端统一按 UTC+8 作为业务日期口径（时间戳仍以 UTC ISO 存储）。
const todayStr = businessToday
const dayOf = businessDayOf
const delay = <T>(data: T, ms = 160): Promise<T> => new Promise((resolve) => setTimeout(() => resolve(data), ms))
const isoAfter = (minutes: number) => new Date(Date.now() + minutes * 60000).toISOString()
const TASK_WINDOWS: Record<string, string> = {
  now: '现在',
  soon: '30 分钟内',
  later: '2 小时内',
  tonight: '今晚',
  bedtime: '睡前',
  tomorrow_morning: '明早',
}
const WINDOW_MINUTES: Record<string, number> = { now: 5, soon: 30, later: 120 }
const clockOf = (iso: string) => {
  const date = new Date(iso)
  return Number.isNaN(date.getTime())
    ? '时间未知'
    : date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
}

const CARE_ACTIONS: CareAction[] = [
  {
    action_id: 'care_water_refresh', title: '换一碗新鲜水', category: 'hydrate',
    steps: ['倒掉旧水并清洗水碗', '倒入常温新鲜饮水', '把水碗放回原位'],
    duration_min: 2, points: 10, species: ['cat', 'dog'], checkable: false, tags: ['饮水'],
  },
  {
    action_id: 'care_feed', title: '按量喂食', category: 'feed',
    steps: ['按平时份量取粮', '确认食盆干净', '记录本次喂食时间'],
    duration_min: 3, points: 10, species: ['cat', 'dog'], checkable: false, tags: ['进食'],
  },
  {
    action_id: 'care_play', title: '陪玩十分钟', category: 'play',
    steps: ['取出常用的逗猫棒或玩具', '连续互动十分钟', '结束时让宠物平静下来'],
    duration_min: 10, points: 18, species: ['cat', 'dog'], checkable: false, tags: ['情绪', '活动'],
  },
  {
    action_id: 'care_groom', title: '梳理毛发', category: 'groom',
    steps: ['从上到下顺着毛发生长方向梳', '遇到打结处放慢动作', '结束后清理掉落的毛'],
    duration_min: 5, points: 12, species: ['cat', 'dog'], checkable: false, tags: ['清洁'],
  },
  {
    action_id: 'care_litter', title: '清理猫砂盆', category: 'litter',
    steps: ['铲除结块', '补充猫砂至原有厚度', '确认盆内无异味'],
    duration_min: 4, points: 12, species: ['cat'], checkable: false, tags: ['清洁'],
  },
  {
    action_id: 'care_window_check', title: '检查阳台与窗台', category: 'safety',
    steps: ['确认窗户已关好', '收起窗台边可被叼咬的物品', '检查阳台地面无异物'],
    duration_min: 3, points: 15, species: ['cat', 'dog'], checkable: false, tags: ['安全'],
  },
  {
    action_id: 'care_rest', title: '留出安静休息区', category: 'rest',
    steps: ['把窝移到远离门口的位置', '降低环境噪音', '不要主动打扰'],
    duration_min: 3, points: 10, species: ['cat', 'dog'], checkable: false, tags: ['休息'],
  },
  {
    action_id: 'care_observe', title: '观察十分钟并记录', category: 'rest',
    steps: ['在远处不打扰地观察', '记下活动量与进食饮水变化', '与昨日同一时段对比'],
    duration_min: 10, points: 14, species: ['cat', 'dog'], checkable: false, tags: ['观察'],
  },
]

const BEHAVIOR_TO_ACTIONS: Record<BehaviorCode, string[]> = {
  drinking: ['care_water_refresh'],
  eating: ['care_feed'],
  active: ['care_play'],
  grooming: [],
  resting: [],
  low_activity: ['care_play', 'care_observe'],
  scratching: ['care_groom', 'care_observe'],
  near_hazard: ['care_window_check'],
  vomiting: ['care_observe'],
  unknown: [],
}

const BEHAVIOR_REASON: Record<BehaviorCode, string> = {
  drinking: '在水碗区域停留 12 秒，头部接近碗口',
  eating: '在食盆区域停留超过 15 秒',
  active: '连续运动强度高于个人基线',
  grooming: '实验模型观察到舔毛样动作，尚未验证为照护事件',
  resting: '实验模型观察到休息样姿态，尚未验证为照护事件',
  low_activity: '连续 6 小时位移低于个人基线',
  scratching: '同一部位短时重复动作达到阈值',
  near_hazard: '越过阳台或窗台的虚拟警戒线',
  vomiting: '出现疑似呕吐姿态，需主人复核',
  unknown: '证据不足，未生成照护任务',
}

const SOURCES: MediaSourcesData = {
  active_source: 'camera',
  items: [
    { source: 'camera', label: '本机 / 手机摄像头', availability: 'available', note: '浏览器授权后按需抓取单帧' },
    { source: 'dji', label: '大疆 UVC 摄像头', availability: 'available', note: '支持 Webcam 模式的设备按普通摄像头接入' },
    { source: 'rtsp', label: '网络监控摄像头', availability: 'available', note: '需使用桌面版；浏览器版会给出降级提示' },
    { source: 'video', label: '本地视频文件', availability: 'available', note: '用于开发与回放，不接入实时画面' },
    { source: 'simulated', label: '模拟事件', availability: 'available', note: '脚本生成事件，界面标注「演示数据」' },
  ],
}

const store: {
  pet: Pet
  avatar: AvatarState
  activeSource: SourceKind
  disabledSources: SourceKind[]
  events: DetectedEvent[]
  tasks: Task[]
  anomalies: { behavior_code: BehaviorCode; level: number; date: string }[]
  schedule: ScheduleItem[] | null
  purchasedDecorations: string[]
  lifetimePoints: number
  eventCounter: number
  taskCounter: number
} = {
  pet: {
    pet_id: 'pet_demo', name: '团子', species: 'cat', breed: '中华田园猫',
    age_years: 3, weight_kg: 4.2, neutered: true, avatar_style: 'cat_orange',
    created_at: new Date().toISOString(), updated_at: new Date().toISOString(),
  },
  avatar: {
    state: 'idle', state_label: '安静', affection: 62, points: 180, level: 4,
    decorations: [],
    available_decorations: [
      { item_id: 'scarf_red', label: '红色围巾', cost: 0, owned: true, equipped: false },
      { item_id: 'hat_wool', label: '毛线帽', cost: 60, owned: false, equipped: false },
      { item_id: 'bell_gold', label: '小铜铃', cost: 90, owned: false, equipped: false },
      { item_id: 'mat_window', label: '窗边小垫', cost: 120, owned: false, equipped: false },
    ],
    last_change: null, simulated: true, updated_at: new Date().toISOString(),
  },
  activeSource: 'dji',
  disabledSources: [],
  events: [],
  tasks: [],
  anomalies: [],
  schedule: null,
  purchasedDecorations: [],
  // 等级按累计获得积分换算，装扮消费不降级。
  lifetimePoints: 180,
  eventCounter: 5000,
  taskCounter: 6000,
}

// 初始快照，供演示重置
const INITIAL_STORE = JSON.parse(JSON.stringify(store)) as typeof store

const actionById = (id: string) => CARE_ACTIONS.find((a) => a.action_id === id) ?? CARE_ACTIONS[0]

function makeTask(actionId: string, reason: string, eventId: string | null, bucket: DetectedEvent['bucket'], detail = '', window = ''): Task {
  const action = actionById(actionId)
  store.taskCounter += 1
  const dueMinutes = window && WINDOW_MINUTES[window] ? WINDOW_MINUTES[window] : bucket === 'alert' ? 5 : 120
  return {
    task_id: `tk_${store.taskCounter}`,
    action_id: actionId,
    label: action.title,
    reason,
    detail,
    window,
    window_label: TASK_WINDOWS[window] ?? '',
    source_event_id: eventId,
    visibility: action.checkable ? 'checkable' : 'timer_only',
    duration_min: action.duration_min,
    points: action.points,
    status: 'pending',
    due_at: isoAfter(dueMinutes),
    created_at: isoAfter(0),
    simulated: true,
  }
}

function todayTasks() {
  return store.tasks.filter((t) => t.status === 'pending' && dayOf(t.created_at) === todayStr())
}

function syncAvatar(task: Task, affectionDelta: number, pointsDelta: number) {
  store.avatar.affection = Math.max(0, Math.min(100, store.avatar.affection + affectionDelta))
  store.avatar.points += pointsDelta
  store.lifetimePoints += Math.max(0, pointsDelta)
  store.avatar.level = Math.floor((store.lifetimePoints + 60) / 60)
  store.avatar.last_change = {
    affection_delta: affectionDelta,
    points_delta: pointsDelta,
    basis: `任务「${task.label}」完成，来源：${task.reason}`,
    task_id: task.task_id,
  }
  store.avatar.updated_at = new Date().toISOString()
}

export const mockApi = {
  today(): Promise<TodayData> {
    return delay({
      date: todayStr(),
      headline: `${store.pet.name}今天有 ${todayTasks().length} 件照护待办`,
      pet: {
        pet_id: store.pet.pet_id,
        name: store.pet.name,
        species: store.pet.species,
        avatar_style: store.pet.avatar_style,
      },
      avatar: { ...store.avatar },
      event_count: store.events.filter((e) => dayOf(e.detected_at) === todayStr()).length,
      pending_tasks: todayTasks(),
      resolved_actions: {
        done: [...new Set(store.tasks.filter((t) => t.status === 'done' && dayOf(t.created_at) === todayStr()).map((t) => t.action_id))],
        skipped: [...new Set(store.tasks.filter((t) => t.status === 'skipped' && dayOf(t.created_at) === todayStr()).map((t) => t.action_id))],
      },
      alert: null,
      next_action: {
        label: '看看现在适合做什么',
        reason: '按今天的事件与异常记录，给 2–3 个能马上做完的照护动作',
        entry: 'tasks' as const,
      },
      privacy: {
        tagline: '画面留在本机，事件才上传',
        scope: '摄像头画面、视频文件与本机缩略图不进入接口；服务端只保存行为码、分档、置信度与依据文本。主人可在「宠物」页删除本机记录，档案与积分不受影响。',
        disclaimer: '系统只提供照护建议与观察提示，不构成诊断或治疗依据；宠物持续异常请及时联系兽医。演示数据不代表真实检测结果。',
      },
    })
  },

  pet(): Promise<Pet> {
    return delay({ ...store.pet })
  },

  updatePet(patch: Partial<Pet>): Promise<Pet> {
    store.pet = { ...store.pet, ...patch, pet_id: store.pet.pet_id, updated_at: new Date().toISOString() }
    return delay({ ...store.pet })
  },

  avatar(): Promise<AvatarState> {
    return delay({ ...store.avatar })
  },

  decorate(itemId: string, equipped: boolean): Promise<DecorateResult> {
    const item = store.avatar.available_decorations.find((d) => d.item_id === itemId)
    if (!item) throw new MockApiError(4001, '找不到该装扮道具')
    const avatar = store.avatar
    let pointsSpent = 0
    if (equipped && !item.owned) {
      if (avatar.points < item.cost) throw new MockApiError(4001, '积分不足，先完成照护任务')
      // 首次购买：扣分并记为已拥有，之后穿戴免费；等级不因消费下降。
      pointsSpent = item.cost
      avatar.points -= item.cost
      item.owned = true
      store.purchasedDecorations.push(itemId)
      avatar.last_change = {
        affection_delta: 0, points_delta: -pointsSpent,
        basis: `兑换装扮「${item.label}」`, task_id: '',
      }
    }
    item.equipped = equipped
    avatar.decorations = avatar.available_decorations.filter((d) => d.equipped).map((d) => d.item_id)
    avatar.updated_at = new Date().toISOString()
    return delay({ ...avatar, points_spent: pointsSpent })
  },

  imagegenStatus(): Promise<ImagegenStatus> {
    return delay({
      active: 'demo',
      zhipu: false,
      zhipu_model: '',
      ark: false,
      ark_model: '',
      jimeng: false,
      wanxiang: false,
      degraded: true,
      free: false,
      notice: '当前为示例模式，使用内置示例形象展示换装效果；正式服务可根据真实照片生成专属形象。',
    })
  },

  hatchAvatar(_photos: string[], _species: 'cat' | 'dog', label = '照片专属形象'): Promise<HatchResult> {
    // 本地演示没有图生图服务，返回内置切片前缀，完整走通换皮链路
    store.pet.avatar_skin_prefix = 'pokemon-calico'
    store.pet.updated_at = new Date().toISOString()
    return delay({
      skin: { prefix: 'pokemon-calico', label },
      provider: 'demo',
      degraded: true,
      notice: '当前为示例模式，已用内置示例形象展示换装效果。',
    }, 900)
  },

  aiStatus(): Promise<AiStatus> {
    return delay({
      active: 'demo',
      ark: false,
      qwen: false,
      degraded: true,
      vision: false,
      vision_kind: 'none',
      supported_behaviors: [],
      disabled_behaviors: ['drinking', 'eating', 'active', 'low_activity', 'scratching', 'near_hazard', 'vomiting'],
      abstain_behaviors: ['unknown'],
      capabilities: ['care_advice'],
      notice: '当前为演示模式，暂不支持画面识别；示例规则不会分析上传画面。',
      recognition_notice: '当前为演示模式，暂不支持画面识别；示例规则不会分析上传画面。',
    })
  },

  aiRecognize(_frame: string | null, _species: 'cat' | 'dog', _hint?: BehaviorCode): Promise<AiRecognizeResult> {
    throw new MockApiError(4101, '当前为演示模式，暂不支持画面识别。请使用下方手动记录入口，或完成服务配置后重试。', {
      reason: 'vision_unavailable',
    })
  },

  careAdvice(): Promise<CareAdvice> {
    const observations = store.events.slice(-4).map((event) =>
      `${clockOf(event.detected_at)} ${BEHAVIOR_LABEL[event.behavior_code]}${event.simulated ? '（演示）' : ''}`,
    )
    return delay({
      headline: `${store.pet.name}今天有 ${todayTasks().length} 件照护待办`,
      observations: observations.length ? observations : ['今天还没有可确认的行为记录'],
      missing: observations.length
        ? ['饮水、活动减少等行为尚未自动覆盖，不能只凭没有记录下判断']
        : ['今天还没有有效观察记录'],
      advice: todayTasks().length ? '先完成排在最上面的那件照护任务，做完再看它的状态变化。' : '今天没有待办，可以继续留意它的日常。',
      note: '今天记录的每一件事都写明了依据，形象的变化也有据可查。没有异常就照常陪它，一次只调整一处，继续观察就好。',
      model: 'rules',
      provider: 'demo',
      degraded: true,
      notice: '当前展示示例手记；正式服务会根据今日数据生成个性化内容。',
    })
  },

  anomalyNote(): Promise<AnomalyNote> {
    const records = store.anomalies
    let trend = '最近还没有异常记录'
    let note = '继续按现在的照护节奏走，每天收口一处就够。'
    let advice = '保持日常观察，不必额外增加动作。'
    if (records.length > 0) {
      const days = new Set(records.map((a) => a.date))
      const counts = new Map<BehaviorCode, number>()
      records.forEach((a) => counts.set(a.behavior_code, (counts.get(a.behavior_code) ?? 0) + 1))
      const top = [...counts.entries()].sort((x, y) => y[1] - x[1])[0][0]
      trend = `最近记录 ${records.length} 条异常，涉及 ${days.size} 天，${BEHAVIOR_LABEL[top]}最多`
      note = records.length < 2
        ? '记录还少，先继续观察，一次只调整一处。'
        : '记录已按日期归档，可对照回顾；系统不作病因判断。'
      advice = '先做观察与陪伴，程度重或连续多天再联系兽医。'
    }
    return delay({
      trend,
      note,
      advice,
      model: 'rules',
      provider: 'demo',
      degraded: true,
      notice: '当前展示示例趋势说明；正式服务会结合记录生成更完整的趋势说明。',
    })
  },

  petLine(): Promise<PetLine> {
    const fallback: Record<string, [string, PetLine['mood']]> = {
      idle: ['我在窗边趴一会儿，你忙你的。', 'calm'],
      eating: ['水碗刚换过，我正吃着呢。', 'happy'],
      sleeping: ['光线刚好，我先睡一小会儿。', 'calm'],
      playing: ['刚活动完一圈，还想再玩会儿。', 'expect'],
      alert: ['外面有点动静，我盯一会儿就回来。', 'wait'],
      abnormal: ['我今天动静少了些，你回来多看我两眼。', 'wait'],
    }
    const [line, mood] = fallback[store.avatar.state] ?? fallback.idle
    return delay({
      line,
      mood,
      model: 'rules',
      provider: 'demo',
      degraded: true,
      notice: '当前展示示例台词；正式服务会根据当日状态生成。',
    })
  },

  taskPlan(): Promise<TaskPlan> {
    const recent = store.events[0]
    const ids: string[] = []
    if (recent) {
      for (const id of BEHAVIOR_TO_ACTIONS[recent.behavior_code]) {
        if (!ids.includes(id)) ids.push(id)
      }
    }
    for (const fallback of ['care_water_refresh', 'care_play', 'care_groom']) {
      if (ids.length >= 3) break
      if (!ids.includes(fallback)) ids.push(fallback)
    }
    const items = ids.slice(0, 3).map((id, i) => {
      const action = actionById(id)
      const related = store.events.find((event) => BEHAVIOR_TO_ACTIONS[event.behavior_code].includes(id))
      const evidence = store.events
        .filter((event) => BEHAVIOR_TO_ACTIONS[event.behavior_code].includes(id))
        .slice(0, 2)
        .map((event) => `${clockOf(event.detected_at)} ${BEHAVIOR_LABEL[event.behavior_code]}${event.simulated ? '（演示）' : ''}`)
      return {
        action_id: id,
        title: action.title,
        reason: related ? `今天记录了「${BEHAVIOR_LABEL[related.behavior_code]}」，先安排这项照护` : '今天没有新的可确认记录，先做基础照护',
        detail: action.steps.slice(0, 2).join('；').slice(0, 90),
        evidence,
        window: 'later',
        window_label: TASK_WINDOWS.later,
        duration_min: action.duration_min,
        points: action.points,
        priority: i + 1,
        source: 'rules' as const,
      }
    })
    return delay({
      items,
      degraded: true,
      provider: 'demo',
      notice: '当前为示例任务；正式服务会根据事件生成照护建议。',
    })
  },

  adoptTaskPlan(actionId: string, reason?: string, detail?: string, window?: string): Promise<AdoptResult> {
    const existing = todayTasks().find((t) => t.action_id === actionId)
    if (existing) return delay({ task: existing, reused: true })
    // 今天做过的动作不再重复建单，与真后端保持一致的积分口径。
    const done = store.tasks.find(
      (t) => t.action_id === actionId && t.status === 'done' && dayOf(t.created_at) === todayStr(),
    )
    if (done) return delay({ task: done, reused: true })
    // 略过同理：再点一次不该复活成新的待办，否则同一天会攒出多条记录。
    const skipped = store.tasks.find(
      (t) => t.action_id === actionId && t.status === 'skipped' && dayOf(t.created_at) === todayStr(),
    )
    if (skipped) return delay({ task: skipped, reused: true })
    const task = makeTask(actionId, (reason ?? '').slice(0, 60) || '今日照护', null, 'watch', (detail ?? '').slice(0, 120), (window ?? '').slice(0, 30))
    store.tasks.push(task)
    return delay({ task, reused: false })
  },

  mediaSources(): Promise<MediaSourcesData> {
    return delay({
      items: SOURCES.items.filter((s) => !store.disabledSources.includes(s.source)),
      active_source: store.activeSource,
    })
  },

  setMediaSource(source: SourceKind): Promise<{ source: SourceKind; note: string }> {
    if (store.disabledSources.includes(source)) throw new MockApiError(4001, '这个来源已停用')
    store.activeSource = source
    const note = SOURCES.items.find((s) => s.source === source)?.note ?? ''
    return delay({ source, note })
  },

  removeMediaSource(source: SourceKind): Promise<RemoveSourceResult> {
    if (source === 'simulated') throw new MockApiError(4001, '模拟来源不能停用')
    if (!store.disabledSources.includes(source)) store.disabledSources.push(source)
    if (store.activeSource === source) store.activeSource = 'simulated'
    return delay({
      source,
      items: SOURCES.items.filter((s) => !store.disabledSources.includes(s.source)),
      active_source: store.activeSource,
    })
  },

  detectEvent(hint?: BehaviorCode): Promise<DetectedEvent> {
    const sequence: BehaviorCode[] = ['drinking', 'low_activity', 'near_hazard', 'eating']
    const behavior = hint ?? sequence[store.eventCounter % sequence.length]
    store.eventCounter += 1
    if (behavior === 'unknown') {
      throw new MockApiError(4100, '证据不足，未生成照护任务', { reason: 'low_confidence', candidates: [] })
    }
    const bucket: DetectedEvent['bucket'] =
      behavior === 'near_hazard' || behavior === 'vomiting' ? 'alert' : 'watch'
    const event: DetectedEvent = {
      event_id: `ev_${store.eventCounter}`,
      behavior_code: behavior,
      confidence: bucket === 'alert' ? 0.78 : 0.86,
      bucket,
      reason: `${BEHAVIOR_LABEL[behavior]}：${BEHAVIOR_REASON[behavior]}`,
      evidence_ref: `frame_${store.eventCounter}`,
      source: store.activeSource,
      simulated: true,
      detected_at: new Date().toISOString(),
      suggested_action_ids: BEHAVIOR_TO_ACTIONS[behavior],
    }
    store.events.unshift(event)
    return delay(event)
  },

  eventsToday(): Promise<{ date: string; items: DetectedEvent[] }> {
    return delay({ date: todayStr(), items: store.events.filter((e) => dayOf(e.detected_at) === todayStr()) })
  },

  qualityInsights(): Promise<import('./types').QualityInsights> {
    const reviewed = store.events.filter((e) => e.reviewed)
    const corrected = reviewed.filter((e) => e.corrected_behavior)
    const accuracy = reviewed.length ? (reviewed.length - corrected.length) / reviewed.length : null
    const correctionPairs = corrected.reduce<Record<string, number>>((pairs, event) => {
      const key = `${event.original_behavior_code ?? event.behavior_code}->${event.corrected_behavior}`
      pairs[key] = (pairs[key] ?? 0) + 1
      return pairs
    }, {})
    const linkedEventIds = new Set(store.tasks.map((task) => task.source_event_id).filter(Boolean))
    return delay({
      sample_size: store.events.length,
      reviewed_count: reviewed.length,
      corrected_count: corrected.length,
      correction_pairs: correctionPairs,
      reliable_count: store.events.filter((e) => e.confidence >= 0.5).length,
      ai_sample_size: store.events.filter((e) => e.ai_generated).length,
      simulated_sample_size: store.events.filter((e) => !e.ai_generated).length,
      calibrated_accuracy: accuracy,
      correction_rate: reviewed.length ? corrected.length / reviewed.length : null,
      average_confidence: (() => {
        const aiEvents = store.events.filter((e) => e.ai_generated)
        return aiEvents.length ? aiEvents.reduce((s, e) => s + e.confidence, 0) / aiEvents.length : null
      })(),
      accuracy_label: '主人复核代理准确率',
      notice: '准确率以主人复核结果为代理，不等同于医学或实验室准确率；样本越多越有参考价值。',
      comparison: {
        camera_only: { label: '普通摄像头', actionable_events: 0, traceability: 0, description: '提供画面与回放，不把行为整理成可执行任务。' },
        pawnews: { label: '微光·独白', actionable_events: store.events.filter((e) => linkedEventIds.has(e.event_id)).length, traceability: linkedEventIds.size ? 1 : 0, description: '事件带依据、可被主人纠正，并能回溯到照护任务。' },
      },
    })
  },

  /**
   * 演示模式没有观测行，片段列表必然是空的。
   * 照实返回空 + 说明，不编几段假片段 —— 那样最容易被当成"时序能力已验证"。
   */
  episodes(): Promise<import('./types').EpisodesData> {
    return delay({
      date: new Date().toISOString().slice(0, 10),
      items: [],
      observations: 0,
      notice: '当前没有可显示的观察片段；连接摄像头并开启观察后，这里会显示分析结果。',
    })
  },

  confirmEvent(
    eventId: string,
    actionId: string,
    correctedBehavior?: BehaviorCode,
  ): Promise<ConfirmResult> {
    const event = store.events.find((e) => e.event_id === eventId)
    if (!event) throw new Error('未找到该识别记录')
    if (correctedBehavior) {
      event.behavior_code = correctedBehavior
      event.corrected_behavior = correctedBehavior
      event.suggested_action_ids = BEHAVIOR_TO_ACTIONS[correctedBehavior]
    }
    event.reviewed = true
    event.reviewed_at = new Date().toISOString()
    const existing = store.tasks.find((t) => t.source_event_id === eventId)
    if (existing) return delay({ task: existing, avatar: { ...store.avatar }, reused: true })
    const action = actionById(actionId)
    const task = makeTask(
      action.action_id,
      `来自「${BEHAVIOR_LABEL[event.behavior_code]}」事件：${event.reason}${correctedBehavior ? '（主人已纠正行为判定）' : ''}`,
      event.event_id,
      event.bucket,
    )
    store.tasks.unshift(task)
    return delay({ task, avatar: { ...store.avatar } })
  },

  recommend(): Promise<RecommendData> {
    // 候选预览：不入状态、不消耗任务计数器，确认时才生成正式任务。
    const reason = '按今日事件与异常记录排序生成，没有对应事件时作为常规照护选项'
    const options = [CARE_ACTIONS[2], CARE_ACTIONS[0], CARE_ACTIONS[7]].map((a, i) => ({
      task_id: `tk_preview_${String(i + 1).padStart(2, '0')}`,
      action_id: a.action_id,
      label: a.title,
      reason,
      source_event_id: null,
      visibility: a.checkable ? ('checkable' as const) : ('timer_only' as const),
      duration_min: a.duration_min,
      points: a.points,
      status: 'pending' as const,
      due_at: isoAfter(120),
      created_at: isoAfter(0),
      simulated: true,
    }))
    return delay({
      date: todayStr(),
      basis: '先按事件分档过滤，再按照护动作时长与未完成情况排序；推荐在前，执行在后。',
      options,
    })
  },

  completeTask(taskId: string): Promise<CompleteResult> {
    const task = store.tasks.find((t) => t.task_id === taskId)
    if (!task) throw new Error('找不到该任务')
    if (task.status !== 'pending') throw new Error('该任务已结算，不能重复领取积分')
    const alertSource = store.events.some((e) => e.event_id === task.source_event_id && e.bucket === 'alert')
    const affectionDelta = alertSource ? 5 : 3
    task.status = 'done'
    syncAvatar(task, affectionDelta, task.points)
    return delay({
      task_id: taskId,
      status: task.status,
      affection_delta: affectionDelta,
      points_delta: task.points,
      avatar: { ...store.avatar },
      verification_link: { category: 'action', variable: task.action_id },
    })
  },

  skipTask(taskId: string): Promise<SkipResult> {
    const task = store.tasks.find((t) => t.task_id === taskId)
    if (!task) throw new Error('找不到该任务')
    if (task.status !== 'pending') throw new Error('该任务已结算，不能重复略过')
    task.status = 'skipped'
    return delay({
      task_id: taskId,
      status: task.status,
      tomorrow_change: '这条任务已略过，明日的同类提醒会往后放',
    })
  },

  careActions(params: { category?: string; species?: string; exclude?: string } = {}): Promise<CareActionsData> {
    let items = [...CARE_ACTIONS]
    if (params.category) items = items.filter((a) => a.category === params.category)
    if (params.species) items = items.filter((a) => a.species.includes(params.species as Pet['species']))
    if (params.exclude) {
      const excluded = params.exclude.split(',')
      items = items.filter((a) => !excluded.includes(a.action_id))
    }
    return delay({ items, total: items.length })
  },

  anomalyDictionary(): Promise<AnomalyDictionary> {
    return delay({
      behaviors: [
        { code: 'scratching', label: '频繁挠抓' },
        { code: 'near_hazard', label: '靠近危险区' },
        { code: 'vomiting', label: '疑似呕吐' },
      ],
      levels: [
        { code: 1, label: '轻微', hint: '偶尔出现，暂不影响进食与活动' },
        { code: 2, label: '中等', hint: '一天内多次出现，值得关注' },
        { code: 3, label: '明显', hint: '持续出现或影响正常活动' },
      ],
      notice: '仅提供通用照护建议与观察提示，不作诊断，不涉及用药。',
    })
  },

  createAnomaly(
    behaviorCode: BehaviorCode,
    level: number,
    context?: AnomalyContext,
  ): Promise<AnomalyResult> {
    if (!['scratching', 'near_hazard', 'vomiting'].includes(behaviorCode)) {
      throw new MockApiError(4001, 'behavior_code 取值不合法')
    }
    if (![1, 2, 3].includes(level)) {
      throw new MockApiError(4001, 'level 取值应为 1 / 2 / 3')
    }
    store.anomalies.push({ behavior_code: behaviorCode, level, date: todayStr() })
    const actions = behaviorCode === 'vomiting'
      ? [actionById('care_observe')]
      : behaviorCode === 'low_activity'
        ? [actionById('care_play'), actionById('care_observe')]
        : [actionById('care_groom'), actionById('care_observe')]
    const sameDays = new Set(
      store.anomalies.filter((a) => a.behavior_code === behaviorCode && a.level >= level).map((a) => a.date),
    )
    const alert = level >= 3 || sameDays.size >= 3
      ? {
          type: 'seek_vet',
          text: `${BEHAVIOR_LABEL[behaviorCode]}已连续 ${sameDays.size} 天记录且没有缓解，建议联系兽医。`,
          reason: `连续 ${sameDays.size} 天同行为、程度未下降，或单次程度为明显`,
        }
      : null
    return delay({
      record_id: `an_${7000 + store.anomalies.length}`,
      matched_actions: actions,
      reminder: {
        reminder_id: 'rm_8001',
        label: actions[0].title,
        due_at: isoAfter(3),
      },
      alert,
      notice: `照护动作来自固定库，按结构化语境挑选；${context?.trigger === 'new_food' ? '近期更换过食物，优先记录饮食变化。' : '不解释病因，不生成新动作。'}`,
    })
  },

  createSchedule(items: ScheduleItem[]): Promise<ScheduleResult> {
    for (const item of items) {
      const time = /^(?:[01]\d|2[0-3]):[0-5]\d$/
      if (!time.test(item.start) || !time.test(item.end) || item.start === item.end) {
        throw new MockApiError(4001, '请检查安排时间')
      }
    }
    store.schedule = items
    const windows: PlanToday['care_windows'] = {
      morning: { start: '07:00', end: '07:30' },
      evening: { start: '18:30', end: '19:00' },
    }
    return delay({
      schedule_id: 'sc_9001',
      windows,
      note: '照护窗口按宠物日常作息预填，可修改；睡眠段静默且不开画面采集。',
    })
  },

  plansToday(): Promise<PlanToday> {
    const presets: ScheduleItem[] = store.schedule ?? [
      { type: 'away', title: '主人外出', start: '09:00', end: '18:00' },
      { type: 'care', title: '早间照护', start: '07:00', end: '07:30' },
      { type: 'sleep', title: '夜间休息', start: '22:00', end: '06:00' },
    ]
    const segments = presets.map((item, index) => ({
      segment_id: `sg_${String(index + 1).padStart(2, '0')}`,
      start: item.start,
      end: item.end,
      type: item.type,
      title: item.title,
      quiet: item.type === 'sleep',
      observe: {
        mode: item.type === 'away' ? ('observe' as const) : item.type === 'care' ? ('care' as const) : ('none' as const),
        enabled: false,
        requires_consent: item.type === 'away',
      },
    }))
    return delay({
      date: todayStr(),
      segments,
      care_windows: { morning: { start: '07:00', end: '07:30' }, evening: { start: '18:30', end: '19:00' } },
    })
  },

  reset(): Promise<{ date: string }> {
    Object.assign(store, JSON.parse(JSON.stringify(INITIAL_STORE)))
    return delay({ date: todayStr() })
  },

  clearRecords(): Promise<ClearRecordsResult> {
    const cleared = {
      events: store.events.length,
      tasks: store.tasks.length,
      anomalies: store.anomalies.length,
      reminders: 0,
    }
    store.events = []
    store.tasks = []
    store.anomalies = []
    return delay({ cleared })
  },

  tomorrow(): Promise<TomorrowAdjustment> {
    const record = [...store.anomalies].reverse().find((item) => item.date === todayStr())
    return delay({
      date: businessDayAfter(1),
      changes: record ? [{ field: 'observation', text: `明天留意${BEHAVIOR_LABEL[record.behavior_code]}是否再次出现。` }] : [],
      basis: record ? `今天记录了${BEHAVIOR_LABEL[record.behavior_code]}。` : '今日暂无异常记录。',
    })
  },

  /**
   * 端侧感知链路。演示模式下**不编造遥测**：
   * 这些数字只能由真的跑起来的端侧循环产生，这里给一个诚实的空态。
   */
  edgeMetrics(): Promise<EdgeMetricsSnapshot> {
    return delay({
      available: false,
      notice: '当前为演示模式，暂无画面分析数据。',
    })
  },

  /**
   * 演示模式的任务导出。返回一份最小可用的 .ics，让下载流程能点通；
   * 时间用固定值并标注「演示数据」，不假装是真实任务时间。
   */
  taskCalendar(taskId: string): Promise<Blob> {
    const lines = [
      'BEGIN:VCALENDAR',
      'VERSION:2.0',
      'PRODID:-//Pawlogue//演示//CN',
      'BEGIN:VEVENT',
      `UID:${taskId}@pawnews.local`,
      'DTSTAMP:20260101T000000Z',
      'DTSTART:20260101T090000',
      'DURATION:PT3M',
      'SUMMARY:照护任务（演示数据）',
      'END:VEVENT',
      'END:VCALENDAR',
      '',
    ]
    return delay(new Blob([lines.join('\r\n')], { type: 'text/calendar' }))
  },
}
