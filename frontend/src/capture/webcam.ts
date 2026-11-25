import { CaptureError, type Frame, type FrameSource, type PreviewHandle } from './types'

/** 本机摄像头：getUserMedia 只在这一处出现，页面不直接调用。 */
export function createWebcamSource(deviceId?: string): FrameSource {
  let stream: MediaStream | null = null
  let holder: HTMLVideoElement | null = null

  async function attach() {
    if (!stream) return
    const video = document.createElement('video')
    video.muted = true
    video.playsInline = true
    video.srcObject = stream
    // 离屏元素只为 grab() 提供像素源，不插入 DOM
    await video.play().catch(() => undefined)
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
        stream = await navigator.mediaDevices.getUserMedia({
          video: deviceId
            ? { deviceId: { exact: deviceId } }
            : { width: { ideal: 1280 }, height: { ideal: 720 } },
          audio: false,
        })
      } catch (error) {
        const name = (error as DOMException)?.name
        if (name === 'NotAllowedError' || name === 'SecurityError') {
          throw new CaptureError('permission_denied', '没有拿到摄像头权限', '在地址栏或系统设置里允许本页使用摄像头')
        }
        if (name === 'NotFoundError' || name === 'OverconstrainedError') {
          throw new CaptureError('no_device', '没有找到可用的摄像头', '检查设备是否插好，或改用视频文件演示')
        }
        if (name === 'NotReadableError') {
          throw new CaptureError('busy', '摄像头被其他程序占用', '关掉正在使用摄像头的会议软件后重试')
        }
        throw new CaptureError('unknown', '摄像头打开失败', '可继续使用固定机位画面演示')
      }
      await attach()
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
      stream?.getTracks().forEach((track) => track.stop())
      stream = null
      if (holder) {
        holder.srcObject = null
        holder = null
      }
    },
  }

  return source
}
