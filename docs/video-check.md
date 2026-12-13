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

1. **它对应的是 3 分类模型，不是 `results.md` 里的 8 类模型。**
   `models/behavior-prs3-native/training.json` 写着：3 个类别（active / eating_drinking /
   resting），`best_val_accuracy = 0.5524`。44.1% 与它自己的验证集水平同量级，
   说明"抽帧链路没有额外崩掉"，而不是"模型退化了"。
   `results.md` 的 0.722 来自另一个模型（`behavior-prs`，多类，宏平均 F1，口径不同）。

2. **`other` 这一列 0% 是预期内的**：3 分类模型里根本没有 `other` 类，它只能输出三类之一。
   把 `other` 算进"正确率"会低估；把它排除又会高估。这里保留原样，就是为了让读的人看到
   **模型没有"什么都不发生"这个输出**——这与 `capabilities.py` 里 `unknown` = 弃权是两回事。

3. **进食类 0/15 是真问题，不是抽样噪声。** 15 帧全部被判成 resting/active，平均置信度 0.508
   接近随机。可能原因有三个，本**次没有逐个验证**：
   - 评测集用的是**检测器裁剪后的帧**（`scripts/crop_behavior_frames.py` 用 FasterRCNN 找
     动物框再方形裁剪），而这里喂的是**原始构图**，狗在画面里远小于训练时的比例；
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
