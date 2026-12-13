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

## 限制（必须一起说）

- **不是域外样本**：用的是训练来源 PRS 的原始视频，只是"没走过评测预处理"，不是"没见过的数据"。
  真正的域外验证（自家猫、网络视频）仍未完成。
- **样本极小**：4 段视频、59 帧，每类只有一段。这组数字只能说明"链路能跑通、且进食不可靠"，
  不能当作性能指标。
- 沙箱出网受限（Commons / GitHub / HuggingFace / archive.org 均不可达），本轮无法用网络视频；
  如果你把一段视频放进工作区，同一条命令可以直接换成它。
