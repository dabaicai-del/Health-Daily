# Android 安装包：怎么出的、怎么装、怎么改

**产物**：`artifacts/pawnews-debug.apk`（11.2 MB，包名 `cn.pawnews.app`，标签「微光·独白」）
→ 由 `frontend/android/app/build/outputs/apk/debug/app-debug.apk` 复制而来。
`*.apk` 与 `artifacts/` 都在 `.gitignore` 里，不进版本库。

## 结论

**能出。** 这台机器原本什么都没有（无 JDK / Android SDK / gradle），从头装齐约 1 小时，
其中大部分时间花在绕过网络限制上。装完之后 `gradlew assembleDebug` 约 1.5 分钟。

## 装了什么（都在用户目录，不污染仓库）

下面路径中的 `<你的用户名>` 需要替换成自己的 Windows 用户名。

| 组件 | 位置 | 来源 |
|---|---|---|
| JDK 21（必需） | `C:\Users\<你的用户名>\jdk21\jdk21.0.13_1` | Corretto，`corretto.aws` 直链 |
| Android cmdline-tools 12.0 | `C:\Users\<你的用户名>\android-sdk\cmdline-tools\latest` | `dl.google.com` |
| platform-tools / platforms;android-34 / build-tools;34.0.0 | `C:\Users\<你的用户名>\android-sdk` | sdkmanager |
| Gradle 9.8.2（bin） | `C:\Users\<你的用户名>\gradle-9.8.2-bin.zip` | 腾讯镜像 |

> **JDK 版本别搞错**：Capacitor 9 的 `build.gradle` 里写的是 `VERSION_21`。
> 用 JDK 17 会直接报「无效的源发行版: 21」，我第一次就踩了这个坑。

## 四个网络坑（这台机器特有）

1. **winget 装 JDK 失败**：它从 `github.com` 下载，而 github 不可达。
   改用 `corretto.aws` 直链 + `tar` 解压，不需要管理员权限。
2. **Gradle wrapper 极慢**：`services.gradle.org` 会 307 到 `github.com`。Java 下载器
   12 分钟只下了 37 MB；改用 `curl` 从**腾讯镜像**下 `gradle-9.8.2-bin.zip`（144 MB，几十秒），
   再把 `distributionUrl` 临时指向本地文件。
   **仓库里已还原成官方地址** —— 换台机器直接 `./gradlew` 即可。
3. **PKIX 证书错误**：环境有 TLS 拦截，JDK 不认。设
   `JAVA_TOOL_OPTIONS=-Djavax.net.ssl.trustStoreType=WINDOWS-ROOT` 让它读 Windows 根证书。
4. **compileSdk 37**：Capacitor 模板要 API 37，Gradle 会自动补装（需要能连 `dl.google.com`）。

## 完整命令（从零复现）

```powershell
# 1. JDK 21
curl.exe -L -o $env:TEMP\corretto21.zip https://corretto.aws/downloads/latest/amazon-corretto-21-x64-windows-jdk.zip
mkdir C:\Users\<你的用户名>\jdk21; tar -xf $env:TEMP\corretto21.zip -C C:\Users\<你的用户名>\jdk21

# 2. Android SDK
curl.exe -L -o $env:TEMP\cmdline-tools.zip https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip
mkdir C:\Users\<你的用户名>\android-sdk\cmdline-tools; tar -xf $env:TEMP\cmdline-tools.zip -C C:\Users\<你的用户名>\android-sdk\cmdline-tools
Rename-Item C:\Users\<你的用户名>\android-sdk\cmdline-tools\cmdline-tools latest
$env:JAVA_HOME="C:\Users\<你的用户名>\jdk21\jdk21.0.13_1"; $env:ANDROID_HOME="C:\Users\<你的用户名>\android-sdk"
"y`n"*30 | & $env:ANDROID_HOME\cmdline-tools\latest\bin\sdkmanager.bat --sdkmanager_root 2>$null
"y`n"*30 | & $env:ANDROID_HOME\cmdline-tools\latest\bin\sdkmanager.bat --licenses
& $env:ANDROID_HOME\cmdline-tools\latest\bin\sdkmanager.bat "platform-tools" "platforms;android-34" "build-tools;34.0.0"

# 3. 构建
cd frontend
$env:VITE_API_BASE="http://<你的局域网IP>:8000/api/v1"    # 手机上的 127.0.0.1 是手机自己
$env:VITE_USE_MOCK="false"
npm run build
Remove-Item Env:CAPACITOR_SERVER_URL -ErrorAction SilentlyContinue  # 使用随 APK 打包的前端
npx cap sync android
cd android
$env:JAVA_TOOL_OPTIONS="-Djavax.net.ssl.trustStoreType=WINDOWS-ROOT"
.\gradlew.bat assembleDebug
```

## 装上之后要注意的三件事

1. **后端必须监听局域网**：默认 APK 使用构建时的 `VITE_API_BASE`，仓库当前 Android 配置指向
   `http://<构建时填写的局域网IP>:8000/api/v1`（不是固定地址）。换地址时重新 `npm run build` + `cap sync` + 打包。
   如需在同一网络迭代前端，也可在 `cap sync` 前设置 `$env:CAPACITOR_SERVER_URL="http://<电脑局域网IP>:5173"`，
   让 APK 运行时加载开发服务器；同时以 `--host 0.0.0.0` 启动 Vite，并设置
   `$env:VITE_DEV_API_PROXY="http://127.0.0.1:8000"` 后运行 `npm run dev:api -- --host 0.0.0.0`，
   使手机的 `/api` 请求经 Vite 代理到电脑后端。这是开发配置，不要用于正式发布。
2. **允许明文 HTTP**：`AndroidManifest.xml` 里加了 `android:usesCleartextTraffic="true"`。
   正式发布应改成 HTTPS，并去掉这一行。
3. **CORS 已放行套壳来源**：后端 `allow_origin_regex` 加了 `https://localhost` 与
   `capacitor://localhost`（只放这两个固定值，不用通配符）。

## 装到手机

- **最简单**：把 `artifacts/pawnews-debug.apk` 传到手机（微信/网盘/数据线均可），
  在手机上点开安装，第一次要允许「安装未知来源应用」。
- **有线调试**：`adb install -r artifacts/pawnews-debug.apk`（adb 在
  `C:\Users\<你的用户名>\android-sdk\platform-tools\adb.exe`，需要手机开 USB 调试）。

## 发布包（release）

```powershell
# 1. 生成 keystore（只做一次，存在仓库外）
$env:JAVA_HOME="C:\Users\<你的用户名>\jdk21\jdk21.0.13_1"
& "$env:JAVA_HOME\bin\keytool.exe" -genkeypair -keystore C:\Users\<你的用户名>\pawnews-release.keystore `
  -alias pawnews -keyalg RSA -keysize 2048 -validity 10000 `
  -storepass <密码> -keypass <密码> -dname "CN=Pawnews, OU=Dev, O=Pawnews, C=CN"

# 2. 用环境变量喂给 Gradle（密码不进仓库）
$env:PAWNEWS_KEYSTORE="C:\Users\<你的用户名>\pawnews-release.keystore"
$env:PAWNEWS_KEYSTORE_PASS="<密码>"
$env:PAWNEWS_KEY_ALIAS="pawnews"
cd frontend\android
.\gradlew.bat assembleRelease
```

产物 `app-release.apk`（7.6 MB，比 debug 小，因为 `minifyEnabled true`）。
**keystore 与密码都在仓库外、也都不要提交**；`build.gradle` 读不到环境变量时 release 会用
默认配置构建但签名缺失，`apksigner verify` 会报未签名。

用 `apksigner verify --print-certs app-release.apk` 可确认签名者 DN（本机为
`CN=Pawnews, OU=Dev, O=Pawnews`）。这是既有签名证书里的历史 DN，不随品牌改名重签，否则无法覆盖安装。

## 已知限制

- `artifacts/` 里有 **debug 包**（自带调试签名，只适合开发）和 **release 包**（自己的 keystore 签名）。
  debug 包不能上应用商店；release 包可以分发，但**签名密钥要妥善保管**（丢了就没法更新）。
- 图标已换成微光·独白的（`frontend/scripts/make_android_icons.py` 从 `frontend/src/assets/brand/` 的两张主图生成
  5 个密度 × 3 个文件，覆盖 Capacitor 默认图标；自适应图标用透明前景 + 深墨绿底色）。
- 手机端**不能直连 RTSP**（没有 ffmpeg），只能看后端/网关转好的流。
- iOS 这条没做，Windows 上出不了 ipa。
