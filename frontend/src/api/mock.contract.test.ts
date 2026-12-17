import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { mockApi } from './mock'

vi.mock('./client', () => ({
  usingMock: true,
  api: {
    aiRecognize: async (_frame: string, _species: 'cat' | 'dog', _hint: unknown, options: { persist?: boolean }) =>
      options.persist === false
        ? { reliable: false, message: '连续观察需要连接真实后端，请切换到真实接口模式。', reason: 'mock_mode' }
        : Promise.resolve().then(() => mockApi.aiRecognize(_frame, _species)).then(result => {
          return { reliable: true, result }
        }).catch((error: unknown) => {
          if (typeof error === 'object' && error !== null && 'code' in error && error.code === 4101) {
            return { reliable: false, reason: 'vision_unavailable', message: '当前没有视觉识别能力。' }
          }
          throw error
        }),
    aiStatus: () => mockApi.aiStatus(),
  },
}))
import { api } from './client'

describe('mock API task contract', () => {
  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    // UTC+8 23:30，普通任务的 due_at 会落到下一个业务日。
    vi.setSystemTime(new Date('2026-12-05T15:30:00.000Z'))
    await mockApi.reset()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('keeps a newly adopted task visible when its due time crosses midnight', async () => {
    const adopted = await mockApi.adoptTaskPlan('care_water_refresh', '跨日契约测试')
    const today = await mockApi.today()

    expect(adopted.task.created_at).toBe('2026-12-05T15:30:00.000Z')
    expect(adopted.task.due_at).toBe('2026-12-05T17:30:00.000Z')
    expect(today.pending_tasks.map((task) => task.task_id)).toContain(adopted.task.task_id)
  })

  it('reuses the same action on the same creation day', async () => {
    const first = await mockApi.adoptTaskPlan('care_water_refresh', '第一次')
    const second = await mockApi.adoptTaskPlan('care_water_refresh', '第二次')

    expect(first.reused).toBe(false)
    expect(second.reused).toBe(true)
    expect(second.task.task_id).toBe(first.task.task_id)
  })

  it('does not revive a skipped action into a brand-new task', async () => {
    const first = await mockApi.adoptTaskPlan('care_water_refresh', '先加入再略过')
    await mockApi.skipTask(first.task.task_id)

    const again = await mockApi.adoptTaskPlan('care_water_refresh', '反悔想再做')
    const today = await mockApi.today()

    // 与后端同一口径：略过是「今天这件先不做」，再点一次复用原任务，
    // 不新建待办，否则同一天同一个动作会攒出多条记录。
    expect(again.reused).toBe(true)
    expect(again.task.task_id).toBe(first.task.task_id)
    expect(again.task.status).toBe('skipped')
    expect(today.pending_tasks.map((task) => task.task_id)).not.toContain(first.task.task_id)
  })

  it('persists and clears the generated avatar skin prefix', async () => {
    const hatched = await mockApi.hatchAvatar(['data:image/png;base64,demo'], 'cat')
    expect((await mockApi.pet()).avatar_skin_prefix).toBe(hatched.skin.prefix)

    await mockApi.updatePet({ avatar_skin_prefix: '' })
    expect((await mockApi.pet()).avatar_skin_prefix).toBe('')
  })

  it('does not create a mock event for preview-only recognition', async () => {
    const before = (await mockApi.eventsToday()).items.length
    const result = await api.aiRecognize('data:image/jpeg;base64,demo', 'dog', undefined, { persist: false, observe: true })

    if (!result.reliable) expect(result.reason).toBe('mock_mode')
    else throw new Error('Expected preview-only recognition to be unavailable in mock mode')
    expect((await mockApi.eventsToday()).items.length).toBe(before)
  })

  it('mock AI status states that uploaded frames are not visually analyzed', async () => {
    const status = await mockApi.aiStatus()
    expect(status.vision).toBe(false)
    expect(status.vision_kind).toBe('none')
    expect(status.recognition_notice).toContain('不会分析上传画面')
  })

  it('does not turn an uploaded frame into a fabricated mock recognition', async () => {
    const before = (await mockApi.eventsToday()).items.length
    const recognition = Promise.resolve().then(() => mockApi.aiRecognize('data:image/jpeg;base64,demo', 'cat'))
    await expect(recognition)
      .rejects.toMatchObject({ code: 4101, data: { reason: 'vision_unavailable' } })
    expect((await mockApi.eventsToday()).items.length).toBe(before)
  })
})
