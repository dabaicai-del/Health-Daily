# 真实视频抽帧验证（2026-12-13）

> **一句话**：把"原始视频 → 抽帧 → 模型 → 逐帧判定"这条**出厂链路**真跑了一遍，
> 3 分类模型在 4 段真实视频上逐帧正确率 **44.1%**，其中「进食」类 **0%**。
> 这个数字不能和 `results.md` 的 0.72 直接比 —— 它们不是同一个模型，也不是同一套预处理。

## 为什么做这个

`docs/results.md` 的所有数字都来自**已经整理好的帧级数据集**（`data/behavior/processed/`）。
产品实际走的是：摄像头/视频 → 抽帧 → 模型。这两条路之间隔着采样密度、构图、裁剪三件事，
而**没有人端到端跑过一次**。这次补上。

## 方法与可复现命令

数据来源：仓库内 PRS 原始视频（`data/behavior/raw/prs-group28/all-clips/`，CC-BY-4.0，
标注见 `data/behavior/manifest.prs.csv`）。**不是域外样本**，见文末限制。

```powershell
# 1. 每类取一段真实视频，2 fps 抽帧（前 20 秒）
$ff = "desktop\node_modules\@ffmpeg-installer\win32-x64\ffmpeg.exe"
& $ff -t 20 -i <clip>.mp4 -vf "fps=2" "$TEMP\pawnews-video-check\<label>\%03d.jpg"

# 2. 直接跑基线（ImageFolder 需要"类别目录名"）
python scripts/predict_behavior_baseline.py `
  --model models/behavior-prs3-native/model.pt `
  --data  $env:TEMP\pawnews-video-check `
  --output $env:TEMP\pawnews-video-check\predictions.csv
```

## 结果（59 帧）

| 视频片段（人工判定） | 帧数 | 判定正确 | 逐帧正确率 | 平均置信度 | 模型实际预测 |
|---|---|---|---|---|---|
| active（狗在走动） | 21 | 15 | 71.4% | 0.598 | active 15 / resting 6 |
| **eating_drinking（狗在进食）** | 15 | **0** | **0.0%** | 0.508 | resting 12 / active 3 |
| other（不含目标行为） | 12 | 0 | 0.0% | 0.548 | active 11 / resting 1 |
| resting（狗趴着） | 11 | 11 | 100.0% | 0.668 | resting 11 |
| **合计** | **59** | **26** | **44.1%** | — | — |

## 怎么读这组数字（三条，缺一条都会误导）

1. **是同一个模型，但协议完全不同。** 这就是 `models/behavior-prs3-native`（3 分类），
   `results.md` 2.1 的 0.722 也来自它 —— 但那是 **18 段 × 12 帧 + 12 帧多数投票**；
   这里是 **4 段原始视频、2 fps 逐帧、不投票**。所以 44.1% 不是"模型退化了"，
   而是**换了一条更接近产品的路之后，0.722 没有跟过来**。

   把投票补上能恢复多少？用同一批 59 帧按片段做多数投票：

   | 片段 | 逐帧 | 多数投票 | 结果 |
   |---|---|---|---|
   | active | 71.4% | active | ✅ |
   | eating_drinking | 0% | resting | ❌ 仍然错 |
   | other | 0% | active | （模型没有 other 类） |
   | resting | 100% | resting | ✅ |

   投票把「活动」救回来了，**救不回「进食」**。所以 0.722 那 5.5 点收益里，
   有一部分是投票平滑带来的，有一部分是评测集的构图比真实视频干净 —— 后者这次没有量化。

2. **`other` 这一列 0% 是结构性的**：3 分类模型里没有 `other` 类，只能输出三类之一。
   保留这一列，是为了让读的人看到**模型没有"什么都不发生"这个输出**——
   这与 `capabilities.py` 里 `unknown` = 弃权是两回事。

3. **进食类 0/15 是真问题，不是抽样噪声。** 15 帧全部被判成 resting/active，平均置信度 0.508
   接近随机。可能原因有三个，本**次没有逐个验证**：
   - 评测帧是**检测器裁剪后**的（`scripts/crop_behavior_frames.py` 用 FasterRCNN 找动物框再
     方形裁剪），这里喂的是**原始构图**，狗在画面里的占比远小于训练时；
   - 抽帧密度 2 fps 与训练帧的采样方式不同；
   - 3 分类模型本身就把"低头靠近食盆"和"趴着"混在一起。

   要定位是哪一个，需要按裁剪链路重跑一次对照实验。**在没做之前，不要写"端到端可用"。**

## 顺带发现的两件事

1. **当前数据集是 dog-only。** `manifest.prs.csv` 196 条全部 `species=dog`，
   而产品主角是猫（团子）。"实测可自动判定 eating/active"这句话，严格说只对狗成立过。
2. **类别不齐**：manifest 有 4 个标签（active / eating_drinking / resting / other），
   模型只有 3 个。`other` 的 98 段目前无法被模型表达。

## 外部猫视频（Pexels，Pexels License 免费可商用）

沙箱出网只放行了少数域名：Commons / GitHub / HuggingFace / archive.org 全部不可达（`000`），
**`videos.pexels.com` 可达**。所以域外样本用的是 Pexels 的两段猫视频：

| 片段 | 来源 | 内容（人工观看） | 授权 |
|---|---|---|---|
| A | `https://videos.pexels.com/video-files/855282/855282-hd_1280_720_25fps.mp4` | 橘猫在沙发上**舔毛**、几乎不动 | Pexels License |
| B | `https://videos.pexels.com/video-files/5991137/5991137-hd_1280_720_30fps.mp4` | 狸花猫在户外**走动/攀爬**，**黑白画面** | Pexels License |

同一套抽帧与预测命令，2 fps，共 90 帧：

| 片段（人工判定） | 帧数 | 判定正确 | 逐帧正确率 | 平均置信度 | 模型预测 |
|---|---|---|---|---|---|
| A 舔毛 → resting | 26 | **0** | **0.0%** | **0.802** | **eating_drinking 26** |
| B 走动 → active | 64 | 36 | 56.2% | 0.566 | active 36 / eating_drinking 17 / resting 11 |
| 合计 | 90 | 40 | 40.0% | — | — |

> 口径提醒：目录名只是容器（`cat_grooming_resting` 不是类名），直接用目录名当真值会算出
> 假的 0%。上表按显式映射（`cat_grooming_resting → resting`）统计。

### 三条解读

1. **高置信度的错误比"不确定"更危险。** A 段 26 帧**全部**判成 `eating_drinking`，
   平均置信度 **0.802** —— 高于它自己在验证集上的水平。也就是说，一只猫在沙发上舔毛，
   系统会很有把握地认为它在进食。对"猫优先"的产品，这是最坏的一类误报。
2. **跨物种 + 跨域是叠加的。** 训练集 196 段**全是狗**（`manifest.prs.csv`），这里是猫；
   B 段还是黑白、户外、逆光。B 段逐帧 56.2% 与模型验证集 0.5524 几乎一致，
   说明"没有额外崩"，但 A 段说明它会在**某些具体行为上**系统性地错。
3. **"other / 什么都不发生"没有出口。** 3 分类模型只能输出 active / eating_drinking / resting，
   舔毛这种不属于任何一类的情况被强行映射到 `eating_drinking`。这与 `capabilities.py` 里
   `unknown` = 弃权的设计是矛盾的：**弃权只存在于代码里，不存在于这个模型里。**

### 对产品的含义

如果按现模型上线，"猫舔毛"会被判成"进食"并触发进食类任务与提醒。
在 8 类模型（`behavior-prs`）里 `eating` 与 `drinking` 还有区分，但本次没有对 8 类模型做同样的
外部视频验证 —— **不能拿它的数字替 3 分类模型辩护**。

## 对照实验：检测器裁剪能不能救回来（2026-12-14）

前一轮最大的疑点是"评测帧被检测器裁剪过、我喂的是原始构图"。所以把同一批外部猫帧
用 `scripts/crop_behavior_frames.py`（FasterRCNN，cat/dog 两类，`margin=0.12`）裁剪后再跑一遍：

| | 原图 | 裁剪后 |
|---|---|---|
| 90 帧检测命中 | — | 80/90，均值 0.767 |
| 动物占画面比例 | — | 0.295（p10 0.097 / p90 1.0） |
| 舔毛 → 判成 `eating_drinking` | 26/26 | **26/26** |
| 舔毛 平均置信度 | 0.802 | **0.827** |
| 走动 逐帧正确率 | 56.2% | 50.0% |
| 合计 | 40.0% | 35.6% |

**结论：构图不是主因，裁剪把结果变差了。** 这个假设必须放弃。

那剩下的解释只有两个，而且它们指向同一件事——**模型没见过猫、也没有"舔毛/无行为"这个类**：

1. 训练集 196 段全是狗（`manifest.prs.csv`），猫的体型、毛发、姿态全在分布外；
2. 3 分类（active / eating_drinking / resting）里没有 grooming，也没有 none，
   "低头 + 身体蜷着"只能被塞进 eating_drinking —— 裁剪之后这个错误还更自信了，
   说明模型对这个错误特征是"学会了"的，不是被背景干扰。

**所以下一步不是加裁剪，而是重训**：加猫的数据、加 grooming 与 none 两个类。
本轮已按这个方向开始收集数据（见 [`cat-retrain.md`](cat-retrain.md)）。

### 复现命令

```powershell
# 外部帧先摆成脚本要求的 train/val/test 结构（val/test 可以是空目录）
python scripts/crop_behavior_frames.py --source $env:TEMP\pawnews-external\ext-split `
  --output $env:TEMP\pawnews-external\ext-crop --size 256 --margin 0.12
python scripts/predict_behavior_baseline.py --model models/behavior-prs3-native/model.pt `
  --data $env:TEMP\pawnews-external\ext-crop\train --output $env:TEMP\pawnews-external\ext-crop\pred.csv
```


## 限制（必须一起说）

- **样本极小**：内部 4 段 / 59 帧，外部 2 段 / 90 帧。只能说明"链路能跑通、并指出具体失效模式"，
  不能当作性能指标。
- **内部样本不是域外**：用的是训练来源 PRS 的原始视频，只是没走过评测预处理。
  外部样本（Pexels）是**真域外**，但只有两段、两个场景。
- **出网受限**：Commons / GitHub / HuggingFace / archive.org 不可达，无法用你指定的来源；
  如果你把视频放进工作区，同一条命令可以直接换成它。
