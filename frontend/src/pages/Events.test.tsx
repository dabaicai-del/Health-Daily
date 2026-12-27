/* 观察页的确认流程：这是产品的主链路，也是唯一会让用户「点一下改变待办」的地方。
 *
 * 只覆盖状态机与文案，不覆盖取帧：抓画面要真实设备或视频解码，
 * 那些在 scripts/verify_camera_live.mjs 里用虚拟摄像头验。
 * 连续观察组件单独成篇且有自己的轮询，这里替换成空实现，
 * 否则它的定时器会把确认流程的断言搅乱。
 */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { CareAction, DetectedEvent } from '../api/types'

const { detectEvent, aiRecognize, mediaSources, confirmEvent, eventsToday, setMediaSource, aiStatus } = vi.hoisted(() => ({
  detectEvent: vi.fn(),
  aiRecognize: vi.fn(),
  mediaSources: vi.fn(),
  confirmEvent: vi.fn(),
  eventsToday: vi.fn(),
  setMediaSource: vi.fn(),
  aiStatus: vi.fn(),
}))

const ACTIONS: CareAction[] = [
  { action_id: 'care_feed', title: '按量喂食', category: 'feed', steps: [], duration_min: 3, points: 10, species: ['cat'], checkable: true, tags: [] },
  { action_id: 'care_water_refresh', title: '换一碗新鲜饮水', category: 'hydrate', steps: [], duration_min: 2, points: 10, species: ['cat'], checkable: true, tags: [] },
]

const EVENT: DetectedEvent = {
  event_id: 'ev-1',
  behavior_code: 'eating',
  confidence: 0.82,
  bucket: 'watch',
  reason: '低头靠近食盆并持续咀嚼',
  evidence_ref: 'ev-1-1',
  source: 'simulated',
  simulated: true,
  detected_at: '2026-12-10T12:00:00',
  suggested_action_ids: ['care_feed'],
}

vi.mock('../api/client', () => ({
  usingMock: false,
  api: {
    mediaSources: (...args: unknown[]) => mediaSources(...args),
    careActions: vi.fn(async () => ({ items: ACTIONS, total: ACTIONS.length })),
    pet: vi.fn(async () => ({ species: 'cat' })),
    aiStatus: (...args: unknown[]) => aiStatus(...args),
    eventsToday: vi.fn(async () => ({ items: [] })),
    // 行为片段是新增的只读区块：没有观测行时返回空列表 + 说明，页面照实显示空态
    episodes: vi.fn(async () => ({ date: '2026-12-13', items: [], observations: 0, notice: '没有观测行' })),
    setMediaSource: (...args: unknown[]) => setMediaSource(...args),
    detectEvent: (...args: unknown[]) => detectEvent(...args),
    aiRecognize: (...args: unknown[]) => aiRecognize(...args),
    confirmEvent: (...args: unknown[]) => confirmEvent(...args),
  },
}))

vi.mock('../components/ContinuousObservation', () => ({
  ContinuousObservation: () => null,
}))

const { default: Events } = await import('./Events')

function renderEvents() {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Events />
    </MemoryRouter>,
  )
}

describe('观察页的确认流程', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mediaSources.mockResolvedValue({
      items: [{ source: 'simulated', label: '模拟事件', availability: 'available', note: '' }],
      active_source: 'simulated',
    })
    eventsToday.mockResolvedValue({ items: [] })
    aiStatus.mockResolvedValue({ vision: true, vision_kind: 'local_baseline', notice: '' })
    aiRecognize.mockResolvedValue({
      reliable: true,
      result: { event: EVENT, degraded: false, provider: 'test', notice: '' },
    })
  })

  it('生成演示事件后展示待确认结果，确认时把所选动作提交给后端', async () => {
    detectEvent.mockResolvedValue({ reliable: true, event: EVENT })
    confirmEvent.mockResolvedValue({
      task: { task_id: 't-1', action_id: 'care_feed', label: '按量喂食', status: 'pending' },
      created: true,
    })
    const user = userEvent.setup()
    renderEvents()

    // 演示入口在折叠区里，先展开再选行为
    await user.click(await screen.findByText('手动记录或演示流程'))
    await user.click(screen.getByRole('button', { name: '进食' }))
    await user.click(screen.getByRole('button', { name: '生成演示事件' }))

    await waitFor(() => expect(detectEvent).toHaveBeenCalledWith('eating'))
    const section = (await screen.findByText('识别结果待确认')).closest('section') as HTMLElement
    // 「进食」在结果卡与纠正下拉里各出现一次，只确认它至少在结果区出现过
    expect(within(section).getAllByText('进食').length).toBeGreaterThan(0)
    expect(within(section).getByText('需关注')).toBeTruthy()
    expect(within(section).getByText(/低头靠近食盆并持续咀嚼/)).toBeTruthy()
    // 置信度按四舍五入写成人能读的百分比，不要显示 0.82
    expect(within(section).getByText(/置信度 82%/)).toBeTruthy()

    await user.click(within(section).getByRole('button', { name: '确认并生成任务' }))

    await waitFor(() => expect(confirmEvent).toHaveBeenCalledWith('ev-1', 'care_feed', undefined))
    expect(await screen.findByText('任务已生成')).toBeTruthy()
    // 提交成功后待确认区收起，避免同一件事被确认两次
    expect(screen.queryByText('识别结果待确认')).toBeNull()
  })

  it('没有选中动作时不提交，只提示先选择', async () => {
    // 后端没有给建议动作：确认按钮仍可点，但必须在客户端挡住
    detectEvent.mockResolvedValue({ reliable: true, event: { ...EVENT, suggested_action_ids: [] } })
    const user = userEvent.setup()
    renderEvents()

    await user.click(await screen.findByText('手动记录或演示流程'))
    await user.click(screen.getByRole('button', { name: '进食' }))
    await user.click(screen.getByRole('button', { name: '生成演示事件' }))

    const section = (await screen.findByText('识别结果待确认')).closest('section') as HTMLElement
    await user.click(within(section).getByRole('button', { name: '确认并生成任务' }))

    expect(await screen.findByText('请先选择照护动作')).toBeTruthy()
    expect(confirmEvent).not.toHaveBeenCalled()
  })

  it('证据不足时展示依据卡而不是报错，也不生成任务', async () => {
    detectEvent.mockResolvedValue({
      reliable: false,
      message: '证据不足，未生成照护任务',
      reason: 'low_confidence',
    })
    const user = userEvent.setup()
    renderEvents()

    await user.click(await screen.findByText('手动记录或演示流程'))
    await user.click(screen.getByRole('button', { name: '进食' }))
    await user.click(screen.getByRole('button', { name: '生成演示事件' }))

    expect(await screen.findByText('证据不足，未生成照护任务')).toBeTruthy()
    expect(screen.queryByText('识别结果待确认')).toBeNull()
    expect(confirmEvent).not.toHaveBeenCalled()
  })

  it('当前没有视觉通道时明确说明不会分析真实画面', async () => {
    aiStatus.mockResolvedValue({ vision: false, vision_kind: 'none', notice: '' })
    renderEvents()
    expect(await screen.findByText(/当前暂不支持画面识别/)).toBeTruthy()
  })

  it('手动事件入口标明为记录或演示，避免和画面识别混为一谈', async () => {
    renderEvents()
    expect(await screen.findByText('手动记录或演示流程')).toBeTruthy()
  })

  it('显示服务端提供的识别范围说明', async () => {
    aiStatus.mockResolvedValue({
      vision: true,
      vision_kind: 'vlm',
      recognition_notice: '仅验证活动与合并进食/饮水',
      notice: '',
    })
    renderEvents()
    expect(await screen.findByText('仅验证活动与合并进食/饮水')).toBeTruthy()
  })

  it('本机摄像头权限失败后提供系统设置、重试和视频替代入口', async () => {
    const user = userEvent.setup()
    const getUserMedia = vi.fn().mockRejectedValue(new DOMException('blocked', 'NotAllowedError'))
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia },
    })
    const openSettings = vi.fn().mockResolvedValue({ opened: true })
    ;(window as unknown as { pawnews: { openCameraSettings: typeof openSettings } }).pawnews = {
      openCameraSettings: openSettings,
    }
    mediaSources.mockResolvedValue({
      items: [{ source: 'camera', label: '本机摄像头', availability: 'available', note: '' }],
      active_source: 'camera',
    })
    renderEvents()

    await user.click(await screen.findByRole('button', { name: '从本机摄像头抓取' }))
    const hint = await screen.findByText('允许应用使用摄像头后，回到这里重新尝试')
    const recovery = within(hint.parentElement!)
    await user.click(screen.getByRole('button', { name: '打开摄像头权限' }))
    expect(openSettings).toHaveBeenCalledOnce()
    expect(screen.getByRole('button', { name: '重新取帧' })).toBeTruthy()
    const mediaInput = screen.getByLabelText('选择图片或视频', { selector: 'input[type="file"]' })
    const openFilePicker = vi.spyOn(mediaInput, 'click')
    try {
      await user.click(recovery.getByRole('button', { name: '选择图片或视频' }))
      expect(openFilePicker).toHaveBeenCalledOnce()
    } finally {
      openFilePicker.mockRestore()
    }
    expect(getUserMedia).toHaveBeenCalledOnce()
  })

})
