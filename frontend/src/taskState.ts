/* 会话内的动作结果：只服务于「这一件刚刚做过了，别让按钮又变回可点」。
   以业务日为界，跨天自动清空——否则昨天完成过的动作，今天会一直显示「已完成」。
   业务日必须与后端同口径，否则本机时区一偏就会错开一天。 */

import { businessToday } from './businessDay'

export type ActionResolution = 'done' | 'skipped'

const dayKey = businessToday

let currentDay = dayKey()
let resolutions = new Map<string, ActionResolution>()
let version = 0

function ensureToday() {
  const day = dayKey()
  if (day !== currentDay) {
    currentDay = day
    resolutions = new Map()
  }
}

export function markAction(actionId: string, status: ActionResolution) {
  ensureToday()
  resolutions.set(actionId, status)
}

export function actionResolution(actionId: string): ActionResolution | undefined {
  ensureToday()
  return resolutions.get(actionId)
}

export function forgetAction(actionId: string) {
  resolutions.delete(actionId)
}

/** 重置演示或清空记录后，会话内的完成状态与建议缓存一并作废。 */
export function clearResolutions() {
  resolutions = new Map()
  version += 1
}

export function sessionVersion(): number {
  return version
}
