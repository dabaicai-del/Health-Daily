import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { actionResolution, clearResolutions, markAction, sessionVersion } from './taskState'

describe('会话内的动作结果', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-12-10T09:00:00'))
    clearResolutions()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('记录当天已完成与已略过', () => {
    markAction('care_feed', 'done')
    markAction('care_play', 'skipped')
    expect(actionResolution('care_feed')).toBe('done')
    expect(actionResolution('care_play')).toBe('skipped')
    expect(actionResolution('care_groom')).toBeUndefined()
  })

  it('跨过业务日之后自动清空，不会把昨天的结果带到今天', () => {
    markAction('care_feed', 'done')
    vi.setSystemTime(new Date('2026-12-11T00:10:00'))
    expect(actionResolution('care_feed')).toBeUndefined()
  })

  it('重置演示后版本号递增，建议缓存随之失效', () => {
    const before = sessionVersion()
    clearResolutions()
    expect(sessionVersion()).toBe(before + 1)
    expect(actionResolution('care_feed')).toBeUndefined()
  })
})
