/* 量画面容器与底图的实际比例关系，判断识别框的百分比定位是否会漂移。
   用法：node scripts/measure_camera_frame.mjs
*/

const CDP_PORT = 9222
const BASE = 'http://127.0.0.1:5173'

const VIEWPORTS = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'tablet', width: 768, height: 1024 },
  { name: 'phone', width: 390, height: 844 },
]

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

async function connect() {
  const targets = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/list`)).json()
  const page = targets.find((t) => t.type === 'page')
  if (!page) throw new Error('没有可用的页面目标')
  const ws = new WebSocket(page.webSocketDebuggerUrl)
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve, { once: true })
    ws.addEventListener('error', reject, { once: true })
  })
  let id = 0
  const pending = new Map()
  ws.addEventListener('message', (event) => {
    const msg = JSON.parse(event.data)
    if (msg.id && pending.has(msg.id)) {
      const { resolve: res, reject: rej } = pending.get(msg.id)
      pending.delete(msg.id)
      msg.error ? rej(new Error(JSON.stringify(msg.error))) : res(msg.result)
    }
  })
  const send = (method, params = {}) => {
    const key = ++id
    return new Promise((res, rej) => {
      pending.set(key, { resolve: res, reject: rej })
      ws.send(JSON.stringify({ id: key, method, params }))
    })
  }
  return { send }
}

const EXPR = `(() => {
  const frame = document.querySelector('.live-cam-frame')
  if (!frame) return { error: '没有找到画面容器' }
  const img = frame.querySelector('.live-cam-still')
  const box = frame.querySelector('.live-cam-detect')
  const fr = frame.getBoundingClientRect()
  const br = box ? box.getBoundingClientRect() : null
  const cs = getComputedStyle(img)
  let shown = null
  if (img && img.naturalWidth) {
    // object-fit: cover 下，底图按「填满容器」等比放大，超出的部分被裁掉。
    const k = Math.max(fr.width / img.naturalWidth, fr.height / img.naturalHeight)
    const shownW = img.naturalWidth * k
    const shownH = img.naturalHeight * k
    shown = {
      k: +k.toFixed(4),
      shownW: Math.round(shownW),
      shownH: Math.round(shownH),
      // 相对容器左上角，底图被裁掉多少（左右对称、上下对称）
      cropX: Math.round((shownW - fr.width) / 2),
      cropY: Math.round((shownH - fr.height) / 2),
    }
  }
  return {
    frame: { w: Math.round(fr.width), h: Math.round(fr.height), ratio: +(fr.width / fr.height).toFixed(4) },
    imgNatural: img ? { w: img.naturalWidth, h: img.naturalHeight, ratio: +(img.naturalWidth / img.naturalHeight).toFixed(4) } : null,
    objectFit: cs.objectFit,
    objectPosition: cs.objectPosition,
    shown,
    box: br ? {
      left: Math.round(br.left - fr.left),
      top: Math.round(br.top - fr.top),
      w: Math.round(br.width),
      h: Math.round(br.height),
      pctLeft: +((br.left - fr.left) / fr.width * 100).toFixed(2),
      pctTop: +((br.top - fr.top) / fr.height * 100).toFixed(2),
    } : null,
  }
})()`

async function main() {
  const cdp = await connect()
  await cdp.send('Runtime.enable')
  await cdp.send('Page.enable')

  for (const vp of VIEWPORTS) {
    await cdp.send('Emulation.setDeviceMetricsOverride', {
      width: vp.width, height: vp.height, deviceScaleFactor: 1, mobile: vp.width < 500,
    })
    await cdp.send('Page.navigate', { url: BASE + '/' })
    await sleep(1800)
    const { result } = await cdp.send('Runtime.evaluate', { expression: EXPR, returnByValue: true })
    const v = result.value
    console.log(`\n--- ${vp.name} ${vp.width}x${vp.height} ---`)
    if (v.error) { console.log('  ', v.error); continue }
    console.log('  容器:', v.frame)
    console.log('  底图:', v.imgNatural, 'object-fit:', v.objectFit, 'position:', v.objectPosition)
    if (v.shown) console.log('  覆盖缩放下实际显示:', v.shown)
    console.log('  识别框:', v.box)
    if (v.frame && v.imgNatural) {
      const drift = Math.abs(v.frame.ratio - v.imgNatural.ratio)
      console.log(`  比例差: ${drift.toFixed(4)} ${drift > 0.01 ? '← 不匹配，框会漂移' : '← 匹配'}`)
    }
  }
  await cdp.send('Emulation.clearDeviceMetricsOverride')
}

main().then(() => process.exit(0)).catch((e) => { console.error(e.message); process.exit(1) })
