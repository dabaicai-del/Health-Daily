# 宠物照护助手 · 产品流程说明

> 文档定位：本文件按「一天到三天」的时间顺序描述完整八步流程，供前后端对齐职责与边界。
> 字段名、枚举值与返回结构以《接口契约 docs/api.md》为唯一契约；产品主张与边界见《产品主张 docs/product.md》。
> 文中「主人」指宠物照护的责任人；全部叙述面向团队，不引入旧方案的场景与口径。

---

## 一、流程总览

主线可概括为：**宠物建档 → 接入画面来源并按段授权 → 本机识别事件（规则或 VLM）→ 主人确认或纠正 → 推荐照护任务 → 执行并反馈到虚拟形象 → 每日收口一处（含 AI 照护手记）→ 三日验证假设。**

| 步骤 | 名称 | 核心产出 | 主要接口 |
|---|---|---|---|
| ① | 宠物建档与虚拟形象创建 | `Pet` 档案与初始 `AvatarState` | `GET/PUT /pets/current`、`GET /avatar` |
| ② | 画面来源接入与按段观察授权 | 生效来源与按段 `observe` 配置 | `GET /media/sources`、`POST /media/source`、`POST /schedules`、`GET /plans/today` |
| ③ | 本机行为识别产出结构化事件（规则或 VLM） | `DetectedEvent` 或 `4100` 证据不足 | `POST /events/detect`、`POST /ai/recognize`、`GET /ai/status`、`GET /events/today` |
| ④ | 事件确认与纠正 | 任务与更新后的形象 | `POST /events/{event_id}/confirm` |
| ⑤ | 照护任务推荐 | 2–3 个带理由的 `Task` 选项 | `GET /tasks/recommend`、`GET /care-actions` |
| ⑥ | 任务执行与虚拟形象反馈 | 结算结果与可回溯的 `last_change` | `POST /tasks/{task_id}/complete`、`POST /tasks/{task_id}/skip`、`GET /avatar` |
| ⑦ | 每日一处收口 | 一处 `TomorrowAdjustment` 与一个待验证假设 | `GET /adjustments/tomorrow`、`GET /today` |
| ⑧ | 三日验证 | 假设 `confirmed` / `rejected` 或更换候选 | `GET /adjustments/tomorrow` |

三条贯穿全流程的纪律：

1. **推荐在前**：先有事件与任务选项，再考虑是否需要画面辅助；推荐接口绝不打开摄像头。
2. **单一变量**：每次收口只改一个变量，任一时刻只保留一个 `status: observing` 的假设。
3. **画面留在本机**：常规事件接口只接收结构化事件、分档、置信度、依据文本与来源，不接收视频流、图片或原始帧。启用 VLM 时由本机主动提交单帧 dataURL 供模型判定，用完即弃、不落库；主人可不启用，此时全链路仍为纯结构化事件。

---

## 二、分步说明

### ① 宠物建档与虚拟形象创建

| 项 | 内容 |
|---|---|
| 输入 | 宠物基本信息：`name`、`species`（`cat` / `dog`，当前仅支持猫与狗）、`breed`、`age_years`、`weight_kg`、`neutered`、`avatar_style` |
| 处理 | 后端创建单份 `Pet` 档案；虚拟形象以初始状态呈现（`state: idle`、`affection`、`points`、`level`、`decorations`） |
| 输出 | `Pet` 档案与 `AvatarState` |
| 涉及接口 | `GET /pets/current`、`PUT /pets/current`（请求体为 `Partial<Pet>`，忽略 `pet_id` 与 `created_at`）、`GET /avatar` |
| 隐私边界 | 档案只收基础字段，不采集健康诊断信息；形象初始数值由示例数据给定，不代表真实宠物状态 |

建档是后续所有事件的归属基础。当前版本只维护单一宠物档案，不提供多成员切换。虚拟形象在创建时即绑定外观标识 `avatar_style`，状态变化从初始态开始逐条记录。

### ② 画面来源接入与按段观察授权

| 项 | 内容 |
|---|---|
| 输入 | 来源选择 `source`（`dji` / `video` / `simulated`）；计划项 `{type, title, start, end}`；按段 `observe` 设置 |
| 处理 | 后端返回可用来源与默认模式；本机按 `PlanSegment.observe` 决定该段是否开启采集，`sleep` 段静默且不采集 |
| 输出 | `active_source` 与 `PlanSegment[]`；每段含 `ObserveMode`（`none` / `observe` / `care`）、`enabled`、`requires_consent` |
| 涉及接口 | `GET /media/sources`、`POST /media/source`、`POST /schedules`、`GET /plans/today` |
| 隐私边界 | 接口不接收视频流；后端只下发默认模式，是否开启由前端本机按段记住；主人可随时暂停来源、关闭推送、删除本机记录 |

三类来源共用同一事件接口：大疆设备为当前来源，普通监控摄像头后续替换接入，本地视频文件与 `simulated` 用于无设备演示。来源切换只改变本机取帧方式，不改变事件结构与任务链路。`requires_consent` 为真的段须先获得主人授权，模式切换不得静默开启。

### ③ 本机行为识别产出结构化事件

| 项 | 内容 |
|---|---|
| 输入 | 本机取帧与检测结果；可选 `source`、可选 `hint`（人工指定模拟事件） |
| 处理 | 将检测结果映射为 `BehaviorCode`，计算 `confidence` 与 `bucket`（`normal` / `watch` / `alert`），生成 `reason` 与 `suggested_action_ids`。启用 VLM 时由视觉语言模型给出行为码 / 置信度 / 可见依据，经白名单与敏感词校验后落库 |
| 输出 | `DetectedEvent`；证据不足时返回 `code: 4100`，`data: {reason: 'low_confidence', candidates: []}` |
| 涉及接口 | `POST /events/detect`（规则/演示）、`GET /ai/status`、`POST /ai/recognize`（VLM，返回同结构 `event`）、`GET /events/today` |
| 隐私边界 | 常规事件接口不接收视频流、图片或原始帧；`evidence_ref` 只是本机缩略图标识，不上传原图。启用 VLM 时由本机主动提交**单帧** dataURL，用完即弃、不落库、不写日志，主人可不启用。演示事件须带 `simulated: true`，模型生成的事件须带 `ai_generated: true` |

VLM 与规则识别共用同一个事件出口（`main.py` 的 `build_event()`），字段结构完全一致，因此 ④ 确认、⑤ 推荐、⑥ 反馈、⑧ 三日验证都不需要区分事件来源。模型只描述可见动作，不推断病因、不下诊断；输出的行为码不在枚举内、JSON 解析失败、超时或没配 Key 时，一律降级到规则结果。模型判定 `unknown` 或 `confidence < 0.5` 时同样走 `4100`，不生成任务。

`BehaviorCode` 共八类：`drinking`、`eating`、`active`、`low_activity`、`scratching`、`near_hazard`、`vomiting`、`unknown`。`bucket` 由后端下发，前端不自行换算。仅 `alert` 档事件触发推送，且推送须由主人主动开启。

`4100` 不是故障：前端展示「证据不足」卡片并提供手动选任务入口，不弹出错误提示。`unknown` 码同样不生成任务。这一纪律保证系统不把不确定观察伪装成结论。

### ④ 事件确认与纠正

| 项 | 内容 |
|---|---|
| 输入 | `event_id`、`action_id`，可选 `corrected_behavior` |
| 处理 | 主人确认行为事件并选择对应动作；若提供 `corrected_behavior`，表示主人纠正了识别结果，纠正记录写入事件证据链 |
| 输出 | `data: {task: Task, avatar: AvatarState}` |
| 涉及接口 | `POST /events/{event_id}/confirm` |
| 隐私边界 | 纠正只改行为码与证据链，不上传主人描述原文；纠正后可重新进入推荐，不丢弃原始事件记录 |

任务在此步骤首次生成，其 `source_event_id` 指向来源事件，`reason` 须可回溯到该事件。纠正行为不绕过证据链：原识别结果与纠正后的行为码同时保留，供后续回溯查看。

### ⑤ 照护任务推荐

| 项 | 内容 |
|---|---|
| 输入 | 已确认事件、主人手动选择的动作，或异常记录的 `context`（`scene` / `trigger`） |
| 处理 | 从固定动作库过滤后排序，给出 2–3 个候选项，每项附生成原因与预计时长 |
| 输出 | `data: {date, basis, options: Task[]}`，`options` 长度为 2–3 |
| 涉及接口 | `GET /tasks/recommend`、`GET /care-actions`、`GET /anomalies/dictionary` |
| 隐私边界 | 推荐接口绝不打开摄像头，也不读取本机画面；不消费主人自述原文，异常输入只接收结构化 `context` |

推荐遵循「推荐在前、监督在后」：先给出可选项，再由主人决定是否执行。每个任务标明 `visibility`（`checkable` 可由画面判定 / `timer_only` 仅计时），使主人预先知道执行结果如何被确认。手动任务 `source_event_id` 为 `null`。

动作来自 `CareAction` 固定库（`category` 为 `hydrate` / `feed` / `play` / `groom` / `litter` / `safety` / `rest`）。库中不存在的 `action_id` 一律丢弃，推荐与确认链路均不得生成新动作。

### ⑥ 任务执行与虚拟形象反馈

| 项 | 内容 |
|---|---|
| 输入 | `task_id`，可选 `duration_sec` 与 `simulated`；装扮操作为 `{item_id, equipped}` |
| 处理 | 完成任务按规则结算好感度与积分：`affection_delta = 3`（来自 `alert` 事件再加 2），`points_delta` 取动作库 `points`，`level = floor(累计获得积分 / 60) + 1`；装扮消费不降级，跳过任务不改变结算 |
| 输出 | `data: {task_id, status, affection_delta, points_delta, avatar, verification_link}`，其中 `verification_link` 为 `{category, variable} \| null` |
| 涉及接口 | `POST /tasks/{task_id}/complete`、`POST /tasks/{task_id}/skip`、`GET /avatar`、`PUT /avatar/decorate` |
| 隐私边界 | 积分仅用于兑换装扮，不影响照护建议排序；装扮不改变宠物状态判定；演示执行须带 `simulated: true` |

虚拟形象的每次变化都写入 `last_change`，包含 `affection_delta`、`points_delta`、`basis` 与 `task_id`。这是「每个形象状态变化可回溯到具体事件与任务」的落点：`basis` 说明依据，`task_id` 指向任务，任务再指向事件。积分不足时兑换返回 `code: 4001`。

跳过任务返回 `tomorrow_change`，用于次日收口；跳过不产生好感度与积分变化。形象状态采用有限状态动画呈现，不做物理级实时仿真。

### ⑦ 每日一处收口

| 项 | 内容 |
|---|---|
| 输入 | 当日事件、任务完成与跳过记录、异常记录 |
| 处理 | 后端汇总形成一处次日调整，并附带一个唯一待验证假设；同一时刻只保留一个 `status: observing` 的假设 |
| 输出 | `TomorrowAdjustment`：一处调整与 `Hypothesis`（`category`、`variable`、`statement`、`start_date`、`day_index` / `days_total`、`status`、`next_candidate`） |
| 涉及接口 | `GET /adjustments/tomorrow`、`GET /today`、`GET /ai/care-advice` |
| 隐私边界 | 收口只消费已产生结构化记录，不新增画面采集；异常提示只写「建议观察或就医」，不写病因与用药；LLM 只接收结构化文本，不接收原始画面 |

收口只给一处，不提供多项选择：同时改多个变量将无法判断哪一项起作用。`GET /today` 返回 `headline`、`avatar`、`event_count`、`pending_tasks`、`alert`、`next_action` 与 `privacy`，作为当日一屏汇总；`privacy` 文案由后端统一下发，前端照原样渲染。

`GET /ai/care-advice` 额外产出「今日概括 / 一条建议 / 每日手记」三段文案，用于今日页「今日照护手记」卡片。模型只做叙述与措辞，**不推断病因、不作因果断言、不改一处调整与唯一假设**；未配 Key 或输出越界时降级为固定规则文案。文案是收口的表达层，不是新的决策层。

### ⑧ 三日验证

| 项 | 内容 |
|---|---|
| 输入 | 连续三日的观察记录与主人反馈；变量类别为 `behavior` / `action` / `diet` / `time` |
| 处理 | `day_index` 逐日推进至 `days_total = 3`；第三日后由主人反馈决定 `confirmed` 或 `rejected` |
| 输出 | 假设状态更新；不成立时取 `next_candidate` 作为下一候选变量 |
| 涉及接口 | `GET /adjustments/tomorrow` |
| 隐私边界 | 只保留结构化观察与结论，不生成因果断言；三日结果仅作提示性依据 |

假设成立则保留为默认，不成立则更换候选变量。系统从不断言「因为某变量，所以出现某行为」，只提出可检验的假设并等待主人裁定。这一纪律与「不从视频直接得出情绪或疾病结论」共同构成数据诚实边界。

---

## 三、落地前自查

以下各项在接入真实来源前逐条核对；所有涉及字段的检查均以《接口契约 docs/api.md》为准。

| # | 检查项 | 判定依据 |
|---|---|---|
| 1 | 六页路由与接口清单是否与契约一致 | 路由为 `/`、`/events`、`/tasks`、`/anomaly`、`/schedule`、`/pet`，接口路径与契约第 4 节逐条对应 |
| 2 | 统一返回结构是否解析正确 | 业务失败为 HTTP 200 + `code` 非 0；前端按 `code` 分支，不依赖 HTTP 状态码 |
| 3 | `4100` 是否按证据不足处理 | 展示证据不足卡片与手动选任务入口，不弹错误 |
| 4 | 来源枚举是否严格限用 | `source` 仅 `dji` / `video` / `simulated`；接口不接收视频流 |
| 5 | `bucket` 是否直接采用后端值 | 前端不换算分档；仅 `alert` 档触发推送且须主人主动开启 |
| 6 | 纠正记录是否进入证据链 | `corrected_behavior` 写入后原识别结果不丢失 |
| 7 | 推荐数量与顺序是否正确 | `options` 为 2–3 项，先过滤再排序；推荐接口不打开摄像头 |
| 8 | `action_id` 是否全部来自固定库 | 返回库中不存在的 `action_id` 一律丢弃 |
| 9 | 结算公式是否与契约一致 | `affection_delta = 3`（`alert` 再加 2）；`level = floor(累计获得积分 / 60) + 1`；`points_delta` 取动作库值；装扮消费不降级 |
| 10 | 形象变化是否可回溯 | `last_change` 含 `basis` 与 `task_id`，任务含 `source_event_id` |
| 11 | 收口是否只改一处、只留一个假设 | `TomorrowAdjustment` 只给一处；`status: observing` 的假设唯一 |
| 12 | 异常提示是否守住口径 | 只输出「建议观察或就医」，不写病因、不涉及用药 |
| 13 | 演示数据是否标注 | `simulated: true` 的数据在界面显式标注「演示数据」 |
| 14 | 剖析与健康表述是否克制 | 不作诊断、不断言因果、不从视频直接得出情绪或疾病结论 |
| 15 | AI 识别是否守住同一事件结构 | `POST /ai/recognize` 返回的 `event` 与 `POST /events/detect` 字段一致；行为码经白名单校验；`unknown` / 低置信度走 `4100` |
| 16 | 大模型是否只做表达层 | 不生成任务、不结算积分、不改状态机、不改写动作库；越界谈诊断或未配 Key 时降级到规则结果 |
| 17 | 趋势叙述是否守住「不下结论」 | `GET /ai/anomaly-note` 拦截「已证实 / 已好转 / 已痊愈 / 疗程」等结论性措辞；记录少于两条必须写「先继续观察」；不参与判定、不影响提醒与告警 |
| 18 | 形象台词是否越界 | `GET /ai/pet-line` 禁止描述疼痛、提医疗用药、承诺好转、催促回家；纯展示，不写入事件、不影响好感度 |
