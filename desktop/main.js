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

const { app, BrowserWindow, Menu, Notification, Tray, ipcMain, nativeImage, session, shell } = require('electron')
const path = require('node:path')
const fs = require('node:fs')
const http = require('node:http')
const { spawn } = require('node:child_process')

const { createAppServer } = require('./lib/server')
const { createMediaAuth } = require('./lib/media_auth')
const os = require('node:os')
const { RtspPool } = require('./lib/ffmpeg')
const { SourceRegistry } = require('./lib/sources')
const { probeUrl } = require('./lib/probe')

const PROJECT_ROOT = path.resolve(__dirname, '..')

// 数据目录固定成 ASCII 名，不跟随产品名：名字以后再改，用户已经建好的
// 宠物档案和填好的 Key 不该跟着搬家。也顺带避开中文路径的麻烦——
// 这个路径会原样传给 Python 后端。
app.setPath('userData', path.join(app.getPath('appData'), 'pawnews-desktop'))
// 打包后前端产物在 resources/web，配置要落到 userData（asar 内不可写）
const DIST_DIR = app.isPackaged
  ? path.join(process.resourcesPath, 'web')
  : path.join(PROJECT_ROOT, 'frontend', 'dist')
const BACKEND_DIR = app.isPackaged ? '' : path.join(PROJECT_ROOT, 'backend')
// 打包态随包分发的后端可执行文件（PyInstaller 产物，见 package.json 的 extraResources）
const PACKAGED_BACKEND = app.isPackaged
  ? path.join(
      process.resourcesPath,
      'backend',
      process.platform === 'win32' ? 'pawnews-server.exe' : 'pawnews-server',
    )
  : ''
const API_BASE = process.env.PAWNEWS_API_BASE || 'http://127.0.0.1:8000'

/* ---------------------------------------------------------------- 预览服务的可见范围

   默认只绑回环：`/preview/:id` 会把摄像头画面交给请求方，绑到局域网等于对同网段公开。
   手机要看的场景必须显式设 `PAWNEWS_MEDIA_HOST`，此时预览地址一律带 10 分钟有效的
   签名 token（见 lib/media_auth.js）。找不到局域网地址时**仍退回只绑本机**，
   而不是绑了 0.0.0.0 却给前端一个连不上的地址。
*/
const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1'])

function firstLanAddress() {
  const faces = os.networkInterfaces()
  for (const name of Object.keys(faces)) {
    for (const item of faces[name] || []) {
      if (item.family === 'IPv4' && !item.internal) return item.address
    }
  }
  return null
}

function resolveMediaHost(raw) {
  const wanted = String(raw || '').trim()
  if (!wanted || LOOPBACK_HOSTS.has(wanted)) return { host: '127.0.0.1', lan: false }
  if (wanted === '0.0.0.0' || wanted === 'lan') {
    const address = firstLanAddress()
    if (!address) return { host: '127.0.0.1', lan: false, note: '没找到局域网地址，仍只绑定本机' }
    return { host: '0.0.0.0', lan: true, address }
  }
  return { host: wanted, lan: !LOOPBACK_HOSTS.has(wanted), address: wanted }
}

const MEDIA = resolveMediaHost(process.env.PAWNEWS_MEDIA_HOST)
const MEDIA_HOST = MEDIA.host
// 进程级密钥：重启后旧预览地址全部失效，不需要额外的吊销表
const MEDIA_AUTH = createMediaAuth()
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
let tray = null
let appServer = null
let backendChild = null
let pool = null
let registry = null
let logFile = ''

/* 终端可能比进程先死：从某个 shell 或后台任务里启动 Electron，那个父进程退出后
   stdout 就成了一条断掉的管道，下一次 console.log 抛 `EPIPE: broken pipe`，
   把主进程带崩并弹出「A JavaScript error occurred in the main process」。
   这不是假设 —— 实测弹过一次。两道防线：
   1) 进程级吞掉 stdout/stderr 的 EPIPE（别的库打日志也不会崩）；
   2) `log()` 自己永不抛，而且先落盘再打控制台。 */
for (const stream of [process.stdout, process.stderr]) {
  if (!stream || typeof stream.on !== 'function') continue
  stream.on('error', (error) => {
    if (error && error.code === 'EPIPE') return
  })
}

function log(message) {
  const line = `${new Date().toISOString()} ${message}`
  /* 先写文件：控制台断掉时，这几行恰恰是排查启动失败最需要的 */
  if (logFile) {
    try {
      fs.appendFileSync(logFile, line + '\n')
    } catch {
      /* 日志写不了不影响主流程 */
    }
  }
  try {
    console.log(line)
  } catch {
    /* 管道已断，丢掉这一行；不要因为打不出日志把应用弄崩 */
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

/** 首启动把配置复制到 userData，用户之后可直接在这个文件里改 Key。
 *  只在打包态做：源码态的配置本来就在 backend/.env。
 *
 *  优先级：随包的 `.env`（打正式版时会把本机配置一起带上，装完即用）
 *        > `.env.example`（只有模板，用户得自己填 Key，否则降级 demo）。
 *  落点是 userData 而不是安装目录：安装目录可能只读，且升级会覆盖；
 *  放 userData 后用户改一次就长期有效，卸载重装也不丢。 */
function ensureEnvTemplate() {
  if (!app.isPackaged) return
  const target = path.join(app.getPath('userData'), '.env')
  if (fs.existsSync(target)) return

  const bundled = path.join(process.resourcesPath, 'backend', '.env')
  const example = path.join(process.resourcesPath, 'backend', '.env.example')
  const source = fs.existsSync(bundled) ? bundled : example
  if (!fs.existsSync(source)) {
    log('[env] 未随包携带 .env / .env.example，跳过快进')
    return
  }
  try {
    fs.copyFileSync(source, target)
    log(
      source === bundled
        ? `[env] 已释放随包配置 ${target}（含 Key，装完即可用）`
        : `[env] 已生成配置模板 ${target}（填好 Key 后重启生效）`,
    )
  } catch (e) {
    log(`[env] 配置复制失败：${e.message}`)
  }
}

/** 双击即用：后端没起就替用户拉起来，起不来也不阻塞窗口，前端会显示接口错误。
 *
 *  两种启动方式：
 *    · 源码态 —— spawn `python -m uvicorn`，改后端代码立即生效
 *    · 打包态 —— spawn 随包分发的 pawnews-server.exe（PyInstaller 产物），
 *                用户机器不需要装 Python
 */
async function ensureBackend() {
  if (process.env.PAWNEWS_SKIP_BACKEND === '1') return
  if (await probeBackend(API_BASE)) {
    log('[backend] 已在运行，复用')
    return
  }

  const port = String(new URL(API_BASE).port || '8000')

  // 打包态优先用内置后端；找不到才提示用户自行提供
  if (app.isPackaged) {
    if (!fs.existsSync(PACKAGED_BACKEND)) {
      log(`[backend] 未找到内置后端 ${PACKAGED_BACKEND}，请确认 PAWNEWS_API_BASE 指向可用服务`)
      return
    }
    log(`[backend] 启动内置后端 pawnews-server --port ${port}`)
    backendChild = spawn(PACKAGED_BACKEND, ['--port', port], {
      cwd: path.dirname(PACKAGED_BACKEND),
      windowsHide: true,
      stdio: ['ignore', 'pipe', 'pipe'],
      // 让后端把 .env 与立绘数据写到 userData，而不是安装目录（可能只读）
      env: { ...process.env, PAWNEWS_USER_DIR: app.getPath('userData') },
    })
    attachBackendLogs()
    // 首次启动要解压依赖，给足 25 秒（每 500ms 探一次）
    await waitForBackend(50)
    return
  }

  if (!BACKEND_DIR) return
  if (!fs.existsSync(path.join(BACKEND_DIR, 'app', 'main.py'))) {
    log('[backend] 未找到 backend/app/main.py，跳过')
    return
  }

  const python = process.env.PAWNEWS_PYTHON || 'python'
  log(`[backend] 启动 ${python} -m uvicorn`)
  backendChild = spawn(
    python,
    ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', port, '--log-level', 'warning'],
    { cwd: BACKEND_DIR, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] },
  )
  attachBackendLogs()
  await waitForBackend(16)
}

function attachBackendLogs() {
  if (!backendChild) return
  backendChild.stdout.on('data', (d) => log(`[backend] ${String(d).trim()}`))
  backendChild.stderr.on('data', (d) => log(`[backend] ${String(d).trim()}`))
  backendChild.on('error', (e) => log(`[backend] 启动失败：${e.message}`))
  backendChild.on('exit', (code) => {
    log(`[backend] 退出 code=${code}`)
    backendChild = null
  })
}

async function waitForBackend(rounds) {
  for (let i = 0; i < rounds; i += 1) {
    if (await probeBackend(API_BASE, 800)) {
      log('[backend] 就绪')
      return
    }
    await new Promise((r) => setTimeout(r, 500))
  }
  log(`[backend] ${(rounds * 0.5).toFixed(0)} 秒内未就绪，先开窗口，前端会显示接口错误`)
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

      // 超时仍无帧：返回明确的网络错误，别让页面显示一个永远黑屏的地址
      if (!rtsp || !rtsp.latest) {
        rtsp?.stop()
        pool.sessions.delete(id)
        const e = new Error('网络摄像头没有返回画面')
        e.code = 'network'
        e.hint = '检查 RTSP 地址、账号密码与网络；新设备默认 H.265 时请改用 H.264 子码流'
        throw e
      }

      if (options && options.preview) {
        return ok({
          type: 'url',
          url: previewUrl(id),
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

  // 保存前的连通性测试。**永不抛异常**：失败也是一种结果，表单要就地显示原因。
  ipcMain.handle('capture:probe', async (_event, url) => {
    try {
      const result = await probeUrl({ ffmpegPath: pool.ffmpegPath, url })
      log(`[probe] ${result.ok ? 'ok' : result.code} ${result.message}`)
      return ok(result)
    } catch (e) {
      return ok({ ok: false, code: 'unknown', message: '连通性测试异常', hint: String(e && e.message ? e.message : e), stderr: '' })
    }
  })

  ipcMain.handle('capture:add-source', async (_event, draft) => {
    try {
      const descriptor = registry.add(draft || {})
      log(`[sources] 已添加 ${descriptor.id}`)
      return ok(descriptor)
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

  /**
   * 系统通知。渲染进程只在「真的产生了新任务」时调它。
   *
   * Windows 上要弹出来，必须三件齐：主进程设过 AppUserModelId、用 new Notification、
   * 且应用有可用的开始菜单快捷方式（打包后由 electron-builder 生成）。
   * 开发态（npm start）通常也能弹，但偶尔会被系统静音策略吞掉 —— 那是环境问题，不是代码问题。
   */
  ipcMain.handle('app:notify', async (_event, payload) => {
    try {
      if (!Notification.isSupported()) {
        return ok({ shown: false, reason: '系统不支持桌面通知' })
      }
      const title = String((payload && payload.title) || '爪讯').slice(0, 64)
      const body = String((payload && payload.body) || '').slice(0, 200)
      const notification = new Notification({ title, body })
      notification.on('click', focusWindow)
      notification.show()
      return ok({ shown: true })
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
    title: '爪讯 Pawnews',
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

/** 预览地址：局域网模式下用本机局域网 IP，并带上 10 分钟有效的签名 token。 */
function previewUrl(id) {
  const host = MEDIA.lan && MEDIA.address ? MEDIA.address : '127.0.0.1'
  const token = MEDIA_AUTH.sign(id)
  return `http://${host}:${appServer.port}/preview/${encodeURIComponent(id)}?token=${encodeURIComponent(token)}`
}

/** 把窗口拉到前台。托盘点击、通知点击、第二个实例都走这里，行为必须一致。 */
function focusWindow() {
  if (!win) {
    createWindow()
    return
  }
  if (win.isMinimized()) win.restore()
  win.show()
  win.focus()
}

/**
 * 托盘：赛题 2 的「系统级」最便宜的实证 —— 关掉窗口也还能从任务栏角落找到它。
 *
 * 图标必须是 png/ico 而不是从立绘缩，16 px 下立绘会糊成一团（见 assets/make_tray_icon.py）。
 * 找不到图标时**跳过托盘而不是崩**：少一个入口不能让整个桌面版起不来。
 */
function createTray() {
  const iconPath = path.join(__dirname, 'assets', 'tray.png')
  let icon = nativeImage.createFromPath(iconPath)
  if (icon.isEmpty()) {
    log(`[tray] 图标缺失（${iconPath}），跳过托盘`)
    return
  }
  icon = icon.resize({ width: 16, height: 16 })
  tray = new Tray(icon)
  tray.setToolTip('爪讯 Pawnews')
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: '打开爪讯', click: focusWindow },
    {
      label: '今日任务',
      click: () => {
        focusWindow()
        // 渲染进程订阅 app:navigate 后切路由；浏览器里没有托盘，也就没有这条消息
        if (win) win.webContents.send('app:navigate', '/tasks')
      },
    },
    { type: 'separator' },
    { label: '退出', click: () => app.quit() },
  ]))
  tray.on('click', focusWindow)
  log('[tray] 已创建')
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

  // Windows 通知的稳定性依赖它：不设或与打包 appId 不一致时，通知可能不显示或点了不回到应用。
  // 必须与 package.json 的 build.appId 保持一致（cn.pawnews.desktop）。
  app.setAppUserModelId('cn.pawnews.desktop')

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

  appServer = await createAppServer({
    distDir: DIST_DIR,
    apiBase: API_BASE,
    previews: pool,
    host: MEDIA_HOST,
    mediaAuth: MEDIA_AUTH,
  })
  log(`[server] http://127.0.0.1:${appServer.port} → ${DIST_DIR}`)
  log(MEDIA.lan
    ? `[media] 局域网 http://${MEDIA.address}:${appServer.port}（预览需 token，10 分钟有效）`
    : '[media] 只绑定 127.0.0.1，仅本机可预览')

  registerIpc()
  // 首启动给用户一份可编辑的配置模板（含各家 Key 的填法），不然装完不知道去哪配
  ensureEnvTemplate()
  // 先让后端就绪再开窗口：否则首屏请求打在一个还没起来的服务上，
  // 用户看到的是"正在读取…"停住，很难判断到底是壳的问题还是后端的问题。
  await ensureBackend()
  createWindow()
  createTray()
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
