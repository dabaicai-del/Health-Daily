/* 能力清单在前端的镜像。
 *
 * 后端 `app/capabilities.py` 是唯一事实来源；这里再写一份是因为按钮不能等 `/ai/status`
 * 回来才渲染。两处不一致就会让演示承诺做不到的行为，所以用测试钉住清单本身。
 */
import { describe, expect, it } from 'vitest'

import {
  BEHAVIOR_LABEL, BEHAVIOR_OPTIONS, MANUAL_ONLY_BEHAVIORS, MEASURED_BEHAVIORS, isManualOnly,
} from './behaviors'

describe('能力清单', () => {
  it('能自动判定的只有 eating 与 active', () => {
    expect(MEASURED_BEHAVIORS).toEqual(['eating', 'active'])
  })

  it('五类只能人工录入', () => {
    expect(MANUAL_ONLY_BEHAVIORS).toEqual([
      'drinking', 'low_activity', 'scratching', 'near_hazard', 'vomiting',
    ])
  })

  it('实验模型观察标签不能进入产品行为选择器', () => {
    expect(BEHAVIOR_LABEL.grooming).toContain('实验观察')
    expect(BEHAVIOR_LABEL.resting).toContain('实验观察')
    expect(BEHAVIOR_OPTIONS.map(item => item.value)).not.toContain('grooming')
    expect(BEHAVIOR_OPTIONS.map(item => item.value)).not.toContain('resting')
  })

  it('两组合起来正好是除 unknown 之外的七类，不重不漏', () => {
    const all = [...MEASURED_BEHAVIORS, ...MANUAL_ONLY_BEHAVIORS].sort()
    const expected = (Object.keys(BEHAVIOR_LABEL) as string[])
      .filter((code) => code !== 'unknown' && code !== 'grooming' && code !== 'resting')
      .sort()
    expect(all).toEqual(expected)
    expect(new Set(all).size).toBe(all.length)
  })

  it('选项带 manualOnly 标记，且 unknown 不出现在可选列表里', () => {
    const options = BEHAVIOR_OPTIONS
    expect(options.map((item) => item.value)).not.toContain('unknown')
    expect(options.find((item) => item.value === 'near_hazard')?.manualOnly).toBe(true)
    expect(options.find((item) => item.value === 'active')?.manualOnly).toBe(false)
  })

  it('isManualOnly 与清单一致', () => {
    for (const code of MANUAL_ONLY_BEHAVIORS) expect(isManualOnly(code)).toBe(true)
    for (const code of MEASURED_BEHAVIORS) expect(isManualOnly(code)).toBe(false)
  })
})
