import type { BehaviorCode } from './api/types'

export const BEHAVIOR_LABEL: Record<BehaviorCode, string> = {
  drinking: '饮水', eating: '进食', active: '活动中', grooming: '舔毛（实验观察）', resting: '休息（实验观察）', low_activity: '活动减少',
  scratching: '频繁挠抓', near_hazard: '靠近危险区', vomiting: '疑似呕吐', unknown: '未确认',
}

/**
 * 能**自动判定**的行为码。与 `backend/app/capabilities.py` 一一对应，
 * 改一边必须改另一边 —— `behaviors.test.ts` 会盯住这份清单。
 *
 * 为什么要在这里再写一份：前端不能等 `/ai/status` 回来才渲染按钮，
 * 而把「能识别哪几类」硬编码进 UI 又会让演示承诺做不到的事。所以显式列出并加测试。
 */
export const MEASURED_BEHAVIORS: BehaviorCode[] = ['eating', 'active']

/** 不能自动判定、只能人工/演示录入的行为码。 */
export const MANUAL_ONLY_BEHAVIORS: BehaviorCode[] = [
  'drinking', 'low_activity', 'scratching', 'near_hazard', 'vomiting',
]

export interface BehaviorOption {
  value: BehaviorCode
  label: string
  /** true 表示这一类没有识别能力，按钮只用于演示/人工录入 */
  manualOnly: boolean
}

export const BEHAVIOR_OPTIONS: BehaviorOption[] = (Object.keys(BEHAVIOR_LABEL) as BehaviorCode[])
  .filter(code => code !== 'unknown' && code !== 'grooming' && code !== 'resting')
  .map(value => ({
    value,
    label: BEHAVIOR_LABEL[value],
    manualOnly: MANUAL_ONLY_BEHAVIORS.includes(value),
  }))

export function isManualOnly(code: BehaviorCode): boolean {
  return MANUAL_ONLY_BEHAVIORS.includes(code)
}
