import type { BehaviorCode } from './api/types'

export const BEHAVIOR_LABEL: Record<BehaviorCode, string> = {
  drinking: '饮水', eating: '进食', active: '活动中', low_activity: '活动减少',
  scratching: '频繁挠抓', near_hazard: '靠近危险区', vomiting: '疑似呕吐', unknown: '未确认',
}

export const BEHAVIOR_OPTIONS = (Object.keys(BEHAVIOR_LABEL) as BehaviorCode[])
  .filter(code => code !== 'unknown')
  .map(value => ({ value, label: BEHAVIOR_LABEL[value] }))
