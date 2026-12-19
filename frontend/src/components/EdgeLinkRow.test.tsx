/* 感知链路这一行的三种状态。
 *
 * 最容易犯的错是"没数据就编一个好看的"——端侧遥测尤其不能编：
 * 它直接对应"云端花了多少钱"，编一个数字等于对成本撒谎。
 */
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const edgeMetrics = vi.fn()

vi.mock('../api/client', () => ({
  usingMock: false,
  api: {
    edgeMetrics: (...args: unknown[]) => edgeMetrics(...args),
  },
}))

const { EdgeLinkRow } = await import('./EdgeLinkRow')

const LIVE = {
  available: true,
  model_version: 'behavior-prs3-native:224',
  frames_in: 208,
  frames_sent_cloud: 6,
  cloud_calls: 6,
  suppressed: 106,
  p50_infer_ms: 50.0,
  p95_infer_ms: 70.8,
  edge_fps: 2.1,
  window_seconds: 102,
  cloud_frames_per_minute: 3.5,
  max_send_gap_seconds: 45.2,
  triggers: { heartbeat: 1, low_confidence: 3 },
  received_at: '2026-12-13T07:00:00Z',
}

beforeEach(() => {
  edgeMetrics.mockReset()
})

describe('没有上报时', () => {
  it('读取过程中有可见的占位，而不是整行消失', async () => {
    edgeMetrics.mockReturnValue(new Promise(() => {}))
    render(<EdgeLinkRow />)
    expect(screen.getByText('正在读取画面分析状态…')).toBeTruthy()
  })

  it('显示空态，不显示任何数字，也不提示用户去跑脚本', async () => {
    edgeMetrics.mockResolvedValue({ available: false, notice: '当前为演示模式，暂无画面分析数据。' })
    render(<EdgeLinkRow />)
    expect(await screen.findByText('当前为演示模式，暂无画面分析数据。')).toBeTruthy()
    expect(screen.getByText('画面分析')).toBeTruthy()
    expect(screen.queryByText(/fps/)).toBeNull()
    expect(screen.queryByText(/计划上传/)).toBeNull()
    expect(screen.queryByText(/scripts\//)).toBeNull()
  })

  it('读取失败时给重试入口', async () => {
    edgeMetrics.mockRejectedValueOnce(new Error('502'))
    render(<EdgeLinkRow />)
    expect(await screen.findByText('暂时读取不到画面分析状态，请稍后重试。')).toBeTruthy()
    expect(screen.getByRole('button', { name: '重试' })).toBeTruthy()
  })
})

describe('有上报时', () => {
  it('折起来只给一行摘要', async () => {
    edgeMetrics.mockResolvedValue(LIVE)
    render(<EdgeLinkRow />)
    expect(await screen.findByText(/本机 2\.1 帧\/秒/)).toBeTruthy()
    expect(screen.getByText(/计划上传 6 帧/)).toBeTruthy()
    expect(screen.getByText(/云端最长间隔 45 秒/)).toBeTruthy()
  })

  it('展开后给完整指标，并写清"没有真的调用云端"', async () => {
    const user = userEvent.setup()
    edgeMetrics.mockResolvedValue(LIVE)
    render(<EdgeLinkRow />)
    await user.click(await screen.findByText(/本机 2\.1 帧\/秒/))
    // p50 / p95 在同一个 dd 里是多个文本节点，按 dt 定位它的兄弟更稳
    const latency = screen.getByText('识别耗时（中位 / 95%）').nextElementSibling
    expect(latency?.textContent).toBe('50.0 / 70.8 ms')
    expect(screen.getByText('106 次')).toBeTruthy()
    expect(screen.getByText('behavior-prs3-native:224')).toBeTruthy()
    expect(screen.getByText(/当前版本尚未实际调用云端/)).toBeTruthy()
  })

  it('刷新会重新取数', async () => {
    const user = userEvent.setup()
    edgeMetrics.mockResolvedValue(LIVE)
    render(<EdgeLinkRow />)
    await user.click(await screen.findByText(/本机 2\.1 帧\/秒/))
    await user.click(screen.getByRole('button', { name: '刷新' }))
    await waitFor(() => expect(edgeMetrics).toHaveBeenCalledTimes(2))
  })
})
