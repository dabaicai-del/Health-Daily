# 分工与并行开发

> **当前阶段提示**：框架已完成，分工已切换到视觉设计。请以 [`design-split.md`](design-split.md) 为准；本文保留作为搭建期的历史记录，其中目录所有权与环境约定仍然有效，「第一周排期」已失效。

> 本文说明三人的目录所有权、环境约定、分支策略与第一周排期。
> 字段以 [`api.md`](api.md) 为唯一契约，Git 操作见 [`git-workflow.md`](git-workflow.md)，验收标准见 [`../CONTRIBUTING.md`](../CONTRIBUTING.md)。
> 一句话原则：**契约是唯一耦合点，目录是唯一边界。**

---

## 一、目录所有权

同一时刻一个文件只有一个负责人。跨目录改动先在小群说一句，不要"顺手改一下"。

| 模块 | 负责人 | 文件 |
|---|---|---|
| 后端全部 | 组长 | `backend/**`、`scripts/**` |
| 共享前端层（**只读**） | 组长独占 | `src/api/types.ts`、`client.ts`、`mock.ts`、`src/styles/theme.css`、`src/components/Common.tsx`、`TabBar.tsx`、`AvatarSprite.tsx`、`AvatarRig.tsx`、`AvatarTurntable.tsx`、`coats.ts`、`src/theme.ts` |
| 今日 / 事件（看见 → 确认） | 前端成员 A | `src/pages/Today.tsx`、`src/pages/Events.tsx`、`src/components/LiveCamera.tsx` |
| 任务 / 异常 / 计划（做 → 反馈） | 前端成员 B | `src/pages/Tasks.tsx`、`src/pages/Anomaly.tsx`、`src/pages/Schedule.tsx` |
| 宠物页 · 姿态采集 | 前端成员 A | `src/pages/pet/HatchSection.tsx` |
| 宠物页 · 档案与形象装扮 | 前端成员 B | `src/pages/pet/AvatarShowcase.tsx`、`src/pages/pet/PetProfileCard.tsx` |
| 宠物页 · 外壳与设置 | 组长 | `src/pages/Pet.tsx`、`src/pages/pet/PetSettings.tsx` |

**宠物页已拆成 5 个文件**（原 550 行单文件，现 151 行外壳 + 4 个区块组件）。拆法见第四节。

### 三条硬纪律

1. **共享层只读**：前端成员需要 `types.ts` / `client.ts` / `theme.css` 改动时，写一句需求给组长（"哪个文件、为什么、期望变成什么"），由组长合入。改这里等于同时改三个人的地基。
2. **字段只认 `api.md`**：要加字段，先改文档，再改后端，最后改前端。三处同时改的直接驳回。
3. **一次提交只做一件事**：改功能不夹带样式，改样式不夹带文档。`feat` / `fix` / `style` / `docs` / `refactor` / `chore` 前缀见 Git 手册。

---

## 二、环境与数据源（这是最容易踩的坑）

前端有两套运行模式，**不要靠各自的 `.env.local` 口头约定**——那个文件被 gitignore，每人本地状态不同，最后三个人看到的数值都不一样，讨论界面时会全程错位。

| 命令 | 数据来源 | 什么时候用 |
|---|---|---|
| `npm run dev` | 本地演示数据（mock） | 纯前端打磨、单页预览、没有后端也能跑 |
| `npm run dev:api` | 本地后端真实接口 | 联调、验收、答辩前 |

`npm run dev:api` 读仓库里已提交的 `frontend/.env.api`（`VITE_USE_MOCK=false`），不需要自己在本地建 `.env.local`。连之前先起后端：

```bash
# 终端 1
cd backend && uvicorn app.main:app --reload --port 8000
# 终端 2
cd frontend && npm run dev:api
```

**规矩**：交付到 `main` 的界面，必须在 `dev:api` 下验过一遍。只在 mock 下验过的，视为未完成。

另一条：`getUserMedia` 只在 `localhost` 或 HTTPS 下可用。用 `http://192.168.x.x:5173` 在手机上测摄像头会一律拿不到权限——不是代码错，是浏览器的安全上下文限制。

---

## 三、分支与发布

| 分支 | 用途 | 谁推 |
|---|---|---|
| `main` | 随时可演示的稳定版 | 只接受 PR 合入 |
| `feature/backend-persist` | 后端落库与鉴权 | 组长 |
| `feature/frontend-see-confirm` | 今日 / 事件 / 姿态采集 | 前端成员 A |
| `feature/frontend-do-feedback` | 任务 / 异常 / 计划 / 装扮 | 前端成员 B |

每天开工先 `git checkout main && git pull origin main`，再切回自己的分支 `git merge main`。合并前跑三项自检：

```bash
cd frontend && npm run build      # 类型检查 + 构建
python backend/smoke_test.py      # 后端 22 项契约冒烟（需先起服务）
git status                        # 确认没有多余文件
```

版本用 tag 标记可演示状态：`v0.1.0` 是已上传 GitHub 的原型，之后每个能完整演示的节点打一个。

---

## 四、宠物页为什么这样拆

原 `Pet.tsx` 550 行里有五块互不相干的内容，谁接手都会和另一人撞在同一个文件上。拆成 5 个文件后，"分给谁"变成"分文件"，冲突概率接近零。

| 文件 | 行数 | 内容 | 归属 |
|---|---|---|---|
| `Pet.tsx` | 151 | 外壳：取数、跨区块状态、toast | 组长 |
| `pet/AvatarShowcase.tsx` | 180 | 四种渲染模式、动作预览、花色、姿态图集、装扮货架 | B |
| `pet/HatchSection.tsx` | 207 | 摄像头 / 相册 / 监控视频三个取图入口、截帧、图生图生成 | A |
| `pet/PetProfileCard.tsx` | 77 | 档案表单 | B |
| `pet/PetSettings.tsx` | 56 | 数据范围（重置演示）+ 外观主题 | 组长 |
| `pet/keys.ts` | 4 | 三个 localStorage 键名 | 组长 |

拆分的三条约定，改动时不要破坏：

1. **数据获取留在父层**。`api.pet()` / `api.avatar()` 只在 `Pet.tsx` 调一次，往子组件传 props。子组件各调一次会产生三份请求和三份不一致的状态——这是新手最容易引入的 bug。
2. **子组件不写 `fetch`，也不直接改 localStorage 的共用键**。`HATCHED_KEY` / `SKIN_KEY` 由外壳管，参考照片键由 `HatchSection` 管。
3. **重置演示的联动靠 `resetToken`**。外壳重置后把 `resetToken` 加一，`HatchSection` 监听到变化就清空本机参考图。不要改成让子组件自己猜。

**为什么这样分配**：

- 姿态采集归 A——她手上已经有 `LiveCamera` 的 `getUserMedia`、截帧、视频元素经验，`HatchSection` 是同一套技能，学一次用两处。
- 档案与装扮归 B——她负责任务结算，而积分的唯一出口就是装扮消费；"做完任务 → 攒积分 → 换装扮"闭环在她手里是通的，她能看到自己那半边的结果。
- **`PetSettings` 留在组长手里**：`重置演示数据` 是答辩现场反复演示的命门，一旦被改坏，现场无法重来。宁可不分出去。

---

## 五、第一周排期

| 天 | 组长 | 前端成员 A | 前端成员 B |
|---|---|---|---|
| D1 | 打 `v0.1.0`、建三条分支、冻结契约 | `npm install` → `npm run dev` 跑通；读 `docs/api.md` 第 4 节 | 同左 |
| D2 | 后端建表：`pets` / `events` / `tasks` | 今日页补三态：加载中 / 空数据 / 请求失败 | 任务页、异常页补三态 |
| D3 | 后端 SQLite 迁移 + `demo/reset` 兼容 | `npm run dev:api` 跑自己页面，记《对接问题清单》 | 同左 |
| D4 | JWT 鉴权 + 22 项冒烟全绿 | 事件页：纠正行为码写入证据链 | 计划页：按段观察模式 |
| D5 | review + 合并 + 打 `v0.2.0` | 按清单返工，自测后提 PR | 同左 |

**验收标准**（写进 PR 描述，缺一项不合并）：

- `npm run build` 通过（会跑 `tsc --noEmit`，类型错过不去）
- 自己在 `dev:api` 下走通本页六步：识别 → 确认 → 完成 → 形象变化 → 次日调整
- 说明本次有没有动共享层（动了就是组长改的，写清改了什么）
- 一次提交一件事

---

## 六、自由发挥位（留给前端成员的创意空间）

排期只占七成，**每人留一个"自由发挥位"**：自己找、自己做、自己答辩时讲。这是她们在这项目里唯一能说"这块是我想到的"的地方，比多改两个页面值钱。

**机制**：

1. 在 GitHub Issues 里发一条，标题写 `[创意] 一句话想法`，正文一句话讲**用户什么场景下会多看到什么、或少做什么**。
2. 组长 24 小时内回一个"做 / 不做 / 缩小范围做"，避免做到一半被否。
3. 认领后在**自己的分支**上做，**限 1–2 天可交付**。超过两天说明范围太大，砍一半。
4. 做完在 PR 里放一张对比截图（改前 / 改后），答辩时可以直接用。

**三条硬约束**（越界即驳回，不是审美问题）：

- 不改接口字段、不改枚举值、不改结算公式
- 不新增 npm 依赖（要加先问）
- 不动共享层

**创意池**（只是起点，鼓励她们提池子外的）：

| 方向 | 想法 | 落点文件 | 量级 |
|---|---|---|---|
| 今日页 | 24h 事件刻度悬停出卡片，点击定位到那条事件 | `Today.tsx` | 半天 |
| 今日页 | 首屏"此刻该做的一件"做成可折叠，滚下去才看到任务 | `Today.tsx` | 半天 |
| 事件页 | 识别框可拖拽微调，松手后按新框重新判定 | `Events.tsx` | 1 天 |
| 任务页 | 任务完成时形象播一次对应动作（用现成六态） | `Tasks.tsx` | 半天 |
| 异常页 | 七日次数迷你折线，只画走势不下结论 | `Anomaly.tsx` | 1 天 |
| 计划页 | 时间段可拖拽调起止，落到 `POST /schedules` | `Schedule.tsx` | 1–2 天 |
| 装扮 | 装扮拖拽到形象上直接上身（替代点选） | `AvatarShowcase.tsx` | 1–2 天 |
| 姿态采集 | 截帧后自动按三分法裁切，避免参考图带整间屋子 | `HatchSection.tsx` | 1 天 |

一条口径提醒：异常与健康相关的文案，一律「建议观察 / 建议就医」，不写病因、不写用药。创意也不能越这条线。
