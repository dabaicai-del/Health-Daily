/* 感知链路：端侧看多少、上云多少、云端静默多久。
 *
 * 这一行存在的理由很简单：端侧常驻是**看不见**的能力。没有它，评委和用户只能听我们说
 * "端侧一直在看"，屏幕上什么都证明不了。
 *
 * 三条纪律：
 *   1. 没上报就显示空态，**不编数字**。演示模式（mock）也返回空态；
 *   2. 折起来只给一行摘要，展开才给完整指标 —— 首页不该变成监控面板；
 *   3. 「未真正调用云端」这句话必须写在这里，否则 `上云 6 帧` 会被读成 6 次 API 调用。
 */
import { useCallback, useEffect, useState } from 'react'

import { api } from '../api/client'
import type { EdgeMetricsSnapshot } from '../api/types'

function num(value: number | undefined, digits = 0, suffix = ''): string {
  if (value === undefined || value === null || Number.isNaN(value)) return '—'
  return `${value.toFixed(digits)}${suffix}`
}

export function EdgeLinkRow() {
  const [snapshot, setSnapshot] = useState<EdgeMetricsSnapshot | null>(null)
  const [failed, setFailed] = useState(false)

  const load = useCallback(async () => {
    setFailed(false)
    try {
      setSnapshot(await api.edgeMetrics())
    } catch {
      setFailed(true)
    }
  }, [])

  useEffect(() => {
    let alive = true
    api.edgeMetrics()
      .then((data) => { if (alive) setSnapshot(data) })
      .catch(() => { if (alive) setFailed(true) })
    return () => { alive = false }
  }, [])

  if (failed) {
    return (
      <div className="edge-row" data-state="failed">
        <span className="edge-row-label">感知链路</span>
        <span className="edge-row-note">读取失败，稍后重试</span>
        <button type="button" className="edge-row-refresh" onClick={() => void load()}>重试</button>
      </div>
    )
  }

  if (!snapshot) {
    // 首帧不能 return null：那样"没有上报"和"这一行不存在"在界面上是一回事，
    // 演示时说不清"我们如实显示缺失"。
    return (
      <div className="edge-row" data-state="loading">
        <span className="edge-row-label">感知链路</span>
        <span className="edge-row-note">正在读取端侧上报…</span>
      </div>
    )
  }

  if (!snapshot.available) {
    return (
      <div className="edge-row" data-state="idle">
        <span className="edge-row-label">感知链路</span>
        <span className="edge-row-note">{snapshot.notice || '端侧循环还没有上报。'}</span>
        <button type="button" className="edge-row-refresh" onClick={() => void load()}>刷新</button>
      </div>
    )
  }

  return (
    <details className="edge-row" data-state="live">
      <summary>
        <span className="edge-row-label">感知链路</span>
        <span className="edge-row-summary">
          端侧 {num(snapshot.edge_fps, 1, ' fps')} · 上云 {num(snapshot.frames_sent_cloud, 0, ' 帧')}
          {' '}· 云端最长静默 {num(snapshot.max_send_gap_seconds, 0, ' 秒')}
        </span>
      </summary>
      <dl className="edge-row-grid">
        <div>
          <dt>端侧帧率</dt>
          <dd>{num(snapshot.edge_fps, 2, ' fps')}</dd>
        </div>
        <div>
          <dt>端侧处理帧数</dt>
          <dd>{num(snapshot.frames_in, 0, ' 帧')}</dd>
        </div>
        <div>
          <dt>上云帧数</dt>
          <dd>{num(snapshot.frames_sent_cloud, 0, ' 帧')}</dd>
        </div>
        <div>
          <dt>折算上云速率</dt>
          <dd>{num(snapshot.cloud_frames_per_minute, 1, ' 帧/分钟')}</dd>
        </div>
        <div>
          <dt>云端最长静默</dt>
          <dd>{num(snapshot.max_send_gap_seconds, 1, ' 秒')}</dd>
        </div>
        <div>
          <dt>端侧推理 p50 / p95</dt>
          <dd>{num(snapshot.p50_infer_ms, 1)} / {num(snapshot.p95_infer_ms, 1, ' ms')}</dd>
        </div>
        <div>
          <dt>被上云预算压掉</dt>
          <dd>{num(snapshot.suppressed, 0, ' 次')}</dd>
        </div>
        <div>
          <dt>端侧模型</dt>
          <dd>{snapshot.model_version || '—'}</dd>
        </div>
      </dl>
      <p className="edge-row-note">
        「上云帧数」是**会**送往云端的帧数，当前链路没有真的调用云端；画面本身不出设备。
        数字由端侧循环上报（<code>scripts/run_edge_loop.py --post</code>），最近一次
        {snapshot.received_at ? ` ${snapshot.received_at.replace('T', ' ').replace('Z', '')}` : ''}。
      </p>
      <button type="button" className="edge-row-refresh" onClick={() => void load()}>刷新</button>
    </details>
  )
}
