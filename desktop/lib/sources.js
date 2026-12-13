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

/** 带 code / hint 的错误，主进程 fail() 与前端 CaptureError 靠这两个字段出文案。 */
function captureError(code, message, hint) {
  const error = new Error(message)
  error.code = code
  error.hint = hint || ''
  return error
}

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

  /**
   * 表单写入：校验 → 去重 → 落盘。
   * 地址里的账号密码只留在本机这一个文件里，不经后端、不进安装包、不进日志。
   */
  add({ id, label, url }) {
    const cleanId = String(id || '').trim()
    const cleanUrl = String(url || '').trim()
    const cleanLabel = String(label || '').trim() || '网络摄像头'
    if (!cleanId) throw captureError('unknown', '缺少来源标识', '重开表单再试一次')
    if (cleanId === 'webcam') throw captureError('unknown', '该标识被本机摄像头占用', '换一个名称')
    if (!/^rtsps?:\/\//i.test(cleanUrl)) {
      throw captureError('unknown', '地址必须是 rtsp:// 或 rtsps://', '从摄像头后台复制完整地址')
    }

    this.ensureFile()
    let parsed
    try {
      parsed = JSON.parse(fs.readFileSync(this.filePath, 'utf8'))
    } catch {
      throw captureError('unknown', 'sources.json 不是合法 JSON', '先把该文件改回合法 JSON 再添加')
    }
    const list = Array.isArray(parsed) ? parsed : parsed.sources
    if (!Array.isArray(list)) {
      throw captureError('unknown', 'sources.json 结构不认识', '检查 sources 字段是否为数组')
    }
    if (list.some((item) => item && item.id === cleanId)) {
      throw captureError('unknown', `来源 ${cleanId} 已存在`, '换一个名称')
    }

    list.push({ id: cleanId, kind: 'rtsp', label: cleanLabel, url: cleanUrl, enabled: true })
    const payload = Array.isArray(parsed) ? list : { ...parsed, sources: list }
    fs.writeFileSync(this.filePath, JSON.stringify(payload, null, 2), 'utf8')
    // 文件里有明文账号密码：至少别让同机其它用户读走。
    // Windows 上 chmod 基本是空操作（ACL 才是真的），所以文档里另写了「本机凭据」的说明。
    try {
      fs.chmodSync(this.filePath, 0o600)
    } catch {
      /* 权限改不了不影响功能，凭据仍只在本机 */
    }

    return { id: cleanId, kind: 'rtsp', label: cleanLabel, available: true }
  }
}

module.exports = { SourceRegistry, TEMPLATE }
