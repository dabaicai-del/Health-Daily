/* 「添加摄像头」表单：名称、地址、账号密码，提交前先做连通性测试。
 *
 * 三条纪律：
 *   1. 密码只进密码框、只随 URL 交给原生侧，不回显、不写日志、不发后端；
 *   2. 保存前必须先测通 —— 没测通的地址存进去，用户回到界面只会看到黑屏；
 *   3. 桌面壳不支持这两个能力时，明说「只能手改配置」，不做一个永远失败的按钮。
 */
import { useMemo, useState } from 'react'

import { CaptureError, addCamera, maskUrl, normalizeRtspUrl, probeCamera, withCredentials } from '../capture'

interface Props {
  onAdded: () => void
  onClose: () => void
}

type Phase = 'idle' | 'testing' | 'reached' | 'failed' | 'saving'

export function AddCameraForm({ onAdded, onClose }: Props) {
  const [label, setLabel] = useState('')
  const [address, setAddress] = useState('')
  const [user, setUser] = useState('')
  const [password, setPassword] = useState('')
  const [phase, setPhase] = useState<Phase>('idle')
  const [message, setMessage] = useState('')

  const normalized = useMemo(() => normalizeRtspUrl(address), [address])
  const fullUrl = useMemo(
    () => (normalized.ok ? withCredentials(normalized.url, user, password) : ''),
    [normalized, user, password],
  )
  const preview = fullUrl ? maskUrl(fullUrl) : ''
  const busy = phase === 'testing' || phase === 'saving'

  async function test() {
    if (!normalized.ok) {
      setPhase('failed')
      setMessage(normalized.error ?? '地址不合法')
      return
    }
    setPhase('testing')
    setMessage('正在连到摄像头（最多等 8 秒）…')
    try {
      const result = await probeCamera(fullUrl)
      setPhase(result.ok ? 'reached' : 'failed')
      setMessage(result.ok ? '连接成功，可以保存了' : `${result.message}：${result.hint}`)
    } catch (error) {
      setPhase('failed')
      setMessage(error instanceof CaptureError ? `${error.message}：${error.hint}` : '连通性测试失败')
    }
  }

  async function save() {
    if (!normalized.ok) {
      setPhase('failed')
      setMessage(normalized.error ?? '地址不合法')
      return
    }
    if (phase !== 'reached') {
      setPhase('failed')
      setMessage('先点「测试连接」，测通了再保存')
      return
    }
    setPhase('saving')
    try {
      await addCamera({
        id: `cam-${Date.now().toString(36)}`,
        label: label.trim() || '网络摄像头',
        url: fullUrl,
      })
      onAdded()
    } catch (error) {
      setPhase('failed')
      setMessage(error instanceof CaptureError ? `${error.message}：${error.hint}` : '保存失败')
    }
  }

  return (
    <form
      className="live-cam-add"
      onSubmit={(event) => {
        event.preventDefault()
        void save()
      }}
      aria-label="添加网络摄像头"
    >
      <p className="live-cam-add-title">添加网络摄像头</p>
      <p className="live-cam-add-note">
        地址与账号只保存在本机（<code>desktop/sources.json</code>），不上传、不进后端。
        不知道地址时先看 <code>docs/capture.md</code> 里的品牌对照表。
      </p>

      <label className="live-cam-add-row">
        <span>名称</span>
        <input
          value={label}
          onChange={(event) => setLabel(event.target.value)}
          placeholder="客厅摄像头"
          maxLength={24}
        />
      </label>

      <label className="live-cam-add-row">
        <span>RTSP 地址</span>
        <input
          value={address}
          onChange={(event) => {
            setAddress(event.target.value)
            setPhase('idle')
            setMessage('')
          }}
          placeholder="rtsp://192.168.1.64:554/Streaming/Channels/102"
          spellCheck={false}
          autoComplete="off"
        />
      </label>

      <div className="live-cam-add-pair">
        <label className="live-cam-add-row">
          <span>用户名</span>
          <input
            value={user}
            onChange={(event) => setUser(event.target.value)}
            autoComplete="off"
            placeholder="可留空"
          />
        </label>
        <label className="live-cam-add-row">
          <span>密码</span>
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete="off"
            placeholder="可留空"
          />
        </label>
      </div>

      {preview && <p className="live-cam-add-preview">将保存为 {preview}</p>}
      {message && (
        <p className={`live-cam-add-status is-${phase}`} role="status">
          {message}
        </p>
      )}

      <div className="live-cam-add-actions">
        <button type="button" onClick={() => void test()} disabled={busy || !address.trim()}>
          {phase === 'testing' ? '测试中…' : '测试连接'}
        </button>
        <button type="submit" className="primary" disabled={busy || phase !== 'reached'}>
          {phase === 'saving' ? '保存中…' : '保存并接入'}
        </button>
        <button type="button" onClick={onClose} disabled={busy}>
          取消
        </button>
      </div>
      <p className="live-cam-add-hint">
        浏览器里做不到这件事：RTSP 需要原生侧拉流，请用桌面版。
      </p>
    </form>
  )
}
