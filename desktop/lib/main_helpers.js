'use strict'

function ok(value) {
  return { ok: true, value }
}

function fail(error) {
  return {
    ok: false,
    error: {
      code: (error && error.code) || 'unknown',
      message: (error && error.message) || String(error),
      hint: (error && error.hint) || '',
    },
  }
}

function registerIpcHandler(ipcMain, channel, operation) {
  ipcMain.handle(channel, async (...args) => {
    try {
      return ok(await operation(...args))
    } catch (error) {
      return fail(error)
    }
  })
}

async function probeBackend(http, base, timeoutMs = 1500) {
  return new Promise((resolve) => {
    let settled = false
    const finish = (available) => {
      if (settled) return
      settled = true
      resolve(available)
    }
    let request
    try {
      request = http.get(`${base}/api/v1/health`, { timeout: timeoutMs }, (response) => {
        response.resume()
        finish(response.statusCode === 200)
      })
      request.on('timeout', () => {
        request.destroy()
        finish(false)
      })
      request.on('error', () => finish(false))
    } catch {
      finish(false)
    }
  })
}

module.exports = { ok, fail, registerIpcHandler, probeBackend }
