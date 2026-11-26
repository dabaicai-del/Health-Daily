import { createWebcamSource } from './webcam'
import {
  CaptureError,
  type CaptureErrorCode,
  type CaptureKind,
  type FrameSource,
  type NativeCaptureBridge,
} from './types'

export * from './types'
export { createWebcamSource } from './webcam'

/** 桌面版原生侧是否注入（Electron preload / Tauri command）。浏览器里为 null。 */
export function nativeBridge(): NativeCaptureBridge | null {
  return typeof window !== 'undefined' ? (window.pawnews?.capture ?? null) : null
}

export const isDesktop = () => nativeBridge() !== null

const KNOWN_CODES: CaptureErrorCode[] = [
  'permission_denied',
  'no_device',
  'not_supported',
  'network',
  'busy',
  'closed',
  'unknown',
]

/** 原生侧的错误码约定放在 message 前缀 [code] 里 —— 跨 context 抛异常时
 *  自定义属性会被剥离，字符串不会。这里还原成 CaptureError，页面按 code 分支即可。 */
function normalizeNativeError(err: unknown): CaptureError {
  if (err instanceof CaptureError) return err
  const raw = err instanceof Error ? err.message : String(err)
  const matched = /^\[([a-z_]+)\]\s*/.exec(raw)
  const code = matched?.[1] as CaptureErrorCode | undefined
  const message = matched ? raw.slice(matched[0].length) : raw
  const hint = (err as { hint?: string } | null)?.hint ?? ''
  return new CaptureError(code && KNOWN_CODES.includes(code) ? code : 'unknown', message, hint)
}

/** 网络摄像头（RTSP）：流由原生侧拉取并转本地流，浏览器里给明确错误而不是崩。 */
function createRtspSource(sourceId: string): FrameSource {
  const source: FrameSource = {
    kind: 'rtsp',
    label: '网络摄像头',
    async open() {
      const bridge = nativeBridge()
      if (!bridge) {
        throw new CaptureError(
          'not_supported',
          '网络摄像头需要在桌面版中接入',
          '浏览器无法直接播放 RTSP，请改用桌面版或本地视频文件',
        )
      }
      try {
        return await bridge.open(sourceId, { preview: true })
      } catch (err) {
        throw normalizeNativeError(err)
      }
    },
    async grab() {
      const bridge = nativeBridge()
      if (!bridge) throw new CaptureError('not_supported', '网络摄像头需要在桌面版中接入', '')
      try {
        return await bridge.grab(sourceId)
      } catch (err) {
        throw normalizeNativeError(err)
      }
    },
    close() {
      void nativeBridge()
        ?.close(sourceId)
        .catch(() => undefined)
    },
  }
  return source
}

/**
 * 取帧层唯一工厂。页面按来源拿到统一的 FrameSource，不关心背后是
 * getUserMedia、ffmpeg 抽帧还是录好的文件。
 */
export function createFrameSource(
  kind: CaptureKind,
  options: { deviceId?: string; sourceId?: string; facingMode?: 'user' | 'environment' } = {},
): FrameSource {
  switch (kind) {
    case 'webcam':
      return createWebcamSource(options.deviceId, { facingMode: options.facingMode })
    case 'rtsp':
      return createRtspSource(options.sourceId ?? 'default')
    case 'file':
      throw new CaptureError('not_supported', '视频文件请用文件选择器直接传入', '选择视频后由播放器截帧，不需要建来源')
    case 'simulated':
      throw new CaptureError('not_supported', '模拟来源由后端生成事件', '不需要取帧，直接调用事件检测接口')
    default:
      throw new CaptureError('not_supported', '未知的画面来源', '')
  }
}

/** 客户端取帧类型 → 上报给后端的 source 值。契约见 docs/api.md 第 3 节。 */
export function toSourceKind(kind: CaptureKind, isDjiDevice = false): 'dji' | 'camera' | 'rtsp' | 'video' | 'simulated' {
  if (kind === 'webcam') return isDjiDevice ? 'dji' : 'camera'
  if (kind === 'file') return 'video'
  if (kind === 'rtsp') return 'rtsp'
  return 'simulated'
}
