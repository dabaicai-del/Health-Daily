# 能力与证据总表（2026-12-13）

> 这张表的唯一作用：**每一个数字都能指回一条命令和一个产物文件**。
> 答辩、文档、README 里出现任何数字，都必须能在这里找到出处；找不到的就不要写。
>
> 口径活在 [`eval-protocol.md`](eval-protocol.md)；各阶段的细节在
> [`behavior-episode.md`](behavior-episode.md)、[`edge-cloud.md`](edge-cloud.md)、
> [`domain-dataset.md`](domain-dataset.md)、[`capture.md`](capture.md)。

---

## 一、八类行为码：现在能说什么

| 行为码 | 中文 | 有没有实测数字 | 依据 / 缺口 |
|---|---|---|---|
| `active` | 活动中 | **有**（跨域） | 三分类模型 + VLM 都能产出 |
| `eating` | 进食 | **有**（跨域，**含饮水**） | 上游把进食与饮水合并，不能单独宣称识别饮水 |
| `drinking` | 饮水 | 无 | 没有能拆分进食/饮水的链路 |
| `low_activity` | 活动减少 | 无 | 需要多日个人基线与时间窗，单帧分类器给不出 |
| `scratching` | 频繁挠抓 | 无 | 需要重复动作的周期特征，尚未建模 |
| `near_hazard` | 靠近危险区 | 无 | 跟踪器与重叠计算已就绪且单测通过，**但没接真实检测器** |
| `vomiting` | 疑似呕吐 | 无 | 需要时序模型 + 人工复核 |
| `unknown` | 未确认 | 有（作为拒识输出） | 是 `4100` 的兜底语义，不是识别结果 |

**三有、五无。** 五个「无」不是 0 分，是没测 —— 这条纪律写在评测规程里，也写在这里。

## 二、五组实验

### 2.1 单帧 vs 多帧 vs 时序头（PRS 测试集，18 段 × 12 帧）

| 聚合方式 | 宏 F1（95% CI） | 端到端准确率 |
|---|---|---|
| 单帧基线 | 0.593（0.349–0.842） | 0.667 |
| **12 帧投票** | **0.704**（0.407–0.936） | **0.722** |
| GRU 时序头 | 0.674（0.349–0.911） | 0.722 |
| 注意力池化 | 0.692（0.410–0.917） | 0.722 |

结论：**收益来自"用了多帧"这件事本身**（+5.5 点）；学出来的时序头没有打败无参数投票，
训练集只有 59 段，GRU 第 11 轮就到最优。四组区间大幅重叠，差异都在噪声内。

### 2.2 阈值扫描（同一 18 段）

| 阈值 | 作答 | 拒识率 | 作答准确率 | **端到端准确率** | 宏 F1 |
|---|---|---|---|---|---|
| 0.40 | 18 | 0.0% | 0.722 | **0.722** | 0.704 |
| 0.50 | 17 | 5.6% | 0.765 | 0.722 | 0.724 |
| 0.60 | 12 | 33.3% | 0.833 | 0.556 | 0.532 |
| 0.70 | 6 | 66.7% | 1.000 | 0.333 | 0.396 |
| 0.80 | 5 | 72.2% | 1.000 | 0.278 | 0.357 |

结论：**提高阈值能把"作答准确率"推到 100%，但端到端正确率从 0.722 掉到 0.278。**
只报前者就是在用拒识换数字。产品默认 `PAWNEWS_LOCAL_VISION_MIN=0.8` 是保守兜底，
不是最优工作点；真正的解法是校准置信度。

### 2.3 端侧 / 云端 / 融合（回归集 24 段，同一批片段）

| 序列 | 作答 | 拒识率 | 宏 F1（95% CI） | 端到端准确率 | 负例误报率 |
|---|---|---|---|---|---|
| 端侧本机模型 | 24 | 0.0% | 0.472（0.248–0.664） | 0.458 | 100% |
| 云端 VLM（三帧） | 13 | 45.8% | 0.493（0.343–0.590） | 0.375 | 50% |
| 端云融合 | 17 | 29.2% | 0.748（0.503–0.892） | 0.542 | 50% |

结论：融合在**仍然弃权 29%** 的前提下把端到端准确率从 0.458 / 0.375 提到 0.542。
但三条区间大幅重叠，只能说「机制跑得通、口径与上线规则一致」，**不能说"融合让模型更准"**。

### 2.4 逐帧判定 → episode（同一 18 段，标称 2 fps）

| 指标 | 数值 |
|---|---|
| 总帧数 / 识别出类别 | 216 / 106 |
| 过了该类进入阈值 | 59 |
| 产出 episode | 7 段（active 6、eating 1） |
| 相对逐帧上报下降 | 88.1% |

逐个片段：9 个正例片段覆盖 6 个（67%），9 个休息片段误报 1 个（11%）。
**状态机换的是汇报粒度，不是准确率** —— 它继承并放大了帧模型的错误。

### 2.5 端云协同的预算-覆盖曲线（约 102 秒连续流，208 帧）

| 每分钟上云预算 | 实际上云 | 折算 24 小时 | 相对现网（4320 帧/天） | 云端最长静默 |
|---|---|---|---|---|
| **3 次** | 6 帧 | 5,112 帧/天 | **1.18×** | 45.16 秒 |
| 6 次 | 12 帧 | 10,224 帧/天 | 2.37× | 45.32 秒 |
| 不限 | 81 帧 | 69,048 帧/天 | **16×** | 10.73 秒 |

结论：**把预算压到与现网相同，云端成本基本不变，端侧覆盖从 0.05 fps 抽样变成 2.1 fps 的持续处理（约 42 倍，离线回放口径，不是常驻进程）。**
不设预算会失控到 16 倍 —— 所以预算是这条链路的前提，不是优化项。

### 2.6 负例误报：三个候选修法都试过，都不成立

产品语言里最难看的一条：**猫在睡觉，系统报"活动"**。24 段回归集上端侧对负例 24/24 全报。
本轮把三个候选修法都测了，结论是**在这批数据上都不该落地**。

**(a) 上调 `active` 最短持续**（`build_episodes.py --min-active`，真实时间轴）：

| `active` 最短持续 | 正例覆盖 | 静息片段误报 | 误报/小时 |
|---|---|---|---|
| 2 秒（当前默认） | 6/9 | 1/9 | 35.35 |
| 4 秒 | 5/9 | 1/9 | 35.35 |
| 6 秒 | 3/9 | 0/9 | 0 |
| 8 秒 | 2/9 | 0/9 | 0 |
| 12 秒 | 1/9 | 0/9 | 0 |

误报清零要 6 秒，但 PRS 片段本身只有 3–10 秒，6 秒阈值等于放弃一半正例。
**这不是产品结论，是数据集长度不够得出的假象** —— 真实 24 小时流没有这个限制。

**(b) 运动门控**（每段平均帧差，`build_episodes.py --motion`）：

| 帧差 | 真值 | 是否出 episode |
|---|---|---|
| 0.58 | active | 是 |
| **0.63** | **resting（误报）** | **是** |
| 0.97 | active | 是 |

误报片段的运动量**比一个真 active 片段还高**，中间没有可分的阈值。
任何 0.6 左右的阈值都会同时砍掉真活动和误报 —— 等于用覆盖率换一个数字。

**(c) 温度缩放校准**（`scripts/calibrate_temperature.py`，T 只在验证集学）：

| 切分 | 帧数 | 准确率 | ECE | NLL | 平均置信 |
|---|---|---|---|---|---|
| val（学 T） | 252 | 0.575 | 0.315 → **0.205** | 1.496 → 1.091 | 0.616 → 0.371 |
| test | 216 | 0.685 | 0.117 → **0.310** | 0.762 → 1.016 | 0.672 → 0.375 |

T = 10.2 在验证集上确实把 ECE 压下去了，但**在测试集上把 ECE 从 0.117 推到 0.310**。
21 段验证集学出来的温度不迁移。**不落地**，等域内数据够了再学一次。

**三条共同的结论**：18–21 段、102 秒的样本定不出误报阈值。把任何一个数写进默认参数，
都是拿测试集调参。所以默认值一个都没改，只把**指标**和**旋钮**做出来了：
`误报/小时`、`--min-active`、`--motion`。等域内集到位，用同一组命令重跑即可。

**复现**：

```powershell
python scripts/build_episodes.py --model models/behavior-prs3-native/model.pt `
  --data data/behavior/processed/prs3-seq/test --motion --out runs/behavior/episodes-test.json
python scripts/build_episodes.py --model models/behavior-prs3-native/model.pt `
  --min-active 6 --out runs/behavior/episodes-active6.json
python scripts/calibrate_temperature.py --out runs/behavior/calibration.json
```

## 三、工程侧的三件事

| 事项 | 证据 |
|---|---|
| MJPEG 黑屏修复 | `<video>` 不解 `multipart/x-mixed-replace`，改按 `preview.type` 分元素渲染；`LiveCamera.test.tsx` 8 项 |
| 添加摄像头 + 连通性测试 | ffmpeg 试拉 3 秒，stderr 归成 5 类原因；`node desktop/test_probe.mjs` 8 组（含真实失败路径 5.7s） |
| 感知链路上屏 | 首页可折叠一行；5 项单测；`GET /metrics/edge` 真后端往返验证 |

## 四、不能怎么读这些数字

1. **全部是跨域的**：PRS 是别人的犬、别人的房间。域内（自家猫、固定机位）的结果要等
   [`domain-dataset.md`](domain-dataset.md) 的四条命令跑完才有。
2. **全是犬，没有猫**：产品默认形象是猫，这是能力与定位之间的真实错位。
3. **样本小**：18 段、24 段、102 秒。所有区间都很宽，任何 <8 个百分点的差异都在噪声内。
4. **"上云帧数"不是 API 调用**：链路没有真的调云端，统计的是"会送往云端的帧数"。
5. **`eating` 含饮水**：上游合并了这两类，本机三分类同样合并。

## 五、复现清单

**第 0 步：取回模型。** 权重不进版本库，`models/` 是 gitignore 的，
新 clone 直接跑下面的命令会报「模型不存在」（这条现在有明确提示，不是 raw traceback）：

```powershell
python scripts/fetch_assets.py --base-url <发布地址>   # 校验 sha256 后才落盘
python scripts/test_assets.py                          # 清单与本地模型一致才继续
```

| 数字 | 命令 | 产物 |
|---|---|---|
| 2.1 多帧对比 | `python scripts/evaluate_behaviors.py edge --data data/behavior/processed/prs3-seq/test --model models/behavior-seq-gru/model.pt --out ...` + `report --series ...` | `runs/behavior/eval/sequence-compare/report.md` |
| 2.2 阈值扫描 | 同上，`report --sweep 0.4 0.5 0.6 0.7 0.8` | `runs/behavior/eval/prs3-3class/report.md` |
| 2.3 端云融合 | `cloud --input runs/behavior/qwen4-video-final-24.csv` + `report --fuse ...` | `runs/behavior/eval/regression24/report.md` |
| 2.4 episode | `python scripts/build_episodes.py --model models/behavior-prs3-native/model.pt --data data/behavior/processed/prs3-seq/test --out runs/behavior/episodes-test.json` | `runs/behavior/episodes-test.json` |
| 2.5 预算曲线 | `python scripts/run_edge_loop.py --budget 3`（再跑 6 与 1000） | `runs/behavior/edge-loop/budget*.json` |
| 2.6 误报与校准 | `build_episodes.py --motion`、`--min-active 6`、`calibrate_temperature.py` | `runs/behavior/calibration.json` |
| 口径单测 | `python scripts/test_eval_core.py` | 29 项 |

`runs/` 与 `models/` 都在 `.gitignore` 里：数字必须由命令重跑得到，不进版本库。

## 六、还没做到的（不要对外宣称）

1. **没接真实检测器**：`zone` 触发与 IoU 跟踪只有合成单测覆盖，实测 `zone_overrides` 恒为 0。
2. **没真调用云端**：要真调用得配 Key，且会消耗额度；这里只证明成本结构。
3. **端侧循环不是常驻进程**：`run_edge_loop.py` 跑完就退出，做成开机自启属于打包工作。
4. **没有域内数据**：五类未覆盖的根因，需要真实宠物与摄像头去拍 70–90 段。
5. **episode 只读展示已接入，未接进 `/events/detect` 主链路**：`GET /events/episodes` 和事件页会展示由观测行组装的只读片段，但不写库、不参与事件与任务判定；`DetectedEvent` 里仍然没有 `episode` 字段。
6. **误报阈值与校准都没落地**：2.6 试了三种修法，18–21 段的数据定不出阈值，默认参数一个没改。
