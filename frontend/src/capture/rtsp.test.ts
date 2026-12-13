/* RTSP 地址处理的三个纯函数。
 *
 * 这几条是最容易出错、出错又最难查的地方：密码里的 @ : / # 会让手拼的地址错位，
 * 报出来却是「连接失败」，让人以为是网段或密码错。所以固定成测试。
 */
import { describe, expect, it } from 'vitest'

import { maskUrl, normalizeRtspUrl, withCredentials } from './rtsp'

describe('normalizeRtspUrl', () => {
  it('补上缺省的协议头', () => {
    const result = normalizeRtspUrl('192.168.1.64:554/Streaming/Channels/102')
    expect(result.ok).toBe(true)
    expect(result.url).toBe('rtsp://192.168.1.64:554/Streaming/Channels/102')
  })

  it('保留已经写好的协议头', () => {
    const result = normalizeRtspUrl('rtsps://cam.local/stream')
    expect(result.ok).toBe(true)
    expect(result.url).toBe('rtsps://cam.local/stream')
  })

  it('空地址给出可读原因', () => {
    const result = normalizeRtspUrl('   ')
    expect(result.ok).toBe(false)
    expect(result.error).toContain('请填写')
  })

  it('拒绝非 rtsp 协议', () => {
    const result = normalizeRtspUrl('http://192.168.1.64:8080/live')
    expect(result.ok).toBe(false)
    expect(result.error).toContain('rtsp')
  })

  it('没有主机名时不通过', () => {
    const result = normalizeRtspUrl('rtsp://')
    expect(result.ok).toBe(false)
  })
})

describe('withCredentials', () => {
  it('没有用户名时原样返回，不造一个空账号', () => {
    const url = 'rtsp://192.168.1.64:554/stream'
    expect(withCredentials(url, '', 'secret')).toBe(url)
  })

  it('密码里的 @ : / # 会被正确编码', () => {
    const url = withCredentials('rtsp://192.168.1.64:554/Streaming/Channels/102', 'ad@min', 'p:w/d#')
    expect(url).toBe('rtsp://ad%40min:p%3Aw%2Fd%23@192.168.1.64:554/Streaming/Channels/102')
  })

  it('地址不合法时原样返回，不抛异常', () => {
    expect(withCredentials('not a url', 'u', 'p')).toBe('not a url')
  })
})

describe('maskUrl', () => {
  it('遮掉密码但保留用户名与路径', () => {
    const masked = maskUrl('rtsp://ad%40min:p%3Aw%2Fd%23@192.168.1.64:554/Streaming/Channels/102')
    expect(masked).toBe('rtsp://ad%40min:••••@192.168.1.64:554/Streaming/Channels/102')
    expect(masked).not.toContain('p%3Aw')
  })

  it('没有账号密码时不改动', () => {
    const url = 'rtsp://192.168.1.64:554/stream'
    expect(maskUrl(url)).toBe(url)
  })
})
