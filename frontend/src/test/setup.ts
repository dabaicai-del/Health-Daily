/* 组件测试的浏览器环境补齐。
   jsdom 没有实现这几样，而组件在模块顶层或副作用里会碰到它们，
   不桩就会以「window.matchMedia is not a function」的形式失败，
   与要验证的业务行为无关。 */
import { afterEach, vi } from 'vitest'
import { cleanup } from '@testing-library/react'

if (!window.matchMedia) {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => undefined,
      removeListener: () => undefined,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      dispatchEvent: () => false,
    }),
  })
}

if (!('ResizeObserver' in window)) {
  class ResizeObserverStub {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  Object.defineProperty(window, 'ResizeObserver', { writable: true, value: ResizeObserverStub })
}

// 每个用例结束后卸载组件，避免上一个用例的定时器与订阅污染下一个。
afterEach(() => {
  cleanup()
  vi.useRealTimers()
})
