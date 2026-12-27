/* 取帧层契约。
 *
 * 所有画面来源（本机摄像头 / 视频文件 / 网络摄像头 RTSP / 模拟）都实现同一个
 * FrameSource 接口，页面只调用这个接口，不直接碰 getUserMedia 或 RTSP。
 *
 * 目的：以后接网络摄像头或桌面版原生侧，只新增一个实现，六个页面一行不改。
 * 画面在本机解码；用户启用云视觉识别时，单帧发往配置的模型服务，用完即弃、不落库。
 */

export type CaptureKind = 'webcam' | 'file' | 'rtsp' | 'simulated'

export type CaptureErrorCode =
  | 'permission_denied'
  | 'no_device'
  | 'not_supported'
  | 'network'
  | 'busy'
  | 'closed'
  | 'unknown'

/** 取帧失败统一用这个错误，前端按 code 出文案，不靠猜异常文本。 */
export class CaptureError extends Error {
  code: CaptureErrorCode
  /** 给用户看的一句话处置建议，可直接渲染 */
  hint: string

  constructor(code: CaptureErrorCode, message: string, hint = '') {
    super(message)
    this.name = 'CaptureError'
    this.code = code
    this.hint = hint
  }
}

/** open() 的返回：给 <video> 用的预览通道。三种形态互斥。 */
export type PreviewHandle =
  | { type: 'stream'; stream: MediaStream }
  /** 原生侧转好的本地流地址：HLS / MJPEG / WebRTC */
  | { type: 'url'; url: string }
  /** 只抽帧、不预览 */
  | { type: 'none' }

export interface Frame {
  /** 单帧 dataURL，供用户主动启用的视觉识别使用，不落库 */
  dataUrl: string
  width: number
  height: number
  capturedAt: string
}

export interface FrameSource {
  readonly kind: CaptureKind
  readonly label: string
  /** 打开来源。权限只在这里请求，不在组件挂载时请求。 */
  open(): Promise<PreviewHandle>
  /** 取一帧。画面未就绪时抛 busy，不要返回空白图。 */
  grab(): Promise<Frame>
  /** 释放设备。必须可重复调用。 */
  close(): void
}

/* ---------- 桌面版原生侧桥接契约 ---------- */

export interface NativeSourceDescriptor {
  id: string
  kind: CaptureKind
  label: string
  available: boolean
  /** 不可用时给用户看的原因 */
  reason?: string
}

/** 「添加摄像头」表单提交的内容。密码在 url 里，不会离开本机。 */
export interface CameraDraft {
  id: string
  label: string
  url: string
}

/** 连通性测试结果。**不抛异常**：失败也是一种结果，表单要能就地显示原因。 */
export interface ProbeResult {
  ok: boolean
  code: CaptureErrorCode
  /** 给用户看的一句话，例如「认证失败」 */
  message: string
  /** 该怎么处置，例如「检查账号密码」 */
  hint: string
}

/**
 * Electron preload 或 Tauri command 注入到 window.pawnews.capture。
 * 浏览器里为 undefined —— 这就是"是否桌面版"的判据，不需要读 UA。
 *
 * `probe` 与 `addSource` 是后来加的，声明成可选：旧版桌面壳没有这两个方法时，
 * 页面要降级成「只能手改 sources.json」而不是崩掉。
 */
export interface NativeCaptureBridge {
  listSources(): Promise<NativeSourceDescriptor[]>
  open(id: string, options?: { preview?: boolean }): Promise<PreviewHandle & { deviceLabel?: string }>
  grab(id: string): Promise<Frame>
  close(id: string): Promise<void>
  probe?(url: string): Promise<ProbeResult>
  addSource?(draft: CameraDraft): Promise<NativeSourceDescriptor>
  removeSource?(id: string): Promise<{ removed: boolean }>
}

declare global {
  interface Window {
    pawnews?: {
      capture?: NativeCaptureBridge
      /** Open the operating system camera privacy settings from the desktop app. */
      openCameraSettings?: () => Promise<{ opened: boolean }>
      /** 桌面壳的系统通知。浏览器里没有这个桥，调用方必须自己判空。 */
      notify?: (payload: { title: string; body: string }) =>
        Promise<{ shown: boolean; reason?: string }>
      /** 托盘等原生入口发来的路由切换；返回取消订阅函数 */
      onNavigate?: (handler: (path: string) => void) => () => void
    }
  }
}
