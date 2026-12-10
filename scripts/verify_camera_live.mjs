/* 验证摄像头「已接入」态：用虚拟设备模拟授权，点接入按钮后检查界面是否
   切到实时态、是否还残留示例标注或识别框。
   用法：node scripts/verify_camera_live.mjs [outDir]
*/
import fs from 'node:fs/promises'

const outDir = process.argv[2] || null
const width = Number(process.argv[3] || 1280)
const height = Number(process.argv[4] || 900)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

const targets = await (await fetch('http://127.0.0.1:9222/json/list')).json()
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
  width, height, deviceScaleFactor: 1, mobile: width < 500,
})
await send('Page.navigate', { url: 'http://127.0.0.1:5173/' })

for (let i = 0; i < 40; i += 1) {
  await sleep(250)
  if (await evaluate("!!document.querySelector('.live-cam-frame')")) break
}
await sleep(900)

const before = await evaluate(`(() => {
  const f = document.querySelector('.live-cam-frame')
  return {
    isLive: f.classList.contains('is-live'),
    hasBadge: !!document.querySelector('.live-cam-badge'),
    hasCta: !!document.querySelector('.live-cam-cta'),
    hasDetectBox: !!document.querySelector('.live-cam-detect, .live-cam-corner'),
    devText: (document.querySelector('.live-cam-dev')?.innerText || '').replace(/\\s+/g, ' ').trim(),
  }
})()`)
console.log('接入前:', JSON.stringify(before))

// 点「接入摄像头看实时画面」
const clicked = await evaluate(`(() => {
  const btn = document.querySelector('.live-cam-cta')
  if (!btn) return false
  btn.click()
  return true
})()`)
console.log('点击接入按钮:', clicked)

let after = null
for (let i = 0; i < 40; i += 1) {
  await sleep(250)
  after = await evaluate(`(() => {
    const f = document.querySelector('.live-cam-frame')
    const v = f.querySelector('video')
    return {
      isLive: f.classList.contains('is-live'),
      videoReady: !!v && v.videoWidth > 0,
      hasBadge: !!document.querySelector('.live-cam-badge'),
      hasCta: !!document.querySelector('.live-cam-cta'),
      hasDetectBox: !!document.querySelector('.live-cam-detect, .live-cam-corner'),
      devText: (document.querySelector('.live-cam-dev')?.innerText || '').replace(/\\s+/g, ' ').trim(),
      ctaText: (document.querySelector('.live-cam-cta')?.innerText || '').trim(),
      // 设备条是否被挤出容器：右边缘超出就说明按钮堆不开
      barOverflow: (() => {
        const bar = document.querySelector('.live-cam-devbar') || document.querySelector('.live-cam-dev')?.parentElement
        if (!bar) return null
        const r = bar.getBoundingClientRect()
        return { wide: Math.round(r.width), scroll: Math.round(bar.scrollWidth), overflow: Math.round(bar.scrollWidth - r.width) }
      })(),
      pageOverflow: Math.round(document.documentElement.scrollWidth - document.documentElement.clientWidth),
    }
  })()`)
  if (after.isLive) break
}
console.log('接入后:', JSON.stringify(after))

const checks = [
  ['切到实时态 is-live', after.isLive === true],
  ['视频有画面（videoWidth>0）', after.videoReady === true],
  ['示例标注已移除', after.hasBadge === false],
  ['接入按钮已移除', after.hasCta === false],
  ['不残留识别框', after.hasDetectBox === false],
  ['设备条显示本机/后置', /本机|后置|镜头/.test(after.devText)],
  ['设备条未溢出', !after.barOverflow || after.barOverflow.overflow <= 1],
  ['页面无横向溢出', after.pageOverflow <= 1],
]
let pass = 0
for (const [name, ok] of checks) {
  console.log(`  ${ok ? '✓' : '✗'} ${name}`)
  if (ok) pass += 1
}
console.log(`\n通过 ${pass}/${checks.length} 项`)

if (outDir) {
  await fs.mkdir(outDir, { recursive: true })
  const shot = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false })
  await fs.writeFile(`${outDir}/camera-live.png`, Buffer.from(shot.data, 'base64'))
  console.log('截图:', `${outDir}/camera-live.png`)
}

process.exit(pass === checks.length ? 0 : 1)
