/* 逐帧渲染虚拟形象：起静态服务 → 连 headless Chrome → 按物种/状态/角度截图。
 *
 * 用法：
 *   node scripts/avatar3d/build.mjs                 # 猫狗两套，24 角度 + 6 状态
 *   node scripts/avatar3d/build.mjs --species cat   # 只渲猫
 *   node scripts/avatar3d/build.mjs --angles 24
 *   AVATAR_CDP_PORT=8811 node scripts/avatar3d/build.mjs
 *
 * 为什么不用 9222：本机 Windows 把 9160–9859 整段保留给 Hyper-V，Chrome 绑不上，
 * 会报 bind() 0x271D 然后 devtools 端口永远不出现。默认改用保留段之外的 8811。
 *
 * 产物：runs/avatar3d/frames/{species}-turn-{00..23}.png
 *       runs/avatar3d/frames/{species}-{state}-front.png
 * 之后由 scripts/avatar3d/pack.py 压成 WebP 放进前端。
 */
import { spawn } from 'node:child_process'
import fs from 'node:fs'
import fsp from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { startServer } from './server.mjs'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '../..')
const OUT = path.join(ROOT, 'runs', 'avatar3d', 'frames')
const SIZE = 1024
const CHROME_CANDIDATES = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
]

const argv = process.argv.slice(2)
const opt = (name, fallback) => {
  const i = argv.indexOf(`--${name}`)
  return i >= 0 && argv[i + 1] ? argv[i + 1] : fallback
}
const SPECIES = opt('species', 'all')
const ANGLES = Number(opt('angles', '24'))
const PORT = Number(opt('port', '8011'))
const CDP_PORT = Number(process.env.AVATAR_CDP_PORT || opt('cdp', '8811'))
const STATES = ['idle', 'playing', 'sleeping', 'eating', 'alert', 'abnormal']
const CDP = `http://127.0.0.1:${CDP_PORT}`

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

async function cdpTargets() {
  try {
    const res = await fetch(`${CDP}/json/list`)
    return await res.json()
  } catch {
    return null
  }
}

async function ensureChrome() {
  if (await cdpTargets()) return null
  const exe = CHROME_CANDIDATES.find((p) => fs.existsSync(p))
  if (!exe) throw new Error('没有找到 Chrome/Edge，无法离屏渲染')
  const profile = path.join(ROOT, 'runs', 'avatar3d', `chrome-${CDP_PORT}`)
  let stderr = ''
  const child = spawn(exe, [
    '--headless=new',
    `--remote-debugging-port=${CDP_PORT}`,
    '--remote-debugging-address=127.0.0.1',
    `--user-data-dir=${profile}`,
    '--use-angle=swiftshader',
    '--enable-unsafe-swiftshader',
    '--hide-scrollbars',
    '--mute-audio',
    '--no-first-run',
    '--disable-extensions',
    'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe'] })
  child.stderr?.on('data', (chunk) => { stderr = (stderr + chunk.toString()).slice(-1200) })
  for (let i = 0; i < 60; i += 1) {
    await sleep(250)
    if (await cdpTargets()) return child
  }
  child.kill()
  throw new Error(`Chrome 调试端口 ${CDP_PORT} 未就绪：${stderr.replace(/\s+/g, ' ').slice(-400)}`)
}

function connect(wsUrl) {
  const ws = new WebSocket(wsUrl)
  const pending = new Map()
  let seq = 0
  ws.addEventListener('message', (event) => {
    const msg = JSON.parse(event.data)
    if (!msg.id || !pending.has(msg.id)) return
    const { resolve, reject } = pending.get(msg.id)
    pending.delete(msg.id)
    msg.error ? reject(new Error(JSON.stringify(msg.error))) : resolve(msg.result)
  })
  const ready = new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve, { once: true })
    ws.addEventListener('error', reject, { once: true })
  })
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++seq
    pending.set(id, { resolve, reject })
    ws.send(JSON.stringify({ id, method, params }))
  })
  return { ws, ready, send }
}

async function main() {
  await fsp.mkdir(OUT, { recursive: true })
  const chrome = await ensureChrome()
  const server = await startServer()
  const url = `http://127.0.0.1:${PORT}/render.html`
  const speciesList = SPECIES === 'all' ? ['cat', 'dog'] : [SPECIES]

  const created = await fetch(`${CDP}/json/new?${encodeURIComponent(url)}`, { method: 'PUT' })
  const target = await created.json()
  const { ws, ready, send } = connect(target.webSocketDebuggerUrl)
  await ready
  await send('Page.enable')
  await send('Runtime.enable')
  await send('Emulation.setDeviceMetricsOverride', { width: SIZE, height: SIZE, deviceScaleFactor: 1, mobile: false })
  await send('Emulation.setDefaultBackgroundColorOverride', { color: { r: 0, g: 0, b: 0, a: 0 } })
  await send('Page.navigate', { url })

  for (let i = 0; i < 60; i += 1) {
    await sleep(200)
    const { result } = await send('Runtime.evaluate', { expression: 'window.__ready === true', returnByValue: true })
    if (result.value === true) break
    if (i === 59) {
      const info = await send('Runtime.evaluate', {
        expression: 'JSON.stringify({ err: window.__error || "", text: document.body.innerText.slice(0, 200) })',
        returnByValue: true,
      })
      throw new Error(`渲染页没有就绪：${info.result.value}`)
    }
  }
  console.log('render page ready')

  async function shot(file) {
    const { data } = await send('Page.captureScreenshot', {
      format: 'png',
      captureBeyondViewport: false,
      clip: { x: 0, y: 0, width: SIZE, height: SIZE, scale: 1 },
    })
    await fsp.writeFile(file, Buffer.from(data, 'base64'))
  }

  let count = 0
  for (const species of speciesList) {
    for (let i = 0; i < ANGLES; i += 1) {
      const deg = Math.round((360 / ANGLES) * i)
      await send('Runtime.evaluate', {
        expression: `window.__avatar3d.pose(${JSON.stringify(species)}, 'idle', ${deg})`,
        returnByValue: true,
      })
      await sleep(70)
      await shot(path.join(OUT, `${species}-turn-${String(i).padStart(2, '0')}.png`))
      count += 1
    }
    for (const state of STATES) {
      await send('Runtime.evaluate', {
        expression: `window.__avatar3d.pose(${JSON.stringify(species)}, ${JSON.stringify(state)}, 0)`,
        returnByValue: true,
      })
      await sleep(70)
      await shot(path.join(OUT, `${species}-${state}-front.png`))
      count += 1
    }
    console.log(`${species}: ${ANGLES + STATES.length} frames`)
  }

  ws.close()
  await fetch(`${CDP}/json/close/${target.id}`).catch(() => {})
  server.close()
  if (chrome) chrome.kill()
  console.log(`done, ${count} frames -> ${path.relative(ROOT, OUT)}`)
}

main().catch((error) => {
  console.error('render failed:', error.message)
  process.exit(1)
})
