/* 量一次真实首屏的下载量：按资源类型汇总 CDP 的 encodedDataLength（压缩后字节数）。
   与「dist 目录多大」不是一回事——中文字体是按 unicode-range 分片加载的，
   实际只拉用到的那几片；立绘则是实打实的整张图。

   node scripts/measure_page_weight.mjs [path] [width] [height]

   测生产构建时把地址换成 preview 服务：
   BASE_URL=http://localhost:4174 node scripts/measure_page_weight.mjs root 1440 900
*/
const rawPath = process.argv[2] ?? 'root'
// Git Bash 会把 "/" 改写成 Windows 路径（C:/Program Files/Git/…），
// 所以只取最后一段再补前导斜杠；root/home/today 表示首页。
const lastSegment = rawPath.split(/[\\/]/).filter(Boolean).pop() || ''
const path = ['root', 'home', 'today', ''].includes(lastSegment) ? '/' : '/' + lastSegment
const [width = '1440', height = '900'] = process.argv.slice(3)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

const targets = await (await fetch('http://127.0.0.1:8811/json/list')).json()
const page = targets.find((t) => t.type === 'page')
const ws = new WebSocket(page.webSocketDebuggerUrl)
await new Promise((resolve, reject) => {
  ws.addEventListener('open', resolve, { once: true })
  ws.addEventListener('error', reject, { once: true })
})

let seq = 0
const pending = new Map()
const requests = new Map()
ws.addEventListener('message', (event) => {
  const msg = JSON.parse(event.data)
  if (msg.method === 'Network.responseReceived') {
    const { requestId, response, type } = msg.params
    requests.set(requestId, { type, url: response.url, size: 0 })
  }
  if (msg.method === 'Network.loadingFinished') {
    const item = requests.get(msg.params.requestId)
    if (item) item.size = msg.params.encodedDataLength
  }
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

await send('Network.enable')
await send('Page.enable')
await send('Emulation.setDeviceMetricsOverride', {
  width: Number(width), height: Number(height), deviceScaleFactor: 1, mobile: Number(width) < 500,
})
await send('Page.navigate', { url: (process.env.BASE_URL || 'http://127.0.0.1:5173') + path })
for (let i = 0; i < 30; i += 1) {
  await sleep(250)
  const { result } = await send('Runtime.evaluate', {
    expression: 'document.readyState === "complete" && !document.body.innerText.includes("正在读取")',
    returnByValue: true,
  })
  if (result.value === true) break
}
await sleep(1200)

const byType = new Map()
let total = 0
for (const item of requests.values()) {
  if (!item.size) continue
  const key = item.type === 'Other' ? (item.url.includes('/avatars/') ? 'Avatar' : 'Other') : item.type
  byType.set(key, (byType.get(key) || 0) + item.size)
  total += item.size
}

const kb = (n) => `${(n / 1024).toFixed(0)} KB`
console.log(`${path} @ ${width}×${height}  请求 ${requests.size} 个，传输合计 ${kb(total)}`)
for (const [key, value] of [...byType.entries()].sort((a, b) => b[1] - a[1])) {
  console.log(`  ${key.padEnd(10)} ${kb(value).padStart(9)}  ${((value / total) * 100).toFixed(0)}%`)
}
const heaviest = [...requests.values()].filter((r) => r.size).sort((a, b) => b.size - a.size).slice(0, 5)
for (const item of heaviest) console.log(`  重: ${kb(item.size).padStart(9)}  ${item.url.split('/').pop()}`)
process.exit(0)
