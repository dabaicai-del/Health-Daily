# 移动端：能不能出安装包

## 结论先说

| 路线 | 能出安装包吗 | 本机能否出 | 工作量 | 主要风险 |
|---|---|---|---|---|
| **PWA（添加到主屏幕）** | 不算安装包，但装完有图标、全屏、独立窗口 | ✅ **今天已落地** | 0（已做） | 必须 HTTPS；iOS 能力受限 |
| **Capacitor 套壳出 APK** | ✅ 能 | ❌ **缺 JDK + Android SDK** | 1–2 天（含一次真机调试） | WebView 里摄像头/权限、后端地址、签名 |
| **iOS ipa** | ✅ 能 | ❌ Windows 上做不了 | 3 天+ | 必须有 macOS + Xcode + 开发者账号 |
| **原生重写** | ✅ | — | 2–3 周 | 一个月周期内不现实 |

**一句话**：安装包不是"技术做不到"，是"这台机器没有安卓工具链，而且 iOS 在 Windows 上根本出不了"。
今天能马上拿去用的是 PWA。

## 已经做的：PWA

`frontend/public/manifest.webmanifest` + `public/pwa-192.png` / `pwa-512.png` /
`pwa-maskable-512.png`（由 `frontend/scripts/make_pwa_icons.py` 从 `frontend/src/assets/brand/` 的品牌主图生成），
`index.html` 里加了 manifest、favicon 与 Apple touch 图标。浏览器标签页、主屏幕快捷方式和桌面快捷方式使用同一套爪印图形。

**怎么用**：

1. 页面必须是 **HTTPS 或 localhost**（HTTP 的局域网地址在多数浏览器里没有安装入口）。
2. 安卓 Chrome：地址栏右侧菜单 →「安装应用」/「添加到主屏幕」。
3. iOS Safari：分享 →「添加到主屏幕」。
4. 打开后是全屏独立窗口，没有浏览器地址栏。

**局限（必须知道）**：
- 不经过应用商店，没有推送（iOS 的 Web Push 需要 16.4+ 且有限制）。
- iOS 对 `getUserMedia`、后台运行限制更多；「手机自己拍画面」在 iOS 上要 HTTPS + 用户授权。
- 离线：`public/sw.js` 缓存应用外壳（HTML/JS/CSS/图标），**断网仍能打开页面**；
  `/api` 不缓存（数据必须实时）。导航网络优先、静态资源缓存优先。
  Service Worker 只在生产构建注册（开发态不注册，避免 HMR 被缓存干扰）。

## 如果要出真正的 APK：Capacitor 路线

前置（本机全缺，需先装）：

```powershell
# 1. JDK 17（Temurin）
winget install EclipseAdoptium.Temurin.17.JDK
# 2. Android SDK command-line tools + platform-33 + build-tools
#    装完设 ANDROID_HOME，并把 platform-tools 加进 PATH
```

然后：

```powershell
cd frontend
npm i -D @capacitor/cli
npm i @capacitor/core @capacitor/android
npx cap init "微光·独白" cn.pawnews.app --web-dir dist
npm run build -- --mode api      # 必须先有 dist
npx cap add android
npx cap sync android
cd android
.\gradlew assembleDebug          # 产物：app\build\outputs\apk\debug\app-debug.apk
```

要改成安装包还得配 `applicationId`、图标、签名（`assembleRelease` + keystore）。

**三个必须先想清楚的技术点**：

1. **后端地址**：手机上的 `127.0.0.1` 是手机自己。要么把壳指向部署好的后端
   （`PAWNEWS_API_BASE` 那套思路），要么在 Capacitor 里配 `server.url` 指向局域网 IP。
   `frontend/src/api/client.ts` 已支持 `VITE_API_BASE`（构建时注入，不设时仍是相对路径）；
APK 的地址是构建时写死的 `VITE_API_BASE`，换环境要重新 `npm run build` 后打包。
2. **摄像头**：WebView 里的 `getUserMedia` 需要安全上下文。Capacitor 默认 `https://localhost`
   方案可以满足，但要真机验证授权弹窗与前后摄像头切换。
3. **RTSP**：手机端**没有** ffmpeg，无法像桌面壳那样把 RTSP 转成 MJPEG。
   手机要么看后端/网关上转好的流，要么直接不支持 RTSP —— 详见 [`capture.md`](capture.md) 10.4。

## 建议

1. **优先 PWA**：零依赖、零商店审核、今天就能装到手机上。演示时说"添加到主屏幕"，效果和 App 差不多。
2. **只有必须进应用商店时才上 Capacitor**，并且要预留一次真机调试的时间。
3. **iOS 这版不做**：Windows 上出不了 ipa，别在计划里写它。
