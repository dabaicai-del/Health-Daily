import { CaptureError, type Frame, type FrameSource, type PreviewHandle } from './types'

/** 本机摄像头：getUserMedia 只在这一处出现，页面不直接调用。 */
export function createWebcamSource(
  deviceId?: string,
  options: { facingMode?: 'user' | 'environment' } = {},
): FrameSource {
  let stream: MediaStream | null = null
  let holder: HTMLVideoElement | null = null

  /** 统一释放。契约要求 close() 可重复调用，这里保证多次调用安全。 */
  function release() {
    stream?.getTracks().forEach((track) => track.stop())
    stream = null
    if (holder) {
      holder.srcObject = null
      holder.remove()
      holder = null
    }
  }

  async function attach() {
    if (!stream) return
    const video = document.createElement('video')
    video.muted = true
    video.playsInline = true
    video.autoplay = true
    // iOS Safari 不解码未插入文档的 video，grab() 会一直拿不到尺寸。
    // 挂到文档但完全不可见，兼顾桌面与移动端。
    video.style.cssText = 'position:fixed;left:-9999px;top:0;width:1px;height:1px;opacity:0;pointer-events:none;'
    video.srcObject = stream
    document.body.appendChild(video)
    try {
      await video.play()
    } catch {
      // 自动播放被浏览器拦下时保留元素，grab() 会抛 busy 由调用方提示
    }
    holder = video
  }

  const source: FrameSource = {
    kind: 'webcam',
    label: '本机摄像头',

    async open(): Promise<PreviewHandle> {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new CaptureError(
          'not_supported',
          '当前环境不支持调用摄像头',
          '非安全上下文下浏览器不提供摄像头，请用 localhost 或 HTTPS 打开',
        )
      }
      try {
        const constraints: MediaStreamConstraints = {
          video: deviceId
            ? { deviceId: { exact: deviceId } }
            : {
                width: { ideal: 1280 },
                height: { ideal: 720 },
                // 拍宠物默认后置；ideal 而非 exact，桌面无后置时不会失败
                ...(options.facingMode ? { facingMode: { ideal: options.facingMode } } : {}),
              },
          audio: false,
        }
        stream = await navigator.mediaDevices.getUserMedia(constraints)
      } catch (error) {
        const name = (error as DOMException)?.name
        if (name === 'NotAllowedError' || name === 'SecurityError' || name === 'AbortError') {
          throw new CaptureError(
            'permission_denied',
            '没有拿到摄像头权限',
            '允许应用使用摄像头后，回到这里重新尝试',
          )
        }
        if (name === 'NotFoundError' || name === 'OverconstrainedError') {
          throw new CaptureError('no_device', '没有找到可用的摄像头', '检查设备是否插好，或改用视频文件演示')
        }
        if (name === 'NotReadableError') {
          throw new CaptureError('busy', '摄像头被其他程序占用', '关掉正在使用摄像头的会议软件后重试')
        }
        throw new CaptureError('unknown', '摄像头打开失败', '可继续使用固定机位画面演示')
      }
      try {
        await attach()
      } catch (error) {
        // 附着失败时流已经拿到，必须释放，否则指示灯常亮
        release()
        throw new CaptureError('busy', '摄像头画面未能就绪', '关闭后重试，或改用视频文件演示')
      }
      return { type: 'stream', stream }
    },

    async grab(): Promise<Frame> {
      if (!stream) throw new CaptureError('closed', '摄像头未打开', '先接入摄像头再取帧')
      const width = holder?.videoWidth ?? 0
      const height = holder?.videoHeight ?? 0
      if (!holder || !width || !height) {
        throw new CaptureError('busy', '画面还没就绪', '等画面出来再取帧')
      }
      const canvas = document.createElement('canvas')
      canvas.width = width
      canvas.height = height
      const ctx = canvas.getContext('2d')
      if (!ctx) throw new CaptureError('unknown', '取帧失败', '可继续使用固定机位画面演示')
      ctx.drawImage(holder, 0, 0, width, height)
      return {
        dataUrl: canvas.toDataURL('image/jpeg', 0.85),
        width,
        height,
        capturedAt: new Date().toISOString(),
      }
    },

    close() {
      release()
    },
  }

  return source
}
