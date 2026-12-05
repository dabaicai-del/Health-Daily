import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { mockApi } from './mock'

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

  it('persists and clears the generated avatar skin prefix', async () => {
    const hatched = await mockApi.hatchAvatar(['data:image/png;base64,demo'], 'cat')
    expect((await mockApi.pet()).avatar_skin_prefix).toBe(hatched.skin.prefix)

    await mockApi.updatePet({ avatar_skin_prefix: '' })
    expect((await mockApi.pet()).avatar_skin_prefix).toBe('')
  })
})
