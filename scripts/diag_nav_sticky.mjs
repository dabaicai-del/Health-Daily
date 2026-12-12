/* 验证桌面导航粘在顶部：滚到中段后截图，并量导航的实际停靠位置。
   node scripts/diag_nav_sticky.mjs [outFile] [width] [height] */
import fs from 'node:fs/promises'

const [out = 'runs/behavior/diag/nav-stuck.png', width = '1440', height = '900', theme = ''] = process.argv.slice(2)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

const targets = await (await fetch('http://127.0.0.1:8811/json/list')).json()
const page = targets.find((t) => t.type === 'page')
if (!page) throw new Error('没有可用的页面目标')

const ws = new WebSocket(page.webSocketDebuggerUrl)
await new Promise((resolve, reject) => {
  ws.addEventListener('open', resolve, { once: true })
  ws.addEventListener('error', reject, { once: true })
})

let seq = 0
const pending = new Map()
ws.addEventListener('message', (event) => {
  const msg = JSON.parse(event.data)
  if (!msg.id || !pending.has(msg.id)) return
  const { resolve, reject } = pending.get(msg.id)
  pending.delete(msg.id)
  msg.error ? reject(new Error(JSON.stringify(msg.error))) : resolve(msg.result)
})
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const id = ++seq
  pending.set(id, { resolve, reject })
  ws.send(JSON.stringify({ id, method, params }))
})

await send('Page.enable')
await send('Runtime.enable')
await send('Emulation.setDeviceMetricsOverride', {
  width: Number(width), height: Number(height), deviceScaleFactor: 1, mobile: Number(width) < 500,
})
await send('Page.navigate', { url: 'http://127.0.0.1:5173/' })
for (let i = 0; i < 25; i += 1) {
  await sleep(220)
  const { result } = await send('Runtime.evaluate', {
    expression: 'document.readyState === "complete"',
    returnByValue: true,
  })
  if (result.value === true) break
}
// 指定主题时改 localStorage 后重载：深浅两套都要看一眼，只验一套容易漏掉对比度/底色问题
if (theme === 'light' || theme === 'dark') {
  await send('Runtime.evaluate', { expression: `localStorage.setItem('theme', '${theme}'); location.reload()` })
  await sleep(1800)
}
// 等首页首屏数据渲染完，避免截到加载态
for (let i = 0; i < 20; i += 1) {
  await sleep(250)
  const { result } = await send('Runtime.evaluate', {
    expression: '!document.body.innerText.includes("正在读取")',
    returnByValue: true,
  })
  if (result.value === true) break
}

await send('Runtime.evaluate', { expression: 'window.scrollTo(0, Math.min(720, document.documentElement.scrollHeight - window.innerHeight))' })
await sleep(600)

const info = (await send('Runtime.evaluate', {
  expression: `(() => {
    const n = document.querySelector('.tabbar')
    if (!n) return 'no-nav'
    const r = n.getBoundingClientRect()
    const cs = getComputedStyle(n)
    const over = document.elementsFromPoint(window.innerWidth / 2, r.top + r.height / 2)
      .slice(0, 3).map((e) => e.className || e.tagName)
    const below = document.elementsFromPoint(window.innerWidth / 2, r.bottom + 4)
      .slice(0, 3).map((e) => e.className || e.tagName)
    return JSON.stringify({
      position: cs.position, top: Math.round(r.top), height: Math.round(r.height), stuck: r.top <= 1,
      radius: cs.borderRadius, shadow: cs.boxShadow, bg: cs.backgroundColor,
      topMostAtNavCenter: over, firstBelowNav: below,
    })
  })()`,
  returnByValue: true,
})).result.value
console.log(info)

const shot = await send('Page.captureScreenshot', { format: 'png' })
await fs.writeFile(out, Buffer.from(shot.data, 'base64'))
console.log('saved', out)
process.exit(0)
