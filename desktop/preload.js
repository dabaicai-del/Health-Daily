'use strict'
/* preload：唯一的渲染进程 ↔ 原生侧通道。
 *
 * 只暴露一个 window.pawnews.capture，形状与 frontend/src/capture/types.ts 的
 * NativeCaptureBridge 严格一致。contextIsolation 打开、nodeIntegration 关闭，
 * 页面代码拿不到 require/process —— 这是壳的安全底线。
 */

const { contextBridge, ipcRenderer } = require('electron')

/** 主进程统一返回 { ok, value | error }，这里还原成异常，前端按 code 分支。 */
function unwrap(result) {
  if (result && result.ok) return result.value
  const code = (result && result.error && result.error.code) || 'unknown'
  const message = (result && result.error && result.error.message) || '原生侧调用失败'
  const hint = (result && result.error && result.error.hint) || ''
  // code 打进 message 前缀：跨 context 抛异常时自定义属性可能被剥离，
  // 但字符串一定活着。前端 capture/index.ts 负责解析回来。
  const err = new Error(`[${code}] ${message}`)
  err.code = code
  err.hint = hint
  throw err
}

const invoke = (channel, ...args) => ipcRenderer.invoke(channel, ...args).then(unwrap)

contextBridge.exposeInMainWorld('pawnews', {
  app: {
    isDesktop: true,
    version: process.env.PAWNEWS_VERSION || '',
    platform: process.platform,
  },
  capture: {
    listSources: () => invoke('capture:list-sources'),
    open: (id, options) => invoke('capture:open', id, options),
    grab: (id) => invoke('capture:grab', id),
    close: (id) => invoke('capture:close', id),
    /** 连通性测试：失败也 resolve，返回 {ok,code,message,hint}，表单就地显示 */
    probe: (url) => invoke('capture:probe', url),
    /** 表单保存：地址里的账号密码只落在本机 sources.json */
    addSource: (draft) => invoke('capture:add-source', draft),
  },
  /** 打开 sources.json 所在文件夹，方便用户改地址后重启 */
  revealSources: () => invoke('app:reveal-sources'),
  /** 打开系统摄像头隐私设置，方便用户恢复桌面应用权限 */
  openCameraSettings: process.platform === 'win32' ? () => invoke('app:open-camera-settings') : undefined,
  /** 系统通知：只在真的产生了新任务时调，不要拿来做"已保存"这种提示 */
  notify: (payload) => invoke('app:notify', payload),
  /** 托盘菜单等原生入口发来的导航请求；返回取消订阅函数 */
  onNavigate: (handler) => {
    const listener = (_event, target) => handler(String(target || '/'))
    ipcRenderer.on('app:navigate', listener)
    return () => ipcRenderer.removeListener('app:navigate', listener)
  },
})
