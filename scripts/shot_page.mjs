/* 单页整页截图：node scripts/shot_page.mjs <path> <outFile> [width] [height]
   用于看长页面的下半部分（顶部截图看不到设置区）。 */
import fs from 'node:fs/promises'

const rawPath = process.argv[2] ?? '/'
// Git Bash 会把以 / 开头的参数改写成 Windows 路径（/pet → C:/Program Files/Git/pet），
// 所以这里只取最后一段并统一补上前导斜杠；today/home/root 表示首页。
const lastSegment = rawPath.split(/[\\/]/).filter(Boolean).pop() || ''
const path = ['today', 'home', 'root', ''].includes(lastSegment) ? '/' : '/' + lastSegment
const [out = 'shot.png', width = '390', height = '844'] = process.argv.slice(3)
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

await send('Runtime.enable')
await send('Page.enable')
await send('Emulation.setDeviceMetricsOverride', {
  width: Number(width), height: Number(height), deviceScaleFactor: 1, mobile: Number(width) < 500,
})
await send('Page.navigate', { url: (process.env.BASE_URL || 'http://127.0.0.1:5173') + path })
for (let i = 0; i < 25; i += 1) {
  await sleep(220)
  const { result } = await send('Runtime.evaluate', {
    expression: 'document.readyState === "complete" && (document.fonts ? document.fonts.status === "loaded" : true)',
    returnByValue: true,
  })
  if (result.value === true) break
}
await sleep(600)

/* 不用 captureBeyondViewport：那条路径返回的数据会让 CDP 消息解压失败。
   改为滚到目标区块再截当前视口，与巡检脚本里已验证可行的截图方式一致。 */
const focus = process.argv[6]
if (focus) {
  await send('Runtime.evaluate', {
    expression: `(() => {
      const heading = [...document.querySelectorAll('h2.section-title, .section-title')]
        .find((el) => el.textContent.includes(${JSON.stringify(focus)}))
      if (!heading) return false
      const section = heading.closest('section') || heading.parentElement
      section.scrollIntoView({ block: 'start' })
      window.scrollBy(0, -16)
      return true
    })()`,
    returnByValue: true,
  })
  await sleep(700)
}

const shot = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false })
await fs.writeFile(out, Buffer.from(shot.data, 'base64'))
console.log(`saved ${out}`)
process.exit(0)
