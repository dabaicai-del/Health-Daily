/* RTSP 地址的三个纯函数：补协议头、塞账号密码、遮掉密码用于回显。
 *
 * 为什么单独成文件：
 *   这些是唯一会碰到账号密码的代码，必须能被单测覆盖，而且**不能**散在组件里。
 *   组件只负责把结果交给原生侧，密码不进日志、不进状态持久化、不回显到界面。
 *
 * 为什么用 URL 而不是正则拼字符串：
 *   密码里出现 @ : / # 时，手拼必然拼错，而报错会显示成「连接失败」，让人以为是网段问题
 *   —— docs/capture.md 第五节把这个坑单独列过。URL 的 username/password setter 会按规范
 *   百分号编码，正好解决这一条。
 */

/** 常见品牌只给「192.168.1.64:554/...」时补上协议头，省一次手打。 */
export function normalizeRtspUrl(input: string): { ok: boolean; url: string; error?: string } {
  const raw = input.trim()
  if (!raw) return { ok: false, url: '', error: '请填写 RTSP 地址' }
  const withScheme = /^[a-z][a-z0-9+.-]*:\/\//i.test(raw) ? raw : `rtsp://${raw}`
  let parsed: URL
  try {
    parsed = new URL(withScheme)
  } catch {
    return { ok: false, url: withScheme, error: '地址无法解析，检查是否缺少主机名或端口' }
  }
  if (parsed.protocol !== 'rtsp:' && parsed.protocol !== 'rtsps:') {
    return { ok: false, url: withScheme, error: '目前只支持 rtsp:// 或 rtsps:// 地址' }
  }
  if (!parsed.hostname) {
    return { ok: false, url: withScheme, error: '地址里没有主机名（例如 192.168.1.64）' }
  }
  return { ok: true, url: parsed.toString() }
}

/** 把表单里的用户名/密码塞进地址。用户名为空时原样返回，不无中生有一个空账号。 */
export function withCredentials(url: string, user: string, password: string): string {
  if (!user) return url
  let parsed: URL
  try {
    parsed = new URL(url)
  } catch {
    return url
  }
  // 直接赋原值：URL 会按规范编码 @ : / # 这些字符
  parsed.username = user
  parsed.password = password
  return parsed.toString()
}

/** 回显用：把密码换成圆点。界面上永远不显示真实密码。
 *
 * 不用 `parsed.password = '••••'` 再 toString —— URL 会把圆点百分号编码成
 * `%E2%80%A2...`，回显出来比密码还难读。这里直接拼字符串，只拼已编码的用户名。
 */
export function maskUrl(url: string): string {
  let parsed: URL
  try {
    parsed = new URL(url)
  } catch {
    return url
  }
  if (!parsed.username && !parsed.password) return url
  const auth = parsed.username ? `${parsed.username}:••••@` : ''
  return `${parsed.protocol}//${auth}${parsed.host}${parsed.pathname}${parsed.search}`
}
