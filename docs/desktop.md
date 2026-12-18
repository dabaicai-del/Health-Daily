# 桌面版（Electron 壳）

`desktop/` 是外层容器，**不改 `frontend/` 一个文件**。它的存在只为一件事：给前端一个能跑原生进程的后台。

```
desktop/
├── main.js               主进程：起本地服务、探活后端、注册 IPC
├── preload.js            唯一的桥：window.pawnews.capture
├── lib/
│   ├── server.js         静态文件 + /api 代理 + MJPEG 预览
│   ├── ffmpeg.js         RTSP 拉流、切帧、重连
│   └── sources.js        sources.json 读写与可用性判断
├── sources.example.json  来源模板（复制成 sources.json 再填）
└── package.json          含 electron-builder 打包配置
```

## 一、三种运行方式

| 场景 | 命令 | 说明 |
|---|---|---|
| 写页面（学妹日常） | `cd frontend && npm run dev` | 纯浏览器，热更新，**不需要装 Electron** |
| 联调真后端 | `cd frontend && npm run dev:api` | 浏览器 + 本机后端 |
| 跑桌面版 | `cd desktop && npm start` | 自动构建前端 → 起服务 → 开窗口 → 拉起后端 |
| 打包成 exe | `cd desktop && npm run dist` | 产物在 `desktop/release/` |

学妹**永远只用第一条**。加壳对她们零影响，拉代码也不用装 Electron。

首次使用需装依赖（桌面壳会在 `npm start` 前自动构建前端，所以前端依赖也要先装好）：

```bash
cd frontend && npm install
cd ../backend && python -m pip install -r requirements.txt
cd ../desktop && npm install
```

## 二、为什么不用 `loadFile(dist/index.html)`

两个硬原因，都会直接白屏或废掉摄像头：

1. Vite 产物的资源路径是 `/assets/...`，在 `file://` 下会解析到盘符根目录；
2. `file://` 不是安全上下文，`getUserMedia` 拿不到摄像头。

所以壳起了一个 `127.0.0.1:随机端口` 的本地服务，把 `dist` 当站点跑，并把 `/api` 转发到 `http://127.0.0.1:8000`。这样壳里的环境和 `npm run dev` 完全一致，前端代码一行不用改。

## 三、接网络摄像头（RTSP）

### 1. ffmpeg（已内置兜底，装新版更好）

`npm install` 时会带一个 ffmpeg（`@ffmpeg-installer/ffmpeg`），**开箱即可连 RTSP，不需要额外安装**。但它是 4.1 版（2018 年），对 H.265 等新编码支持差。想要更好的兼容性，装一个新版：

```bash
winget install Gyan.FFmpeg
```

壳的查找顺序是：`PAWNEWS_FFMPEG` 环境变量 → `desktop/bin/ffmpeg.exe` → 系统 PATH → 常见安装位置 → npm 内置。**装了新版就自动优先用新版**，不用改配置。

把 `ffmpeg.exe` 直接丢进 `desktop/bin/` 也认（该目录已 gitignore，适合放便携版）。

没装、也没有 node_modules 时，壳不会崩：`listSources()` 里 RTSP 来源返回 `available: false` 和原因，前端选不了，其余功能正常。

### 2. 填地址

```bash
cd desktop
cp sources.example.json sources.json
```

编辑 `sources.json`（已在 `.gitignore` 里，含密码不会入库）：

> **凭据怎么存：有系统密钥链就加密，没有就退回明文。**
> 桌面壳把 `sources.json` 的写入接到了 Electron `safeStorage`（Windows 走 DPAPI、
> macOS 走钥匙串、Linux 走 libsecret）：地址保存为 `urlEncrypted`，读回时解密。
> 既有明文条目在下一次写入时自动迁移。**密钥链不可用时**（无 libsecret 的 Linux 等）
> 会退回明文 `url` 并继续可用 —— 文档不假装它一定加密了。
> 另一个边界：换了系统账号/重装系统后旧密文解不开，界面会提示"无法解密，请重新填写"，
> 不会崩溃。`chmod 0600` 在 Windows 上是空操作，威胁模型仍是"同机其他账号/文件被误传"。
> 不要把它放进版本库，不要截图时带上完整 URL（界面显示的是 `maskUrl()` 掩码后的地址）。

```json
{
  "sources": [
    {
      "id": "living-room",
      "kind": "rtsp",
      "label": "客厅摄像头",
      "url": "rtsp://admin:pass123@192.168.1.64:554/Streaming/Channels/102",
      "enabled": true
    }
  ]
}
```

改完**重启桌面版**。

### 3. 不用手改配置：界面里添加（2026-12-13）

首页摄像头的设备条上有「添加摄像头」：填名称、RTSP 地址、账号密码 → 点「测试连接」
（原生侧用 ffmpeg 试拉 3 秒）→ **测通之后才能保存**。保存写的就是上面这个 `sources.json`。

- 地址栏只显示掩码后的 URL，密码不回显；账密只随 URL 交给主进程，不写日志、不发后端。
- 测不通会给一句可读原因 + 一条处置建议（认证失败 / 网络不通 / 路径不对 / H.265 /
  拉到的不是视频流），归类逻辑在 `desktop/lib/probe.js`，`node desktop/test_probe.mjs` 可复现。
- 新增的两个 IPC：`capture:probe`（**永不抛异常**，失败也是一种结果，表单就地显示）
  与 `capture:add-source`（校验 + 去重 + 落盘）。
- 浏览器里没有这个入口 —— RTSP 需要原生侧拉流，不做一个永远失败的按钮。

### 3. 四个一定会踩的坑

| 现象 | 真实原因 |
|---|---|
| 连接失败，密码明明是对的 | 密码里有 `@ : / #`，必须 URL 编码（`@` → `%40`） |
| 连上就报解码错误 | 设备默认 H.265，去后台把子码流改成 H.264 |
| 一直超时 | 路径错了（海康 `101/102`、大华 `cam/realmonitor?...`），或电脑和设备不在同一网段 |
| 卡顿、延迟大 | 用了主码流，换子码流（`102`）；或把 `fps` 从 4 降到 2 |

先用 `ffplay "rtsp://..."` 单独验证一次——**ffplay 能播，壳就能播**；ffplay 播不了，别在代码里找原因。

## 四、画面怎么流

```
RTSP 摄像头 ──ffmpeg 子进程──▶ MJPEG 帧（本机内存）
                                ├─ grab()  → dataURL → 本机识别
                                └─ /preview/:id → <img> 实时预览（延迟 <1s）
```

- 一个 ffmpeg 进程同时服务抽帧和预览，不重复拉流
- 只保留最新一帧，`grab()` 拿到的永远是新鲜画面；超过 8 秒没新帧直接报 `network`，**绝不返回空白图**（空白图会被模型当成"画面里没人"，这是最危险的误判）
- 视频流不落盘、不上传；启用视觉模型时，仅提交主人主动抓取的当前单帧，用完即弃、不落库
- ffmpeg 异常退出会自动重连（最多 3 次），10 秒内退出的算失败重试，跑稳了就重置计数

## 五、权限（桌面版比浏览器简单）
| 项 | Windows | macOS |
|---|---|---|
| 摄像头 | 首次弹窗允许一次 | `Info.plist` 声明 `NSCameraUsageDescription` |
| 局域网 | 首次防火墙提示选"允许" | 新版系统会问"本地网络" |
| RTSP 账号 | 摄像头自己的用户名密码 | 同左 |

浏览器那条"必须 HTTPS 或 localhost"的限制，在壳里自动消失。

## 五之二、托盘与系统通知

赛题 2 要"系统级"。网页再顺，也只是浏览器里的一个标签页；托盘图标和系统通知是壳才能做的事。

**托盘**（`desktop/main.js` 的 `createTray()`）：菜单三项 —— 打开微光·独白 / 今日任务 / 退出。
单击图标也能唤回窗口。"今日任务"先 `focusWindow()`，再向渲染进程发 `app:navigate`，
由 `App.tsx` 订阅后切路由（浏览器里没有这条消息，页面代码靠 `window.pawnews?.onNavigate` 判空）。

图标是 `desktop/assets/tray.png`（32×32），exe/快捷方式用 `desktop/assets/icon.ico`，窗口用 `desktop/assets/icon.png`。三者都由品牌主图经 `assets/make_desktop_icons.py` 生成。
**它必须出现在打包白名单里**（`package.json` 的 `build.files` 已加 `assets/**/*`）——
漏了的话开发态有托盘、装完的 exe 里没有，而且只是静默跳过，不会报错。

**通知**：渲染进程调 `window.pawnews.notify({title, body})` → 主进程 `new Notification`。
只在"真的新增了待办"时弹（`Tasks.tsx` 的 `notifyNewTask`），复用的旧任务不重复打扰——
系统通知一旦用成"已保存"这种提示，用户很快会关掉，真正需要叫醒他时反而叫不醒。

Windows 上要弹得出来，三件齐：`app.setAppUserModelId('cn.pawnews.desktop')`
（必须与 `build.appId` 一致）、`new Notification`、以及打包后由 electron-builder 生成的
开始菜单快捷方式。开发态偶尔被系统静音策略吞掉，那是环境问题。

> **本机踩坑**：如果终端里带 `ELECTRON_RUN_AS_NODE=1`（某些 IDE / agent 环境会注入），
> `npm start` 会以纯 Node 模式跑 Electron，报 `Cannot read properties of undefined (reading 'setPath')`
> —— `require('electron')` 返回的是二进制路径字符串而不是 API 对象。
> 绕过：直接调二进制，`.\node_modules\electron\dist\electron.exe .`。

## 六、打包：后端已经打进安装包了

`npm run dist` 会依次做三件事：构建前端 → 用 PyInstaller 打后端 → 用 electron-builder 打壳。
产物是**一个双击即用的 exe**，目标机器不需要装 Python。

```
frontend/dist            → resources/web        前端静态站点
backend/dist/pawnews-server → resources/backend  Python 后端（PyInstaller 单目录产物）
backend/.env             → resources/backend/.env           随包配置（有就带，装完即用）
backend/.env.example     → resources/backend/.env.example   没有 .env 时的兜底模板
```

首次启动时，壳按优先级把配置释放到用户数据目录：

1. 随包的 `.env`（打正式版时会把本机配置一起带上，**装完直接能用真模型**）；
2. 没有就退回 `.env.example`（只有模板，用户得自己填 Key，否则降级 demo）。

```
%APPDATA%/pawnews-desktop/.env
%APPDATA%/pawnews-desktop/data/…      立绘图层等可写数据
```

**注意**：随包的 `.env` 含真实密钥，拿到 exe 的人解包就能读到。所以这个 exe 只适合本机答辩用，不要外传；要公开分发就把 `desktop/package.json` 里 extraResources 的 `.env` 项去掉，只留 `.env.example`。

启动顺序是**先等后端就绪，再开窗口**——否则首屏请求打在一个还没起来的服务上，用户会看到「正在读取…」停住，分不清是壳的问题还是后端的问题。

三种交付形态，按需选：

| 方式 | 做法 | 适合 |
|---|---|---|
| 壳 + 内置后端（默认） | `npm run dist`，后端已随包分发 | 交安装包给评委 |
| 壳 + 本机 Python | `PAWNEWS_SKIP_BACKEND=1` + 自己起 uvicorn | 改后端代码时调试 |
| 壳 + 远程后端 | `PAWNEWS_API_BASE=https://...` | 多端共用、手机也能连 |

**体积**：后端约 88MB，壳约 165MB，合成一个便携版 exe 约 250MB。这是 Python 运行时的代价，换来的是「评委机器双击就跑」。真嫌大，改 `--onedir` 为 `--onefile` 能小一点，但每次启动要多等 3–5 秒解压。

**重复打包**：`backend/build_exe.py` 会先把旧产物改名挪开再构建。直接让 PyInstaller 覆盖已存在的目录，在部分环境会因批量删除受限而「打包成功但产物是旧的」——这个坑踩过一次。

**打包卡住不动（几乎都是下载）**：electron-builder 要从 GitHub 拉两样东西——Electron 本体、以及 `winCodeSign`（改 exe 图标/版本号用的 `rcedit`）。网络一差就是「卡十几分钟然后 `Response code 502`」，日志停在 `downloaded label=electron progress=100%` 后面没动静，产物目录 0 字节。此时**不要**反复重试，直接用本地已有的东西绕开网络：

```bash
cd desktop

# ① Electron：让 builder 用 node_modules 里已解压好的那份，不再下载
npx electron-builder --win portable \
  --config.directories.output=release \
  --config.electronDist="$(pwd)/node_modules/electron/dist"

# ② winCodeSign：先手动取一次，解压到 builder 的缓存目录
#    国内镜像比 GitHub 稳
curl -L -o /tmp/wcs.7z \
  "https://registry.npmmirror.com/-/binary/electron-builder-binaries/winCodeSign-2.6.0/winCodeSign-2.6.0.7z"
#    用 electron-builder 自带的 7za 解压（路径见下）
"$LOCALAPPDATA/electron-builder/Cache/7zip@1.0.0/7zip-win-x64-1nrf7/bin/7za.exe" \
  x /tmp/wcs.7z -o"$LOCALAPPDATA/electron-builder/Cache/winCodeSign-2.6.0" -y
```

两个缓存就位后，同样的命令几秒钟就能进到 `packaging` 阶段。判断是否真卡住：看产物目录体积有没有在长（`du -sh release`），`win-unpacked` 到 500MB+ 之后进入 NSIS 压缩，这一步要几分钟且**体积涨得慢**，属正常。

## 七、排错

日志在 `%APPDATA%/pawnews-desktop/desktop.log`（macOS 是 `~/Library/Application Support/pawnews-desktop/`）。里面能看到：ffmpeg 是否找到、本地服务端口、后端是否拉起、ffmpeg 的 stderr 尾部，以及一条启动自检：

### 弹「A JavaScript error occurred in the main process / EPIPE: broken pipe」

从终端、IDE 或后台任务里启动 Electron，那个**父进程比应用先退出**时，stdout 会变成一条断掉的管道；下一次 `console.log` 抛 `EPIPE`，就把主进程带崩了。

修法是两道防线（`main.js` 顶部）：进程级吞掉 stdout/stderr 的 `EPIPE`，并且 `log()` 先落盘、再打控制台且永不抛。这样控制台没了，日志文件里仍然有记录 —— 而那几行正是排查启动问题最需要的。

验证方式不是"看起来没问题"，而是**真的掐断管道**：起一个父进程 spawn Electron、1.5 秒后销毁 child 的 stdout/stderr，等 15 秒看主进程是否还活着、日志文件里有没有新增行。实测：进程存活、启动行与渲染自检行都在。

另外，自己启动时尽量让 stdio 落在文件里，而不是继承一个随时会死的终端：

```powershell
Start-Process -FilePath ".\node_modules\electron\dist\electron.exe" -ArgumentList "." `
  -RedirectStandardOutput "$env:TEMP\pawnews.out.log" -RedirectStandardError "$env:TEMP\pawnews.err.log"
```


```
[window] 渲染自检 nodes=100 bridge=object capture=true text="PET CARE NOTES · 远程照护手记 …"
```

`nodes` 太小说明白屏，`capture=false` 说明 preload 没注入。

**启动就报 `Cannot read properties of undefined (reading 'isPackaged')`**：说明环境变量 `ELECTRON_RUN_AS_NODE=1` 被设置了，electron 会以纯 Node 模式运行，拿不到 GUI API。清掉再启动：

```bash
env -u ELECTRON_RUN_AS_NODE npm start
```

某些 IDE 的集成终端会带这个变量，独立终端一般不会。

常用环境变量：

| 变量 | 作用 |
|---|---|
| `PAWNEWS_API_BASE` | 后端地址，默认 `http://127.0.0.1:8000` |
| `PAWNEWS_FFMPEG` | 指定 ffmpeg 路径 |
| `PAWNEWS_PYTHON` | 指定 python 解释器，默认 `python` |
| `PAWNEWS_SKIP_BACKEND=1` | 不自动拉起后端（自己手动起） |
| `PAWNEWS_DEV_URL` | 指向 `http://localhost:5173`，调试壳的同时保留热更新 |
