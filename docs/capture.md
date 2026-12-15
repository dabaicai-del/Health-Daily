# 取帧层与画面来源接入

> 本文定义「画面怎么进来」的客户端契约：所有来源收敛到一个 `FrameSource` 接口，页面只认接口、不认设备。
> 来源取值以 [`api.md` 3.3](api.md) 为准；隐私边界见 [`product.md`](product.md) 第二章。
> 一句话：**换设备只换一个实现，六个页面一行不改。**

---

## 一、为什么要有这一层

原来的写法是页面里直接调 `navigator.mediaDevices.getUserMedia`。这在只有本机摄像头时没问题，但一旦要接网络摄像头或大疆设备，就会变成：

- 每个用到画面的页面各写一份取流代码，四处 `getUserMedia`、四处错误处理；
- 接 RTSP 时浏览器根本不能播，页面要么崩要么白屏，降级逻辑散落各处；
- 页面在学妹手上，改一次取流就冲突一次。

所以把「取流」提到 `frontend/src/capture/`，页面只调 `open()` / `grab()` / `close()`。

```
页面（Today / Events / Pet）
        │  只调 FrameSource
        ▼
   createFrameSource(kind)          frontend/src/capture/index.ts
        ├── webcam  → getUserMedia                    浏览器内
        ├── file    → 文件选择器 + 播放器截帧          浏览器内
        ├── rtsp    → 原生侧 ffmpeg 抽帧 / go2rtc     桌面版
        └── simulated → 后端生成事件，不需要取帧        无画面
```

---

## 二、契约

```ts
interface FrameSource {
  readonly kind: 'webcam' | 'file' | 'rtsp' | 'simulated'
  readonly label: string
  open(): Promise<PreviewHandle>   // 权限只在这里请求
  grab(): Promise<Frame>           // 取单帧，用完即弃
  close(): void                    // 必须可重复调用
}
```

`open()` 返回三种互斥形态之一：

| 形态 | 含义 | 谁用 |
|---|---|---|
| `{ type: 'stream', stream }` | 浏览器内的 `MediaStream` | 本机摄像头 |
| `{ type: 'url', url }` | 原生侧转好的本地流（HLS / MJPEG / WebRTC） | RTSP |
| `{ type: 'none' }` | 只抽帧，不预览 | 后台巡检 |

`grab()` 返回单帧 `dataURL`。这一帧只在内存里短暂存在：规则识别不上传；启用云端视觉模型时会发送当前单帧完成一次识别，但后端不落盘、不入库、不写日志，也不会上传整段视频。

---

## 三、客户端类型 → 上报值

| 取帧实现 | `kind` | 上报 `source` | 说明 |
|---|---|---|---|
| 本机摄像头 / 免驱 UVC | `webcam` | `camera` | 笔记本、手机、USB 摄像头 |
| 大疆 Osmo 的 webcam 模式 | `webcam` | `dji` | 设备切到网络摄像头后系统按普通摄像头识别 |
| 网络摄像头 RTSP | `rtsp` | `rtsp` | 需桌面版；浏览器内抛 `not_supported` |
| 本地视频文件 | `file` | `video` | 演示与回放 |
| 后端模拟 | `simulated` | `simulated` | 事件带 `simulated: true` |

映射函数已实现：`toSourceKind(kind, isDjiDevice)`。

---

## 四、错误码

`CaptureError` 带 `code` 与一句可直接渲染的 `hint`。页面按 `code` 出文案，不解析异常文本。

| `code` | 触发 | 界面文案方向 |
|---|---|---|
| `permission_denied` | 用户拒绝、非安全上下文 | 提示去允许权限；继续用固定机位 |
| `no_device` | 找不到设备 | 提示检查设备或改用视频文件 |
| `not_supported` | 浏览器不支持、RTSP 在浏览器里 | 说明需要桌面版，不弹错误 |
| `network` | RTSP 连不上、超时 | 提示检查网段与账号 |
| `busy` | 设备被占用、画面未就绪 | 提示关掉占用的程序或稍等 |
| `closed` | 已关闭还调 `grab` | 内部错误，不该出现在界面 |

**降级纪律**：任何取流失败都不中断演示，一律回落到固定机位画面 + 一条提示。这条与 `4100` 的处理方式一致——失败是状态，不是错误。

---

## 五、权限时机（三条纪律）

1. **只在用户点击时 `open()`**，不在组件挂载时请求。挂载即请求会让用户一进首页就吃一个权限弹窗。
2. **离开页面必须 `close()`**，否则摄像头指示灯常亮，用户会以为在偷拍。
3. **不猜环境**：桌面版与否用 `window.pawnews?.capture` 是否存在判断，不读 UA。

---

## 六、RTSP 接入规范（桌面版原生侧）

浏览器没有 RTSP 播放能力，这条路必须由原生侧完成。两种做法：

**A. 只抽帧（推荐，符合隐私边界）**

```bash
ffmpeg -rtsp_transport tcp -i "rtsp://user:pass@192.168.1.64:554/Streaming/Channels/102" \
  -vf fps=1/2 -q:v 2 -update 1 /tmp/pawnews/frame.jpg
```

原生侧定时读这一帧转 dataURL 交给识别，画面从不出设备。

**B. 要实时预览时**，本机起 `go2rtc` 转 WebRTC，`open()` 返回 `{ type: 'url', url: 'http://127.0.0.1:1984/...' }`，前端 `<video>` 直接播本地流，延迟 1 秒内。

**常见 RTSP 地址**（拿不到流先怀疑路径，不是密码）：

| 品牌 | 地址 |
|---|---|
| 海康 | `/Streaming/Channels/101`（主码流）、`102`（子码流） |
| 大华 | `/cam/realmonitor?channel=1&subtype=0` |
| TP-Link / 通用 ONVIF | `/stream1`、`/stream2` |

**四个会真卡住的坑**：

1. **H.265 解不了**：不少新机器默认 H.265，ffmpeg 会报错。去摄像头后台把子码流切成 H.264。
2. **密码含 `@ : / #`** 必须 URL 编码，否则报"连接失败"，其实是 URL 解析错位。
3. **网络隔离**：摄像头常在另一网段或开了 AP 隔离，先 `ping` 通再谈接入。
4. **码流选错**：主码流分辨率高但抽帧慢，只做识别用子码流足够。

---

## 七、大疆

| 设备 | 能否接入 | 方式 |
|---|---|---|
| Osmo Pocket / Action 系列（部分机型） | 能 | 机身切到「网络摄像头 / Webcam」模式，系统识别为普通摄像头，`kind: 'webcam'`，**代码零改动** |
| Mavic / Air / Mini 等无人机 | 不能直连 | 不是 UVC 设备，浏览器与桌面壳都没有它的接口 |
| 行业机型（Mavic 3E/3T、M30、机场等） | 有条件 | DJI 上云 API：需企业开发者资质 + 机型在白名单 + 直播配置 |
| 任意无人机 | 可行但重 | 遥控器/飞机推 RTMP 到本机，本机 ffmpeg 收流后抽帧 |

结论：**桌面壳解决的是 RTSP，不解决无人机。** 无人机那条卡的是资质与机型，不是代码。演示想让画面有"大疆感"，走 Osmo 的 webcam 模式最划算。

---

## 八、原生桥接落点

桌面版把下面四个方法注入到 `window.pawnews.capture`，前端代码其余部分完全不动：

```ts
interface NativeCaptureBridge {
  listSources(): Promise<NativeSourceDescriptor[]>
  open(id: string, options?: { preview?: boolean }): Promise<PreviewHandle>
  grab(id: string): Promise<Frame>
  close(id: string): Promise<void>
}
```

| 壳 | 注入位置 |
|---|---|
| Electron | `preload.ts` 里 `contextBridge.exposeInMainWorld('pawnews', { capture })`，主进程用 `child_process.spawn('ffmpeg', ...)` |
| Tauri | `#[tauri::command]` 三个命令 + `sidecar` 带上 ffmpeg 二进制，前端包装成同一个对象 |

壳是可换的：两种情况对外都是同一份 bridge 契约，所以现在不必立刻决定用哪个。

---

## 九、不变量（改代码时守住）

1. **视频不出设备**：不上传视频流或视频文件；云端视觉识别只发送用户主动抓取的当前单帧，且不落库、不写日志。
2. **接口只收结构化事件**：行为码、分档、置信度、依据文本、来源。
3. **失败即降级**：取流失败回落到固定机位，不弹错误、不中断演示。
4. **页面不出现 `getUserMedia`**：只允许出现在 `src/capture/webcam.ts` 一处。
5. **MJPEG 不能用 `<video>` 播**：`{type:'url'}` 必须走 `<img src>`。见第十节的踩坑记录。

---

## 十、播放形态与「添加摄像头」（2026-12-13）

### 10.1 两种播放形态，两个元素

`PreviewHandle` 的三种形态里，只有 `stream` 能喂 `<video>`：

| 形态 | 元素 | 说明 |
|---|---|---|
| `{type:'stream'}` | `<video>` + `srcObject` | 本机摄像头 |
| `{type:'url'}` | `<img src>` | 原生侧转好的 MJPEG |
| `{type:'none'}` | 不渲染 | 只抽帧 |

**踩过的坑**：早期版本把 `url` 赋给 `video.src`，页面一直是黑的，而设备条已经打了 `LIVE`
—— 那比不显示更糟，等于告诉用户"画面在，只是你看不见"。`<video>` 不解
`multipart/x-mixed-replace`，必须用 `<img>`。这条现在有测试盯着
（`frontend/src/components/LiveCamera.test.tsx`「选中来源后接入，用 img 播 MJPEG」）。

### 10.2 来源选择

设备条上出现来源下拉框的条件是**原生侧登记了摄像头**（`nativeBridge()` 存在且
`listSources()` 返回非空）。浏览器里没有下拉框，也没有「添加摄像头」按钮 —— 不做一个
永远失败的入口。

选项里不可用的来源**仍然可选**：选中时当场显示 `reason`（例如"尚未填写 rtsp 地址"），
比一个灰掉的选项更能说清问题。

### 10.3 添加摄像头

表单在 `frontend/src/components/AddCameraForm.tsx`，写入路径：

```
表单 → window.pawnews.capture.addSource(draft)
     → 主进程 ipcMain 'capture:add-source'
     → SourceRegistry.add() 校验 + 去重 + 写 desktop/sources.json
```

三条纪律：

1. **保存前必须测通**：`测试连接` 走 `capture:probe` → `desktop/lib/probe.js` 用
   ffmpeg 试拉 3 秒，把 stderr 归成一句话 + 一条处置建议（认证失败 / 网络不通 /
   路径不对 / 编码是 H.265 / 拉到的不是视频流）。
2. **密码不回显**：界面只显示 `maskUrl()` 掩码后的地址；账密只随 URL 交给主进程，
   不写日志、不发后端、不入库。
3. **编码交给 URL**：密码里的 `@ : / #` 必须百分号编码，手拼必错，而错了只会报
   "连接失败"。实现在 `frontend/src/capture/rtsp.ts`，有 10 项单测。

### 10.4 手机能不能看（默认不能，是刻意的）

预览接口 `/preview/:id` 会把摄像头画面交给请求方，所以桌面版**默认只绑 `127.0.0.1`**：
同一 Wi-Fi 下的手机访问这个地址，访问到的是手机自己。

要开也可以，两步：

```powershell
$env:PAWNEWS_MEDIA_HOST='lan'   # 也可以写 0.0.0.0 或具体网卡 IP
npm start
```

启动日志会打印 `[media] 局域网 http://<你的IP>:<端口>（预览需 token，10 分钟有效）`。

- 预览地址带 `exp.mac` 形式的签名 token（`lib/media_auth.js`，HMAC，进程级密钥）：
  过期后返回 `403 / 4030`，回应用里重开画面即可。**不靠"地址猜不到"**。
- token 绑定预览 id：拿 A 摄像头的 token 访问 B 会 403。
- 找不到局域网地址时**退回只绑本机**，不会绑了 `0.0.0.0` 却给前端一个连不上的地址。

三条必须说清的限制：

1. **同网段、无加密**。这是 HTTP，仅限同一 Wi-Fi 下演示，不要在公司网络或公网开。
2. **HTTPS 页面配 HTTP 预览会被当混合内容拦掉**。所以"公网域名 HTTPS 页面 + 本机 HTTP
   预览"这条路不通；要么整页走局域网 HTTP，要么给预览也配 TLS（本版没做）。
3. **手机自己拍画面仍需要 HTTPS 安全上下文**（见 [`deploy-runbook.md`](deploy-runbook.md)）；
   但看 MJPEG 预览是 `<img>` 拉流，不需要摄像头权限。

### 10.5 自己验一遍

```powershell
cd frontend && npm test              # 59 项
node desktop/test_probe.mjs          # 9 组：stderr 归类 + 真实拉流失败路径
node desktop/test_media_auth.mjs     # 9 组：签发 / 过期边界 / 篡改 / 跨进程密钥
node desktop/test_preview_auth.mjs   # 5 组：起真实 HTTP 服务打预览口，验证 403/404 分流
node desktop/test_media_host.mjs     # 12 组：预览绑定范围、局域网地址与 URL 组装
node desktop/test_sources_protect.mjs # 7 组：RTSP 凭据保护与回退行为
```

`desktop/main.js` 的启动序列、后端探活和 IPC 响应包装尚无自动化覆盖。

本轮实测记录（本机 `172.16.63.163`，绑 `0.0.0.0` 后从局域网 IP 访问）：

| 请求 | 结果 |
|---|---|
| `GET /preview/cam1`（无 token） | `403` + `4030` |
| `GET /preview/cam1?token=…`（有效） | `404` + `4040`（鉴权已过，只是没有开的预览） |
| `GET /index.html` | `200` |

**未验证**：从另一台手机上打开整页。本机到本机走局域网 IP 只能证明"绑定与鉴权是对的"，
证明不了手机浏览器行为。真机验证仍需一台手机 + 同网段。

真机验证还需一台支持 RTSP 的摄像头（或旧手机推流），链路见第六节。
