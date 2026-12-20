# Pawlogue｜微光·独白

> 你上班的时候，它一个人在家。这个原型把摄像头里能看见的行为，翻译成此刻该做的一件照护，再把结果反馈到一只会动、能转圈的虚拟形象上。

**Pawlogue｜微光·独白** —— 把它的一举一动，写成温柔的照护。取名与品牌说明见 [`docs/naming.md`](docs/naming.md)。界面刊头用「照护手记」，与产品名解耦：刊头是内容栏目的名字，不该随品牌改名而变。

![React](https://img.shields.io/badge/React-18-1c332b?style=flat-square&logo=react&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5-1c332b?style=flat-square&logo=typescript&logoColor=white)
![Vite](https://img.shields.io/badge/Vite-5-1c332b?style=flat-square&logo=vite&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110-1c332b?style=flat-square&logo=fastapi&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-b32741?style=flat-square)

![首页：监控实景在上，数字分身在下的首屏](docs/assets/states/screens/screenshot-home.jpg)

<p align="center">
  <img src="docs/assets/states/screens/screenshot-avatar.jpg" width="49%" alt="虚拟形象：骨架唯一、皮肤可换，支持 360° 转圈" />
  <img src="docs/assets/states/screens/screenshot-tasks.jpg" width="49%" alt="任务编排：模型只从固定动作库里挑选" />
</p>

## 它解决什么

市面上的宠物摄像头给你**更多画面**，却不给你**更少焦虑**。看十次直播，也回答不了「它今天到底怎么样、我现在该做什么」。

这个原型换了个切法：不做 7×24 直播，只在**值得看的时候**给你一段有结论的画面，并把结论变成一件当下能做完的小事。

```
```

四条自我约束：

- **推荐在前**：先给 2–3 个任务选项，由主人决定；推荐接口绝不打开摄像头。
- **单一变量**：每次收口只改一个变量，同一时刻只保留一个待验证假设。当前版本不启用多日验证流程，完成照护时保存的是动作级验证线索（`verification_link`）。
- **可回溯**：形象的好感度变化必须能指回具体事件与任务，不做无来源的养成数值。
- **画面留在本机**：接口只收行为码、分档、置信度与依据文本，不收视频流。

## 快速开始

想用自己家宠物的视频做行为评测：见 [`docs/own-video-eval.md`](docs/own-video-eval.md)（离线脚本，不需要启动前端）。

### 只跑前端（推荐先这样）

默认使用本地演示数据，不需要后端、不需要任何 API Key。

```bash
cd frontend
npm install
npm run dev
```

打开 <http://localhost:5173>，六个页面均可点击走通主线，数据为内置演示数据并在界面标注「演示数据」。

数据源默认值按构建模式区分：开发默认演示数据，生产构建（`npm run build`）默认连真实接口。`frontend/.env.production` 显式声明了 `VITE_USE_MOCK=false`，`vite.config.ts` 会在打包时断言它存在——忘设环境变量会直接报错，不会静默打包出一份演示数据的产物。

### 前后端一起跑

```bash
# 终端 1
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Swagger 在 <http://127.0.0.1:8000/docs>，可直接调试接口。

```bash
# 终端 2
cd frontend
npm run dev:api    # 读 .env.api（VITE_USE_MOCK=false），无需自建 .env.local
```

Vite 已配置代理，`/api` 转发至 `127.0.0.1:8000`，无需处理跨域。

### 跑成桌面应用（可选）

`desktop/` 是 Electron 壳，**不改 `frontend/` 任何代码**。它做三件浏览器做不到的事：起本地服务加载构建产物、自动拉起后端、用 ffmpeg 抽 RTSP 帧。

```bash
# 首次使用：前端、后端和桌面壳的依赖都要装
cd frontend && npm install
cd ../backend && python -m pip install -r requirements.txt
cd ../desktop && npm install
npm start        # 自动构建前端 → 打开桌面窗口 → 拉起后端 → ffmpeg 就绪
npm run dist     # 打成单文件 exe（后端一并打包，目标机器不用装 Python）
```

写页面仍然用 `cd frontend && npm run dev`，热更新照旧，**写页面的同学不需要装 Electron**。接网络摄像头见 [`docs/desktop.md`](docs/desktop.md)。

打包产物约 250MB，双击即用，不需要目标机器装 Python。首次启动会在 `%APPDATA%/pawnews-desktop/` 生成一份 `.env` 模板，填完 Key 重启即可启用大模型。

### 接大模型（可选）

复制 `backend/.env.example` 为 `backend/.env`，填入任意一家 Key 即可自动启用；**不填也能完整演示**，界面会标注 `degraded`。降级时：照护建议、任务建议与台词由固定规则生成；行为识别不再编造结果——没有画面帧返回「未获取到画面」，有画面但没有视觉通道返回「当前没有可用的视觉模型」，需要演示流程请用「模拟事件」入口。

```bash
AI_PROVIDER=auto          # auto 按 方舟 > 百炼 > DeepSeek 顺序探测
ARK_API_KEY=              # 火山方舟 / 豆包：视觉 + 文本
ARK_VLM_MODEL=            # 视觉模型名，复制 backend/.env.example 的当前推荐值
ARK_LLM_MODEL=            # 文本模型名，复制 backend/.env.example 的当前推荐值
DASHSCOPE_API_KEY=        # 阿里百炼：视觉 + 文本，与图生图万相共用
DEEPSEEK_API_KEY=         # 任意 OpenAI 兼容端点；文本与视觉可各指一个模型
DEEPSEEK_VLM_MODEL=       # 留空 = 无视觉，识别走规则；填真正支持图片的模型名才启用
```

> **DeepSeek 通道支持两个模型名**：`DEEPSEEK_MODEL` 跑文案与任务编排，`DEEPSEEK_VLM_MODEL` 跑看图识别。官方端点填 `deepseek-flash` 即可（它同时支持文本与图片）；用第三方兼容站时，视觉必须填该站支持的视觉模型，否则会返回 `is not a multimodal model` 并静默降级。`/ai/status` 的 `vision` 字段会如实反映当前是否真的能看图。

### 只用本机基线跑通识别（可选，无需 Key）

不想配任何云端 Key，又想让「观察」页真的由画面产生判定，可以单独起训练好的本地基线：

```bash
# 终端 1：实验性推理服务，只监听本机，不进安装包
python scripts/serve_behavior_model.py --model models/behavior-prs3-native/model.pt --port 8010
```

```bash
# 终端 2：后端显式打开这条通道
PAWNEWS_LOCAL_VISION_URL=http://127.0.0.1:8010 uvicorn app.main:app --reload --port 8000
```

`/ai/status` 会如实标为 `vision_kind=local_baseline`。**能力边界要讲清**：该服务只输出
`active` / `resting` / `eating_drinking` 三分类概率，只有 `active` 且置信度达到
`PAWNEWS_LOCAL_VISION_MIN`（默认 0.8）才映射为「活动中」；其余一律返回 `4100` 证据不足，
不会把休息猜成「活动减少」、也不会把合并类猜成「进食」或「饮水」。服务没起则返回 `4101`。
独立自测：`cd backend && python test_local_vision.py`（13 项，不需要 torch）。

### 演示重置

「宠物 → 数据范围 → 重置演示数据」，或 `POST /api/v1/demo/reset`，把档案、积分、装扮、事件、任务恢复初始状态，不必重启服务。

## 项目结构

```
.
├── frontend/                     React 18 + TypeScript + Vite
│   ├── src/api/                  数据层：client.ts / mock.ts / types.ts
│   ├── src/pages/                六个页面
│   ├── src/pages/pet/            宠物页拆出的四个区块组件
│   ├── src/components/           形象、监控、公共组件
│   ├── src/styles/theme.css      设计变量与全局样式
│   └── public/avatars/           立绘、三层切片、转圈帧、stage3d/ 六态 3D 图
├── backend/                      Python + FastAPI（SQLite 持久化 + JWT 鉴权）
│   ├── app/main.py               全部接口
│   ├── app/ai.py                 统一 AI 网关：方舟 / 百炼 / DeepSeek / 演示降级
│   ├── app/imagegen.py           图生图适配：智谱 CogView(免费) / 方舟 Seedream / 即梦 / 万相 / 演示降级
│   └── smoke_test.py             43 项契约冒烟
├── desktop/                      Electron 壳（不改前端一行）
│   ├── main.js                   本地服务 + 后端探活 + IPC
│   ├── preload.js                window.pawnews.capture 桥
│   └── lib/ffmpeg.js             RTSP 拉流、切帧、自动重连
├── scripts/
│   ├── make_avatar.py            立绘 → 去背 → 三层骨骼切片
│   ├── make_turntable.py         三角度/六态对齐 → 统一比例尺画布
│   ├── preview_rig.py            尾巴根部自检三连帧
│   └── avatar3d/                 离线 3D 渲染：Chrome + Three.js 逐帧出图 → WebP
├── docs/                         接口契约、产品、流程、设计规范、命名、协作手册
└── CONTRIBUTING.md               协作规范与验收标准
```

## 六个页面

| 页面 | 路径 | 职责 |
|---|---|---|
| 今日 | `/` | 摄像头实景（识别框 + 事件时间轴）、虚拟形象、好感度与积分、今日任务、明日一处调整、照护手记 |
| 事件 | `/events` | 来源切换、AI 视觉行为识别、事件确认与纠正、证据链 |
| 任务 | `/tasks` | 模型编排建议、固定照护动作库、查看步骤与加入待办 |
| 异常 | `/anomaly` | 记录走势叙述、异常结构化上报、就医提示 |
| 计划 | `/schedule` | 照护计划导入、时间段与时间轴 |
| 宠物 | `/pet` | 档案、形象装扮、照片建档、数据范围、外观 |

## 四个工程要点

### 一、首屏先给实景，再给分身

打开首页，最上面是**摄像头实景**，往下才是数字分身。顺序是有意的：形象再精致，也不能替主人看一眼。

画面不是一张贴图，而是四层叠加出来的「正在录的一段画面」：深色设备条（红点呼吸、机位名、1080P·25fps·H.265、逐秒时钟）、32 秒一轮的极缓推近（`scale 1.02 → 1.065`，幅度必须小，大了就像做特效）、贴在宠物身上的虚线识别框与 24 小时事件刻度、以及克制的扫描线与镜头暗角。

设备条上有三个操作：**镜头**（前置 / 后置，默认后置拍宠物；桌面只有一个镜头时自动回落，不会报错）、**全屏**（进入铺满屏幕的监控视图，虚拟形象作为画中画小窗叠在右上角，像视频通话那样同屏看实景与分身，按 Esc 退出）、**接入本机摄像头**（走 `getUserMedia`，拿到权限就用真实画面替换固定机位，按钮变成「断开本机摄像头」，离开页面自动释放轨道）。拿不到权限就在图注后补一句提示，继续用固定机位，演示不中断。全屏与普通视图复用同一个流，切换全屏不会重复申请权限；切镜头时先释放旧流，避免两个镜头同时占用。

> 一个坑：识别框是**相对容器的百分比，不是相对图片**。换底图或改 `aspect-ratio` 时必须同步改 `.live-cam-detect` 的四个百分比，否则框会飘。全屏视图的识别框是 `.cam-fs-detect`，单独定位，改的时候两处一起看。

### 二、骨架唯一，皮肤可换

虚拟形象分两层，**先有骨架，再做外观**：

- **骨架**：`AvatarSprite.tsx` + `theme.css` 的 `sp-*` 关键帧，全站唯一一套，与任何图片无关。六种状态（安静 / 进食 / 休息 / 玩耍 / 警觉 / 异常）各绑定头、身、尾三个关节的独立运动。
- **外观**：三张透明切片 `-head` / `-body` / `-tail`，靠文件名前缀与骨架对接。内置橘白猫、柯基，三花为「照片孵化」示例。

换一只宠物只换皮肤，骨架动作与状态映射完全复用：

```bash
python scripts/make_avatar.py <卡通立绘.png> <输出前缀>
# 产物：frontend/public/avatars/rig/<前缀>-{head,body,tail}.png

# 切成 PNG 后统一转 WebP 再提交：同尺寸、同透明度，体积约降到 1/10
python scripts/optimize_avatar_assets.py
```

脚本做了泛洪去背、清抗锯齿毛边、归一化 1024 画布、按头颈分界与尾巴范围互斥羽化切三层，最后拼合自检（误差 < 2/255 视为无缝）。

两个坑写进脚本注释了：**不要给已有描边的原画再加卡边**（会把胡须胀成黑棍，且在切层前烤进图片，尾巴一转就露出黑缝）；**尾巴根部要重叠**（向身体多留 72px，旋转时才有像素衔接），且轴心随皮肤下发（`AvatarSkin.tailOrigin`），不能写死在 CSS。

自检：`python scripts/preview_rig.py pokemon-cat --origin 72,62 --angles=-18,0,18` 输出尾巴摆动三连帧，肉眼看根部有没有断。

### 三、形象是预渲染的 3D 图，不是运行时 3D

宠物页有两套展示：**3D 立绘**（六态：安静 / 进食 / 休息 / 玩耍 / 警觉 / 需要关注）与 **3D 转圈**（正 / 侧 / 背三视图，15° 插值）。内置猫狗各一套，走同一条管线：透明底渲染图 → 按 alpha 包围盒对齐 → WebP → 前端播放。

资产有两条来源，前端只认文件、不关心出处：

1. **图像生成的 3D 渲染立绘**（当前内置的橘猫与柯基）：三视图与六态分别生成，靠同一张正面图做参考保持角色一致，再统一比例尺。
2. **几何体离线渲染**（`scripts/avatar3d/`）：Chrome headless + Three.js 摆出球/胶囊/挤出的耳朵，逐角度截图。它可复现、无素材版权问题，任意角度都成立，作为兜底与后续迭代基础。

**为什么不做运行时 Three.js**：包体要多 600KB 引擎与模型，低端机首次渲染会掉帧，而序列帧只是换图。让眼睛相信「是同一个物体在转」，靠三点：

1. **重心一致**：三帧按 alpha 包围盒统一高度、底边对齐、水平居中。不统一就会忽大忽小、上下跳。
2. **换帧不硬切**：每个 90° 区间最后 42% 交叉淡化，换帧瞬间再做 3% 横向压窄——真实物体转到接近侧棱时投影会变窄，这一下压窄刚好掩盖两帧轮廓差。
3. **阴影跟着走**：转身时重心左右微移，地面阴影同步位移。

背面帧必须是**真背视**。拿一张「侧后方」当背面，转到 180° 仍会露出眼睛，转身立刻露馅。

**六态要共用一把尺子**：AI 生成时每张构图不同，躺下的猫在画面里可能和坐着的一样高；只按包围盒统一高度会把「趴着」放大成「站着」。`scripts/avatar3d/pack_states.py` 以 idle 高度为基准，按状态给缩放系数，切换时不会突然变大变小。

重新生成内置形象：

```bash
# A. 几何体版：逐角度/逐状态出 PNG（需要本机 Chrome，默认端口 8811）
node scripts/avatar3d/build.mjs --species all --angles 24

# B. 把任意来源的立绘对齐成转圈三帧或六态，再压成 WebP
python scripts/make_turntable.py cat --front f.png --side s.png --back b.png \
    --out-prefix stage3d-cat --target-h 900 --baseline 1012
python scripts/avatar3d/pack_states.py
```

注意：本机 Windows 把 9160–9859 整段保留给 Hyper-V，Chrome 绑不上 9222，脚本统一改用 **8811**；换机器时可用 `AVATAR_CDP_PORT` 覆盖。

### 四、字体是本地的子集，不是整套分片

中文衬线用 Noto Serif SC，但**不直接用 @fontsource 的分片声明**：3 个字重 × 101 个 `unicode-range` 分片，光 `@font-face` 就 367 KB，而它是主样式表的一部分——浏览器必须下完、解析完才能首次绘制，首屏等于被一份「字体索引」挡住。

改成按实际用字切两个文件：

```bash
cd frontend && npm run fonts
# 字符集 = GB2312 一级汉字（3755）+ 项目源码实际用字 + 全角符号/拉丁，去重 4430 字
# 产物：src/assets/fonts/noto-serif-sc-{400,600}-subset.woff2，各约 700 KB
```

主样式表 428 KB → **62 KB**（gzip 169 → 13 KB）；字体总量也从首屏 1883 KB（三个字重按需命中 17 个分片）降到 1400 KB（两个字重一次取完，之后强缓存）。字体带内容哈希，`font-display: swap` 让首屏先用兜底字体绘制。

两条边界要记住：字重只留 400 / 600 两档（500 与 700 已归并，中文衬线这两档的差别小于一档字距）；子集之外的字（生僻人名用字等）走 `Songti SC` / `SimSun` 兜底，不会缺字。**新增文案用到一级字以外的字时，跑一次 `npm run fonts` 补进去。**

## AI 接入

图生图只是建档时用一次的美术资产；真正每次都在跑的是行为识别与文案。所有调用收敛在 `backend/app/ai.py` 一个网关，不在页面里分散调用。

| 能力 | 接口 | 模型做什么 | 模型不能做什么 |
|---|---|---|---|
| 视觉行为识别 | `POST /ai/recognize` | 判定行为码、置信度、可见依据 | 置信度 < 0.5 直接走「证据不足」，不生成任务 |
| 照护手记 | `GET /ai/care-advice` | 写今日观察、缺口、建议与每日手记 | 不诊断、不承诺好转；没有记录时不编造 |
| 异常趋势 | `GET /ai/anomaly-note` | 写走势与观察提示 | 不参与判定，不触发告警 |
| 形象台词 | `GET /ai/pet-line` | 一句宠物口吻的日常对白 | 不提疼痛、医疗、用药，纯装饰 |
| 任务编排 | `GET /ai/task-plan` | 从动作库里**挑** 2–3 件，写清证据、理由、具体做法和时间窗 | 不创造任务，`action_id` 白名单校验，越界整条丢弃 |


四条边界写进 prompt 与解析校验，任何一条不满足就退回规则版：只出判定与文案（不生成任务、不结算积分、不改状态机）、行为码白名单、不作诊断、任何异常都降级而非报错。

照片建档（`POST /avatar/hatch`）走另一条链：

```
本机照片(dataURL) → 图生图生成卡通立绘 → make_avatar.py 自动切片 → 新皮肤前缀 → 前端换皮
```

其中 `backend/app/imagegen.py` 支持智谱 CogView（免费）/ 火山方舟 Seedream / 智能视觉即梦 / 通义万相，都没配 Key 时降级为 `demo`（复制内置切片演示换皮流程），原始照片生成后即删、不入库。

**想零成本跑通**：在 [bigmodel.cn](https://bigmodel.cn) 注册 + 实名，建一把 API Key 填进 `ZHIPU_API_KEY` 即可。`cogview-3-flash` 是官方免费模型，0 元/张、不用充值；识图用的 `glm-4v-flash` 同样免费。这条路的流程是「视觉模型先读懂照片外观 → 拼成 prompt → 文生图」，因为免费模型不吃参考图——但这反而让出图姿势更规整（prompt 锁死正面坐姿全身），切片比图生图更稳。

**想要更好画质**：方舟这条路只要一把 `ARK_API_KEY`（与即梦是同一批 Seedream 模型），无需 AK/SK 签名，开通免费、按张计费约 0.2 元/张。把 `IMAGEGEN_PROVIDER` 设成 `ark` 即可切过去。

## 接口约定

- 统一返回 `{ "code": 0, "message": "OK", "data": {...} }`；业务失败仍为 HTTP 200，前端按 `code` 分支。
- `code: 4100` 表示事件不可信、不生成任务，界面展示「证据不足」与手动选任务入口，不弹错误。
- 认证统一 `Authorization: Bearer {token}`，演示令牌由 `POST /auth/demo-login` 获取。
- 画面来源仅 `dji` / `video` / `simulated` 三种，共用 `POST /events/detect`；常规事件接口不接收视频流与原始帧。
- 实验性 Python 边车 `scripts/edge_runner.py` 可本机推理视频/RTSP；默认 dry-run，显式 `--post` 才提交事件。猫模型与跨域限制见 `docs/cat-retrain.md`。
- `bucket` 由后端下发（`normal` / `watch` / `alert`），前端不自行换算；仅 `alert` 档触发推送，且须主人主动开启。
- 照护动作来自固定动作库，返回库中不存在的 `action_id` 一律丢弃。
- 字段契约以 [`docs/api.md`](docs/api.md) 为准，字段改动先改文档再改代码。

前端数据入口集中在 `src/api/client.ts`：页面只调 `api.xxx()`，不直接写 `fetch`，切换真实接口只改环境变量。

## 设计系统

全站是 **Editorial 编辑风**：象牙纸底 + 深墨绿主色 + 绛绯强调，细规则线、编辑式编号、大字号衬线标题。

| 变量 | 浅色 | 深色 | 用途 |
|---|---|---|---|
| `--bg` | `#f2ede2` | `#12201b` | 页面底色 |
| `--card` | `#faf7f0` | `#1b2e26` | 卡片底色 |
| `--text` | `#1c2b25` | `#ece6d9` | 主文字 |
| `--accent` | `#b32741` | `#ef8ba0` | 绛绯：主按钮、进度、完成态 |
| `--warn` | `#a4542f` | `#e79a70` | 待办与异常提示 |

三条硬规则：浅色铺大面积、深色只做点缀（绛绯在整屏只出现在主按钮与一处短线上）；纸张质感克制，不做玻璃拟态；同一套变量覆盖深浅主题，组件不写死颜色。

深浅切换由 `src/theme.ts` 管理（`light` / `dark` / `system`，存 `localStorage`），首屏在 `index.html` 内联脚本先定深浅，避免刷新闪白。

## 隐私边界

- 原始画面、视频文件、本机缩略图**不进入接口**；接口只接收行为码、分档、置信度、依据文本与来源。
- 启用 VLM 识别时是例外：本机主动提交**单帧** dataURL，用完即弃、不落库、不写日志，主人可以不启用。
- 异常上报只收结构化字段，描述原文不上传；提示只写「建议观察 / 建议就医」，不写病因与用药。
- 形象装扮只改外观，不参与状态判定，也不影响好感度。

## 已知限制

- 后端使用本机 SQLite 持久化并按账号隔离；当前仍是单机原型，不提供云端多设备同步。
- 行为识别默认依赖外部 VLM；未配置 Key 时是规则序列 + 手动 hint，不是真实检测。可选开启本机基线通道（`PAWNEWS_LOCAL_VISION_URL`），但它只做三分类粗判、仅「活动中」达到阈值才判定，不等于产品级识别能力。
- 摄像头实景的默认机位是一张静态底图加动效，**只有点「接入本机摄像头」才是真实画面**。
- 形象是预渲染序列帧：转圈为 3 张三视图按 15° 插值，快速拖动时能看出帧间过渡；六态是静态图 + 轻微呼吸/弹跳，不是骨骼动画。装扮只在「卡通立绘」模式叠加，3D 立绘暂不支持装扮。
- 未做多宠物、家庭组、排行榜与中断惩罚（产品上刻意舍弃，见 [`docs/product.md`](docs/product.md)）。

## 文档

| 文档 | 内容 |
|---|---|
| [`docs/api.md`](docs/api.md) | 唯一字段契约：接口、枚举、错误码 |
| [`docs/results.md`](docs/results.md) | **能力与证据总表**：每个数字指向一条命令与一个产物，含「不能怎么读」 |
| [`docs/capture.md`](docs/capture.md) | 取帧层契约：本机摄像头 / RTSP / 大疆的接入方式与降级纪律 |
| [`docs/desktop.md`](docs/desktop.md) | 桌面壳：为什么加壳、RTSP 配置、ffmpeg 安装、打包与排错 |
| [`docs/deploy.md`](docs/deploy.md) | 密钥放哪、为何不能进客户端、部署拓扑与上线前的洞 |
| [`docs/deploy-runbook.md`](docs/deploy-runbook.md) | 手机访问为什么需要常开服务器、HTTPS 安全上下文、单进程约束、服务器部署步骤与验收清单 |
| [`docs/product.md`](docs/product.md) | 问题来源、产品主张、闭环、差异化、舍弃项 |
| [`docs/flow.md`](docs/flow.md) | 完整八步流程与落地前自查 |
| [`docs/behavior-baseline-2026-12-10.md`](docs/behavior-baseline-2026-12-10.md) | 行为识别基线：数据来源、六组实验、真实指标与能力边界 |
| [`docs/eval-protocol.md`](docs/eval-protocol.md) | 行为评测规程：指标口径、半小时复现命令、八类覆盖表与当前实测数字 |
| [`docs/behavior-episode.md`](docs/behavior-episode.md) | 片段级行为理解：episode 结构、八类时序规则、状态机与跟踪器、四种聚合方式实测 |
| [`docs/edge-cloud.md`](docs/edge-cloud.md) | 端云协同：触发策略、上云预算、融合判定、`/metrics/edge` 与三档预算实测 |
| [`docs/domain-dataset.md`](docs/domain-dataset.md) | 域内评测集：采集网格、标注工具用法、清单字段、四条命令出表 |
| [`docs/own-video-eval.md`](docs/own-video-eval.md) | 用自己的视频做本地评测：依赖、模型包获取、录制与回收结果 |
| [`docs/behavior-resolution-and-crop-2026-12-10.md`](docs/behavior-resolution-and-crop-2026-12-10.md) | 分辨率与主体裁剪对照：五组实验，以及「先检测再分类」为何被否掉 |
| [`docs/design-system.md`](docs/design-system.md) | 工程选型、来源接入、配色与形象动画规范 |
| [`docs/naming.md`](docs/naming.md) | 命名理由与候选池 |
| [`docs/team-split.md`](docs/team-split.md) | 三人分工、目录所有权、分支策略与第一周排期 |
| [`docs/git-workflow.md`](docs/git-workflow.md) | Git 与 GitHub 日常操作手册（新手向） |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | 协作规范、验收标准与流程表 |

## 验证

```bash
python backend/smoke_test.py     # 43 项契约冒烟（需先起后端）：UTC+8 归日、confirm 幂等、积分不重复结算、白名单、采纳幂等、装扮回滚、记录删除
cd backend && python test_local_vision.py   # 13 项：本机基线视觉通道的映射与拒识纪律，不需要 torch
cd backend && python test_episodes.py       # 34 项：episode 状态机与 IoU 跟踪，不需要 torch
cd backend && python test_edge.py           # 32 项：触发优先级、上云预算、静默兜底、融合判定，不需要 torch
cd backend && python test_capabilities.py   # 18 项：能力表与阈值口径，不需要 torch
cd backend && python test_calendar.py       # 17 项：iCalendar 导出（CRLF/75 字节折行/时区/转义）
cd backend && python test_avatar_state.py   # 11 项：形象状态映射
cd backend && python test_behavior_veto.py  # 7 项：进食降级门控（低置信 + 无容器）
cd backend && python test_episode_service.py # 11 项：观测→片段组装 + 重复检测冷却
cd backend && python test_product_metrics.py # 7 项：产品漏斗口径（只报计数）
cd backend && python test_store_tables.py    # 16 项：查询镜像表与 JSON 瘦身迁移
cd backend && python test_single_instance.py # 3 项：数据库排他锁
python scripts/test_label_tool.py           # 24 项：片段发现、导出校验、Range 解析
python scripts/test_assets.py                # 7 项：复现资产清单与 sha256
python scripts/test_app_icons.py             # 6 项：Web/PWA/Android/桌面图标资产与快捷方式配置
python scripts/test_brand_names.py           # 4 项：Pawlogue｜微光·独白的各端显示名与旧名清理
python scripts/test_episodes_pipeline.py     # 7 项：负例契约（静息片段不能产出事件）
python scripts/check_capabilities.py         # 后端能力表与前端按钮清单一致，否则退出 1
cd frontend && npm test          # 59 项：任务状态 3 + mock 契约 5 + 错误映射 8 + 页面交互 12 + 摄像头 18 + 感知链路 6 + 能力清单 5 + 通用组件 2
node desktop/test_probe.mjs      # 9 组：RTSP stderr 归类、入参拦截、凭据脱敏、真实失败路径
node desktop/test_media_auth.mjs # 9 组：预览 token 签发/过期/篡改/跨进程
node desktop/test_preview_auth.mjs # 5 组：真起 HTTP 服务打预览口（403/404 分流）
node desktop/test_media_host.mjs # 12 组：绑定范围决策与预览地址拼接
node desktop/test_sources_protect.mjs # 7 组：RTSP 凭据加密落盘/迁移/解密失败
cd frontend && npm run build     # 类型检查 + 生产构建（会断言 VITE_USE_MOCK 已显式声明）
```

上面这些计数是写这份文档时的快照，**以跑一次的实际输出为准**；数字对不上时先看是不是新增了用例。

上面这些就是 CI 跑的全部内容（[`.github/workflows/ci.yml`](.github/workflows/ci.yml)）：
**不需要摄像头、不需要 API Key、不需要模型权重**。CI 绿了只说明干净 clone 能过单测，
不等于端到端验证过。

界面与真实接口的验收脚本需要先启动前后端，再用带调试端口的 Chrome：
```bash
# 1. 起一个带调试端口的无头浏览器
chrome --headless=new --remote-debugging-port=8811 --user-data-dir=/tmp/cdp about:blank

# 2. 1440/768/390 三档 × 六页，量横向溢出、导航遮挡（含首屏是否被横切）、控制台错误、失败请求与正文对比度
node scripts/audit_pages.mjs --base http://127.0.0.1:5173
node scripts/audit_pages.mjs --base http://127.0.0.1:5173 --theme dark   # 深色再跑一遍
node scripts/audit_pages.mjs --base http://127.0.0.1:5173 --shots ./shots  # 顺带出图

# 3. 摄像头两种状态：用虚拟设备模拟授权，验证接入后不再残留示例标注或识别框
chrome ... --use-fake-ui-for-media-stream --use-fake-device-for-media-stream
node scripts/verify_camera_live.mjs ./shots 390 844

# 4. 桌面视口：导航是否仍粘在顶部、条下有没有内容透出来（出一张滚动态截图 + 量停靠位置）
node scripts/diag_nav_sticky.mjs runs/behavior/diag/nav-stuck-1440.png 1440 900
node scripts/diag_nav_sticky.mjs runs/behavior/diag/nav-stuck-light-1440.png 1440 900 light
```

导航形态按视口分两套：`≥1024px` 是顶部粘性栏目条（不压内容，滚动时停在视口顶端），
`<1024px` 是底部悬浮胶囊（拇指可达）。两套共用一个 `TabBar`，靠 CSS 切换。

巡检输出里出现 `[限流/未加载]` 表示该页在数据回来前就被测量（多因连续跑满 AI 限流），
这一行不可作为结论，等一分钟重跑即可。

行为识别这条线另有独立验证（不参与产品验收，产出与指标见
[`docs/behavior-baseline-2026-12-10.md`](docs/behavior-baseline-2026-12-10.md)）。
**模型权重不进版本库**，新 clone 先取一次：

```bash
python scripts/fetch_assets.py --base-url <发布地址>   # 校验 sha256；离线时用 --from <目录>
```

```bash
python scripts/validate_behavior_dataset.py data/behavior/manifest.prs.csv
python scripts/train_behavior_baseline.py --data data/behavior/processed/prs3 --output models/behavior --freeze-backbone --no-class-weight
python scripts/evaluate_behavior_clip_level.py --model models/behavior/model.pt --data data/behavior/processed/prs3/test --mode vote

# 原生分辨率（不压成 256 补边）：当前最好的一组，片段级 0.722
python scripts/prepare_behavior_frames.py data/behavior/splits-prs/train.csv data/behavior \
  data/behavior/processed/prs3-native/train --frames 5 --native --ffmpeg /path/to/ffmpeg
python scripts/crop_behavior_frames.py --source data/behavior/processed/prs3-native \
  --output data/behavior/processed/prs3-native-crop --size 224 --margin 0.12
```

行为评测（统一口径，产出逐类 P/R/F1、拒识率、覆盖表；数字全部来自 `metrics.json`）：

```powershell
python scripts/test_eval_core.py     # 29 项口径单测，不需要 torch

python scripts/evaluate_behaviors.py edge `
  --data data/behavior/processed/prs3-native/test `
  --model models/behavior-prs3-native/model.pt `
  --out runs/behavior/eval/pred-edge-prs3.csv

python scripts/evaluate_behaviors.py report `
  --series "端侧本机模型=runs/behavior/eval/pred-edge-prs3.csv" `
  --labels active eating_drinking resting --sweep 0.5 0.6 0.7 0.8 `
  --out-dir runs/behavior/eval/prs3-3class
```

片段级行为理解（状态机 + 时序头，实测与复现见 [`docs/behavior-episode.md`](docs/behavior-episode.md)）：

```powershell
python backend/test_episodes.py      # 34 项时序语义单测，不需要 torch

python scripts/train_sequence_model.py --head gru --out models/behavior-seq-gru
python scripts/build_episodes.py --model models/behavior-prs3-native/model.pt `
  --data data/behavior/processed/prs3-seq/test --out runs/behavior/episodes-test.json
```

口径与结果见 [`docs/eval-protocol.md`](docs/eval-protocol.md)。**八类里只有 `active` 与 `eating` 有实测数字，
其余五类在覆盖表里明确写「未覆盖」，不写 0。**

## License

[MIT](LICENSE)
