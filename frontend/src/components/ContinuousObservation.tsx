import { useEffect, useRef, useState } from 'react'
import { api, usingMock } from '../api/client'
import { createFrameSource, type FrameSource } from '../capture'

type Observation = { at: number; behavior: string; confidence: number }

export function ContinuousObservation({ species, onRunningChange }: {
  species: 'cat' | 'dog'; onRunningChange: (running: boolean) => void
}) {
  const [running, setRunning] = useState(false)
  const [notice, setNotice] = useState('')
  const [observations, setObservations] = useState<Observation[]>([])
  const [trend, setTrend] = useState<Awaited<ReturnType<typeof api.activityTrend>> | null>(null)
  const sourceRef = useRef<FrameSource | null>(null)
  const previewRef = useRef<HTMLVideoElement | null>(null)
  const generationRef = useRef(0)
  const timerRef = useRef<ReturnType<typeof setTimeout>>()

  useEffect(() => { onRunningChange(running) }, [running, onRunningChange])

  function stop() {
    generationRef.current += 1
    clearTimeout(timerRef.current)
    sourceRef.current?.close()
    sourceRef.current = null
    setRunning(false)
  }

  useEffect(() => {
    api.activityTrend().then(setTrend).catch(() => setNotice('历史观察记录读取失败，可重新进入页面重试。'))
    const pause = () => {
      if (document.hidden) {
        stop()
        setNotice('页面进入后台，观察已停止。返回后可重新开启。')
      }
    }
    document.addEventListener('visibilitychange', pause)
    return () => {
      document.removeEventListener('visibilitychange', pause)
      generationRef.current += 1
      clearTimeout(timerRef.current)
      sourceRef.current?.close()
    }
  }, [])

  async function start() {
    if (usingMock) {
      setNotice('当前为演示模式，连接真实接口后才能启动连续观察。')
      return
    }
    stop()
    const generation = generationRef.current
    const source = createFrameSource('webcam', { facingMode: 'environment' })
    sourceRef.current = source
    setRunning(true)
    setNotice('正在申请摄像头权限…')
    const started = Date.now()
    let failures = 0
    try {
      const preview = await source.open()
      if (generation !== generationRef.current) { source.close(); return }
      if (preview.type === 'stream' && previewRef.current) {
        previewRef.current.srcObject = preview.stream
        await previewRef.current.play()
      }
      async function sample() {
        if (generation !== generationRef.current) return
        if (Date.now() - started >= 30 * 60_000) {
          stop()
          setNotice('本轮 30 分钟观察已结束，可重新开启。')
          return
        }
        try {
          setNotice('正在采样三帧并识别…')
          const frames: string[] = []
          for (let index = 0; index < 3; index += 1) {
            await new Promise(resolve => setTimeout(resolve, 1000))
            if (generation !== generationRef.current) return
            frames.push((await source.grab()).dataUrl)
          }
          const result = await api.aiRecognize(frames, species, undefined, { persist: false, observe: true, source: 'camera' })
          if (generation !== generationRef.current) return
          if (result.reliable && !result.result.degraded) {
            const event = result.result.event
            setObservations(previous => [...previous, {
              at: Date.now(), behavior: event.behavior_code, confidence: event.confidence,
            }].slice(-180))
            setNotice(`最近一次观察：${event.reason}。60 秒后继续采样。`)
          } else {
            setNotice('本轮证据不足，60 秒后重新采样。')
          }
          failures = 0
          api.activityTrend().then(setTrend).catch(() => undefined)
        } catch (error) {
          if (generation !== generationRef.current) return
          failures += 1
          if (failures >= 3) {
            stop()
            setNotice('连续三次失败，观察已停止。检查网络和模型配置后重试。')
            return
          }
          setNotice(`${error instanceof Error ? error.message : '本轮识别失败'}，60 秒后重试。`)
        }
        if (generation === generationRef.current) timerRef.current = setTimeout(sample, 60_000)
      }
      await sample()
    } catch (error) {
      if (generation !== generationRef.current) return
      stop()
      setNotice(error instanceof Error ? error.message : '摄像头打开失败')
    }
  }

  const active = observations.filter(item => item.behavior === 'active').length
  const span = observations.length > 1
    ? Math.round((observations[observations.length - 1].at - observations[0].at) / 60_000) : 0

  return (
    <section className="section">
      <h2 className="section-title">手机连续观察</h2>
      <div className="card">
        <p className="hint">开启后每轮取 3 帧并发送给云模型，识别完成后间隔 60 秒继续，单轮最长 30 分钟。请保持页面前台显示。</p>
        <button className="btn-secondary" onClick={running ? stop : start}>
          {running ? '停止连续观察' : '开启手机摄像头观察'}
        </button>
        {running && <video ref={previewRef} autoPlay playsInline muted aria-label="连续观察实时预览" style={{ width: '100%', maxHeight: 240, objectFit: 'contain' }} />}
        <div role="status" className="hint">{notice}</div>
        <p>本页累计 {observations.length} 次有效观察，覆盖 {span} 分钟，活动中 {active} 次。</p>
        <p className="hint">此处统计采样次数，间隔内的行为未知。活动减少趋势需要多日同时间段基线，当前数据仅供观察参考。</p>
        {trend && <div>
          <p className="hint">{trend.notice}</p>
          {trend.hours.slice(-24).map(hour => <p key={hour.hour}>
            {hour.hour} · 采样 {hour.samples} 次 · 活动 {hour.active} 次 · 不确定 {hour.uncertain} 次
          </p>)}
        </div>}
      </div>
    </section>
  )
}
