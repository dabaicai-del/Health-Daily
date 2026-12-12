/* 真实接口模式下的整站巡检：逐页收集控制台错误、页面异常、失败请求，
   并在三档视口下量 overflowX 与底部导航遮挡。

   依赖 Chrome 的 CDP（--remote-debugging-port）与 Node 22 自带的 WebSocket。
   用法：node scripts/audit_pages.mjs [--base http://127.0.0.1:5173] [--shots outDir]
*/

const BASE = process.argv.includes('--base')
  ? process.argv[process.argv.indexOf('--base') + 1]
  : 'http://127.0.0.1:5173'
const SHOT_DIR = process.argv.includes('--shots')
  ? process.argv[process.argv.indexOf('--shots') + 1]
  : null
/* 深色主题单独跑一遍：同一套布局，但配色与对比度是另一套计算。 */
const THEME = process.argv.includes('--theme')
  ? process.argv[process.argv.indexOf('--theme') + 1]
  : null

const PAGES = [
  ['/', 'today'],
  ['/events', 'events'],
  ['/tasks', 'tasks'],
  ['/anomaly', 'anomaly'],
  ['/schedule', 'schedule'],
  ['/pet', 'pet'],
]

const VIEWPORTS = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'tablet', width: 768, height: 1024 },
  { name: 'phone', width: 390, height: 844 },
]

const CDP_PORT = 8811

async function listTargets() {
  const res = await fetch(`http://127.0.0.1:${CDP_PORT}/json/list`)
  return res.json()
}

class Cdp {
  constructor(ws) {
    this.ws = ws
    this.id = 0
    this.pending = new Map()
    this.handlers = new Map()
    ws.addEventListener('message', (event) => {
      const msg = JSON.parse(event.data)
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id)
        this.pending.delete(msg.id)
        if (msg.error) reject(new Error(JSON.stringify(msg.error)))
        else resolve(msg.result)
      } else if (msg.method) {
        const list = this.handlers.get(msg.method) || []
        list.forEach((fn) => fn(msg.params))
      }
    })
  }

  on(method, fn) {
    if (!this.handlers.has(method)) this.handlers.set(method, [])
    this.handlers.get(method).push(fn)
  }

  send(method, params = {}) {
    const id = ++this.id
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject })
      this.ws.send(JSON.stringify({ id, method, params }))
    })
  }
}

async function connect() {
  const targets = await listTargets()
  const page = targets.find((t) => t.type === 'page')
  if (!page) throw new Error('没有可用的页面目标')
  const ws = new WebSocket(page.webSocketDebuggerUrl)
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve, { once: true })
    ws.addEventListener('error', reject, { once: true })
  })
  return new Cdp(ws)
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

async function main() {
  const cdp = await connect()
  const consoleErrors = []
  const pageErrors = []
  const failedRequests = []

  cdp.on('Runtime.consoleAPICalled', (p) => {
    if (p.type !== 'error') return
    const text = (p.args || []).map((a) => a.value ?? a.description ?? '').join(' ')
    consoleErrors.push(text.slice(0, 200))
  })
  cdp.on('Runtime.exceptionThrown', (p) => {
    const d = p.exceptionDetails
    pageErrors.push(`${d.text || ''} ${d.exception?.description || ''}`.slice(0, 240))
  })
  cdp.on('Network.responseReceived', (p) => {
    const r = p.response
    if (r.status >= 400 && r.url.includes('/api/')) failedRequests.push(`${r.status} ${r.url.replace(/^https?:\/\/[^/]+/, '')}`)
  })

  await cdp.send('Runtime.enable')
  await cdp.send('Network.enable')
  await cdp.send('Page.enable')

  if (THEME) {
    // 先把主题写进 localStorage 再进站，避免加载时闪一下浅色
    await cdp.send('Page.navigate', { url: BASE + '/' })
    await sleep(1200)
    await cdp.send('Runtime.evaluate', {
      expression: `localStorage.setItem('theme', ${JSON.stringify(THEME)})`,
    })
    console.log(`主题已设为 ${THEME}`)
  }

  const report = []

  for (const viewport of VIEWPORTS) {
    await cdp.send('Emulation.setDeviceMetricsOverride', {
      width: viewport.width,
      height: viewport.height,
      deviceScaleFactor: 1,
      mobile: viewport.width < 500,
    })

    for (const [path, name] of PAGES) {
      let lastOverlap = -1
      const before = { c: consoleErrors.length, p: pageErrors.length, f: failedRequests.length }
      await cdp.send('Page.navigate', { url: BASE + path })
      // 等页面真正渲染出内容再量。只等 readyState 会在数据回来之前就截图，
      // 量到的是「正在读取…」的骨架，标题与对比度都会失真。
      for (let wait = 0; wait < 30; wait += 1) {
        await sleep(250)
        const { result: ready } = await cdp.send('Runtime.evaluate', {
          expression: `(() => {
            const fontsReady = document.fonts ? document.fonts.status === 'loaded' : true
            // 主内容出现：有区块标题、或有空态、或明确出现错误提示
            const contentReady = !!document.querySelector('.section-title, .empty, [role="alert"]')
            const noLoading = !document.body.innerText.includes('正在读取')
            return document.readyState === 'complete' && fontsReady && contentReady && noLoading
          })()`,
          returnByValue: true,
        })
        if (ready.value === true) break
      }
      await sleep(400)

      // 先滚到底部再量遮挡：不滚动时 last 元素还在视口下方几千像素，
      // 用它的 bottom 减导航 top 得到的是「离视口多远」，不是遮挡量。
      // 图表类组件会在滚动后重排，等待不足会量到中间态，所以等两轮再取终值。
      const MEASURE = `(() => {
          const doc = document.documentElement
          const body = document.body
          // scrollWidth 不含滚动条、clientWidth 也不含，有滚动条时不会误报。
          const overflow = Math.max(doc.scrollWidth, body.scrollWidth) - doc.clientWidth
          const nav = document.querySelector('nav, .tabbar, .bottom-nav')
          let navOverlap = 0
          let navDock = 'none'
          if (nav) {
            const nr = nav.getBoundingClientRect()
            // 导航分两种停靠：底部悬浮条会永久压住内容，需要量；桌面端改成顶部粘性条后，
            // 内容从导航下方滚过是正常滚动行为，按底部那条算法会量出「内容高度」这种假数字。
            navDock = nr.top < window.innerHeight / 2 ? 'top' : 'bottom'
          }
          if (nav && navDock === 'bottom') {
            const nr = nav.getBoundingClientRect()
            const main = document.querySelector('main, .app-main, .content') || body
            // 滚到底后，内容底边若仍低于导航顶边，说明最后一块被压住。
            let lowest = 0
            for (const el of main.querySelectorAll('section, .card, footer')) {
              const r = el.getBoundingClientRect()
              if (r.height > 0 && r.bottom > lowest) lowest = r.bottom
            }
            navOverlap = Math.round(Math.max(0, lowest - nr.top))
          }
          // 首屏遮挡：滚动到顶时，底部固定导航会直接压住可见内容。
          // 滚到底的测量只说明「内容能否滚出来」，量不到「第一眼看不看得见」，
          // 上一轮桌面首屏标题被压住 65px 就是这么漏掉的。
          let firstScreen = 0
          const firstScreenHits = []
          if (nav) {
            const nr = nav.getBoundingClientRect()
            const viewportBottom = window.innerHeight
            for (const el of document.querySelectorAll('main h1, main h2, main h3, main p, main button, main a, main .cover-title')) {
              if (nav.contains(el)) continue
              const r = el.getBoundingClientRect()
              if (r.height <= 0 || r.width <= 0) continue
              if (r.top >= viewportBottom || r.bottom <= 0) continue
              const cover = Math.min(r.bottom, nr.bottom) - Math.max(r.top, nr.top)
              // 只算「被横切」：元素上下两侧都还露在导航外。
              // 完全落在导航带里的元素属于「在折线以下」，滚动即可见，不算缺陷；
              // 被劈开的那种才是视觉错误（文字上下两半出现在导航两侧）。
              const bisected = r.top < nr.top - 2 && r.bottom > nr.bottom + 2
              if (bisected && cover > 4) {
                firstScreen += 1
                if (firstScreenHits.length < 3) {
                  firstScreenHits.push(((el.textContent || '').trim().slice(0, 18) || el.className) + ' (' + Math.round(cover) + 'px)')
                }
              }
            }
          }
          const text = (document.body.innerText || '').replace(/\\s+/g, ' ')
          // 被限流时页面会停在「正在读取…」或提示「请求太频繁」，这种数据不能当验收结论。
          // 文案改过一轮：旧版是「请求太频繁」，现为「请求过于频繁」，两种都认，
          // 否则限流被静默当成正常结果。
          const rateLimited = /请求过于?频繁/.test(text) || text.includes('正在读取')

          // WCAG 对比度：只查直接含文本、字号 >= 12 且可见的元素，
          // 背景向上找第一个不透明祖先。渐变/图片背景算不准，跳过不算违规。
          const lum = (css) => {
            const parts = (css.match(/[\\d.]+/g) || []).slice(0, 3).map(Number)
            if (parts.length < 3) return null
            const [r, g, b] = parts.map((v) => {
              const s = v / 255
              return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4)
            })
            return 0.2126 * r + 0.7152 * g + 0.0722 * b
          }
          const bgOf = (el) => {
            let node = el
            while (node && node !== document.documentElement) {
              const bg = getComputedStyle(node).backgroundColor
              const nums = bg.match(/[\\d.]+/g)
              if (nums && nums.length >= 3 && (nums.length < 4 || Number(nums[3]) > 0.9)) return bg
              node = node.parentElement
            }
            return getComputedStyle(document.body).backgroundColor
          }
          let worst = null
          for (const el of document.querySelectorAll('p, span, div, strong, h1, h2, h3, label, button, a, li')) {
            // 只看自己直接持有文本的元素，避免把容器重复计入
            const hasOwnText = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim().length > 1)
            if (!hasOwnText) continue
            const cs = getComputedStyle(el)
            if (cs.visibility === 'hidden' || cs.display === 'none' || Number(cs.opacity) < 0.5) continue
            const size = parseFloat(cs.fontSize)
            if (size < 12) continue
            const rect = el.getBoundingClientRect()
            if (rect.width < 2 || rect.height < 2) continue
            const fg = lum(cs.color)
            const bg = lum(bgOf(el))
            if (fg === null || bg === null) continue
            const ratio = (Math.max(fg, bg) + 0.05) / (Math.min(fg, bg) + 0.05)
            const need = size >= 24 || (size >= 18.66 && Number(cs.fontWeight) >= 700) ? 3 : 4.5
            if (!worst || ratio / need < worst.gap) {
              worst = { ratio: +ratio.toFixed(2), need, gap: ratio / need, sample: (el.textContent || '').trim().slice(0, 18) }
            }
          }

          return {
            overflow,
            navOverlap,
            hasEmpty: !!document.querySelector('.empty'),
            textLength: text.length,
            title: (document.querySelector('.section-title')?.textContent || '').trim(),
            theme: document.documentElement.dataset.theme || '',
            contrast: worst,
            rateLimited,
            firstScreen,
            firstScreenHits,
            navDock,
          }
        })()`

      // 先量首屏：滚到底会把标题滚出视口，遮挡就消失，必须先量。
      await cdp.send('Runtime.evaluate', { expression: 'window.scrollTo(0, 0)' })
      await sleep(320)
      const first = (await cdp.send('Runtime.evaluate', { expression: MEASURE, returnByValue: true })).result.value

      let m = null
      for (let round = 0; round < 3; round += 1) {
        await cdp.send('Runtime.evaluate', {
          expression: 'window.scrollTo(0, document.documentElement.scrollHeight)',
        })
        await sleep(round === 0 ? 260 : 500)
        const { result } = await cdp.send('Runtime.evaluate', { expression: MEASURE, returnByValue: true })
        m = result.value
        // 连续两轮量到同样结果才算稳定，避免把布局中间态记成缺陷
        if (round > 0 && m.navOverlap === lastOverlap) break
        lastOverlap = m.navOverlap
      }

      report.push({
        viewport: viewport.name,
        page: name,
        path,
        theme: m.theme,
        overflow: m.overflow,
        navOverlap: m.navOverlap,
        firstScreen: first.firstScreen,
        firstScreenHits: first.firstScreenHits,
        navDock: first.navDock,
        contrast: m.contrast,
        rateLimited: m.rateLimited,
        textLength: m.textLength,
        title: m.title,
        consoleErrors: consoleErrors.length - before.c,
        pageErrors: pageErrors.length - before.p,
        failedRequests: failedRequests.length - before.f,
      })

      if (SHOT_DIR) {
        // 量完遮挡后回到顶部再截，否则截到的是页面底部。
        await cdp.send('Runtime.evaluate', { expression: 'window.scrollTo(0, 0)' })
        await sleep(220)
        const shot = await cdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false })
        const fs = await import('node:fs/promises')
        await fs.mkdir(SHOT_DIR, { recursive: true })
        await fs.writeFile(`${SHOT_DIR}/${viewport.name}-${name}.png`, Buffer.from(shot.data, 'base64'))
      }

      // 页面之间留出间隔：单页会触发 2～3 次大模型请求，连续跑满 40 次/分钟
      // 会被限流，之后测到的全是「正在读取…」，结论不可用。
      await sleep(1500)
    }
  }

  await cdp.send('Emulation.clearDeviceMetricsOverride')

  console.log('\n=== 逐页巡检 ===')
  const pad = (s, n) => String(s).padEnd(n)
  console.log(`${pad('视口', 9)}${pad('页面', 10)}${pad('主题', 6)}${pad('溢出', 6)}${pad('遮挡', 6)}${pad('首屏', 6)}${pad('对比度', 9)}${pad('控制台', 8)}${pad('异常', 6)}${pad('失败', 6)}标题`)
  for (const r of report) {
    const c = r.contrast ? `${r.contrast.ratio}/${r.contrast.need}` : '-'
    console.log(
      `${pad(r.viewport, 9)}${pad(r.page, 10)}${pad(r.theme || '-', 6)}${pad(r.overflow, 6)}${pad(r.navOverlap, 6)}${pad(r.firstScreen, 6)}${pad(c, 9)}${pad(r.consoleErrors, 8)}${pad(r.pageErrors, 6)}${pad(r.failedRequests, 6)}${r.rateLimited ? '[限流/未加载] ' : ''}${r.title}`,
    )
  }

  const bad = report.filter((r) =>
    r.rateLimited || r.overflow > 1 || r.navOverlap > 2 || r.firstScreen > 0 || r.consoleErrors || r.pageErrors || r.failedRequests
    // 对比度不足才算违规；字母/描边类元素本来就小，这里只看正文级文字
    || (r.contrast && r.contrast.ratio < r.contrast.need))
  console.log(`\n超标项：${bad.length} 处`)
  for (const r of bad) {
    if (r.firstScreen > 0) {
      console.log(`  首屏被底部导航压住 ${r.viewport}/${r.page}: ${r.firstScreen} 处 → ${(r.firstScreenHits || []).join('、')}`)
    }
    if (r.contrast && r.contrast.ratio < r.contrast.need) {
      console.log(`  对比度不足 ${r.viewport}/${r.page} ${r.theme}: ${r.contrast.ratio} < ${r.contrast.need} 「${r.contrast.sample}」`)
    }
  }
  if (consoleErrors.length) console.log('\n控制台错误：\n' + [...new Set(consoleErrors)].map((s) => '  - ' + s).join('\n'))
  if (pageErrors.length) console.log('\n页面异常：\n' + [...new Set(pageErrors)].map((s) => '  - ' + s).join('\n'))
  if (failedRequests.length) console.log('\n失败请求：\n' + [...new Set(failedRequests)].map((s) => '  - ' + s).join('\n'))
}

main().then(() => process.exit(0)).catch((e) => {
  console.error('巡检失败:', e.message)
  process.exit(1)
})
