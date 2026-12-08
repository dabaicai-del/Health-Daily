# 协作规范与验收标准

> 产品口径以 [`docs/api.md`](docs/api.md) 为唯一字段契约，流程细节以 [`docs/flow.md`](docs/flow.md) 为准。
> 本文件说明能力范围、协作规范与产品完整流程，供参与开发的同学对照执行。

---

## 一、技能范围与验收标准

| 能力 | 项目落点 | 验收标准 |
|---|---|---|
| 前端三件套（React / TypeScript / Vite） | `frontend/src/pages/`、`frontend/src/components/` | 能运行 `npm run dev` 与 `npm run build`，修改即时可见且无类型错误 |
| 版本库协作 | 共享仓库 | 掌握 `clone / pull / add / commit / push`，能按流程解决冲突 |
| Agent 使用 | 指定文件修改与结果核对 | 写明目标、输入、输出格式、约束与完成后自报，核对变更记录 |
| 调用接口 | `frontend/src/api/client.ts` | 依据接口契约定位字段并映射到页面，按 `code` 分支处理业务失败 |
| 环境配置 | 依赖、端口、数据来源切换 | 能切换 `VITE_USE_MOCK`，解读启动与构建报错信息 |

**暂不纳入两位前端成员的任务**：数据库、后端框架深入、行为识别模型训练、部署与 TypeScript 高级类型。当前后端使用本机 SQLite 持久化；前端成员仍可用本地演示数据走通主线，联调验收再切真实接口。

**统一约定**：修改页面前，核对 `frontend/src/api/types.ts` 与接口契约的字段名及枚举值。常见问题集中在字段拼写、可选字段判空与分档换算——`bucket` 一律采用后端下发值，前端不自行换算。

### 环境约定（两套运行模式）

| 命令 | 数据来源 | 用途 |
|---|---|---|
| `npm run dev` | 本地演示数据（mock） | 纯前端打磨，不需要后端 |
| `npm run dev:api` | 本地后端真实接口 | 联调、验收、答辩前 |

`npm run dev:api` 读取仓库内已提交的 `frontend/.env.api`，**不需要各自新建 `.env.local`**。联调前先起后端（`cd backend && uvicorn app.main:app --reload --port 8000`）。

交付到 `main` 的界面必须在 `dev:api` 下验过一遍；只在 mock 下验过的视为未完成。另外 `getUserMedia` 仅在 `localhost` 或 HTTPS 下可用，用局域网 IP 在手机上测摄像头拿不到权限属于浏览器限制，不是代码问题。

### 目录所有权（一个文件只有一个负责人）

| 模块 | 负责人 | 目录 |
|---|---|---|
| 后端、脚本、共享前端层 | 组长 | `backend/`、`scripts/`、`frontend/src/api/`、`src/styles/`、`src/components/`、`src/theme.ts` |
| 今日 / 事件 / 姿态采集 | 学妹 A | `src/pages/Today.tsx`、`Events.tsx`、`pet/HatchSection.tsx`、`components/LiveCamera.tsx` |
| 任务 / 异常 / 计划 / 档案装扮 | 学妹 B | `src/pages/Tasks.tsx`、`Anomaly.tsx`、`Schedule.tsx`、`pet/AvatarShowcase.tsx`、`pet/PetProfileCard.tsx` |

**共享层只读**：需要改 `types.ts` / `client.ts` / `theme.css` 时，写一句需求给组长，由组长合入。完整分工、分支策略与第一周排期见 [`docs/team-split.md`](docs/team-split.md)。

### 自由发挥位

排期之外每人留一块自选题：自己提 Issue、自己做、自己答辩时讲。约束是**不改契约字段、不新增依赖、不动共享层，限 1–2 天可交付**。候选方向见 `docs/team-split.md` 第六节，池子外的想法同样欢迎。


---

## 二、Agent 协作规范

协作规范的核心在于明确任务边界与结果验收，而非依赖记忆提示词模板。任务描述须写明五点：目标、输入、输出格式、约束条件、完成后自报。

```
仅修改 frontend/src/pages/Events.tsx，其他文件保持不变。
为事件候选卡增加「纠正行为码」入口，字段取自 types.ts 的
DetectedEvent.behavior_code（见 docs/api.md 3.4 / 4.5）。
不改动数据结构、依赖与其他文件，沿用现有样式与配色变量；
完成后说明核对方式。
```

**验收顺序**：先在「变更」视图确认改动文件与内容，再运行 `npm run dev` 与 `npm run build`，最后核对字段与接口契约一致。小步提交，重要文件先备份；密钥、原始画面与个人描述原文不得进入对话。

**工作模式**：目标明确时使用 Agent；需求模糊或涉及多步骤时使用 Plan；仅讨论而不修改文件时使用 Ask。工具用法以 WorkBuddy 官方文档为准。

---

## 三、产品完整流程

主线为 **画面来源 → 事件 → 任务 → 虚拟形象反馈 → 三日验证**。虚拟形象是照护闭环的反馈界面，不是独立养成游戏；每个形象状态变化都必须可回溯到具体事件与任务。

| 步骤 | 名称 | 输入 | 输出 | 涉及接口 | 隐私边界 |
|---|---|---|---|---|---|
| ① | 宠物建档与虚拟形象创建 | 宠物基础信息与 `avatar_style` | `Pet` 档案与初始 `AvatarState` | `GET/PUT /pets/current`、`GET /avatar` | 只收基础字段，不采集诊断信息 |
| ② | 画面来源接入与按段观察授权 | 来源 `dji` / `video` / `simulated`；计划段 `observe` | 生效来源与按段观察配置 | `GET /media/sources`、`POST /media/source`、`POST /schedules`、`GET /plans/today` | 接口不接收视频流；`sleep` 段静默不采集，授权段不得静默开启 |
| ③ | 本机行为识别产出结构化事件 | 本机取帧与检测结果；可选 `hint` | `DetectedEvent` 或 `4100` | `POST /events/detect`、`GET /events/today` | 原始画面与缩略图不出设备；证据不足不生成任务 |
| ④ | 事件确认与纠正 | `event_id`、`action_id`、可选 `corrected_behavior` | 任务与更新后的形象 | `POST /events/{event_id}/confirm` | 纠正进入证据链，不上传描述原文 |
| ⑤ | 照护任务推荐 | 已确认事件或异常结构化 `context` | 2–3 个 `Task` 选项 | `GET /tasks/recommend`、`GET /care-actions` | 推荐接口不打开摄像头；动作只来自固定库 |
| ⑥ | 任务执行与虚拟形象反馈 | `task_id`、可选 `duration_sec` / `simulated` | 结算结果与 `last_change` | `POST /tasks/{task_id}/complete`、`POST /tasks/{task_id}/skip`、`GET /avatar` | 积分不影响建议排序；装扮不改变状态判定 |
| ⑦ | 每日一处收口 | 当日事件、任务与异常记录 | 一处调整与一个待验证假设 | `GET /adjustments/tomorrow`、`GET /today` | 只消费结构化记录，不新增画面采集 |
| ⑧ | 三日验证 | 连续三日观察与主人反馈 | `confirmed` / `rejected` 或下一候选 | `GET /adjustments/tomorrow` | 仅提示性依据，不作因果断言 |

### 三条纪律

1. **推荐在前**：先给出 2–3 个任务选项，再由主人决定是否执行；推荐接口绝不打开摄像头。
2. **单一变量**：每次收口只改一个变量，任一时刻只保留一个 `status: observing` 的假设；第三日后由主人裁定，不成立时更换 `next_candidate`。
3. **画面留在本机**：接口只接收行为码、分档、置信度、依据文本与来源；仅 `alert` 档事件触发推送，且须主人主动开启。

### 明确舍弃

不诊断疾病、不给用药建议；不从视频直接得出情绪或疾病结论；不自动生成照护动作，库外 `action_id` 一律丢弃；不做物理级实时仿真，形象采用有限状态动画；不上传视频帧或图片；不设排行榜与中断惩罚；不做多宠物档案与家庭组。

异常行为提示仅使用「建议观察」「建议就医」，提示不写病因、不涉及用药；「就医」仅用于宠物异常行为提示，不沿用旧方案的其他口径。
