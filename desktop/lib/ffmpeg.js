'use strict'
/* RTSP 抽帧 —— 桌面版存在的真正理由。
 *
 * 浏览器拿不到 RTSP，因为那是原生 socket + 解码的活。这里用 ffmpeg 子进程
 * 拉流、按 4fps 解成 MJPEG 送 stdout，主进程负责：
 *   · 按 SOI/EOI 切出单帧，只保留最新一帧（grab 用）
 *   · 把同一帧推给所有 MJPEG 订阅者（<img src> 直接可播，延迟 <1s）
 *   · 进程死了自动重连，答辩现场网络抖一下不至于整场挂掉
 *
 * 画面全程只在本机内存里流转，不上传、不落盘 —— 与产品主张一致。
 */

const { spawn } = require('node:child_process')
const fs = require('node:fs')
const path = require('node:path')

const SOI = Buffer.from([0xff, 0xd8])
const EOI = Buffer.from([0xff, 0xd9])
const MAX_BUFFER = 8 * 1024 * 1024
const FRAME_STALE_MS = 8000

function captureError(code, message, hint) {
  const err = new Error(message)
  err.code = code
  err.hint = hint || ''
  return err
}

/** 从 JPEG 头部读宽高（SOF0/SOF1/SOF2 段）。读不到就给 0，不猜。 */
function jpegSize(buf) {
  let i = 2
  while (i + 9 < buf.length) {
    if (buf[i] !== 0xff) {
      i += 1
      continue
    }
    const marker = buf[i + 1]
    if (marker === 0xd8 || marker === 0x01 || (marker >= 0xd0 && marker <= 0xd7)) {
      i += 2
      continue
    }
    if (marker === 0xda || marker === 0xd9) break
    const len = buf.readUInt16BE(i + 2)
    const isSof = marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc
    if (isSof) return { height: buf.readUInt16BE(i + 5), width: buf.readUInt16BE(i + 7) }
    if (len < 2) break
    i += 2 + len
  }
  return { width: 0, height: 0 }
}

/** asar 内的 exe 无法被 spawn（Electron 不会替你解包可执行文件），
 *  打包后 installer 报的路径在 app.asar 里，要改指 app.asar.unpacked。 */
function unpackAsarExe(p) {
  if (!p || !p.includes('app.asar') || p.includes('app.asar.unpacked')) return p
  const unpacked = p.replace(/app\.asar([\\/])/, 'app.asar.unpacked$1')
  try {
    fs.accessSync(unpacked, fs.constants.X_OK)
    return unpacked
  } catch {
    return p
  }
}

/** 找 ffmpeg：环境变量 → desktop/bin → 系统 PATH → 常见位置 → npm 内置兜底。
 *  顺序是有意的：优先用户装的新版（解码器全），npm 附带的 4.1 只作最后兜底。 */
function findFfmpeg(appRoot) {
  const exe = process.platform === 'win32' ? 'ffmpeg.exe' : 'ffmpeg'
  const candidates = []

  if (process.env.PAWNEWS_FFMPEG) candidates.push(process.env.PAWNEWS_FFMPEG)
  candidates.push(path.join(appRoot, 'bin', exe))

  for (const dir of (process.env.PATH || '').split(path.delimiter)) {
    if (dir) candidates.push(path.join(dir, exe))
  }
  if (process.platform === 'win32') {
    candidates.push(
      'C:\\ffmpeg\\bin\\ffmpeg.exe',
      path.join(process.env.LOCALAPPDATA || '', 'Microsoft', 'WinGet', 'Links', 'ffmpeg.exe'),
      'C:\\ProgramData\\chocolatey\\bin\\ffmpeg.exe',
    )
  } else {
    candidates.push('/opt/homebrew/bin/ffmpeg', '/usr/local/bin/ffmpeg', '/usr/bin/ffmpeg')
  }

  for (const candidate of candidates) {
    try {
      if (!candidate) continue
      fs.accessSync(candidate, fs.constants.X_OK)
      return unpackAsarExe(candidate)
    } catch {
      /* 下一个 */
    }
  }

  // 兜底：npm 附带的二进制，保证"装了 node_modules 就能连摄像头"
  try {
    const bundled = require('@ffmpeg-installer/ffmpeg')
    if (bundled && bundled.path) {
      const resolved = unpackAsarExe(bundled.path)
      fs.accessSync(resolved, fs.constants.X_OK)
      return resolved
    }
  } catch {
    /* 没装就继续返回 null */
  }

  return null
}

/** 单路 RTSP 会话：一个 ffmpeg 进程同时服务抽帧与 MJPEG 预览。 */
class RtspSession {
  /**
   * @param {object} options
   * @param {string} options.id 来源 id
   * @param {string} options.url rtsp:// 地址
   * @param {string} options.ffmpegPath ffmpeg 可执行文件
   * @param {number} [options.fps] 抽帧帧率，默认 4
   * @param {(msg: string) => void} [options.log]
   */
  constructor({ id, url, ffmpegPath, fps = 4, log = () => {} }) {
    this.id = id
    this.url = url
    this.ffmpegPath = ffmpegPath
    this.fps = fps
    this.log = log

    this.proc = null
    this.clients = new Set()
    this.buf = Buffer.alloc(0)
    this.latest = null
    this.latestAt = 0
    this.stopped = false
    this.retries = 0
    this.lastError = ''
    this.startedAt = 0
  }

  get running() {
    return Boolean(this.proc)
  }

  start() {
    if (this.proc) return this
    this.stopped = false
    this._spawn()
    return this
  }

  _spawn() {
    const args = [
      '-hide_banner',
      '-loglevel', 'error',
      '-rtsp_transport', 'tcp',
      '-fflags', 'nobuffer',
      '-flags', 'low_delay',
      '-i', this.url,
      '-an', '-sn', '-dn',
      '-vf', `fps=${this.fps}`,
      '-q:v', '4',
      '-f', 'mjpeg',
      '-',
    ]

    this.log(`[rtsp:${this.id}] spawn ${this.ffmpegPath}`)
    const proc = spawn(this.ffmpegPath, args, { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] })
    this.proc = proc
    this.startedAt = Date.now()
    this.buf = Buffer.alloc(0)

    proc.stdout.on('data', (chunk) => this._onData(chunk))

    let stderrTail = ''
    proc.stderr.on('data', (chunk) => {
      stderrTail = (stderrTail + chunk.toString('utf8')).slice(-800)
    })

    proc.on('error', (err) => {
      this.lastError = `无法启动 ffmpeg：${err.message}`
      this.log(`[rtsp:${this.id}] ${this.lastError}`)
      this.proc = null
    })

    proc.on('exit', (code) => {
      this.proc = null
      if (this.stopped) return
      this.lastError = stderrTail.trim() || `ffmpeg 退出，code=${code}`
      this.log(`[rtsp:${this.id}] ${this.lastError}`)
      // 起来没多久就退出，多半是地址/账号/编码问题；重连三次仍失败就停手，
      // 避免对着一个错密码的地址无限重试刷日志。
      const lived = Date.now() - this.startedAt
      this.retries = lived > 10000 ? 0 : this.retries + 1
      if (this.retries <= 3) {
        setTimeout(() => {
          if (!this.stopped && !this.proc) this._spawn()
        }, 2000)
      }
    })
  }

  _onData(chunk) {
    this.buf = this.buf.length ? Buffer.concat([this.buf, chunk]) : chunk
    if (this.buf.length > MAX_BUFFER) this.buf = this.buf.subarray(this.buf.length - 1024 * 1024)

    let guard = 0
    while (guard++ < 64) {
      const start = this.buf.indexOf(SOI)
      if (start < 0) {
        if (this.buf.length > 1) this.buf = this.buf.subarray(this.buf.length - 1)
        return
      }
      const end = this.buf.indexOf(EOI, start + 2)
      if (end < 0) {
        if (start > 0) this.buf = this.buf.subarray(start)
        return
      }
      const jpeg = Buffer.from(this.buf.subarray(start, end + 2))
      this.buf = this.buf.subarray(end + 2)
      if (jpeg.length > 512) this._publish(jpeg)
    }
  }

  _publish(jpeg) {
    this.latest = jpeg
    this.latestAt = Date.now()
    this.retries = 0

    if (!this.clients.size) return
    const head = Buffer.from(
      `--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ${jpeg.length}\r\n\r\n`,
    )
    const tail = Buffer.from('\r\n')
    for (const res of this.clients) {
      try {
        res.write(head)
        res.write(jpeg)
        res.write(tail)
      } catch {
        this.clients.delete(res)
      }
    }
  }

  /** 抢一帧。没就绪就抛 busy，绝不返回空白图 —— 空白图会被模型当成"画面没人"。 */
  grab() {
    if (!this.latest) {
      throw captureError(
        this.lastError ? 'network' : 'busy',
        this.lastError ? `取帧失败：${this.lastError}` : '画面尚未就绪',
        this.lastError
          ? '检查摄像头地址、账号密码与网段，确认电脑能 ping 通设备'
          : '等两秒再取帧；仍失败就检查网络摄像头是否在线',
      )
    }
    if (Date.now() - this.latestAt > FRAME_STALE_MS) {
      throw captureError(
        'network',
        '画面已停止更新（超过 8 秒无新帧）',
        '检查摄像头电源与网络，或重新连接该来源',
      )
    }
    const size = jpegSize(this.latest)
    return {
      dataUrl: `data:image/jpeg;base64,${this.latest.toString('base64')}`,
      width: size.width,
      height: size.height,
      capturedAt: new Date(this.latestAt).toISOString(),
    }
  }

  /** 挂一个 MJPEG 客户端（<img src> 用），返回取消函数。 */
  subscribe(res) {
    if (!this.running) this.start()
    res.writeHead(200, {
      'content-type': 'multipart/x-mixed-replace; boundary=frame',
      'cache-control': 'no-store, no-cache, must-revalidate',
      connection: 'close',
    })
    this.clients.add(res)
    const drop = () => this.clients.delete(res)
    res.on('close', drop)
    res.on('error', drop)
    return drop
  }

  stop() {
    this.stopped = true
    this.clients.forEach((res) => {
      try {
        res.end()
      } catch {
        /* ignore */
      }
    })
    this.clients.clear()
    if (this.proc) {
      const proc = this.proc
      this.proc = null
      try {
        if (process.platform === 'win32') spawn('taskkill', ['/pid', String(proc.pid), '/f', '/t'], { windowsHide: true })
        else proc.kill('SIGTERM')
      } catch {
        /* ignore */
      }
    }
    this.latest = null
    this.buf = Buffer.alloc(0)
  }
}

/** 会话表：id → RtspSession，同时作为 /preview/:id 的注册表。 */
class RtspPool {
  constructor({ appRoot, log }) {
    this.appRoot = appRoot
    this.log = log || (() => {})
    this.ffmpegPath = findFfmpeg(appRoot)
    this.sessions = new Map()
  }

  get available() {
    return Boolean(this.ffmpegPath)
  }

  get reason() {
    return this.available
      ? ''
      : '未找到 ffmpeg，网络摄像头不可用。安装后重启桌面版即可（winget install Gyan.FFmpeg）。'
  }

  ensure(id, url) {
    if (!this.available) {
      throw captureError('not_supported', '未找到 ffmpeg，无法拉取网络摄像头', this.reason)
    }
    let session = this.sessions.get(id)
    if (!session) {
      session = new RtspSession({ id, url, ffmpegPath: this.ffmpegPath, log: this.log })
      this.sessions.set(id, session)
    }
    if (!session.running) session.start()
    return session
  }

  get(id) {
    return this.sessions.get(id) || null
  }

  /** server.js 的 /preview/:id 入口 */
  open(id, res) {
    const session = this.sessions.get(id)
    if (!session) return false
    session.subscribe(res)
    return true
  }

  stopAll() {
    this.sessions.forEach((s) => s.stop())
    this.sessions.clear()
  }
}

module.exports = { RtspPool, RtspSession, findFfmpeg, jpegSize }
