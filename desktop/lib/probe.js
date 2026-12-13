'use strict'
/* RTSP 连通性测试 —— 「添加摄像头」表单按的那颗按钮。
 *
 * 为什么不让用户存完再试：一个没测通的地址存进去，回到界面只会看到黑屏，
 * 而黑屏有七八种原因（网段、端口、账号、路径、编码、H.265）。这里在保存前
 * 用 ffmpeg 试拉 3 秒，把 stderr 归成一句话和一个处置建议。
 *
 * 分类顺序是有意的：先认认证失败，再认网络，最后才认路径 —— 因为「连接被拒绝」
 * 和「路径 404」在 stderr 里都可能出现 connection 字样，先判路径会把网络问题报成地址问题。
 */

const { spawn } = require('node:child_process')

const RULES = [
  {
    pattern: /401|403|Unauthorized|Forbidden|authentication failed|invalid credentials/i,
    code: 'permission_denied',
    message: '认证失败',
    hint: '账号或密码不对；密码含 @ : / # 时要用编码后的地址',
  },
  {
    pattern: /Connection refused|Connection timed out|No route to host|Network is unreachable|Operation timed out|timed out after/i,
    code: 'network',
    message: '连不上摄像头',
    hint: '确认电脑与摄像头在同一网段、能 ping 通，且 554 端口没被防火墙拦',
  },
  {
    pattern: /404 Not Found|Not Found|method DESCRIBE failed/i,
    code: 'network',
    message: '地址路径不对',
    hint: '多数不是密码问题：核对品牌的 RTSP 路径（海康 /Streaming/Channels/102）',
  },
  {
    pattern: /Could not find codec parameters|Unsupported codec|hevc|H\.265/i,
    code: 'not_supported',
    message: '编码不受支持',
    hint: '新设备常默认 H.265，去摄像头后台把子码流切成 H.264',
  },
  {
    pattern: /Invalid data found|moov atom not found|not a video/i,
    code: 'unknown',
    message: '拉到的不是视频流',
    hint: '核对地址指向的是媒体流，而不是摄像头登录页',
  },
]

const FALLBACK = {
  code: 'network',
  message: '拉流失败',
  hint: '展开诊断看最后一行；ffmpeg 的原始报错通常已经写明了原因',
}

/** 纯函数，单测直接覆盖它。stderr 为空时不要硬猜成成功。 */
function classifyProbeFailure(stderr) {
  const text = String(stderr || '')
  if (!text.trim()) return { ...FALLBACK, message: 'ffmpeg 没有给出报错', hint: '检查 ffmpeg 是否可执行（PAWNEWS_FFMPEG）' }
  for (const rule of RULES) {
    if (rule.pattern.test(text)) {
      return { code: rule.code, message: rule.message, hint: rule.hint }
    }
  }
  return FALLBACK
}

/**
 * 把 stderr 里的 RTSP 账号密码抹掉。
 *
 * ffmpeg 会把完整地址打进错误信息：`rtsp://admin:pass@192.168.1.64:554/... failed`。
 * 目前前端不展示这段，但只要有人把它写进日志或贴进问题反馈，密码就跟着出去了。
 * **返回前统一脱敏**，别指望调用方记得。
 */
function redactCredentials(text) {
  return String(text || '').replace(/(rtsps?:\/\/)[^@\s]*@/gi, '$1***@')
}

/**
 * 试拉一段流。永不抛异常：失败是结果，不是异常。
 * @returns {Promise<{ok: boolean, code: string, message: string, hint: string, stderr: string}>}
 */
function probeUrl({ ffmpegPath, url, seconds = 3, timeoutMs = 15000, socketTimeoutMs = 5 }) {
  return new Promise((resolve) => {
    if (!ffmpegPath) {
      resolve({ ok: false, code: 'not_supported', message: '找不到 ffmpeg', hint: 'winget install Gyan.FFmpeg 后重启桌面版', stderr: '' })
      return
    }
    if (!/^rtsps?:\/\//i.test(String(url || ''))) {
      resolve({ ok: false, code: 'unknown', message: '地址不是 RTSP', hint: '目前只支持 rtsp:// 或 rtsps://', stderr: '' })
      return
    }
    const args = [
      '-hide_banner', '-loglevel', 'error',
      '-rtsp_transport', 'tcp',
      // 端口不通时 ffmpeg 默认会一直重试；给它一个 socket 超时，再由下面的总超时兜底。
      // 实测（ffmpeg 4.1）：不加这条，连一个必然拒绝的端口都会挂到总超时才结束。
      '-stimeout', String(Math.round(socketTimeoutMs * 1000 * 1000)),
      '-i', url,
      '-t', String(seconds),
      '-an', '-f', 'null', '-',
    ]
    let stderr = ''
    let settled = false
    const finish = (payload) => {
      if (settled) return
      settled = true
      resolve({ ...payload, stderr: redactCredentials(stderr).slice(-1200) })
    }

    let proc
    try {
      proc = spawn(ffmpegPath, args, { windowsHide: true, stdio: ['ignore', 'ignore', 'pipe'] })
    } catch (error) {
      resolve({ ok: false, code: 'not_supported', message: '无法启动 ffmpeg', hint: String(error && error.message), stderr: '' })
      return
    }

    const timer = setTimeout(() => {
      try {
        proc.kill()
      } catch {
        /* ignore */
      }
      finish({ ok: false, code: 'network', message: '超时没有画面', hint: '摄像头在线但没在推流，或端口被封；也可能码流太大' })
    }, timeoutMs)

    proc.stderr.on('data', (chunk) => {
      stderr = (stderr + chunk.toString('utf8')).slice(-4000)
    })
    proc.on('error', (error) => {
      clearTimeout(timer)
      finish({ ok: false, code: 'not_supported', message: '无法启动 ffmpeg', hint: String(error && error.message) })
    })
    proc.on('exit', (code) => {
      clearTimeout(timer)
      if (code === 0) {
        finish({ ok: true, code: 'unknown', message: '连接成功', hint: '', stderr })
        return
      }
      finish({ ok: false, ...classifyProbeFailure(stderr) })
    })
  })
}

module.exports = { classifyProbeFailure, probeUrl, redactCredentials }
