/* 轻提示的两个契约：挂在 body 下、关闭键能关掉。
 *
 * 第一条不是形式主义：页面容器 `.page` 的进场动画用了 transform 且 fill-mode: both，
 * 动画结束后 transform 仍然生效，于是页面内任何 position: fixed 元素都会以 `.page`
 * 为包含块。提示因此被放到距顶 1878px 的位置，在 760px 高的窗口里根本看不见。
 * 挂到 body 上才贴着视口 —— 这条测试就是防止有人把 portal 去掉。
 */
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { Toast } from './Common'

afterEach(() => {
  cleanup()
  document.querySelectorAll('.toast').forEach((el) => el.remove())
})

describe('轻提示', () => {
  it('渲染到 document.body 下，而不是页面容器里', () => {
    const { container } = render(<Toast message="已加入今日待办" onDone={() => undefined} />)
    const toast = document.querySelector('.toast')
    expect(toast).toBeTruthy()
    expect(toast?.parentElement).toBe(document.body)
    // RTL 的容器里不应该留下它
    expect(container.querySelector('.toast')).toBeNull()
  })

  it('显示消息，关闭键点了就回调', async () => {
    const user = userEvent.setup()
    const onDone = vi.fn()
    render(<Toast message="已加入今日待办" onDone={onDone} />)
    expect(screen.getByRole('status').textContent).toContain('已加入今日待办')
    await user.click(screen.getByRole('button', { name: '关闭提示' }))
    expect(onDone).toHaveBeenCalledTimes(1)
  })
})
