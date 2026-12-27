/* 摄像头区域的三种状态必须互不混淆：
 *
 *   1. 没接入 → 示例图 + 「示例画面 · 非实时」角标；
 *   2. 接入网络摄像头 → 用 <img> 播 MJPEG，角标是 LIVE 且写明来源类型；
 *   3. 添加摄像头 → 先测通再允许保存。
 *
 * 第 2 条是这次真正修的东西：早先把 MJPEG 的 url 赋给 <video src>，页面一直是黑的，
 * 而角标已经打了 LIVE —— 那比不显示更糟，等于告诉用户「画面在，只是你看不见」。
 */
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { CaptureError, type NativeCaptureBridge } from '../capture'
import { LiveCamera } from './LiveCamera'

const PREVIEW_URL = 'http://127.0.0.1:9/preview/cam-1'

function installBridge(overrides: Partial<NativeCaptureBridge> = {}) {
  const capture = {
    listSources: vi.fn().mockResolvedValue([
      { id: 'cam-1', kind: 'rtsp', label: '客厅摄像头', available: true },
      { id: 'cam-2', kind: 'rtsp', label: '阳台摄像头', available: false, reason: '尚未填写 rtsp 地址' },
    ]),
    open: vi.fn().mockResolvedValue({ type: 'url', url: PREVIEW_URL, deviceLabel: '客厅摄像头' }),
    grab: vi.fn(),
    close: vi.fn().mockResolvedValue({ closed: true }),
    probe: vi.fn().mockResolvedValue({
      ok: false, code: 'network', message: '连不上摄像头', hint: '检查网段与账号密码',
    }),
    addSource: vi.fn().mockResolvedValue({ id: 'cam-3', kind: 'rtsp', label: '卧室', available: true }),
    ...overrides,
  } as NativeCaptureBridge
  ;(window as unknown as { pawnews?: { capture: NativeCaptureBridge } }).pawnews = { capture }
  return capture
}

afterEach(() => {
  delete (window as unknown as { pawnews?: unknown }).pawnews
})

describe('LiveCamera 的示例态', () => {
  it('没接入时明确标示例画面、不出现 LIVE', () => {
    installBridge()
    render(<LiveCamera petName="团子" events={[]} />)
    expect(screen.getByText('示例画面 · 非实时')).toBeTruthy()
    expect(screen.getByText('未接入摄像头')).toBeTruthy()
    expect(screen.queryByText('LIVE')).toBeNull()
  })

  it('浏览器里（没有原生桥）不显示添加摄像头入口', () => {
    render(<LiveCamera petName="团子" events={[]} />)
    expect(screen.queryByRole('button', { name: '添加摄像头' })).toBeNull()
  })
})

describe('LiveCamera 的网络摄像头态', () => {
  it('选中来源后接入，用 img 播 MJPEG 并标出 LIVE 与来源', async () => {
    const user = userEvent.setup()
    const bridge = installBridge()
    render(<LiveCamera petName="团子" events={[]} />)

    const select = await screen.findByLabelText('画面来源')
    await user.selectOptions(select, 'cam-1')
    await user.click(screen.getByRole('button', { name: '接入摄像头' }))

    const image = await screen.findByAltText('网络摄像头 · 客厅摄像头的实时画面')
    expect(image.getAttribute('src')).toBe(PREVIEW_URL)
    expect(bridge.open).toHaveBeenCalledWith('cam-1', { preview: true })
    expect(screen.getByText('LIVE')).toBeTruthy()
    expect(screen.getByText('网络摄像头 · 客厅摄像头')).toBeTruthy()
    // 接入之后示例角标必须消失，否则两种状态会同时出现在一屏上
    expect(screen.queryByText('示例画面 · 非实时')).toBeNull()
  })

  it('不可用的来源不会被当成接入成功', async () => {
    const user = userEvent.setup()
    installBridge()
    render(<LiveCamera petName="团子" events={[]} />)

    const select = await screen.findByLabelText('画面来源')
    await user.selectOptions(select, 'cam-2')
    // 选中当场说明原因，不用等点了接入才失败
    expect(await screen.findByText(/阳台摄像头 当前不可用/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: '接入摄像头' }))

    expect(screen.queryByText('LIVE')).toBeNull()
    expect(screen.getByText('示例画面 · 非实时')).toBeTruthy()
  })

  it('接入失败时给出可读原因，并退回示例画面', async () => {
    const user = userEvent.setup()
    installBridge({ open: vi.fn().mockRejectedValue(new Error('boom')) })
    render(<LiveCamera petName="团子" events={[]} />)

    const select = await screen.findByLabelText('画面来源')
    await user.selectOptions(select, 'cam-1')
    await user.click(screen.getByRole('button', { name: '接入摄像头' }))

    expect(await screen.findByText(/没有可用的画面来源/)).toBeTruthy()
    expect(screen.getByText('示例画面 · 非实时')).toBeTruthy()
  })

  it('权限被拒绝时提供系统设置入口和重试', async () => {
    const user = userEvent.setup()
    const openSettings = vi.fn().mockResolvedValue({ opened: true })
    const bridge = installBridge({
      open: vi.fn()
        .mockRejectedValueOnce(new CaptureError('permission_denied', '没有拿到摄像头权限', '允许应用使用摄像头后重试'))
        .mockResolvedValue({ type: 'url', url: PREVIEW_URL }),
    })
    ;(window as unknown as { pawnews: { capture: NativeCaptureBridge; openCameraSettings: typeof openSettings } }).pawnews.openCameraSettings = openSettings
    render(<LiveCamera petName="团子" events={[]} />)

    await user.selectOptions(await screen.findByLabelText('画面来源'), 'cam-1')
    await user.click(screen.getByRole('button', { name: '接入摄像头' }))
    await user.click(await screen.findByRole('button', { name: '打开摄像头权限' }))
    expect(openSettings).toHaveBeenCalledOnce()

    await user.click(screen.getByRole('button', { name: '重新尝试' }))
    expect(await screen.findByText('LIVE')).toBeTruthy()
    expect(bridge.open).toHaveBeenCalledTimes(2)
  })
})

describe('添加摄像头表单', () => {
  it('测不通就给出原因，并禁用保存', async () => {
    const user = userEvent.setup()
    const bridge = installBridge()
    render(<LiveCamera petName="团子" events={[]} />)

    await user.click(await screen.findByRole('button', { name: '添加摄像头' }))
    await user.type(screen.getByLabelText('RTSP 地址'), '192.168.1.64:554/Streaming/Channels/102')
    await user.click(screen.getByRole('button', { name: '测试连接' }))

    expect(await screen.findByText(/连不上摄像头/)).toBeTruthy()
    expect((screen.getByRole('button', { name: '保存并接入' }) as HTMLButtonElement).disabled).toBe(true)
    expect(bridge.addSource).not.toHaveBeenCalled()
  })

  it('测通后才允许保存，并带上编码后的账号密码', async () => {
    const user = userEvent.setup()
    const bridge = installBridge({
      probe: vi.fn().mockResolvedValue({ ok: true, code: 'unknown', message: '通', hint: '' }),
    })
    render(<LiveCamera petName="团子" events={[]} />)

    await user.click(await screen.findByRole('button', { name: '添加摄像头' }))
    await user.type(screen.getByLabelText('名称'), '卧室')
    await user.type(screen.getByLabelText('RTSP 地址'), '192.168.1.65:554/live')
    await user.type(screen.getByLabelText('用户名'), 'admin')
    await user.type(screen.getByLabelText('密码'), 'p@ss:w')
    await user.click(screen.getByRole('button', { name: '测试连接' }))

    expect(await screen.findByText(/连接成功/)).toBeTruthy()
    // 密码只出现在掩码回显里，不进任何可见文本
    expect(screen.queryByText(/p@ss:w/)).toBeNull()

    await user.click(screen.getByRole('button', { name: '保存并接入' }))
    await waitFor(() => expect(bridge.addSource).toHaveBeenCalledTimes(1))
    const draft = (bridge.addSource as unknown as { mock: { calls: [{ label: string; url: string }][] } })
      .mock.calls[0][0]
    expect(draft.label).toBe('卧室')
    expect(draft.url).toBe('rtsp://admin:p%40ss%3Aw@192.168.1.65:554/live')
  })

  it('旧版桌面壳没有 addSource 时不显示入口', async () => {
    installBridge({ addSource: undefined })
    render(<LiveCamera petName="团子" events={[]} />)
    await waitFor(() => expect(screen.getByLabelText('画面来源')).toBeTruthy())
    expect(screen.queryByRole('button', { name: '添加摄像头' })).toBeNull()
  })
})
