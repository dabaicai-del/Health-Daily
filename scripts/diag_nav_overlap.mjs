/* 取证：桌面视口下底部固定导航与首屏标题是否重叠。
   输出两张图 + 一份量测 JSON，直接给出重叠像素数与涉及的标题文本。

   用法：node scripts/diag_nav_overlap.mjs [width] [height] [outDir] */
import fs from 'node:fs/promises'
import path from 'node:path'

const [width = '1440', height = '900', outDir = 'runs/behavior/diag'] = process.argv.slice(2)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
await fs.mkdir(outDir, { recursive: true })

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

const evaluate = async (expression) => {
  const { result } = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })
  return result.value
}

await send('Runtime.enable')
await send('Page.enable')
await send('Emulation.setDeviceMetricsOverride', {
  width: Number(width), height: Number(height), deviceScaleFactor: 1, mobile: false,
})
await send('Page.navigate', { url: 'http://127.0.0.1:5173/' })
for (let i = 0; i < 30; i += 1) {
  await sleep(220)
  const ready = await evaluate(
    'document.readyState === "complete" && (document.fonts ? document.fonts.status === "loaded" : true)',
  )
  if (ready === true) break
}
await sleep(900)

// 量测：底部固定导航的矩形，以及首屏可见区域内所有标题/文本块的矩形
const measure = await evaluate(`(() => {
  const svgNav = document.querySelector('[class*="tabbar"], [class*="bottom"], nav')
  const all = [...document.querySelectorAll('body *')].filter((el) => {
    const s = getComputedStyle(el)
    const positionFixed = s.position === 'fixed' || s.position === 'sticky'
    const rect = el.getBoundingClientRect()
    return positionFixed && rect.top > window.innerHeight * 0.6 && rect.height > 30 && rect.height < window.innerHeight * 0.4 && rect.width > 200
  })
  const nav = svgNav && svgNav.getBoundingClientRect().top > window.innerHeight * 0.5 ? svgNav : all[0]
  if (!nav) return { error: 'no nav found' }
  const navRect = nav.getBoundingClientRect()
  const targets = [...document.querySelectorAll('h1, h2, h3, .section-title, p, span, button')]
  const hits = []
  for (const el of targets) {
    if (el.closest('nav') || nav.contains(el)) continue
    const rect = el.getBoundingClientRect()
    if (!rect.width || !rect.height) continue
    const overlapY = Math.min(rect.bottom, navRect.bottom) - Math.max(rect.top, navRect.top)
    const overlapX = Math.min(rect.right, navRect.right) - Math.max(rect.left, navRect.left)
    if (overlapY > 0 && overlapX > 0) {
      const text = (el.textContent || '').trim().slice(0, 40)
      if (text) hits.push({ tag: el.tagName.toLowerCase(), text, overlapY: Math.round(overlapY), top: Math.round(rect.top), bottom: Math.round(rect.bottom) })
    }
  }
  return {
    viewport: { w: window.innerWidth, h: window.innerHeight },
    nav: { top: Math.round(navRect.top), bottom: Math.round(navRect.bottom), height: Math.round(navRect.height), className: nav.className && String(nav.className).slice(0, 60) },
    hits: hits.slice(0, 8),
    scrollY: Math.round(window.scrollY),
  }
})()`)
console.log(JSON.stringify(measure, null, 2))

const shotTop = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false })
const topFile = path.resolve(outDir, `nav-overlap-${width}x${height}.png`)
await fs.writeFile(topFile, Buffer.from(shotTop.data, 'base64'))

// 第二张：把被遮的标题滚到视口上方，证明它不是不存在、只是被固定导航压住
await evaluate(`(() => {
  const hit = ${JSON.stringify((measure.hits?.[0]?.text) ?? '')}
  const el = [...document.querySelectorAll('h1, h2, h3, .section-title')].find((n) => (n.textContent || '').includes(hit))
  if (el) el.scrollIntoView({ block: 'center' })
  return true
})()`)
await sleep(600)
const shotScrolled = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false })
const scrolledFile = path.resolve(outDir, `nav-cleared-${width}x${height}.png`)
await fs.writeFile(scrolledFile, Buffer.from(shotScrolled.data, 'base64'))

console.log(`saved ${topFile}`)
console.log(`saved ${scrolledFile}`)
process.exit(0)
