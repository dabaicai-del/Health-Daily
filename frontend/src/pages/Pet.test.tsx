/* 宠物页的装扮。
 *
 * 这里锁的是一个容易查错的地方：扣多少积分必须以后端返回的 points_spent 为准，
 * 不能用本地标价 cost。线上一旦有折扣、赠送或已拥有的情况，两者就不再相等，
 * 用 cost 展示会告诉用户「花了 40 积分」而实际只扣了 0。
 */
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { AvatarState, DecorateResult, Pet } from '../api/types'

const pet = vi.fn()
const avatar = vi.fn()
const today = vi.fn()
const decorate = vi.fn()
const reset = vi.fn()

const PET: Pet = {
  pet_id: 'p1',
  name: '团子',
  species: 'cat',
  breed: '中华田园猫',
  age_years: 3,
  weight_kg: 4.2,
  neutered: true,
  avatar_style: 'calico',
  avatar_skin_prefix: undefined,
  created_at: '2026-11-01T09:00:00',
  updated_at: '2026-12-10T09:00:00',
}

const DECORATION = {
  item_id: 'deco_scarf',
  label: '围巾',
  cost: 40,
  owned: false,
  equipped: false,
}

/** 装扮接口返回的是 AvatarState 再带一个本次实扣积分。 */
function avatarState(overrides: Partial<DecorateResult> = {}): DecorateResult {
  return {
    points_spent: 0,
    state: 'idle',
    state_label: '安静',
    affection: 12,
    points: 100,
    level: 2,
    decorations: [],
    available_decorations: [DECORATION],
    last_change: null,
    simulated: false,
    updated_at: '2026-12-10T12:00:00',
    ...overrides,
  }
}

vi.mock('../api/client', () => ({
  usingMock: false,
  api: {
    pet: (...args: unknown[]) => pet(...args),
    avatar: (...args: unknown[]) => avatar(...args),
    today: (...args: unknown[]) => today(...args),
    decorate: (...args: unknown[]) => decorate(...args),
    updatePet: vi.fn(),
    reset: (...args: unknown[]) => reset(...args),
    clearRecords: vi.fn(),
    hatchAvatar: vi.fn(),
    imagegenStatus: vi.fn().mockResolvedValue({ active: 'demo', degraded: true, free: false }),
  },
}))

const { default: PetPage } = await import('./Pet')

describe('宠物页的装扮扣费', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.stubGlobal('confirm', vi.fn(() => true))
    pet.mockResolvedValue(PET)
    avatar.mockResolvedValue(avatarState())
    today.mockResolvedValue({ privacy: { tagline: '', scope: '', disclaimer: '' }, pending_tasks: [], event_count: 0 })
    reset.mockResolvedValue({ date: '2026-12-15' })
  })

  it('用后端返回的实际扣费提示，而不是本地标价', async () => {
    // 活动价：标价 40，实际只扣 10
    decorate.mockResolvedValue(avatarState({ points: 90, points_spent: 10 }))
    const user = userEvent.setup()
    render(<PetPage />)

    await user.click(await screen.findByRole('button', { name: /围巾/ }))

    expect(decorate).toHaveBeenCalledWith('deco_scarf', true)
    expect(await screen.findByText('已花 10 积分购买并穿戴')).toBeTruthy()
    expect(screen.queryByText(/已花 40 积分/)).toBeNull()
  })

  it('已拥有时做的是穿戴，不该提示扣费', async () => {
    decorate.mockResolvedValue(avatarState({ points_spent: 0, decorations: ['deco_scarf'] }))
    const user = userEvent.setup()
    render(<PetPage />)

    await user.click(await screen.findByRole('button', { name: /围巾/ }))

    expect(await screen.findByText('已穿戴')).toBeTruthy()
  })

  it('装扮失败时把后端的原因说给用户，而不是静默', async () => {
    decorate.mockRejectedValue(new Error('积分不足，完成照护任务后可继续兑换'))
    const user = userEvent.setup()
    render(<PetPage />)

    await user.click(await screen.findByRole('button', { name: /围巾/ }))

    expect(await screen.findByText('积分不足，完成照护任务后可继续兑换')).toBeTruthy()
  })

  it('重置演示数据可以通过宠物页入口恢复已停用的视频来源', async () => {
    const user = userEvent.setup()
    render(<PetPage />)

    await user.click(await screen.findByRole('button', { name: '重置演示数据' }))

    expect(reset).toHaveBeenCalledOnce()
    expect(await screen.findByText('演示数据已恢复到初始状态')).toBeTruthy()
  })
})
