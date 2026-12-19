/* 画面分析：本机处理速度、计划上传帧数、云端间隔。
 *
 * 这一行存在的理由很简单：本机实时分析是**看不见**的能力。没有它，用户只能听我们说
 * "一直在看"，屏幕上什么都证明不了。
 *
 * 三条纪律：
 *   1. 没有数据就显示空态，**不编数字**。演示模式（mock）也返回空态；
 *   2. 折起来只给一行摘要，展开才给完整指标 —— 首页不该变成监控面板；
 *   3. 必须写明「计划上传」不是实际调用，否则会被读成已经上传了多少次。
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
        <span className="edge-row-label">画面分析</span>
        <span className="edge-row-note">暂时读取不到画面分析状态，请稍后重试。</span>
        <button type="button" className="edge-row-refresh" onClick={() => void load()}>重试</button>
      </div>
    )
  }

  if (!snapshot) {
    // 首帧不能 return null：那样"没有上报"和"这一行不存在"在界面上是一回事，
    // 演示时说不清"我们如实显示缺失"。
    return (
      <div className="edge-row" data-state="loading">
        <span className="edge-row-label">画面分析</span>
        <span className="edge-row-note">正在读取画面分析状态…</span>
      </div>
    )
  }

  if (!snapshot.available) {
    return (
      <div className="edge-row" data-state="idle">
        <span className="edge-row-label">画面分析</span>
        <span className="edge-row-note">{snapshot.notice || '暂时还没有画面分析数据，开启摄像头观察后这里会显示当前状态。'}</span>
        <button type="button" className="edge-row-refresh" onClick={() => void load()}>刷新</button>
      </div>
    )
  }

  return (
    <details className="edge-row" data-state="live">
      <summary>
        <span className="edge-row-label">画面分析</span>
        <span className="edge-row-summary">
          本机 {num(snapshot.edge_fps, 1, ' 帧/秒')} · 计划上传 {num(snapshot.frames_sent_cloud, 0, ' 帧')}
          {' '}· 云端最长间隔 {num(snapshot.max_send_gap_seconds, 0, ' 秒')}
        </span>
      </summary>
      <dl className="edge-row-grid">
        <div>
          <dt>本机分析速度</dt>
          <dd>{num(snapshot.edge_fps, 2, ' 帧/秒')}</dd>
        </div>
        <div>
          <dt>已分析帧数</dt>
          <dd>{num(snapshot.frames_in, 0, ' 帧')}</dd>
        </div>
        <div>
          <dt>计划上传帧数</dt>
          <dd>{num(snapshot.frames_sent_cloud, 0, ' 帧')}</dd>
        </div>
        <div>
          <dt>计划上传速率</dt>
          <dd>{num(snapshot.cloud_frames_per_minute, 1, ' 帧/分钟')}</dd>
        </div>
        <div>
          <dt>云端最长间隔</dt>
          <dd>{num(snapshot.max_send_gap_seconds, 1, ' 秒')}</dd>
        </div>
        <div>
          <dt>识别耗时（中位 / 95%）</dt>
          <dd>{num(snapshot.p50_infer_ms, 1)} / {num(snapshot.p95_infer_ms, 1, ' ms')}</dd>
        </div>
        <div>
          <dt>为节省流量跳过</dt>
          <dd>{num(snapshot.suppressed, 0, ' 次')}</dd>
        </div>
        <div>
          <dt>识别模型版本</dt>
          <dd>{snapshot.model_version || '—'}</dd>
        </div>
      </dl>
      <p className="edge-row-note">
        这些数据来自本机实时画面分析，原始画面不会上传。「计划上传」是按策略计算的待上传帧数，
        当前版本尚未实际调用云端。最近一次
        {snapshot.received_at ? ` ${snapshot.received_at.replace('T', ' ').replace('Z', '')}` : ''} 更新。
      </p>
      <button type="button" className="edge-row-refresh" onClick={() => void load()}>刷新</button>
    </details>
  )
}
