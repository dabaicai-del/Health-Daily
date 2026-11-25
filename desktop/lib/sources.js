'use strict'
/* 画面来源注册表 —— desktop/sources.json。
 *
 * 只登记"浏览器做不到"的来源（RTSP / 本地视频文件）。本机摄像头不走这里，
 * 它由渲染进程的 getUserMedia 直接处理，能力更全（设备切换、免配置）。
 *
 * sources.json 含摄像头账号密码，已在 .gitignore 里，不入库。
 */

const fs = require('node:fs')
const path = require('node:path')

const TEMPLATE = {
  _comment: '画面来源配置。改完重启桌面版生效。url 里的密码若含 @ : / 需写成 %40 %3A %2F。',
  _examples: {
    海康: 'rtsp://用户名:密码@192.168.1.64:554/Streaming/Channels/101',
    大华: 'rtsp://用户名:密码@192.168.1.65:554/cam/realmonitor?channel=1&subtype=0',
    通用ONVIF: 'rtsp://用户名:密码@192.168.1.66:554/onvif1',
  },
  sources: [
    {
      id: 'living-room',
      kind: 'rtsp',
      label: '客厅摄像头',
      url: '',
      enabled: false,
    },
  ],
}

class SourceRegistry {
  constructor({ filePath, ffmpegAvailable, ffmpegReason }) {
    this.filePath = filePath
    this.ffmpegAvailable = ffmpegAvailable
    this.ffmpegReason = ffmpegReason
  }

  /** 首次运行写一份模板，省得用户去猜格式。 */
  ensureFile() {
    if (fs.existsSync(this.filePath)) return
    try {
      fs.mkdirSync(path.dirname(this.filePath), { recursive: true })
      fs.writeFileSync(this.filePath, JSON.stringify(TEMPLATE, null, 2), 'utf8')
    } catch {
      /* 写不了就只读内存，不影响启动 */
    }
  }

  read() {
    this.ensureFile()
    try {
      const raw = fs.readFileSync(this.filePath, 'utf8')
      const parsed = JSON.parse(raw)
      const list = Array.isArray(parsed) ? parsed : parsed.sources
      if (!Array.isArray(list)) return []
      return list.filter((s) => s && typeof s.id === 'string' && typeof s.kind === 'string')
    } catch {
      return []
    }
  }

  /** NativeSourceDescriptor[]：available 必须诚实，选不了的要给出原因。 */
  list() {
    return this.read().map((s) => {
      const enabled = s.enabled !== false
      const hasUrl = typeof s.url === 'string' && s.url.trim().length > 0
      let available = enabled && hasUrl
      let reason = ''

      if (!enabled) reason = '已在 sources.json 中禁用'
      else if (!hasUrl) reason = '尚未填写 rtsp 地址，编辑 desktop/sources.json'
      else if (s.kind === 'rtsp' && !this.ffmpegAvailable) {
        available = false
        reason = this.ffmpegReason
      }

      return {
        id: s.id,
        kind: s.kind === 'video' ? 'file' : 'rtsp',
        label: s.label || s.id,
        available,
        reason: reason || undefined,
      }
    })
  }

  resolve(id) {
    const found = this.read().find((s) => s.id === id)
    if (!found) throw new Error(`来源 ${id} 不在 sources.json 里`)
    if (found.enabled === false) throw new Error(`来源 ${id} 已被禁用`)
    if (!found.url) throw new Error(`来源 ${id} 尚未填写地址`)
    return found
  }
}

module.exports = { SourceRegistry, TEMPLATE }
