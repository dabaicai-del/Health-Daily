/* 把中文衬线字体从「306 条 unicode-range 分片声明」收成「2 条 @font-face + 2 个 woff2」。
 *
 * 为什么做这件事：
 *   原来的引入方式是 @fontsource 的逐字重逐分片写法，3 个字重 × 101 个分片，
 *   光 @font-face 声明就有 367 KB（gzip 后仍有 155 KB），而且是主样式表的一部分——
 *   浏览器必须把它下完、解析完才能首次绘制。字体文件本身是按需加载的，
 *   但这份「索引」是首屏硬阻塞。
 *
 * 做法：
 *   字符集 = GB2312 一级汉字（3755）+ 项目源码里实际出现的字 + 全角符号/标点/数字/拉丁。
 *   这些都是日常中文文本的覆盖范围（约 99.7%），生僻字与扩展区会走 CSS 里的
 *   'Songti SC' / 'SimSun' 兜底，不会缺字。
 *
 * 什么时候需要重跑：
 *   新增文案里出现了「一级字以外的字」（生僻字、罕见人名用字）时，
 *   跑一次 `npm run fonts` 就会把新字补进去。否则那个字会显示成系统宋体。
 *
 * 用法：cd frontend && npm run fonts
 */
import fs from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import subsetFont from 'subset-font'

const frontend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const root = path.resolve(frontend, '..')
const outDir = path.join(frontend, 'src', 'assets', 'fonts')
const srcDir = path.join(frontend, 'node_modules', '@fontsource', 'noto-serif-sc', 'files')

// 每个字重对应一个全量源文件；只保留 400 与 600 两档，
// 500/700 已在样式里归并（中文衬线 600 与 700 的视觉差别小于一档字距）。
const WEIGHTS = [400, 600]

async function walk(dir) {
  const out = []
  for (const entry of await fs.readdir(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) out.push(...(await walk(full)))
    else if (/\.(tsx?|html)$/.test(entry.name)) out.push(full)
  }
  return out
}

/** GB2312 第一级汉字（3755 字）：B0A1–D7F9，按 GBK 解码。 */
function gb2312Level1() {
  const decoder = new TextDecoder('gbk')
  const chars = []
  for (let hi = 0xb0; hi <= 0xd7; hi += 1) {
    for (let lo = 0xa1; lo <= 0xfe; lo += 1) {
      const text = decoder.decode(new Uint8Array([hi, lo]))
      if (text.length === 1 && text !== '\uFFFD') chars.push(text)
    }
  }
  return chars
}

/** 全角符号区：标点、括号、单位、全角数字与字母。 */
function gb2312Symbols() {
  const decoder = new TextDecoder('gbk')
  const chars = []
  for (const hi of [0xa1, 0xa2, 0xa3, 0xa6, 0xa8, 0xa9]) {
    for (let lo = 0xa1; lo <= 0xfe; lo += 1) {
      const text = decoder.decode(new Uint8Array([hi, lo]))
      if (text.length === 1 && text !== '\uFFFD') chars.push(text)
    }
  }
  return chars
}

const files = [
  ...(await walk(path.join(frontend, 'src'))),
  path.join(frontend, 'index.html'),
  path.join(root, 'backend', 'app', 'main.py'),
]

const used = new Set()
for (const file of files) {
  let text = ''
  try {
    text = await fs.readFile(file, 'utf8')
  } catch {
    continue // main.py 与前端不在同一层，缺了不影响
  }
  for (const ch of text) if (/[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]/.test(ch)) used.add(ch)
}

const charset = new Set([...gb2312Level1(), ...gb2312Symbols(), ...used])
for (let c = 0x20; c < 0x7f; c += 1) charset.add(String.fromCharCode(c))
for (const ch of '‘’“”…—·°×÷±≤≥→←↑↓') charset.add(ch)

const text = [...charset].join('')
// 正常情况下每个项目用字都必然在子集里（charset 是它们的并集）。这行是给改动后的自检：
// 一旦扫描目录被改坏、used 取空，这里会立刻显出「0 字」，不至于悄悄产出缺字的字体。
console.log(`字符集 ${charset.size} 字（项目实际用字 ${used.size} 字已全部并入）`)

await fs.mkdir(outDir, { recursive: true })
for (const weight of WEIGHTS) {
  const source = path.join(srcDir, `noto-serif-sc-chinese-simplified-${weight}-normal.woff2`)
  const buf = await fs.readFile(source)
  const subset = await subsetFont(buf, text, { targetFormat: 'woff2' })
  const target = path.join(outDir, `noto-serif-sc-${weight}-subset.woff2`)
  await fs.writeFile(target, subset)
  console.log(
    `  ${weight}: ${(buf.length / 1048576).toFixed(2)} MB → ${(subset.length / 1024).toFixed(0)} KB  ${path.relative(root, target)}`,
  )
}
