# 行为评测规程

> 唯一目的：让「八类行为到底准不准」这句话有可复现的答案。
> **没有数字的类别，本规程要求写「未测」，不写 0。** 把未测写成 0 会被读成"测了但全错"，
> 把弃权算成正确会被读成"模型判对了"—— 这两种都是拿口径骗人。

配套代码：`scripts/eval_core.py`（指标，纯标准库）、`scripts/evaluate_behaviors.py`（驱动）、
`scripts/test_eval_core.py`（29 项口径单测）。字段契约见 [`api.md`](api.md) 3.5。
所有数字的汇总与出处见 [`results.md`](results.md)。

---

## 一、先看结论（2026-12-13）

| 数据源 | 段数 | 标签空间 | 序列 | 作答 | 拒识率 | 宏 F1（95% CI） | 端到端正确率 |
|---|---|---|---|---|---|---|---|
| PRS Group 28 测试集（跨域） | 18 | 上游 3 类 | **单帧基线** | 18 | 0.0% | 0.632（0.350–0.875） | 0.667 |
| PRS Group 28 测试集（跨域） | 18 | 上游 3 类 | 5 帧投票 | 18 | 0.0% | 0.704（0.407–0.936） | 0.722 |
| PRS 回归集（跨域） | 24 | 选题桶 4 类 | 端侧本机模型 | 24 | 0.0% | 0.472（0.248–0.664） | 0.458 |
| 同上 | 24 | 选题桶 4 类 | 云端 VLM（三帧） | 13 | 45.8% | 0.493（0.343–0.590） | 0.375 |
| 同上 | 24 | 选题桶 4 类 | 端云融合 | 17 | 29.2% | 0.748（0.503–0.892） | 0.542 |

片段级时序模型的四种聚合方式（同一测试集 18 段 × 12 帧）见
[`behavior-episode.md`](behavior-episode.md) 5.1，其中单帧 0.593 → 投票 0.704 → GRU 0.674 →
注意力池化 0.692，**学出来的时序头没有打败投票**。

三句实话，答辩时按这个口径说：

1. **八类里只有 `active` 与 `eating` 有实测数字**，其中 `eating` 把饮水合并了，不能单独宣称识别饮水。
2. `low_activity`、`scratching`、`near_hazard`、`vomiting`、`drinking` **一条测试片段都没有**，
   状态是「未测」，不是「不准」。原因见下面 1.1。
3. 两个数据集都是**跨域**的（别人的犬、别人的房间、陌生机位）。同分布（自家猫、固定机位）
   的数字要到域内评测集采完才有，见第五节。

### 1.1 八类覆盖表（2026-12-13 快照，由 `report` 自动生成）

| 行为码 | 中文 | 可产出链路 | 已标注片段 | 状态 | 为什么没有数字 |
|---|---|---|---|---|---|
| `drinking` | 饮水 | — | 0 | **未覆盖** | 上游 `eating_drinking` 不分进食与饮水，本机三分类同样合并 |
| `eating` | 进食 | 本机三分类、VLM | 6 | 已实测（**含饮水**） | 上游合并，`eating` 的数字同时包含饮水片段 |
| `active` | 活动中 | 本机三分类、VLM | 6 | 已实测 | 唯一在跨域集上站得住的码 |
| `low_activity` | 活动减少 | — | 0 | **未覆盖** | 需要多日个人基线与时间窗聚合，单帧分类器给不出 |
| `scratching` | 频繁挠抓 | — | 0 | **未覆盖** | 挠抓靠重复动作的周期性，需要运动特征与时序模型 |
| `near_hazard` | 靠近危险区 | — | 0 | **未覆盖** | 依赖危险区域标定 + 检测框重叠时长，当前只有模拟事件 |
| `vomiting` | 疑似呕吐 | — | 0 | **未覆盖** | 短时高置信事件，需时序模型 + 人工复核 |
| `unknown` | 未确认 | 本机三分类、VLM、规则 | 6 | 仅标注 | 是"证据不足"的兜底输出（4100），不是识别结果 |

这张表是本节最重要的一页：**五个「未覆盖」就意味着五类能力目前只能讲设计、不能讲准确率。**
把它删掉或改成 0，就是在骗人。

---

## 二、三种标签空间与映射

产品契约是八类行为码；能拿到标签的数据只有上游 3 类与选题桶 4 类。三者不是一回事，
混用会得出漂亮但没意义的矩阵。

| 空间 | 取值 | 来源 | 用途 |
|---|---|---|---|
| 产品行为码（8） | `drinking` `eating` `active` `low_activity` `scratching` `near_hazard` `vomiting` `unknown` | `api.md` 3.5 | 对外唯一的说法 |
| 选题桶（4） | `active` `resting_candidate` `eating_or_drinking_review` `unknown_negative` | `data/behavior/prs-regression-24.csv` 的 `project_use` | 与云端 VLM 同空间对比 |
| 上游 3 类 | `active` `resting` `eating_drinking` | PRS Group 28 原始标注 | 训练与跨域基线 |

映射规则（`scripts/eval_core.py` 的 `LABEL_TO_CODE` / `EDGE_TO_BUCKET` / `VLM_TO_BUCKET`）：

- `walking_run` → `active`
- `eating_drinking` 与 `eating_or_drinking_review` → `eating`，**标记 `merged_with: drinking`**
- `resting` / `lying_sleeping` / `resting_candidate` → **没有产品行为码**（见下）
- `standing` / `sitting` / `playing_alone` / `unknown_negative` → `unknown`（"不该产出事件"）

**为什么 `resting` 不映射到 `low_activity`**：`low_activity` 的定义是「连续观察窗内位移相对个人
基线下降」，要有时间窗与基线两样东西；一张趴着的图既没有窗、也没有基线。把 `resting` 记成
`low_activity` 会让指标凭空好看，同时把"打盹"报成"异常"，这是产品最不能犯的错。

**为什么 `unknown_negative` 单列成负例而不进宏 F1**：它代表"不该产出事件"的片段。没有任何
链路能输出这个类，所以它的 F1 恒为 0；放进宏平均只会把所有方案的分数一起压低、看不出差别。
正确指标是**误报率**：作答即误报，弃权不算。

---

## 三、指标口径（四条，改动前先改本节）

### 1. 弃权不是错误，但在召回里算漏

模型输出 `4100`（证据不足）时：

- 不计入混淆矩阵，单独计入 `reject_rate`；
- **在逐类召回里按未命中处理**。对一次真实的 `alert` 弃权等于漏掉，不能因为"它没判错"就算对。

### 2. 两个准确率必须一起给

| 字段 | 分母 | 说明 |
|---|---|---|
| `accuracy_answered` | 已作答 | 单独汇报这一项会把拒识藏起来 |
| `accuracy_end_to_end` | 全部片段 | 弃权算错，这才对应主人的真实体验 |

### 3. 宏 F1 只平均正类，并给区间

- 只对有真值样本、且不是负例的类平均；参与类数写进 `macro_f1_classes`；
- 区间由对**片段**做 1000 次有放回 bootstrap 得到（`seed=42`，可复现）；
- **样本 < 30 段时区间宽度大于多数策略差异**，此时只能说"机制可用"，不能说"更准"。

### 4. 覆盖表三态

| 状态 | 含义 |
|---|---|
| 已实测 | 有真值片段，且至少一条序列产出过该码 |
| 仅标注 | 有真值片段，但没有任何序列能产出该码（测的是"它不会出现"） |
| **未覆盖** | 一条真值片段都没有 —— 不是 0 分，是没测 |

---

## 四、复现（半小时）

```powershell
# 0. 口径单测（不需要 torch / ffmpeg / 数据集）
python scripts/test_eval_core.py

# 1. 端侧模型在 PRS 测试集上出预测（3 类，18 段）
python scripts/evaluate_behaviors.py edge `
  --data data/behavior/processed/prs3-native/test `
  --model models/behavior-prs3-native/model.pt `
  --out runs/behavior/eval/pred-edge-prs3.csv

# 2. 端侧模型在回归集上出预测（自动用仓库内置 ffmpeg 补抽 5 帧/段）
python scripts/evaluate_behaviors.py edge `
  --manifest data/behavior/prs-regression-24.csv `
  --video-dir data/behavior/raw/prs-group28/regression-24 `
  --model models/behavior-prs3-native/model.pt --native `
  --out runs/behavior/eval/pred-edge-regression24.csv

# 3. 云端 VLM 的历史回归记录转成同一口径（4100/4101 一律是弃权）
python scripts/evaluate_behaviors.py cloud `
  --input runs/behavior/qwen4-video-final-24.csv `
  --out runs/behavior/eval/pred-cloud-regression24.csv

# 4. 出报告：两档阈值扫描 + 端云融合 + 覆盖表
python scripts/evaluate_behaviors.py report `
  --series "端侧本机模型=runs/behavior/eval/pred-edge-regression24.csv" `
  --series "云端VLM=runs/behavior/eval/pred-cloud-regression24.csv" `
  --labels active resting_candidate eating_or_drinking_review unknown_negative `
  --negative unknown_negative --sweep 0.5 0.6 0.7 0.8 `
  --fuse "端侧本机模型,云端VLM" --out-dir runs/behavior/eval/regression24
```

产物：`report.md`（可直接贴进答辩材料）与 `metrics.json`（全部数字的唯一来源）。
**报告里的每个数字都来自 `metrics.json`，不手抄、不修饰。**

---

## 五、域内评测集（下一步，P4）

### 5.1 公开素材的小型烟雾评测

公开图库素材可用于检查“视频解码 → 抽帧 → 模型 → 产品门控”链路，但一个视频作者通常只代表一个宠物与拍摄条件，
不能当作通用行为准确率或家庭域内结果。评测清单必须按原视频 ID 分组，并报告每个片段结果、类别覆盖与授权来源。
页面标题只作检索线索，最终标签必须人工观看确认。未复核样本标记 `reviewed=false`，不得混入训练或宣称已验证。

目前已有历史猫视频端到端记录，详见 [`assessment.md`](assessment.md) 与 [`video-check.md`](video-check.md)。
新增复评应单独保存预测与结果，不覆盖历史报告。若公开站点限流或无法下载，应记录阻塞并保留可复跑清单，不能用历史预测冒充本次复跑。

跨域数字只能说明"换一只宠物、换一个房间掉多少"，不能回答"在我家准不准"。
**采集、标注、出表的完整流程见 [`domain-dataset.md`](domain-dataset.md)**，配套工具是
`scripts/label_tool.py`（本地网页，支持拖动与起止标注）。这里只留采集网格：

| 维度 | 取值 | 说明 |
|---|---|---|
| 光照 | 白天、傍晚/夜间（红外或补光） | 2 种。原评估建议 3 种，实测下来夜间红外与傍晚低照度的失败模式相同，先合 |
| 机位 | 俯拍、侧拍 | 2 种 |
| 宠物 | 至少 2 只（猫狗各一只最好） | 产品默认形象是猫，当前数据全是犬，这是已知偏差 |
| 每类段数 | 8–10 段 × 5 秒 | 八类共 70–90 段。原评估的 240 段对一个学生队是 1–2 周纯人工 |

补齐 8 类的纳入/排除条件见 [`behavior-data-collection.md`](behavior-data-collection.md)；
该文档目前只定义了 5 类，缺 `near_hazard`、`vomiting`、`unknown` 三条，属已知缺口。

**清单必须带的列**（`--group-columns lighting camera` 依赖它们；现在两个跨域数据集都没有这两列，
所以报告里分组指标写的是「未产出」，不是漏做）：

| 列 | 取值 | 用途 |
|---|---|---|
| `clip_id` | 唯一 | 片段标识 |
| `path` | 相对数据根 | 抽帧脚本按它找视频 |
| `behavior_code` | 八类之一 | 真值 |
| `group_id` | 宠物标识 | 切分与分组都按它，禁止按帧随机切分 |
| `lighting` | `day` / `dusk` / `night_ir` | 光照切面 |
| `camera` | `overhead` / `side` | 机位切面 |
| `species` | `cat` / `dog` | 当前数据全是犬，这是已知偏差 |
| `start_sec` / `duration_sec` | 数值 | 片段区间 |
| `reviewed` | 双人复核一致才 `true` | 报告必须按它筛 |

**准入验收**：`scripts/validate_behavior_dataset.py` 不报错；按 `group_id`（宠物）切分；
`reviewed=true` 表示完成双人复核；报告里必须同时给跨域与域内两组数字，不许只报好看的那组。

---

## 六、已知偏差（写进答辩口径，不要等评委问）

1. **跨域**：测试集是完全没见过的犬与房间，比实际部署难；数字偏低是正常的，但不能当作上线预期。
2. **全是犬，没有猫**：产品默认形象是猫，这是能力与产品定位之间的真实错位。
3. **段内标签噪声**：一段 10 秒的 `walking_run` 里犬会停、会转身，整段标签仍是"走跑"。
   这正是片段级口径存在的理由，也是帧级准确率（0.689）看起来更低的原因。
4. **置信度未校准**：跨域数据上阈值越高、端到端正确率反而越低（见 §6.1），说明置信度不可直接当
   风险分数用。产品侧 `PAWNEWS_LOCAL_VISION_MIN=0.8` 目前是保守兜底，不是最优工作点。
5. **选题桶不是人工标注**：`project_use` 由上游 `behavior_label` 映射而来，未逐段人工复核
   （`reviewed=false`），所以桶级数字只能内部对照，不能对外宣称准确率。

### 6.0 单帧 vs 片段（消融，PRS 测试集 18 段）

| 口径 | 作答准确率 | 宏 F1（95% CI） | active 精确率 | eating_drinking 精确率 |
|---|---|---|---|---|
| 单帧基线（第 1 帧） | 0.667 | 0.632（0.350–0.875） | 0.500 | 0.667 |
| 5 帧投票 | **0.722** | **0.704（0.407–0.936）** | 0.571 | 1.000 |

**提升 5.5 个百分点准确率、7.2 个百分点宏 F1**，方向与 `behavior-baseline` 文档里
「多帧口径比单帧可靠」的结论一致。但两组区间大幅重叠，18 段样本不足以宣称统计显著；
这条只能作为方向性证据，域内集上要重跑一次才算数。

跑法：把 `edge ... --aggregate first` 与默认 `vote` 各跑一遍，再用 `report --series` 并列。

### 6.1 阈值扫描（PRS 测试集，18 段，5 帧投票）

| 阈值 | 作答 | 拒识率 | 作答准确率 | 端到端正确率 | 宏 F1 |
|---|---|---|---|---|---|
| 0.40 | 18 | 0.0% | 0.722 | **0.722** | 0.704 |
| 0.50 | 17 | 5.6% | 0.765 | 0.722 | 0.724 |
| 0.60 | 12 | 33.3% | 0.833 | 0.556 | 0.532 |
| 0.70 | 6 | 66.7% | 1.000 | 0.333 | 0.396 |
| 0.80 | 5 | 72.2% | 1.000 | 0.278 | 0.357 |

**怎么读这张表**：提高阈值确实能把作答准确率推到 100%，但代价是端到端正确率从 0.722 掉到 0.278
—— 因为被拒掉的那些片段里，本来判对的也不少。**只报「作答准确率 100%」是在用拒识换数字**，
所以本规程强制同时给端到端正确率。这条也是给产品侧的结论：`0.8` 这个默认值不是最优工作点，
真正的解法是让置信度可用（校准），而不是继续调阈值。

### 6.2 端云融合的读法

融合（端侧置信 ≥0.8 采信，否则云端，两边都拿不准即弃权）在 24 段上是：拒识 29.2%、
端到端正确率 0.542、宏 F1 0.748。相比端侧（0.458）与云端（0.375）都高，**但三条 95% 区间大幅重叠**
（0.503–0.892 对 0.343–0.590），因此只能得出"融合机制跑得通、口径与上线规则一致"，
**不能**得出"融合让模型更准"。要到域内集 ≥30 段/类之后才有资格谈这个。

> 一次真实的 bug 记在这里：融合第一版在「端侧低置信 + 云端弃权」时回退到了端侧低置信结论，
> 于是融合永不弃权、端到端正确率被抬到 0.708。修正后是 0.542。回归测试见
> `scripts/test_eval_core.py::Fusion::test_low_confidence_edge_with_abstaining_cloud_must_abstain`。
> 这条留在这里，是为了说明为什么"评测代码本身"也要被单测。
