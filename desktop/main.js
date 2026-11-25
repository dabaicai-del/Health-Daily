'use strict'
/* 桌面版主进程（Electron）。
 *
 * 职责边界：
 *   · 起一个 127.0.0.1 静态服务，把 frontend/dist 当本地站点跑（前端零改动）
 *   · 把 /api 转发到本机后端，顺手探活、没起就拉起来
 *   · 提供 RTSP 取帧 / 预览的原生能力（浏览器做不到的部分）
 *
 * 前端在浏览器里开发时，这个文件完全不参与。
 */

const { app, BrowserWindow, Menu, ipcMain, session, shell } = require('electron')
const path = require('node:path')
const fs = require('node:fs')
const http = require('node:http')
const { spawn } = require('node:child_process')

const { createAppServer } = require('./lib/server')
const { RtspPool } = require('./lib/ffmpeg')
const { SourceRegistry } = require('./lib/sources')

const PROJECT_ROOT = path.resolve(__dirname, '..')
// 打包后前端产物在 resources/web，配置要落到 userData（asar 内不可写）
const DIST_DIR = app.isPackaged
  ? path.join(process.resourcesPath, 'web')
  : path.join(PROJECT_ROOT, 'frontend', 'dist')
const BACKEND_DIR = app.isPackaged ? '' : path.join(PROJECT_ROOT, 'backend')
const API_BASE = process.env.PAWNEWS_API_BASE || 'http://127.0.0.1:8000'
// 调试壳本身时用它指向 npm run dev，改前端仍享受热更新
const DEV_URL = process.env.PAWNEWS_DEV_URL || ''

const ok = (value) => ({ ok: true, value })
const fail = (e) => ({
  ok: false,
  error: {
    code: (e && e.code) || 'unknown',
    message: (e && e.message) || String(e),
    hint: (e && e.hint) || '',
  },
})

let win = null
let appServer = null
let backendChild = null
let pool = null
let registry = null
let logFile = ''

function log(message) {
  const line = `${new Date().toISOString()} ${message}`
  console.log(line)
  if (!logFile) return
  try {
    fs.appendFileSync(logFile, line + '\n')
  } catch {
    /* 日志写不了不影响主流程 */
  }
}

/** 开发态放 desktop/sources.json（已 gitignore），打包后放 userData。 */
function sourcesPath() {
  return app.isPackaged ? path.join(app.getPath('userData'), 'sources.json') : path.join(__dirname, 'sources.json')
}

/** 探活：后端起来了返回 true，连不上就是 false，不抛。 */
function probeBackend(base, timeoutMs = 1500) {
  return new Promise((resolve) => {
    const req = http.get(`${base}/api/v1/health`, { timeout: timeoutMs }, (res) => {
      res.resume()
      resolve(res.statusCode === 200)
    })
    req.on('timeout', () => {
      req.destroy()
      resolve(false)
    })
    req.on('error', () => resolve(false))
  })
}

/** 双击即用：后端没起就替用户拉起来，起不来也不阻塞窗口，前端会显示接口错误。 */
async function ensureBackend() {
  if (process.env.PAWNEWS_SKIP_BACKEND === '1') return
  if (!BACKEND_DIR) {
    log('[backend] 打包态不托管 Python 后端，请确认 PAWNEWS_API_BASE 指向可用服务')
    return
  }
  if (await probeBackend(API_BASE)) {
    log('[backend] 已在运行，复用')
    return
  }
  if (!fs.existsSync(path.join(BACKEND_DIR, 'app', 'main.py'))) {
    log('[backend] 未找到 backend/app/main.py，跳过')
    return
  }

  const python = process.env.PAWNEWS_PYTHON || 'python'
  log(`[backend] 启动 ${python} -m uvicorn`)
  backendChild = spawn(
    python,
    ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000', '--log-level', 'warning'],
    { cwd: BACKEND_DIR, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] },
  )
  backendChild.stdout.on('data', (d) => log(`[backend] ${String(d).trim()}`))
  backendChild.stderr.on('data', (d) => log(`[backend] ${String(d).trim()}`))
  backendChild.on('error', (e) => log(`[backend] 启动失败：${e.message}`))
  backendChild.on('exit', (code) => {
    log(`[backend] 退出 code=${code}`)
    backendChild = null
  })

  for (let i = 0; i < 20; i += 1) {
    if (await probeBackend(API_BASE, 800)) {
      log('[backend] 就绪')
      return
    }
    await new Promise((r) => setTimeout(r, 400))
  }
  log('[backend] 8 秒内未就绪，先开窗口，前端会显示接口错误')
}

function stopBackend() {
  if (!backendChild) return
  const child = backendChild
  backendChild = null
  try {
    if (process.platform === 'win32') spawn('taskkill', ['/pid', String(child.pid), '/f', '/t'], { windowsHide: true })
    else child.kill('SIGTERM')
  } catch {
    /* ignore */
  }
}

function registerIpc() {
  ipcMain.handle('capture:list-sources', async () => {
    try {
      return ok(registry.list())
    } catch (e) {
      return fail(e)
    }
  })

  ipcMain.handle('capture:open', async (_event, id, options) => {
    try {
      const source = registry.resolve(id)
      if (source.kind !== 'rtsp') throw new Error(`暂不支持的来源类型：${source.kind}`)
      pool.ensure(id, source.url)

      // 给 ffmpeg 最多 2.5 秒出第一帧，连上就顺，连不上也别把 UI 卡死
      const rtsp = pool.get(id)
      for (let i = 0; i < 5 && rtsp; i += 1) {
        if (rtsp.latest) break
        await new Promise((r) => setTimeout(r, 500))
      }

      if (options && options.preview) {
        return ok({
          type: 'url',
          url: `http://127.0.0.1:${appServer.port}/preview/${encodeURIComponent(id)}`,
          deviceLabel: source.label || id,
        })
      }
      return ok({ type: 'none', deviceLabel: source.label || id })
    } catch (e) {
      return fail(e)
    }
  })

  ipcMain.handle('capture:grab', async (_event, id) => {
    try {
      const rtsp = pool.get(id)
      if (!rtsp) {
        const e = new Error('该来源尚未打开')
        e.code = 'busy'
        e.hint = '先调用 open() 再取帧'
        throw e
      }
      return ok(rtsp.grab())
    } catch (e) {
      return fail(e)
    }
  })

  ipcMain.handle('capture:close', async (_event, id) => {
    try {
      const rtsp = pool.get(id)
      if (rtsp) rtsp.stop()
      pool.sessions.delete(id)
      return ok({ closed: Boolean(rtsp) })
    } catch (e) {
      return fail(e)
    }
  })

  ipcMain.handle('app:reveal-sources', async () => {
    try {
      registry.ensureFile()
      shell.showItemInFolder(sourcesPath())
      return ok({ path: sourcesPath() })
    } catch (e) {
      return fail(e)
    }
  })
}

function createWindow() {
  win = new BrowserWindow({
    width: 1180,
    height: 840,
    minWidth: 920,
    minHeight: 640,
    title: '归巢 PawNews',
    backgroundColor: '#f7f3ec',
    show: false,
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  })

  win.once('ready-to-show', () => win.show())

  // 启动自检：白屏是打包后最常见的问题，这里把"渲染成功与否"写进日志，
  // 免得用户只能看到一片空白却不知道卡在哪。
  win.webContents.on('did-finish-load', async () => {
    try {
      const info = await win.webContents.executeJavaScript(
        `({
          nodes: document.querySelectorAll('*').length,
          text: (document.body.innerText || '').replace(/\\s+/g, ' ').slice(0, 90),
          bridge: typeof window.pawnews,
          capture: !!(window.pawnews && window.pawnews.capture)
        })`,
      )
      log(`[window] 渲染自检 nodes=${info.nodes} bridge=${info.bridge} capture=${info.capture} text="${info.text}"`)
      if (!info.nodes || info.nodes < 5) log('[window] 页面疑似空白：检查 dist 是否完整、控制台是否有报错')
    } catch (e) {
      log(`[window] 渲染自检失败：${e.message}`)
    }
  })

  const target = DEV_URL || appServer.url
  log(`[window] 加载 ${target}`)
  win.loadURL(target)

  // 外部链接交给系统浏览器，窗口本身绝不导航出去
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/i.test(url) && !/^https?:\/\/(127\.0\.0\.1|localhost)/i.test(url)) shell.openExternal(url)
    return { action: 'deny' }
  })
  win.webContents.on('will-navigate', (event, url) => {
    if (!url.startsWith(target)) event.preventDefault()
  })

  win.on('closed', () => {
    win = null
  })
}

async function bootstrap() {
  const userData = app.getPath('userData')
  try {
    fs.mkdirSync(userData, { recursive: true })
    logFile = path.join(userData, 'desktop.log')
  } catch {
    logFile = ''
  }
  log(`=== PawNews desktop v${app.getVersion()} ===`)

  Menu.setApplicationMenu(null)

  // 摄像头权限：桌面版直接放行媒体设备，其余一律拒绝
  session.defaultSession.setPermissionRequestHandler((_wc, permission, callback) => {
    callback(permission === 'media' || permission === 'display-capture')
  })

  if (!fs.existsSync(path.join(DIST_DIR, 'index.html'))) {
    log('[window] 缺少 frontend/dist/index.html')
  }

  pool = new RtspPool({ appRoot: __dirname, log })
  registry = new SourceRegistry({
    filePath: sourcesPath(),
    ffmpegAvailable: pool.available,
    ffmpegReason: pool.reason,
  })
  registry.ensureFile()
  log(`[ffmpeg] ${pool.available ? pool.ffmpegPath : '未找到（网络摄像头不可用）'}`)

  appServer = await createAppServer({ distDir: DIST_DIR, apiBase: API_BASE, previews: pool })
  log(`[server] http://127.0.0.1:${appServer.port} → ${DIST_DIR}`)

  registerIpc()
  // 先让后端就绪再开窗口：否则首屏请求打在一个还没起来的服务上，
  // 用户看到的是"正在读取…"停住，很难判断到底是壳的问题还是后端的问题。
  await ensureBackend()
  createWindow()
}

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (!win) return
    if (win.isMinimized()) win.restore()
    win.focus()
  })

  app.whenReady().then(bootstrap).catch((e) => {
    log(`[fatal] ${e && e.stack ? e.stack : e}`)
    app.quit()
  })

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })

  app.on('window-all-closed', () => app.quit())

  app.on('before-quit', () => {
    if (pool) pool.stopAll()
    stopBackend()
    if (appServer) appServer.server.close()
  })
}
