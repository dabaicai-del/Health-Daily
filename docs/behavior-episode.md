# 片段级行为理解（BehaviorEpisode）

> 解决的问题：单帧判定回答不了「抓挠还是舔毛」「进食十秒还是路过食盆」「靠近危险两秒还是路过」。
> 本文件定义 episode 数据结构、八类的时序规则、状态机语义、跟踪器，以及**实测到了什么、没测到什么**。
>
> 配套代码：`backend/app/episodes.py`（状态机 + 跟踪器，纯标准库）、
> `backend/test_episodes.py`（35 项语义单测）、`scripts/sequence_model.py`（帧级 CNN + 时序头）、
> `scripts/train_sequence_model.py`、`scripts/build_episodes.py`。
> 评测口径见 [`eval-protocol.md`](eval-protocol.md)。

---

## 一、数据结构

```python
BehaviorEpisode(
    behavior,        # 产品行为码，八类之一
    start, end,      # 秒；同一批次内时间基准必须统一
    confidence,      # 峰值置信度（不是均值：短时事件关心"最确定的那一下"）
    evidence_frames, # 回放用的证据帧标识（本机内存引用，不上传原图）
    trigger,         # 触发原因，人话，直接给主人看
    source,          # camera / rtsp / video / simulated
)
```

`as_dict()` 额外给 `duration`。字段刻意与 `docs/api.md` 3.4 的 `DetectedEvent` **不重叠**：
episode 是"一段"，event 是"一次"。两者的关系见第六节的「还没做的事」。

## 二、八类的时序规则

同一套阈值套到八类上必然错判，所以每类一组参数（`EPISODE_RULES`）：

| 行为码 | 进入 | 退出 | 最短持续 | 断档容忍 | 冷却 | 语义 |
|---|---|---|---|---|---|---|
| `eating` | 0.60 | 0.40 | 3.0 s | 2.0 s | 30 s | 时长事件：口鼻对着容器持续几秒 |
| `drinking` | 0.60 | 0.40 | 3.0 s | 2.0 s | 30 s | 同上 |
| `active` | 0.55 | 0.35 | 2.0 s | 3.0 s | 60 s | 位移事件，冷却放长避免一天几十条 |
| `low_activity` | 0.70 | 0.50 | **600 s** | 60 s | 1800 s | 时长事件：十分钟起步，半小时冷却 |
| `scratching` | 0.60 | 0.40 | 2.0 s | 1.5 s | **300 s** | 重复动作，挠抓是持续性的，不该每分钟报 |
| `near_hazard` | 0.70 | 0.45 | 2.0 s | 1.0 s | 120 s | 区域事件：必须同时有危险区重叠 |
| `vomiting` | 0.75 | 0.50 | 0 s | 1.0 s | 600 s | 短时事件：**超过 4 秒就不是呕吐**，整段丢弃 |
| `unknown` | 1.01 | 0.51 | — | — | — | 证据不足不是行为，永不开段 |

参数是**起始默认值，不是调优结果**。域内集到位后按第七节的方法重标定。

### 三条语义要点

1. **迟滞**：进入阈值高于退出阈值的差就是抗抖动带。置信度在 0.4–0.6 之间来回抖，不该把一段
   行为切成五段。
2. **冷却只在上报后才生效**：一段没达到最短持续的噪声**不占用冷却**。否则行为刚开始就被一段
   噪声"占掉"冷却时间，紧接着的真事件会被整段吞掉（`test_failed_min_duration_does_not_consume_cooldown`）。
3. **段尾取最后一次真正见到该行为的时间**，不取流结束时间。否则"最后半秒置信度掉下去"
   也会被算进持续时长，把短事件撑长。

## 三、状态机

逐帧喂入 `RawPrediction`，闭合时产出 `BehaviorEpisode`。一次 `feed` 做两件事：

1. 先处理已在开着的段：本帧支持就刷新 `last_seen` 与峰值；不支持但断档未超时就先留着；
   断档超时才关闭。
2. 再看能不能开新段：类别对得上、置信度过进入阈值、不在冷却期、（区域类）重叠达标。

流结束必须 `flush()`，否则最后一段永远不闭合。

## 四、IoU 跟踪与危险区

- `Box` 用**归一化坐标**（0–1），不同分辨率共用同一个跟踪器；
- `iou()` 处理退化框（面积为 0 返回 0，不除零）；
- `overlap_with_zone()` 用**框面积**做分母（"宠物有多少身体进了危险区"），不是并集；
- `IouTracker` 贪心匹配，`max_age` 秒内断档保留轨迹、超时销毁。

**诚实说明**：仓库里没有检测器（`ultralytics` 未安装），所以跟踪器目前**没有被真实检测框驱动过**，
只有合成序列的单测。它的接线点是 P3：YOLOv8n 出框 → `IouTracker.update` →
`zone_seconds` → 作为 `feed(..., overlap=)` 的输入。这一段不写进能力声明。

## 五、实测（2026-12-13，跨域 PRS）

### 5.1 四种聚合方式，同一个测试集（18 段 × 12 帧）

| 聚合方式 | 宏 F1（95% CI） | 作答准确率 | 说明 |
|---|---|---|---|
| 单帧基线（第 1 帧） | 0.593（0.349–0.842） | 0.667 | 不看时序 |
| 12 帧投票 | **0.704（0.407–0.936）** | **0.722** | 无参数聚合 |
| GRU 时序头 | 0.674（0.349–0.911） | 0.722 | 学出来的顺序建模 |
| 注意力池化 | 0.692（0.410–0.917） | 0.722 | 学着挑帧 |

**怎么读这张表（重要）**：

- 三种多帧方案都比单帧高 5.5 个百分点准确率 —— **收益来自"用了多帧"这件事本身**；
- 但**学出来的时序头没有打败投票**（GRU 0.674、注意力 0.692 vs 投票 0.704）。
  原因很直接：训练集只有 59 段，GRU 第 11 轮就到最优、之后开始过拟合（验证宏 F1 停在 0.445）；
- 四组区间大幅重叠，**任何 < 8 个百分点的差异都在噪声内**，不能据此说谁更好。

所以结论只说到这一步：**多帧有效，时序头在本数据量下不占优。** 要让时序头体现价值，
需要域内集每类 ≥30 段（第七节），不是继续调超参。

### 5.2 状态机把逐帧上报收敛成 episode

同一批 18 段（`--min-active 2`，**真实时长**铺开，总流 102 秒）：

| 指标 | 数值 |
|---|---|
| 总帧数 | 216 |
| 识别出类别的帧 | 106 |
| **过了该类进入阈值的帧** | **59** |
| 产出 episode | **7 段**（active 6、eating 1） |
| 正例覆盖 / 静息误报 | 6/9 / 1/9 |
| 折算误报率 | 35.35 次/小时 |
| 相对"过阈值的逐帧上报"下降 | 88.1% |

> 时间轴已从「标称 2 fps」改为**真实时长**（1.3–10 秒不等）。之前一律按 5.5 秒铺开，
> 会把 1.3 秒的片段和 10 秒的片段当成一样长，最短持续这类时间规则就失真了。
> **35.35 次/小时是在 102 秒上折算的，样本太小，只能用于阈值之间的相对比较，
> 不能当作真实部署速率。**

「88.1% 下降」只说明上报变少，**不说明变准**。逐个片段看是这样：

| 真值片段 | 数量 | 产出 episode | 结果 |
|---|---|---|---|
| `active` | 5 | 4 | 1 段漏（该段只有 2 帧过阈值） |
| `eating_drinking` | 4 | 2 | 1 段对（`eating`）、1 段类别错（报成 `active`）、2 段漏 |
| `resting` | 9 | 1 | **1 段误报** |

即：9 个正例片段覆盖 6 个（67%），9 个休息片段误报 1 个（11%）。
**状态机继承并放大了帧模型的错误，它换的是汇报粒度，不是准确率。** 这一点必须写进答辩口径。

误报怎么治、为什么这三个修法在现有数据上都不成立，见
[`results.md`](results.md) 2.6。

### 5.3 没测到什么

- **没有 episode 级真值**（没有起止时间标注），所以只做到"片段级覆盖"，算不出时间 IoU、
  段级精确率这些指标。要算必须采一批带起止时间的片段。
- **时间轴是标称的**：PRS 片段时长 3–10 秒不等，`--fps 2` 假设 12 帧铺满 5.5 秒，
  不是真实时间。真实延时要在域内固定帧率的流上测。
- **没有跑过真实检测框**（见第四节）。

### 5.4 采样间隔与片段可组成性

同一行为两次观测的间隔超过该类规则 `max_gap` 时，前后不能续成一段；否则会把两次采样之间的空白算成持续行为。`GET /events/episodes` 已读取产品观测行并提供只读展示，移动端当前约 60 秒一轮的观测通常不足以组成连续片段——页面会说明原因，不推断中间状态。

## 六、还没做的事（不要对外宣称）

1. **已提供只读接口和页面，但未接进 `/events/detect` 主链路**：`GET /events/episodes` 和事件页「行为片段」展示由观测行组装的只读片段，不写库、不参与事件判定与任务生成；还没有把 `episode` 字段放进 `DetectedEvent`。
2. **没有本地时序服务**。`scripts/serve_behavior_model.py` 仍只做单帧三分类。
3. **没有滑动窗口实时化**。现在是把已抽好的 12 帧一次性喂给模型；实时链路要按环形缓冲取窗，
   这属于 P3 的端侧循环。**当前实现是离线回放**（`scripts/run_edge_loop.py` 跑完即退出，
没有重连/看门狗/队列），不是常驻进程。

## 七、域内集到位后怎么重标定

1. 采 8 类 × 8–10 段（见 `eval-protocol.md` 第五节），**带起止时间标注**；
2. 用 `scripts/build_episodes.py` 在域内集上跑一遍，按类统计
   **漏报率**（有真值无 episode）与**误报率**（无真值有 episode）；
3. 只调这一类自己的参数：漏报多 → 降 `enter` 或缩 `min_duration`；误报多 → 升 `enter` 或加长
   `min_duration`／`cooldown`；
4. 每次改参数都要重跑第 2 步并记录前后两列数字，**不允许"看着顺眼了"就定稿**。

## 八、复现

```powershell
# 语义单测（不需要 torch）
python backend/test_episodes.py

# 抽 12 帧/段（只需一次）
python scripts/prepare_behavior_frames.py data/behavior/splits-prs/train.csv data/behavior `
  data/behavior/processed/prs3-seq/train --frames 12 --native --exclude other --workers 8 `
  --ffmpeg desktop/node_modules/@ffmpeg-installer/win32-x64/ffmpeg.exe

# 训练两种时序头（冻结主干，特征缓存后只训头）
python scripts/train_sequence_model.py --head gru  --out models/behavior-seq-gru
python scripts/train_sequence_model.py --head attn --out models/behavior-seq-attn

# 同一测试集上比对四种聚合方式
python scripts/evaluate_behaviors.py edge --data data/behavior/processed/prs3-seq/test `
  --model models/behavior-prs3-native/model.pt --aggregate first --out runs/behavior/eval/pred-edge12-single.csv
python scripts/evaluate_behaviors.py edge --data data/behavior/processed/prs3-seq/test `
  --model models/behavior-prs3-native/model.pt --aggregate vote --out runs/behavior/eval/pred-edge12-vote.csv
python scripts/evaluate_behaviors.py edge --data data/behavior/processed/prs3-seq/test `
  --model models/behavior-seq-gru/model.pt --out runs/behavior/eval/pred-seq-gru.csv
python scripts/evaluate_behaviors.py report `
  --series "单帧基线=runs/behavior/eval/pred-edge12-single.csv" `
  --series "12帧投票=runs/behavior/eval/pred-edge12-vote.csv" `
  --series "GRU时序头=runs/behavior/eval/pred-seq-gru.csv" `
  --labels active eating_drinking resting --out-dir runs/behavior/eval/sequence-compare

# 状态机：逐帧判定 → episode
python scripts/build_episodes.py --model models/behavior-prs3-native/model.pt `
  --data data/behavior/processed/prs3-seq/test --out runs/behavior/episodes-test.json --fps 2
```
