export interface ApiEnvelope<T> {
  code: number
  message: string
  data: T
}

export type Species = 'cat' | 'dog'
/* dji：大疆设备；camera：本机/免驱摄像头；rtsp：网络摄像头；
   video：本地视频文件；simulated：模拟事件。契约见 docs/api.md 第 3 节。 */
export type SourceKind = 'dji' | 'camera' | 'rtsp' | 'video' | 'simulated'
export type BehaviorCode =
  | 'drinking'
  | 'eating'
  | 'active'
  | 'grooming'
  | 'resting'
  | 'low_activity'
  | 'scratching'
  | 'near_hazard'
  | 'vomiting'
  | 'unknown'
export type Bucket = 'normal' | 'watch' | 'alert'
export type AvatarStateCode = 'idle' | 'eating' | 'sleeping' | 'playing' | 'alert' | 'abnormal'
export type TaskStatus = 'pending' | 'done' | 'skipped'
export type ObserveMode = 'none' | 'observe' | 'care'
export type ActionCategory = 'hydrate' | 'feed' | 'play' | 'groom' | 'litter' | 'safety' | 'rest'
export type Visibility = 'checkable' | 'timer_only'

export interface Pet {
  pet_id: string
  name: string
  species: Species
  breed: string
  age_years: number
  weight_kg: number
  neutered: boolean
  avatar_style: string
  /** 照片建档生成的三层贴图前缀；服务端持久化，换会话后可恢复专属形象。 */
  avatar_skin_prefix?: string
  created_at: string
  updated_at: string
}

export interface Decoration {
  item_id: string
  label: string
  cost: number
  /** 是否已拥有：免费道具恒为 true，付费道具购买后为 true */
  owned: boolean
  equipped: boolean
}

export interface AvatarState {
  state: AvatarStateCode
  state_label: string
  affection: number
  points: number
  level: number
  decorations: string[]
  available_decorations: Decoration[]
  last_change: {
    affection_delta: number
    points_delta: number
    basis: string
    /** 任务驱动的变化带 task_id；事件驱动的变化为 null 并带 event_id */
    task_id: string | null
    event_id?: string | null
  } | null
  simulated: boolean
  updated_at: string
}

export interface MediaSource {
  source: SourceKind
  label: string
  availability: 'available' | 'unavailable'
  note: string
}

export interface MediaSourcesData {
  items: MediaSource[]
  active_source: SourceKind
}

/** 行为片段：把逐帧判定按时间拼成的一段行为（只读展示，不参与判定）。 */
export interface BehaviorEpisode {
  behavior: string
  label: string
  /** 相对当天首条观测的秒数，画时间轴用 */
  start: number
  end: number
  duration: number
  confidence: number
  evidence_frames: string[]
  trigger: string
  source: string
  /** 绝对时间（UTC ISO），用于显示"几点到几点" */
  start_at: string
  end_at: string
}

export interface EpisodesData {
  date: string
  items: BehaviorEpisode[]
  /** 当天观测行数：用来区分"没数据"和"规则没过" */
  observations: number
  notice: string
}

export interface DetectedEvent {
  event_id: string
  behavior_code: BehaviorCode
  original_behavior_code?: BehaviorCode
  confidence: number
  bucket: Bucket
  reason: string
  evidence_ref: string
  source: SourceKind
  simulated: boolean
  /** 行为码与依据是否由视觉大模型生成；规则/演示判定时为 false */
  ai_generated?: boolean
  detected_at: string
  suggested_action_ids: string[]
  reviewed?: boolean
  corrected_behavior?: BehaviorCode | null
  reviewed_at?: string | null
}

export interface QualityInsights {
  sample_size: number
  reviewed_count: number
  corrected_count: number
  correction_pairs: Record<string, number>
  reliable_count: number
  ai_sample_size: number
  simulated_sample_size: number
  calibrated_accuracy: number | null
  correction_rate: number | null
  average_confidence: number | null
  accuracy_label: string
  notice: string
  comparison: {
    camera_only: { label: string; actionable_events: number; traceability: number; description: string }
    pawnews: { label: string; actionable_events: number; traceability: number; description: string }
  }
}

export interface Task {
  task_id: string
  action_id: string
  label: string
  reason: string
  detail?: string
  window?: string
  window_label?: string
  source_event_id: string | null
  visibility: Visibility
  duration_min: number
  points: number
  status: TaskStatus
  due_at: string
  /** 任务创建时间；归属业务日和同日去重以此为准，不能用可能跨日的 due_at。 */
  created_at: string
  simulated: boolean
}

export interface CareAction {
  action_id: string
  title: string
  category: ActionCategory
  steps: string[]
  duration_min: number
  points: number
  species: Species[]
  checkable: boolean
  tags: string[]
}

export interface CareActionsData {
  items: CareAction[]
  total: number
}

export interface AnomalyDictionary {
  behaviors: { code: BehaviorCode; label: string }[]
  levels: { code: number; label: string; hint: string }[]
  notice: string
}

export interface AnomalyContext {
  scene?: 'home' | 'night' | 'after_meal' | 'unknown'
  trigger?: 'new_food' | 'environment_change' | 'long_alone' | 'unknown'
}

export interface AnomalyResult {
  record_id: string
  matched_actions: CareAction[]
  reminder: { reminder_id: string; label: string; due_at: string } | null
  alert: { type: string; text: string; reason: string } | null
  notice: string
}

export interface ObserveConfig {
  mode: ObserveMode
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
  observe: ObserveConfig
}

export interface PlanToday {
  date: string
  segments: PlanSegment[]
  care_windows: { morning: { start: string; end: string }; evening: { start: string; end: string } }
}

export interface ScheduleItem {
  type: 'away' | 'alone' | 'return' | 'care' | 'sleep' | 'other'
  title: string
  start: string
  end: string
}

export interface ScheduleResult {
  schedule_id: string
  windows: PlanToday['care_windows']
  note: string
}

export interface TomorrowAdjustment {
  date: string
  changes: { field: string; text: string }[]
  basis: string
}

export interface ClearRecordsResult {
  cleared: { events: number; tasks: number; anomalies: number; reminders: number }
}

export interface RemoveSourceResult {
  source: SourceKind
  items: MediaSource[]
  active_source: SourceKind
}

export interface TodayData {
  date: string
  headline: string
  pet: Pick<Pet, 'pet_id' | 'name' | 'species' | 'avatar_style'>
  avatar: AvatarState
  event_count: number
  pending_tasks: Task[]
  /** 今天已完成/已略过的动作：刷新后建议卡据此回填状态 */
  resolved_actions: { done: string[]; skipped: string[] }
  alert: { type: string; text: string; reason: string } | null
  next_action: { label: string; reason: string; entry: 'tasks' }
  privacy: { tagline: string; scope: string; disclaimer: string }
}

export interface DecorateResult extends AvatarState {
  /** 本次实际扣除的积分；免费或已拥有道具为 0 */
  points_spent: number
}

export interface ConfirmResult {
  task: Task
  avatar: AvatarState
}

export interface CompleteResult {
  task_id: string
  status: TaskStatus
  affection_delta: number
  points_delta: number
  avatar: AvatarState
  verification_link: { category: string; variable: string } | null
}

export interface SkipResult {
  task_id: string
  status: TaskStatus
  tomorrow_change: string
}

/** 形象建档结果：skin 直接喂给 AvatarSprite 换皮，骨架不变 */
export interface HatchResult {
  skin: { prefix: string; label: string }
  provider: 'zhipu' | 'ark' | 'jimeng' | 'wanxiang' | 'demo'
  degraded: boolean
  notice: string
}

/** 图生图服务状态 */
export interface ImagegenStatus {
  active: string
  zhipu: boolean
  zhipu_model: string
  ark: boolean
  ark_model: string
  jimeng: boolean
  wanxiang: boolean
  free: boolean
  degraded: boolean
  notice: string
}

/** 统一 AI 能力层状态：视觉行为识别 + 照护建议是否走真实模型 */
export interface AiStatus {
  active: string
  ark: boolean
  qwen: boolean
  degraded: boolean
  capabilities: string[]
  supported_behaviors?: BehaviorCode[]
  disabled_behaviors?: BehaviorCode[]
  abstain_behaviors?: BehaviorCode[]
  behaviors?: Array<{ code: BehaviorCode; label: string; status: 'measured' | 'manual_only' | 'abstain'; note: string }>
  vision?: boolean
  vision_kind?: string
  confidence?: { mode: string; min_confidence: number; local_vision_min: number }
  recognition_notice?: string
  notice: string
}

/** VLM 视觉行为识别结果：event 结构与 /events/detect 完全一致 */
export interface AiRecognizeResult {
  event: DetectedEvent
  degraded: boolean
  provider: string
  notice: string
}

/** LLM 生成的今日小结 / 观察依据 / 缺失数据 / 照护建议 / 每日手记 */
export interface CareAdvice {
  headline: string
  observations: string[]
  missing: string[]
  advice: string
  note: string
  model: string
  provider: string
  degraded: boolean
  notice: string
}

/** LLM 生成的异常趋势叙述：只描述走势，不下诊断 */
export interface AnomalyNote {
  trend: string
  note: string
  advice: string
  model: string
  provider: string
  degraded: boolean
  notice: string
}

/** LLM 生成的形象台词 */
export interface PetLine {
  line: string
  mood: 'calm' | 'happy' | 'expect' | 'wait'
  model: string
  provider: string
  degraded: boolean
  notice: string
}

/** 大模型从固定动作库挑选出的任务建议 */
export interface TaskPlanItem {
  action_id: string
  title: string
  reason: string
  detail: string
  evidence: string[]
  window: string
  window_label: string
  duration_min: number
  points: number
  priority: number
  source: 'llm' | 'rules'
}

export interface TaskPlan {
  items: TaskPlanItem[]
  degraded: boolean
  provider: string
  notice: string
}

export interface AdoptResult {
  task: Task
  reused: boolean
}

export interface RecommendData {
  date: string
  basis: string
  options: Task[]
}

/** 端侧感知链路快照（`GET /metrics/edge`）。只有端侧循环上报过才有数字。 */
export interface EdgeMetricsSnapshot {
  available: boolean
  notice?: string
  received_at?: string
  model_version?: string
  frames_in?: number
  frames_sent_cloud?: number
  cloud_calls?: number
  suppressed?: number
  triggers?: Record<string, number>
  p50_infer_ms?: number
  p95_infer_ms?: number
  edge_fps?: number
  window_seconds?: number
  cloud_frames_per_minute?: number
  max_send_gap_seconds?: number
}
