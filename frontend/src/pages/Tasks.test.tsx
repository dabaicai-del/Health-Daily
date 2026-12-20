/* 照护页的采纳/完成/略过。
 *
 * 这三条是「用户真的会点」的动作，也是最容易出状态不一致的地方：
 * 采纳时后端可能回一个已完成/已略过的旧任务，界面必须跟着回填，
 * 否则卡片会显示「已在待办」而待办里其实没有这一件。
 */
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { CareAction, Task, TaskPlan } from '../api/types'
import { clearResolutions } from '../taskState'

const careActions = vi.fn()
const taskPlan = vi.fn()
const today = vi.fn()
const adoptTaskPlan = vi.fn()
const completeTask = vi.fn()
const skipTask = vi.fn()

const ACTIONS: CareAction[] = [
  { action_id: 'care_feed', title: '按量喂食', category: 'feed', steps: ['称量'], duration_min: 3, points: 10, species: ['cat'], checkable: true, tags: [] },
  { action_id: 'care_water_refresh', title: '换一碗新鲜饮水', category: 'hydrate', steps: [], duration_min: 2, points: 10, species: ['cat'], checkable: true, tags: [] },
]

const PLAN: TaskPlan = {
  items: [
    {
      action_id: 'care_feed',
      title: '按量喂食',
      reason: '14:20 记录了进食，先核对今天这一餐',
      detail: '先确认食盆余量，再按平时份量喂食',
      evidence: ['14:20 进食'],
      window: 'soon',
      window_label: '30 分钟内',
      duration_min: 3,
      points: 10,
      priority: 1,
      source: 'rules',
    },
  ],
  degraded: false,
  provider: 'rules',
  notice: '',
}

const TASK: Task = {
  task_id: 't-1',
  action_id: 'care_feed',
  label: '按量喂食',
  reason: '今天还没进食记录',
  source_event_id: null,
  visibility: 'checkable',
  duration_min: 3,
  points: 10,
  status: 'pending',
  due_at: '2026-12-10T20:00:00',
  created_at: '2026-12-10T09:00:00',
  simulated: false,
}

function todayData(pending: Task[] = []) {
  return {
    date: '2026-12-10',
    headline: '今天',
    pet: { pet_id: 'p1', name: '团子', species: 'cat', avatar_style: 'calico' },
    avatar: {} as never,
    event_count: 0,
    pending_tasks: pending,
    resolved_actions: { done: [], skipped: [] },
    alert: null,
    next_action: { label: '按量喂食', reason: '', entry: 'tasks' as const },
    privacy: { tagline: '', scope: '', disclaimer: '' },
  }
}

vi.mock('../api/client', () => ({
  usingMock: false,
  api: {
    careActions: (...args: unknown[]) => careActions(...args),
    taskPlan: (...args: unknown[]) => taskPlan(...args),
    today: (...args: unknown[]) => today(...args),
    adoptTaskPlan: (...args: unknown[]) => adoptTaskPlan(...args),
    completeTask: (...args: unknown[]) => completeTask(...args),
    skipTask: (...args: unknown[]) => skipTask(...args),
  },
}))

const { default: Tasks } = await import('./Tasks')

describe('照护页的采纳与处理', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    // 建议按业务日缓存在模块里，清掉今天的动作结果会让缓存版本失效，用例之间才互不影响
    clearResolutions()
    careActions.mockResolvedValue({ items: ACTIONS, total: ACTIONS.length })
    taskPlan.mockResolvedValue(PLAN)
    today.mockResolvedValue(todayData())
  })

  it('采纳后把任务放进待办，并给出可完成的操作', async () => {
    adoptTaskPlan.mockResolvedValue({ task: TASK, reused: false })
    const user = userEvent.setup()
    render(<Tasks />)

    expect(await screen.findByText(PLAN.items[0].detail)).toBeTruthy()
    expect(screen.getByText('14:20 进食')).toBeTruthy()
    expect(screen.getByText(/30 分钟内 · 3 分钟/)).toBeTruthy()
    await user.click(await screen.findByRole('button', { name: '加入今日待办' }))

    expect(adoptTaskPlan).toHaveBeenCalledWith(
      'care_feed',
      '14:20 记录了进食，先核对今天这一餐',
      '先确认食盆余量，再按平时份量喂食',
      'soon',
    )
    expect(await screen.findByText('已加入今日待办', { selector: '.task-state' })).toBeTruthy()
    // 采纳成功后进入「今天要做的」，用户下一步就是完成或略过
    expect(await screen.findByText('今天要做的')).toBeTruthy()
    expect(screen.getByRole('button', { name: '完成' })).toBeTruthy()
  })

  it('采纳时后端说这件已经做过，就不该再显示成可在待办', async () => {
    adoptTaskPlan.mockResolvedValue({ task: { ...TASK, status: 'done' }, reused: true })
    const user = userEvent.setup()
    render(<Tasks />)

    await user.click(await screen.findByRole('button', { name: '加入今日待办' }))

    expect(await screen.findByText('今天这件已经做过了')).toBeTruthy()
    // 状态落在「今天已完成」，卡片不再是可点按钮
    expect(await screen.findByText('今天已完成')).toBeTruthy()
    expect(screen.queryByRole('button', { name: '已在待办' })).toBeNull()
  })

  it('完成一件后提示好感度与积分，并把卡片移出待办', async () => {
    today.mockResolvedValue(todayData([TASK]))
    completeTask.mockResolvedValue({
      task_id: 't-1',
      status: 'done',
      affection_delta: 2,
      points_delta: 10,
      avatar: {} as never,
      verification_link: null,
    })
    const user = userEvent.setup()
    render(<Tasks />)

    await user.click(await screen.findByRole('button', { name: '完成' }))

    expect(completeTask).toHaveBeenCalledWith('t-1')
    expect(await screen.findByText('好感度 +2，积分 +10')).toBeTruthy()
    await waitFor(() => expect(screen.queryByRole('button', { name: '完成' })).toBeNull())
    // 建议卡同步变成「今天已完成」，不会又变回可加入
    expect(await screen.findByText('今天已完成')).toBeTruthy()
  })

  it('完成后把验证线索连到具体照护动作', async () => {
    today.mockResolvedValue(todayData([TASK]))
    completeTask.mockResolvedValue({
      task_id: 't-1',
      status: 'done',
      affection_delta: 3,
      points_delta: 10,
      avatar: {} as never,
      verification_link: { category: 'action', variable: 'care_feed' },
    })
    const user = userEvent.setup()
    render(<Tasks />)

    await user.click(await screen.findByRole('button', { name: '完成' }))

    expect(await screen.findByText('好感度 +3，积分 +10 · 已记录「按量喂食」的验证线索')).toBeTruthy()
  })

  it('略过一件后显示明天会怎么变，且卡片不再留在待办里', async () => {
    today.mockResolvedValue(todayData([TASK]))
    skipTask.mockResolvedValue({ task_id: 't-1', status: 'skipped', tomorrow_change: '明天仍会提醒' })
    const user = userEvent.setup()
    render(<Tasks />)

    await user.click(await screen.findByRole('button', { name: '略过' }))

    expect(skipTask).toHaveBeenCalledWith('t-1')
    expect(await screen.findByText('明天仍会提醒')).toBeTruthy()
    await waitFor(() => expect(screen.queryByRole('button', { name: '略过' })).toBeNull())
    expect(await screen.findByText('今天已略过')).toBeTruthy()
  })

  it('同一件在请求未回来时重复点击只发一次请求', async () => {
    let release: (value: unknown) => void = () => undefined
    completeTask.mockReturnValue(new Promise((resolve) => { release = resolve }))
    today.mockResolvedValue(todayData([TASK]))
    const user = userEvent.setup()
    render(<Tasks />)

    const button = await screen.findByRole('button', { name: '完成' })
    await user.click(button)
    // 按钮此时处于 busy 态，但连点仍可能被触发；用 inFlight 兜住，只允许一次
    await user.click(button).catch(() => undefined)

    expect(completeTask).toHaveBeenCalledTimes(1)
    release({ task_id: 't-1', status: 'done', affection_delta: 2, points_delta: 10, avatar: {}, verification_link: null })
  })
})
