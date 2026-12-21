# 宠物远程照护助手 · 接口契约

> 版本 v0.1.0。本文件是前后端唯一字段契约；字段变更须先改本文件，再改代码。
> 技术栈保持 React 18 + TypeScript + Vite 与 Python + FastAPI，不引入数据库。

## 1 产品定位


明确边界：

1. 不诊断疾病，不给出用药建议；异常行为只输出「建议观察或就医」的提示。
2. 摄像头来源当前为大疆设备，后续替换为普通监控摄像头；两类设备共用同一事件接口。
3. 原始画面留在本机，常规事件接口只接收结构化事件、不上传视频流。启用 VLM 视觉识别时，由本机**主动提交单帧 dataURL** 供模型判定，用完即弃、不落库、不留存（见 4.10）；该入口与「原始画面不上云」的口径一致，且可由主人随时不启用。
4. 情绪与疾病类判断不宣称由视频直接得出，一律以可观察行为作为代理指标并经主人确认。

## 2 通用约定

| 项 | 约定 |
|---|---|
| 基础路径 | `/api/v1` |
| 统一返回 | `{ "code": 0, "message": "OK", "data": {...} }` |
| 业务失败 | HTTP 200，`code` 非 0；前端按 `code` 分支，不依赖 HTTP 状态码 |
| 认证 | `Authorization: Bearer {token}`；令牌由 `POST /auth/demo-login` 或 `POST /auth/login` 获取。除 `/health` 与三个登录/注册接口外，**所有 `/api` 请求缺少有效令牌一律返回 HTTP 401 + `code: 4010`** |
| 数据 | 持久化在 SQLite（`pawnews.db`），重启不丢；不同账号各自一份状态，互不可见。演示可 `POST /demo/reset` 恢复初始数据。业务状态是整块 JSON 事实，事件/任务/观测另有查询镜像表，见 [`data-model.md`](data-model.md) |
| 时间 | 时间戳为 ISO 8601 UTC，以 `Z` 结尾；业务日期 `YYYY-MM-DD` 固定按 **UTC+8** 计算（后端 `day_of()`、前端 `dayOf()`），跨日归属以 UTC+8 为准，不用服务器本地时区 |
| 演示标记 | `simulated: true` 表示数据来自模拟来源或人工演示，前端须显式标注 |
| AI 标记 | `ai_generated: true` 表示行为码与依据文本由视觉模型生成，前端须标注「AI 判定」；规则/演示判定为 `false` 或省略 |
| 前端数据入口 | `src/api/client.ts`；页面只调用 `api.xxx()`，不直接写 `fetch` |
| 追踪 | 每个响应都带 `X-Request-ID`（客户端可用同名请求头指定自己的 ID）。401、429 这类被拒的请求也有 —— 用户报"点了一下没反应"时，要这个 ID 就能在日志里定位到那一次请求。日志格式：`GET /api/v1/today -> 401 0ms rid=528f9c5520b5` |

常用业务码：

| code | 含义 | 前端处理 |
|---|---|---|
| 0 | 成功 | 正常渲染 |
| 4001 | 参数不合法 | 提示并检查输入 |
| 4002 | 资源已结算，不可重复操作 | 刷新任务状态，禁止重复领取积分 |
| 4004 | 资源不存在 | 提示后回到列表 |
| 4010 | 未登录或登录已过期 | 清空 token 并跳转登录 |
| 4011 | 演示登录已关闭（`PAWNEWS_DISABLE_DEMO_LOGIN=1` 时） | 改用账号密码登录 |
| 4012 | 注册参数不合法（账号 3 至 32 位、密码不少于 6 位） | 就地提示字段要求 |
| 4013 | 账号已存在 | 提示改用登录 |
| 4100 | 证据不足，未生成照护任务 | 展示「证据不足」卡片，提供手动选任务入口，不弹错误 |
| 4101 | 无法完成画面识别（视觉通道不可用或未配置视觉模型） | 提示稍后重试，可退回手动选行为 |
| 4102 | 形象生成失败 / 服务不可用 | 提示重试；未配 Key 时后端自动降级，一般不会触发 |
| 4290 | 请求过于频繁（HTTP 429，带 `Retry-After`） | 按提示秒数倒计时后重试 |

## 3 数据模型

### 3.1 Pet 宠物档案

| 字段 | 类型 | 说明 |
|---|---|---|
| `pet_id` | string | 宠物标识 |
| `name` | string | 名字 |
| `species` | `'cat' \| 'dog'` | 物种（当前仅支持猫与狗） |
| `breed` | string | 品种，可为空串 |
| `age_years` | number | 年龄（年） |
| `weight_kg` | number | 体重（千克） |
| `neutered` | boolean | 是否绝育 |
| `avatar_style` | string | 虚拟形象花色标识，见下方花色枚举；不可识别时按物种回退到默认花色 |
| `avatar_skin_prefix` | string? | 照片建档生成的三层贴图前缀，用于跨会话恢复专属形象 |
| `created_at` / `updated_at` | string | 时间 |

**花色枚举（`avatar_style`）**：仅改变外观贴图，不影响骨架动作、状态判定与可回溯机制。

- 猫：`cat_orange`（橘白，默认）、`cat_tabby`（狸花）、`cat_tuxedo`（奶牛）、`cat_calico`（三花）、`cat_siamese`（暹罗）
- 狗：`dog_corgi`（柯基，默认）、`dog_shiba`（柴犬）、`dog_golden`（金毛）、`dog_husky`（哈士奇）、`dog_spots`（斑点）

### 3.2 AvatarState 虚拟形象状态

| 字段 | 类型 | 说明 |
|---|---|---|
| `state` | `'idle' \| 'eating' \| 'sleeping' \| 'playing' \| 'alert' \| 'abnormal'` | 状态枚举，对应有限状态动画 |
| `state_label` | string | 状态中文名 |
| `affection` | number | 好感度 0–100 |
| `points` | number | 可用积分 |
| `level` | number | 等级，按累计积分换算 |
| `decorations` | string[] | 已装扮的道具标识 |
| `available_decorations` | `{item_id, label, cost, owned, equipped}[]` | 可兑换道具；`owned` 表示是否已拥有（免费道具恒为 true，付费道具购买后为 true） |
| `last_change` | `null \| {affection_delta, points_delta, basis, task_id, event_id?}` | 最近一次变化的依据，用于可回溯。任务驱动时 `task_id` 有值；事件驱动（alert/异常）时 `task_id` 为 `null`、`event_id` 有值，且两个 delta 都是 0 |
| `simulated` | boolean | 是否处于演示状态 |
| `updated_at` | string | 时间 |

**状态由什么驱动**（`app/avatar_state.py` 的映射，纯函数可单测）：

| 触发 | 状态 |
|---|---|
| 完成进食/饮水类任务 | `eating` |
| 完成陪伴类任务 | `playing` |
| 完成休息类任务 | `sleeping` |
| 完成梳毛/清洁/安全检查任务 | `idle` |
| 产生 `alert` 档事件（靠近危险区、疑似呕吐） | `alert` |
| 记录异常且程度 ≥ 2 | `abnormal` |

状态只表达"刚刚发生了什么"，不代表宠物的真实状态，也不参与任何判定或积分。
每次状态变化都会写 `last_change.basis`，从形象状态可以回查到具体任务或事件。

### 3.3 MediaSource 画面来源

`source` 取值：`'dji'`（大疆设备）、`'camera'`（本机摄像头或免驱 UVC 设备）、`'rtsp'`（网络摄像头，需桌面版本机转码）、`'video'`（本地视频文件）、`'simulated'`（模拟事件）。

`source` 只用于事件归因与界面标注，不参与置信度、分档与任务判定。`camera` 与 `rtsp` 为预留取值：接入真机后由前端按实际取帧方式上报，取值扩大不改变任何现有返回结构。取帧层的客户端契约见 [`capture.md`](capture.md)。

| 字段 | 类型 | 说明 |
|---|---|---|
| `source` | SourceKind | 来源标识 |
| `label` | string | 中文名 |
| `availability` | `'available' \| 'unavailable'` | 是否可用 |
| `note` | string | 隐私与用途说明 |

### 3.4 DetectedEvent 行为事件

| 字段 | 类型 | 说明 |
|---|---|---|
| `event_id` | string | 事件标识 |
| `behavior_code` | BehaviorCode | 行为枚举，见 3.5 |
| `confidence` | number | 0–1 |
| `bucket` | `'normal' \| 'watch' \| 'alert'` | 分档，前端不自行换算 |
| `reason` | string | 可解释依据，说明由哪些观察得出 |
| `evidence_ref` | string | 本机缩略图标识；不上传原图 |
| `source` | SourceKind | 产生事件的来源 |
| `simulated` | boolean | 是否演示数据 |
| `ai_generated` | boolean（可选） | 行为码与 `reason` 是否由视觉语言模型生成；规则/演示判定时为 `false`。不改变其余任何字段 |
| `detected_at` | string | 时间 |
| `suggested_action_ids` | string[] | 后端固定映射给出的照护动作候选 |

### 3.5 BehaviorCode 行为枚举

| code | 中文 | 分档 | 可解释依据示例 |
|---|---|---|---|
| `drinking` | 饮水 | watch | 在水碗区域停留 12 秒，头部接近碗口 |
| `eating` | 进食 | watch | 在食盆区域停留超过 15 秒 |
| `active` | 活动中 | normal | 连续运动强度高于基线 |
| `low_activity` | 活动减少 | watch | 连续 6 小时位移低于个人基线 |
| `scratching` | 频繁挠抓 | watch | 同一部位短时重复动作达到阈值 |
| `near_hazard` | 靠近危险区 | alert | 越过阳台或窗台的虚拟警戒线 |
| `vomiting` | 疑似呕吐 | alert | 出现疑似呕吐姿态，需主人复核 |
| `unknown` | 未确认 | normal | 证据不足，不生成任务 |

`alert` 档事件才会触发推送，且推送须由主人主动开启。

### 3.6 Task 照护任务

| 字段 | 类型 | 说明 |
|---|---|---|
| `task_id` | string | 任务标识 |
| `action_id` | string | 对应固定动作库条目 |
| `label` | string | 任务标题 |
| `reason` | string | 生成原因，须可回溯到事件 |
| `detail` | string? | 给主人的具体做法，可由 AI 任务建议带入 |
| `window` | string? | AI 排定的时间窗键，如 `soon` / `bedtime` |
| `window_label` | string? | 时间窗展示文本，如「30 分钟内」「睡前」 |
| `source_event_id` | `string \| null` | 来源事件；手动任务为 `null` |
| `visibility` | `'checkable' \| 'timer_only'` | 可判定或仅计时 |
| `duration_min` | number | 预计时长 |
| `points` | number | 完成可得积分 |
| `status` | `'pending' \| 'done' \| 'skipped'` | 状态 |
| `due_at` | string | 期望完成时间 |
| `created_at` | string | 任务创建时间；业务日归属和同日去重以此字段为准 |
| `simulated` | boolean | 是否演示数据 |

### 3.7 CareAction 固定照护动作库

| 字段 | 类型 | 说明 |
|---|---|---|
| `action_id` | string | 动作标识，固定不变 |
| `title` | string | 标题 |
| `category` | `'hydrate' \| 'feed' \| 'play' \| 'groom' \| 'litter' \| 'safety' \| 'rest'` | 分类 |
| `steps` | string[] | 执行步骤 |
| `duration_min` | number | 建议时长 |
| `points` | number | 完成积分 |
| `species` | `('cat' \| 'dog')[]` | 适用物种 |
| `checkable` | boolean | 是否可由画面判定完成 |
| `tags` | string[] | 标签 |


### 3.8 AnomalyRecord 异常行为记录

`POST /anomalies` 只接收结构化字段：`behavior_code`、`level`、`context`。`context` 含 `scene`（`home` / `night` / `after_meal` / `unknown`）与 `trigger`（`new_food` / `environment_change` / `long_alone` / `unknown`）。主人描述原文不上传。

## 4 接口清单

### 4.1 认证

令牌为 HS256 签名的 JWT，默认有效期 7 天；密钥首次启动自动生成并落在 `secret.key`，重启后旧令牌仍有效。

`POST /auth/demo-login` → `data: {access_token, token_type, expires_in, user:{user_id, nickname}}`

`POST /auth/register` 请求体 `{user_name, password, nickname?}` → 同上；`user_name` 3~32 位、`password` 至少 6 位。已存在返回 `code: 4013`

`POST /auth/login` 请求体 `{user_name, password}` → 同上；账号或密码错误统一返回 `code: 4010`（不区分账号是否存在，避免枚举）

`GET /auth/me` → `data: {user_id, user_name, nickname, created_at}`

`POST /demo/reset` → 仅重置**当前登录账号**的数据，返回 `data: {date}`；未登录返回 401

### 4.2 宠物档案

`GET /pets/current` → `data: Pet`

`PUT /pets/current` 请求体为 `Partial<Pet>`；忽略 `pet_id` 与 `created_at`，返回 `data: Pet`。将 `avatar_skin_prefix` 设为空字符串可恢复内置形象。

### 4.3 虚拟形象

`GET /avatar` → `data: AvatarState`

`PUT /avatar/decorate` 请求体 `{item_id: string, equipped: boolean}`。采用**购买制**：付费道具首次装备时扣分并置 `owned=true`；已拥有后卸下再穿不重复扣费，卸下不退款；免费道具直接穿戴。积分不足返回 `code: 4001`。返回 `data: AvatarState & {points_spent: number}`（`points_spent` 为本次实际扣除的积分，未购买时为 0）。

**形象建档（照片 → 专属虚拟形象，B 档图生图链路）**

`GET /avatar/imagegen/status` → `data: ImagegenStatus`

| 字段 | 类型 | 说明 |
|---|---|---|
| `active` | string | 当前服务：`jimeng` / `wanxiang` / `demo` |
| `jimeng` / `wanxiang` | boolean | 对应 Key 是否已配置 |
| `degraded` | boolean | 是否处于演示降级（未配 Key） |
| `notice` | string | 给前端展示的服务状态说明 |

`POST /avatar/hatch` 请求体 `{photos: string[], species: 'cat'|'dog', label?: string}`。`photos` 为前端本机照片或监控截帧的 dataURL 数组（只用第一张作身份参考），**原始照片不落库、生成后即删**。服务端调用图生图服务生成宝可梦风卡通立绘，自动切成头/身/尾三层注册为新皮肤；骨架动画与状态映射完全复用（换皮不换骨）。返回：

```json
{
  "code": 0,
  "data": {
    "skin": { "prefix": "hatched_1763900000000", "label": "团子的专属形象" },
    "provider": "ark",
    "degraded": false,
    "notice": "已通过火山方舟 Seedream 按参考照片生成专属立绘并套入通用骨架。"
  }
}
```

- `provider` 取值 `zhipu`（智谱 CogView，免费模型）/ `ark`（方舟 Seedream）/ `jimeng`（智能视觉即梦）/ `wanxiang`（通义万相）/ `demo`；为 `demo` 时表示未配 Key、复制内置切片演示换皮流程，`degraded=true`。
- 真服务调用失败时默认**兜底**为 `demo` 并带 `fallback: true`（`detail` 里是原始错误，`notice` 只给一句人话），保证演示现场不红屏；设 `IMAGEGEN_FALLBACK=off` 可改为原样报错，方便联调。
- 前端拿到 `skin.prefix` 传给 `AvatarSprite` 的 `skin` 属性即可换肤，无需改动骨架。
- 参数不合法（照片太大、base64 坏了、`species` 不对）返回 `4001`；服务端兜底关闭时的第三方失败返回 `4102`。

图生图服务通过环境变量配置：`IMAGEGEN_PROVIDER=auto|zhipu|ark|jimeng|wanxiang|demo`，`auto` 探测顺序为 **智谱（免费）→ 方舟 → 火山 AK/SK → 百炼 → demo**。

- 智谱（零成本首选）：只需 `ZHIPU_API_KEY`（bigmodel.cn 注册 + 实名，不用充值）。模型 `ZHIPU_IMAGE_MODEL`（默认免费模型 `cogview-3-flash`）、识图模型 `ZHIPU_VLM_MODEL`（默认 `glm-4v-flash`）、尺寸 `ZHIPU_IMAGE_SIZE`（默认 `1024x1024`）。
  这条路的实现是**两段式**：先用视觉模型把照片里的毛色、花纹、眼色读成一句英文描述，再用文生图按描述画。原因是 CogView-3-Flash 不吃参考图。
  两段式反而更适合骨架：图生图会把照片里的姿态一起抄过去（猫侧躺，立绘也侧躺，切片直接废），而描述只保留「长什么样」，姿势由 prompt 锁死成正面坐姿全身。
- 方舟（画质最好）：只需 `ARK_API_KEY`，模型由 `JIMENG_MODEL` 指定（已实测 `doubao-seedream-5-0-pro-260628`，约 0.2 元/张），尺寸由 `JIMENG_SIZE` 指定（默认 `2K`）。
  **`JIMENG_MODEL` 必须填该账号「开通管理」里真的开通了那个**，否则报 `ModelNotOpen`——这是账号级权限，换 Key 不会好。
  各 Seedream 版本支持的入参不一致（5.0 Pro 不认 `sequential_image_generation`），`_ark_generate` 会在参数校验失败时自动剥掉那个参数并记住，同一进程不再重复踩，所以换模型不需要改代码。
- 智能视觉即梦：`VOLC_AK` / `VOLC_SK`，可选用 `JIMENG_REQ_KEY` 覆盖请求键。
- 通义万相：`DASHSCOPE_API_KEY`，可选用 `WANXIANG_MODEL` 覆盖模型。

`auto` 把免费模型排在第一位是有意的：项目要证明的是「换皮不换骨」的骨架，立绘由谁画不影响结论。想要更好画质就显式写 `IMAGEGEN_PROVIDER=ark`。

未配置任何 Key 时自动降级 `demo`，保证演示不中断。本地排查链路用 `python scripts/check_imagegen.py <宠物照片>`，它会把 provider 状态、真实生成、切片三步分开报错；智谱路线加 `--describe` 可单独看识图结果（排查「画得不像」时先看这一步，能分清是识别丢信息还是画的时候跑偏），加 `--no-slice` 只验生图不切片。

**形象资源契约（静态文件，不走接口）**

前端只认两套约定好的目录结构，换宠物、加皮肤都不改代码：

| 用途 | 路径 | 说明 |
|---|---|---|
| 骨架三层 | `public/avatars/rig/<prefix>-{head,body,tail}.png` | 1024²、透明底、三层共享同一画布；由 `scripts/make_avatar.py` 从一张立绘切出 |
| 转圈三帧 | `public/avatars/rig/turntable-<skin>-{front,side,back}.png` | 1024²、透明底；由 `scripts/make_turntable.py` 统一缩放与基线 |

骨架层的 `transform-origin` 必须落在**尾巴与身体的根部**，且随皮肤变化（不同皮肤尾巴可能左右不同），因此 `AvatarSkin.tailOrigin` 随皮肤下发，而不是写死在 CSS。切图时尾巴根部会向身体方向多留 72px 重叠，两层都保留这块内容：尾巴旋转时根部始终有像素衔接，静止时重叠部分同色并被身体盖住。

转圈帧只做序列帧，不做真 3D。三帧按 alpha 包围盒统一高度、底边对齐、水平居中——只有重心一致，序列帧才会被读成同一只宠物在转身。切换帧处用短交叉淡化 + 3% 横向压窄衔接，掩盖两帧轮廓差。

自检工具：`python scripts/preview_rig.py <prefix> --origin 72,62 --angles=-18,0,18` 输出尾巴摆动三连帧，用来确认旋转时不断连；`python backend/smoke_test.py` 覆盖接口层硬约束。

### 4.4 画面来源

`GET /media/sources` → `data: {items: MediaSource[], active_source: SourceKind}`

`POST /media/source` 请求体 `{source: SourceKind}`。返回 `data: {source, note}`。

`DELETE /media/source` 请求体 `{source: SourceKind}`：主人主动停用某个来源，从候选列表移除；若该来源正处于激活态，自动切回 `simulated`。返回 `data: {source, items, active_source}`。`simulated` 是兜底来源，不允许停用（返回 `4001`）。停用的来源再次 `POST /media/source` 会被拒绝，并提示先重置演示数据。`POST /demo/reset` 会恢复来源，同时重置当前账号的演示数据。

说明：接口不接收视频流。本机负责取帧、检测与规则判断，只把结构化事件提交给 `POST /events/detect`。

### 4.5 事件与任务

`POST /events/detect`

请求体：普通模拟调用使用 `{hint?: BehaviorCode}`；实验性端侧调用需提供
`{origin: 'edge', source: SourceKind, hint: BehaviorCode, confidence: number, has_cat: boolean, has_container: boolean}`。
`hint` 用于人工指定模拟事件，便于无设备时演示。

**进食降级门控**（`docs/cat-retrain.md` 试验 F）：端侧请求显式标记 `origin='edge'` 并传入
置信度、猫检测与容器检测结果。当 `has_cat=false` 时返回 `4100 reason=no_animal`，不生成事件。
当 `hint='eating'` 且置信度低于 `PAWNEWS_CAT_VETO_THRESHOLD`
（默认 `0.7`）且 `has_container=false` 时，
不生成事件，返回 `4100` 且 `data: {reason: 'no_container', downgraded_from: 'eating', downgraded_to: 'none'}`。
端侧请求缺少来源、置信度或布尔检测结果时返回 `4001`；普通模拟调用继续走既有行为。
`/ai/recognize` 同口径，认 `has_container`（置信度用模型返回值）。

返回 `data: DetectedEvent`。证据不足时返回 `code: 4100`，`data: {reason: 'low_confidence', candidates: []}`。


示例：

```json
{
  "code": 0,
  "message": "OK",
  "data": {
    "event_id": "ev_5001",
    "behavior_code": "drinking",
    "confidence": 0.86,
    "bucket": "watch",
    "reason": "在水碗区域停留 12 秒，头部接近碗口",
    "evidence_ref": "frame_5001",
    "source": "dji",
    "simulated": false,
    "detected_at": "2026-11-22T09:12:00Z",
    "suggested_action_ids": ["care_water_refresh"]
  }
}
```

`POST /events/{event_id}/confirm`

请求体：`{action_id: string, corrected_behavior?: BehaviorCode}`。`corrected_behavior` 存在时表示主人纠正了识别结果，纠正记录进入证据链。

返回 `data: {task: Task, avatar: AvatarState, reused: boolean}`。


`GET /events/today` → `data: {date: string, items: DetectedEvent[]}`

`GET /events/episodes?date=YYYY-MM-DD` → `data: {date, items: BehaviorEpisode[], observations, notice}`

把当天的**观测行**按 [`behavior-episode.md`](behavior-episode.md) 的时序规则组装成「一段行为」。
**只读**：不写库、不建事件、不参与判定 —— 它回答的是"刚才那段算不算一次进食"，而不是替代主链路。
同一行为两次观测间隔超过规则 `max_gap` 时不续段；移动端约 60 秒采样的连续观察只用于趋势，不能组成连续片段。`items` 为空且 `observations > 0` 时，`notice` 会说明"没有形成连续片段"而不是展示一个虚长的片段。

| 字段 | 类型 | 说明 |
|---|---|---|
| `behavior` / `label` | string | 行为码与中文名 |
| `start` / `end` / `duration` | number | 相对当天首条观测的秒数，画时间轴用 |
| `start_at` / `end_at` | string | UTC ISO 绝对时间，显示时按 UTC+8 换算 |
| `confidence` | number | 片段内峰值置信度 |
| `trigger` | string | 触发原因（持续 / 短时高置信 / 区域重叠） |
| `evidence_frames` | string[] | 证据帧引用，最多 8 个 |
| `observations` | number | 当天观测行数：区分"没数据"和"规则没过" |

**重复检测的合并**（主链路）：`POST /events/detect` 遇到「同行为 + 主人未复核 + 90 秒内」的
上一条事件时，直接返回那一条并带 `reused: true`，不再新建。复核过的事件不算 —— 那一条已被
主人处理，之后的检测应该产生新事件。

`GET /insights/quality` → `data: {sample_size, ai_sample_size, simulated_sample_size, reviewed_count, corrected_count, correction_pairs, reliable_count, calibrated_accuracy, correction_rate, average_confidence, accuracy_label, notice, comparison}`。其中 `correction_pairs` 记录如 `drinking->eating` 的纠正方向；`average_confidence` 只统计真实 AI 事件，不混入规则/演示事件；`calibrated_accuracy` 是以主人复核为代理的线上指标，不等同于实验室准确率；没有对应样本时返回 `null`。

`GET /tasks/recommend` → `data: {date, basis, options: Task[]}`。`options` 长度为 2–3，先过滤再排序；本接口绝不打开摄像头。

**口径说明**：页面主线的「今日建议」走 `GET /ai/task-plan` + `POST /ai/task-plan/adopt`（模型从动作库里挑 2–3 件，写清证据、理由和具体做法，`action_id` 白名单校验，越界整条丢弃）。`/tasks/recommend` 是**确定性预览入口**：不调用模型、不产生副作用，供契约冒烟与离线核对选项顺序使用。前端 `api.recommend()` 保留但不在页面主链调用。两者都遵守「推荐在前、监督在后」，不打开摄像头、不生成动作库以外的 `action_id`，因此不是"文档写了却没做"的死接口。

`POST /tasks/{task_id}/complete` 请求体 `{duration_sec?: number, simulated?: boolean}`。

返回 `data: {task_id, status, affection_delta, points_delta, avatar: AvatarState, verification_link: {category, variable} | null}`。

`POST /tasks/{task_id}/skip` 返回 `data: {task_id, status, tomorrow_change}`。

`GET /tasks/{task_id}/calendar.ics` → `text/calendar; charset=utf-8`，把任务导出成 iCalendar。

- **需要登录**：不能把地址直接贴进浏览器（会 401）。页面必须用带 `Authorization` 的
  `fetch` 取回 blob 再触发下载。
- 时间按 UTC+8 写入 `DTSTART;TZID=Asia/Shanghai`，并带 `VTIMEZONE`（固定 `+0800`；
  中国大陆 1991 年后无夏令时，用固定偏移就不依赖 tzdata）。
- `UID` 为 `<task_id>@pawnews.local`：同一任务重复导出，在日历里是同一个事件。
- 行宽按 **75 字节**折行（不是字符，一个汉字 3 字节），换行一律 CRLF。
- 任务不存在返回 `4004`，`due_at`/`duration_min` 不合法返回 `4001`。注意这两个错误
  仍是 **HTTP 200 + JSON 信封**，所以前端要按 `content-type` 分流：JSON 说明没拿到日历。

### 4.6 照护动作库与异常

`GET /care-actions` 查询参数 `category` / `species` / `exclude`。返回 `data: {items: CareAction[], total: number}`。

`GET /anomalies/dictionary` 返回 `data: {behaviors: {code,label}[], levels: {code,label,hint}[], notice}`。`behaviors` 只含 `scratching` / `near_hazard` / `vomiting` 三类；饮水、进食、活动属于日常行为，不进入异常流程，旧记录在统计时会被忽略。

`POST /anomalies` 请求体 `{behavior_code, level, context}`，行为仅支持 `scratching`、`near_hazard`、`vomiting`。

返回 `data: {record_id, matched_actions: CareAction[], reminder: {reminder_id,label,due_at} | null, alert: {type,text,reason} | null, notice}`。

硬规则：同一行为连续 3 天且程度未下降，或单次程度为 3，输出「建议就医」提示。提示不写病因、不涉及用药。

### 4.7 计划与验证

`POST /schedules` 请求体 `{items: {type, title, start, end}[]}`。`type` 取值 `away` / `alone` / `return` / `care` / `sleep` / `other`。返回 `data: {schedule_id, windows, note}`。结束时间早于开始时间时按次日计算，相同时间无效。

`GET /plans/today` → `data: {date, segments: PlanSegment[], care_windows}`。

`PlanSegment`：`{segment_id, start, end, type, title, quiet, observe: {mode: ObserveMode, enabled: boolean, requires_consent: boolean}}`。`ObserveMode = 'none' | 'observe' | 'care'`；后端只下发默认模式，是否开启由前端本机按段记住。`sleep` 段静默且不开启画面采集。

`GET /adjustments/tomorrow` → `data: {date, changes: {field, text}[], basis}`。依据当天最近一条异常记录给出次日留意事项，没有记录时 changes 为空。只有 `scratching` / `near_hazard` / `vomiting` 计入异常，饮水、进食、活动等日常行为不参与。




### 4.8 总览

`GET /today` → `data: TodayData`：

```json
{
  "date": "2026-11-22",
  "headline": "团子今天有 3 件照护待办",
  "pet": { "pet_id": "pet_demo", "name": "团子", "species": "cat", "avatar_style": "cat_orange" },
  "avatar": { "state": "idle", "state_label": "安静", "affection": 62, "points": 180, "level": 4 },
  "event_count": 2,
  "pending_tasks": [],
  "resolved_actions": { "done": ["care_feed"], "skipped": ["care_play"] },
  "alert": null,
  "next_action": { "label": "看看现在适合做什么", "reason": "按今天的事件与异常记录，给 2–3 个能马上做完的照护动作", "entry": "tasks" },
  "privacy": { "tagline": "画面留在本机，事件才上传", "scope": "...", "disclaimer": "..." }
}
```

### 4.9 运维

`GET /health` → `data: {status, build_time}`。为兼容部署探针，同时提供根路径 `/health` 与基础路径下的 `/api/v1/health`。

`GET /version` → `data: {status, version, build_time}`

`GET /metrics/edge` → `data: EdgeMetricsSnapshot`，端侧感知链路的最近一次上报：

| 字段 | 类型 | 说明 |
|---|---|---|
| `available` | boolean | 端侧有没有上报过。**没有就是 `false`**，不返回 0 冒充正常 |
| `notice` | string | `available=false` 时的说明 |
| `frames_in` | number | 端侧处理过的帧数 |
| `frames_sent_cloud` | number | 上云帧数（触发帧） |
| `cloud_calls` | number | 云端调用次数；当前与 `frames_sent_cloud` 相等，分列以备批量送帧 |
| `p50_infer_ms` / `p95_infer_ms` | number | 端侧单帧推理延迟 |
| `edge_fps` | number | 实际端侧帧率 |
| `model_version` | string | 端侧模型标识 |
| `triggers` | object | 触发原因分布，含 `suppressed:*` 计数 |
| `suppressed` | number | 被上云预算压掉的次数 |
| `max_send_gap_seconds` | number | 相邻两次上云的最长间隔；比"上云多少次"更能说明链路是否还活着 |
| `cloud_frames_per_minute` | number | 折算每分钟上云帧数 |

`POST /metrics/edge` 请求体为同一形状（缺 `frames_in` 等必填字段返回 `4001`），供端侧循环上报。
口径与实测见 [`edge-cloud.md`](edge-cloud.md)。

`GET /metrics/product?date=YYYY-MM-DD` → 产品漏斗计数（**不是模型指标**）：

```json
{ "date": "2026-12-13", "unit": "次",
  "counts": { "app_open": 1, "event_shown": 1, "event_confirmed": 0,
              "event_corrected": 1, "task_accepted": 1, "task_completed": 1 },
  "total":  { ... 同上，累计 ... },
  "labels": { "app_open": "打开应用", ... },
  "definitions": { "event_shown": "同一条事件同一天只计一次，轮询不叠加", ... },
  "notes": ["单用户演示，只报计数不报转化率：1/1 也是 100%，会误导。", ...] }
```

六个事件的口径：

| 事件 | 记的时机 |
|---|---|
| `app_open` | 登录成功一次计一次；刷新页面不重复计 |
| `event_shown` | 事件第一次进入「今日」视图；同一天只计一次，轮询不叠加 |
| `event_confirmed` | 确认一条识别记录；重复确认只计一次 |
| `event_corrected` | 确认时纠正了判定；与 `event_confirmed` **互斥** |
| `task_accepted` | 采纳建议并新建任务；复用已有任务不计 |
| `task_completed` | 完成一条任务；略过不计 |

**只给计数、不给比例**：演示是单用户，1/1 也是 100%。同时给 `counts`（当天）与 `total`（累计），
避免把"今天只做了两件事"读成"用户流失"。`/demo/reset` 会清空业务数据与事件/任务镜像，
但**保留**产品漏斗 —— 那是跨演示次数的行为累计。

`DELETE /records` → 删除本机产生的结构化记录（事件、任务、异常、提醒），保留宠物档案、形象与积分。返回 `data: {cleared: {events, tasks, anomalies, reminders}}`，各项为删除条数。与 `/demo/reset` 的区别：本接口不重置养成进度，只清记录。

`POST /demo/reset` → 把进程内的演示数据恢复到初始快照（档案、积分、装扮、事件、任务、异常、计划、假设），返回 `data: {date: string}`。用于答辩现场反复演示，无需重启服务；浏览器本地保存的参考照片与孵化形象由前端同步清除。

### 4.10 大模型能力（统一网关）

`backend/app/ai.py` 是**统一 AI 能力层**，与 `imagegen.py` 并列：图生图解决「建档时长什么样」（4.3），本层解决「每天看到的事件从哪来、给出的建议怎么说」。两类模型能力收敛到一处，业务层只调 `ai.recognize()` / `ai.care_advice()`，不直接碰厂商 SDK，也不在多个页面各调各的模型。

**五条硬约束**（改动前务必读）：

1. **输出必须结构化**。VLM 只输出 `behavior_code / confidence / reason`；LLM 按用途输出今日小结（`headline / observations / missing / advice / note`）、任务编排（`action_id / reason / detail / window / priority / evidence_event_ids`）、`trend / note / advice` 或 `line / mood`。都不允许改写 `task_id`、积分、装扮、状态机等确定性字段。
2. **行为码白名单**。模型输出的行为码不在 3.5 枚举内一律丢弃并降级，防止「发明新行为」污染下游固定映射。
4. **降级不翻车**。未配 Key / 无可用画面 / 超时 / HTTP 错误 / JSON 解析失败 / 字段不合法，全部收敛成规则结果，演示现场行为与接入大模型之前完全一致。
5. **隐私口径一致**。LLM 只接收结构化事件文本，不接收原始画面；VLM 的本机抓帧作为 dataURL 传入，用完即弃、不落库、不写日志。

`GET /ai/status` → `data: AiStatus`

| 字段 | 类型 | 说明 |
|---|---|---|
| `active` | string | 当前服务：`ark` / `qwen` / `deepseek` / `demo` |
| `ark` / `qwen` / `deepseek` | boolean | 对应 Key 是否已配置 |
| `vision` | boolean | 是否具备任意视觉判定能力（云端 VLM 或本机基线） |
| `vision_kind` | string | `vlm` / `local_baseline` / `none`，区分「完整画面识别」与「三分类粗判」 |
| `local_vision` | boolean | 是否已配置本机基线推理服务（`PAWNEWS_LOCAL_VISION_URL`） |
| `degraded` | boolean | 是否处于规则降级（未配 Key） |
| `capabilities` | string[] | 已开放能力：`vision_recognize` / `vision_coarse` / `care_advice` / `anomaly_note` / `pet_line` / `task_plan` |
| `notice` | string | 给前端展示的服务状态说明，不含 Key |
| `supported_behaviors` | string[] | **能自动判定**的行为码。当前恒为 `["eating","active"]` |
| `disabled_behaviors` | string[] | 不能自动判定、只能人工录入的行为码（五类） |
| `abstain_behaviors` | string[] | 拒识出口，当前为 `["unknown"]` |
| `behaviors` | `{code,label,status,note}[]` | 八类能力表，`status` 为 `measured` / `manual_only` / `abstain` |
| `model_version` | string | 端侧模型标识；未配置时返回 `"unset"`，不编造 |
| `confidence` | object | 当前置信度工作点：`{mode, min_confidence, local_vision_min, ...}` |

**能力口径**：行为码枚举始终是八类（历史事件要渲染），但「系统能自动判出几类」由
`supported_behaviors` 单独表达。前端新建事件时按 `behaviors[].status` 给标记，
**不要把 `manual_only` 的行为当成识别能力展示**。逐类原因与实测覆盖见
[`results.md`](results.md) 第一节。

**阈值口径**：接口闸门与基线闸门只在 `app/thresholds.py` 定义一次。
`PAWNEWS_CONFIDENCE_MODE=strict` 会把接口闸门从 0.5 提到 0.8（代价见 `results.md` 2.2）。

`POST /ai/recognize` 请求体 `{frame?: string, species: 'cat'|'dog', hint?: BehaviorCode, persist?: boolean}`。`frame` 为本机抓帧的 dataURL（不超过 8MB），也可用 `frames` 传 1～3 张连续帧。**没有任何画面帧时直接返回 `4100`（`data.reason='no_frame'`），不作判定、不生成事件、不占用事件编号**——「识别这一帧」在没有帧时给不出结论。`persist` 默认 `true`，产品调用会写入事件链；离线评测传 `false` 时不写入今日事件、不推进事件编号。

需要「无设备也能走一遍流程」的演示场景，用 `POST /events/detect` 传 `hint`，那条路径产出的 `simulated=true`，界面上标注为「演示数据」，与真实识别在数据上可区分。返回 `data: AiRecognizeResult`：

```json
{
  "code": 0,
  "data": {
    "event": { "...": "与 4.5 DetectedEvent 字段完全一致，ai_generated=true" },
    "degraded": false,
    "provider": "ark",
    "vision_kind": "vlm",
    "notice": "行为码、置信度与依据文本由视觉语言模型生成，已落入证据链。"
  }
}
```

未配置任何云端 Key、但显式配置了 `PAWNEWS_LOCAL_VISION_URL` 时，改由本机
`scripts/serve_behavior_model.py` 提供三分类粗判（`vision_kind='local_baseline'`）。
该服务只输出 `active` / `resting` / `eating_drinking` 及概率，与产品行为码并不对齐：
**只有 `active` 且置信度达到 `PAWNEWS_LOCAL_VISION_MIN`（默认 0.8）才映射为「活动中」**，
其余一律 `unknown` → `4100` 证据不足，绝不把休息猜成「活动减少」、把合并类猜成「进食」或「饮水」。
服务不可达时仍返回 `4101`（`data.vision_kind` 可用于诊断），不会退回规则编造事件。
画面 dataURL 只在本机环路内传一次，用完即弃、不落库、不写日志。

- `degraded=true` 时 `provider` 为 `demo`、`event.ai_generated=false`，行为与 `POST /events/detect` 一致。
- 模型判定为 `unknown` 或 `confidence < 0.5` 时返回 `code: 4100`（`data.reason='low_confidence'`），**不生成任务**，复用既有「证据不足」卡片。
- 有画面但视觉能力不可用（未配 Key、调用失败、输出校验不通过）返回 `code: 4101`。已配置的通道整体降级时，文案会说明「当前没有可用的视觉模型」并给出替代路径，而不会说成「稍后再试」让人反复重试。
- `species` 不合法返回 `4001`；`frame` 不是合法 dataURL 或超过 8MB 返回 `4001`。

### 视频多帧与连续观察（2026-12-09）

`POST /ai/recognize` 兼容原来的 `frame`，也接受按时间顺序排列的 `frames`（1～3 张 dataURL）。两者同时传入时使用 `frames`。每张上限 8MB。

- `source` 可显式指定 `camera / dji / rtsp / video / simulated`，省略时沿用当前来源。本机文件使用 `video`，手机连续观察使用 `camera`。
- `persist=false` 返回预览结果。评测请求默认不记录观察；连续观察额外传 `observe=true`，将时间、行为、置信度和来源保存到当前账号的 SQLite 状态。
- `observe=true` 必须与 `persist=false` 同时使用，原始帧不写入观察记录。连续观察预览结果需要主人另行确认才进入照护流程。
- `4100` 表示证据不足。连续观察会将其作为不确定采样单列。
- `4101` 表示模型调用或输出校验失败，本次不生成事件；没有画面帧时则返回 `4100(no_frame)`，不走任何降级。
- 短时画面返回 `low_activity` 时转换为证据不足，活动减少需要长期个人基线；多宠物行为不一致时提示模型拒识。

`GET /insights/activity` 返回 `{hours: [{hour, samples, active, uncertain}], notice}`，按 UTC+8 小时汇总最近 7 天的连续观察。只统计实际采样，采样间隔不推算成活动时长。记录上限 10,000 条，沿用账号隔离。`DELETE /records` 同时删除观察历史。

手机连续观察需要用户主动开启。当前实现每轮 3 帧，帧间隔 1 秒，识别结束后等待 60 秒再采样，单轮最多 30 分钟。页面进入后台、离开页面或连续三次失败时停止并释放摄像头。恢复前台后需重新开启。

`GET /ai/care-advice` → `data: CareAdvice`

| 字段 | 类型 | 说明 |
|---|---|---|
| `headline` | string | 今日小结，≤30 字，必须落到具体观察；没有事件时写“没有可确认记录” |
| `observations` | string[] | 1–4 条今日观察，每条≤42 字，包含时间、行为或记录、依据/来源 |
| `missing` | string[] | 0–3 条缺失记录或还不能下的结论，每条≤36 字 |
| `advice` | string | 一条最值得先做的照护建议，≤60 字，必须落在固定动作库范围内 |
| `note` | string | 每日收口手记，≤120 字 |
| `model` | string | `llm`（模型生成）或 `rules`（降级） |
| `provider` | string | `ark` / `qwen` / `deepseek` / `demo` |
| `degraded` | boolean | 是否降级到固定规则文案 |
| `notice` | string | 内部状态说明，不面向用户展示 |

输入由后端组装：宠物档案、当前时间、自动识别覆盖范围、最近 7 天识别记录、今日事件的时刻/行为/来源/置信度/是否演示/画面依据、异常记录、今日完成与略过的动作、最近几天照护反馈、固定动作库标题。**只传结构化文本，不传原始画面与用户隐私**。没有事件时 `observations` 仍会保留一条「没有可确认记录」的真实表述；模型输出中的后台字段口径会被过滤。前端在今日页以「今日照护手记」卡片展示；`notice` 只描述记录来源，不放实现层措辞。

`GET /ai/anomaly-note` → `data: AnomalyNote`

| 字段 | 类型 | 说明 |
|---|---|---|
| `trend` | string | 对记录走势的客观描述，≤30 字 |
| `note` | string | 观察提示，≤88 字；记录少于两条时必须写明「记录还少，先继续观察」 |
| `advice` | string | 一条照护建议，≤40 字，只能取自固定动作库 |
| `model` | string | `llm` 或 `rules` |
| `provider` / `degraded` / `notice` | — | 同 `CareAdvice` |


`GET /ai/pet-line` → `data: PetLine`

| 字段 | 类型 | 说明 |
|---|---|---|
| `line` | string | 宠物第一人称台词，≤30 字 |
| `mood` | string | `calm` / `happy` / `expect` / `wait`，用于形象区的语气微调 |
| `model` / `provider` / `degraded` / `notice` | — | 同上 |

禁止描述疼痛或身体不适、禁止提医疗与用药、禁止承诺会好转、禁止催促主人回家。台词为纯展示装饰，**不写入事件、不影响好感度与状态机**。

`GET /ai/task-plan` → `data: {items: PlanItem[], provider, degraded, notice}`

由模型从**固定动作库**里挑今天的 2–3 件事，写清证据、理由和具体做法，不生成动作本身。

| 字段 | 类型 | 说明 |
|---|---|---|
| `action_id` | string | **必须在动作库内**，越界项直接丢弃 |
| `title` | string | 取自动作库，不采信模型输出 |
| `reason` | string | 模型给出的挑选理由，≤64 字；必须带具体时间/事件/待办/缺口 |
| `detail` | string | 具体执行提示，≤90 字；只基于事件事实与动作步骤，禁止诊断和用药 |
| `evidence` | string[] | 由模型返回的事件编号经白名单校验后映射成可读记录，最多 2 条 |
| `window` | string | AI 选择的时间窗：`now` / `soon` / `later` / `tonight` / `bedtime` / `tomorrow_morning` |
| `window_label` | string | 时间窗的中文显示文本，由后端映射，不采信模型自由文本 |
| `duration_min` / `points` | number | 取自动作库 |
| `priority` | number | 展示顺序，从 1 开始 |
| `source` | string | `llm` 或 `rules` |

约束与降级：
- 模型返回的 `action_id` 若不在库内、或与当前物种不匹配，整条丢弃；全部丢弃时退回规则匹配（`source=rules`）。
- 输入提供宠物品种/年龄/体重/绝育情况、最近 7 天识别记录、动作步骤、今日事件的时间/来源/置信度/是否演示、待办/完成/略过状态、最近几天的完成与略过次数。
- 返回项数上限 3；今日待办、已完成、已略过的动作统一从候选中排除；最近反复略过的动作会在提示中被降权。
- 无 Key 或模型输出非法时，按事件映射和动作步骤给出同样结构，`degraded=true`；前端不区分展示，只呈现建议本身。
- 模型输出被截断、JSON 非法、证据编号越界或命中诊断措辞时，不会把半截内容写入任务；非法或缺失的时间窗回落到 `soon`。
- 采纳时后端用 `window` 计算确定的 `due_at`，模型不能写具体钟点；`window_label` 只作展示。

`POST /ai/task-plan/adopt` 请求体 `{action_id: string, reason?: string, detail?: string, window?: string}`。

返回 `data: {task: Task, reused: boolean}`。**幂等**：同一天、同一 `action_id` 且仍在待办中时，返回既有任务并置 `reused=true`，不重复建单；`action_id` 不在库内或与物种不匹配返回 `4001`。


**环境变量**：`AI_PROVIDER=auto|ark|qwen|deepseek|demo`（默认 `auto`，按已配置的 Key 探测，都没有则降级）。

| 变量 | 用途 |
|---|---|
| `ARK_API_KEY` | 火山方舟 / 豆包，Bearer 鉴权 |
| `DASHSCOPE_API_KEY` | 阿里百炼 / 通义千问；**可与 4.3 的通义万相复用同一个 Key** |
| `DEEPSEEK_API_KEY` | DeepSeek，OpenAI 兼容协议 |
| `ARK_BASE_URL` / `QWEN_BASE_URL` / `DEEPSEEK_BASE_URL` | 端点覆盖，默认官方地址 |
| `ARK_VLM_MODEL` / `ARK_LLM_MODEL` | 方舟视觉 / 文本模型名覆盖 |
| `QWEN_VLM_MODEL` / `QWEN_LLM_MODEL` | 百炼视觉 / 文本模型名覆盖 |
| `DEEPSEEK_MODEL` | DeepSeek 模型名，按控制台可用模型填写 |

模型名与端点随厂商调整，全部收敛在上述变量中，控制台开通后按实际文档核对即可，业务层不用改。真服务调用需要自备密钥；未用真实账号联调过的部分不宣称已验证。

## 5 规则层

1. **事件到任务**：`behavior_code` 经固定映射到 `suggested_action_ids`，主人确认后生成任务。主人可纠正行为码，纠正结果写入事件证据链。
2. **好感度与积分**：任务完成 `affection_delta = 3`（来自 alert 事件再加 2），`points_delta` 取动作库的 `points`；`points` 是可消费积分，`level = floor(累计获得积分 / 60) + 1`，购买装扮只扣可消费积分、不降低等级。积分仅用于兑换装扮，不影响照护建议排序。
3. **装扮**：道具固定定价；采用购买制——首次装备扣除积分并写入 `owned` 与 `decorations`，之后可免费反复穿戴，卸下不退款。装扮不改变宠物状态判定。
4. **任务幂等**：`complete` 与 `skip` 只接受 `status: pending` 的任务，已结算任务返回 `code: 4002`，防止重复领取积分。推荐接口只返回候选预览（ID 前缀 `tk_preview_`），不入状态、不消耗任务计数器，主人确认时才生成正式任务。
5. **演示重置**：`POST /demo/reset` 恢复初始快照，前后端行为一致。
6. **异常提示**：按 4.6 的硬规则触发；连续天数按业务日期（UTC+8）去重计算。
8. **大模型边界**：AI 只提供行为判定与文案（见 4.10），不生成任务、不结算积分、不改状态机、不改写动作库；模型输出不合法、越界谈诊断或不可信时，一律降级到规则结果。任务、积分、装扮三块刻意不引入模型，以保证幂等与可回溯。

## 6 隐私与合规

1. 摄像头画面、视频文件、本机缩略图不进入接口；接口只接收行为码、分档、置信度、依据文本与来源。
2. 主人可随时暂停画面来源、关闭事件推送、删除本机记录；推送与消息发送须由主人明确开启。
3. 虚拟形象的实时表现采用有限状态动画；演示模式事件须带 `simulated: true`，前端须标注「演示数据」。
4. 所有健康相关表述使用「建议观察」「建议就医」，不使用诊断、治疗、用药等措辞；大模型 prompt 与输出校验双重执行此规则（见 4.10）。
5. 启用 VLM 视觉识别时，仅由本机主动提交**单帧**画面 dataURL，用完即弃、不落库、不写日志；LLM 只接收结构化事件文本。主人可不启用该能力，此时全链路退化为纯结构化事件，隐私口径与第 1 条一致。

## 7 最小可运行单元

前端默认读取本地演示数据（`VITE_USE_MOCK=true`），六页均可点击走通主线；后端启动后在 `frontend/.env.local` 设置 `VITE_USE_MOCK=false` 即切换为真实接口。演示数据不代表真实检测结果，界面须标注。

页面与路由：

| 页面 | 路径 | 职责 |
|---|---|---|
| 今日 | `/` | 虚拟形象、好感度与积分、今日任务、明日一处调整、今日照护手记、隐私说明 |
| 事件 | `/events` | 来源切换、AI 视觉行为识别、事件候选确认与纠正、证据卡 |
| 任务库 | `/tasks` | 固定照护动作库查询与筛选 |
| 异常 | `/anomaly` | 异常行为打卡、照护动作匹配、就医提示 |
| 计划 | `/schedule` | 照护计划导入、按段观察模式、时间轴 |
| 宠物 | `/pet` | 宠物档案、虚拟形象装扮、数据范围、外观设置 |
