# 分辨率与主体裁剪：五组对照（2026-12-10）

## 结论先说

1. **唯一稳定正向的改动是「别再降采样」。** 现有训练数据是把 1920×1080 的片段
   压成 256×256 并补黑边，等于先把边长丢掉 7.5 倍；改成保留原始分辨率后，片段级
   准确率从 **0.667（256 补边）→ 0.722（原生 1080p）**，宏 F1 从 0.656 → 0.704。
2. **「先检测主体、裁到身上再分类」这条我上一轮推荐的路，被自己的实验否掉了。**
   三种留边比例（0.12 / 0.6 / 1.2）全部低于原生整图，且 `eating_drinking` 在三种
   裁剪下**全部错到 0**。原因很清楚：判定「在进食」靠的是口鼻与食盆的相对位置，
   把主体紧裁出来，食盆和它所在的位置一起被裁掉了。
3. 主体像素确实是上限所在：在原生帧上量到**主体框只占画面 12.7%（中位），p10 只有
   3.3%**；折算到 224 输入时主体边长**中位 80 px、最差的 10% 只有 41 px**。一张
   41 px 的猫，看不出是趴着还是在舔毛。但结论不是「去裁它」，而是**不要在中途把
   它压小**，以及在产品侧保证机位更近。

## 实验设计

同一份切分（按 `dog_id` 分组，train 109 / val 42 / test 45 段）、同一模型
（mobilenet_v3_small、224 输入、冻结主干、无类别加权、30 轮、seed 42）、同一评估
脚本，只改数据来源。五组：

| 组 | 数据 | 说明 |
|---|---|---|
| E0 | `prs3`（256 补边） | 上一轮基线 |
| E1 | `prs3-native`（原生 1080p，整图缩放） | 只改分辨率 |
| E2 | `prs3-native-crop`（裁剪留边 0.12） | 紧贴主体 |
| E3 | `prs3-crop-m06`（留边 0.6） | 主体 + 少量周边 |
| E4 | `prs3-crop-m12`（留边 1.2） | 接近整幅画面 |

## 结果

| 组 | 帧级准确率 | 帧级宏 F1 | 片段级准确率（5 帧投票） | 片段级宏 F1 |
|---|---|---|---|---|
| E0 256 补边 | 0.6556 | 0.6220 | 0.667 | 0.656 |
| **E1 原生整图** | **0.6889** | **0.6614** | **0.722** | **0.704** |
| E2 裁剪 0.12 | 0.6111 | 0.4720 | 0.667 | 0.516 |
| E3 裁剪 0.6 | 0.5778 | 0.4485 | —— | —— |
| E4 裁剪 1.2 | 0.5556 | 0.4413 | —— | —— |

E1 的每类表现（片段级）：`active` F1 0.667、`eating_drinking` F1 0.667、`resting` F1 0.778。

E2/E3/E4 的 `eating_drinking` 帧级 F1 分别是 **0.000 / 0.091 / 0.080**——三种裁剪
方式都没能挽回这一类，不是某个留边比例调错的问题。

## 主体像素的实测

在原生 1080p 帧上跑 COCO 检测器（FasterRCNN-MobileNetV3-Large-320-FPN，取
`cat`/`dog` 中置信度最高的框），490 帧的结果：

| 指标 | 值 |
|---|---|
| 检测率 | 76.3%（256 帧上只有 31.2%，同为这一个检测器） |
| 主体框面积占画面 | 中位 12.7%，p10 3.3% |
| 折算到 224 输入的主体边长 | 中位 80 px，p10 41 px |

检测率本身也说明了问题：同一个检测器，在 256 帧上只能认出三成主体，在 1080p 帧上
能认出七成六。**分辨率不足时，"先检测再分类"连第一步都做不稳。**

## 为什么裁剪反而更差

- **上下文是标签的一部分。** `eating_drinking` 的判别依据是「口鼻靠近容器并持续
  动作」；紧裁到主体后容器不在画面里，这一类就没有可学的证据了。
- **兜底样本制造了尺度混流。** 23.7% 的帧检测不到主体，按设计退回整幅画面；于是
  同一批训练数据里既有紧裁的方图、又有整幅 16:9 图，模型学到的是"尺度不确定"。
- **测试集太小，别过度解读。** 18 个测试片段，错 1 段就是 5.6 个百分点。E1 相对
  E0 的 +5.5 pt 恰好等于 1 段，**方向可信、幅度不可当结论引用**。E2~E4 在
  `eating_drinking` 上的一致性（4 段全错、三种留边都错）才是这批实验里最硬的信号。

## 对项目的实际结论

1. **修掉训练数据与线上推理的尺度不一致（train-serving skew）。** 产品里是拿摄像头
   原始帧直接缩到 224 的；训练却用 256 补边图，两者分布不同。抽帧脚本已加
   `--native`，训练默认走原生分辨率。这是本轮唯一要落到流程里的改动。
2. **不引入主体裁剪。** 除非将来做「多区域输入」（整图看场景 + 局部看动作）或
   「检测后统一外扩到固定物理尺度」，单路紧裁剪在现有数据上不成立。
3. **扩数据集仍然不是当前该做的事。** 这一轮 +5.5 pt 来自改预处理，没花一分钱数据。
   先解决「主体只有 80 px」——那是机位与画面裁剪策略的问题，不是样本数量的问题。

## 复现

```bash
# 1) 原生分辨率抽帧（需要 ffmpeg；Windows 可用 npm i ffmpeg-static 取得二进制）
for split in train val test; do
  python scripts/prepare_behavior_frames.py data/behavior/splits-prs/$split.csv data/behavior \
    data/behavior/processed/prs3-native/$split --frames 5 --native --ffmpeg /path/to/ffmpeg
done

# 2)（可选）主体裁剪，三种留边对照
python scripts/crop_behavior_frames.py --source data/behavior/processed/prs3-native \
  --output data/behavior/processed/prs3-native-crop --size 224 --margin 0.12

# 3) 训练与片段级评估
python scripts/train_behavior_baseline.py --data data/behavior/processed/prs3-native \
  --output models/behavior-prs3-native --arch mobilenet_v3_small --input-size 224 \
  --freeze-backbone --no-class-weight --epochs 30 --batch-size 16 --lr 3e-4 --seed 42
python scripts/evaluate_behavior_clip_level.py --model models/behavior-prs3-native/model.pt \
  --data data/behavior/processed/prs3-native/test --mode vote \
  --output runs/behavior/clip-native-vote.json
```

`prs3-native` 与 `prs3-native-crop` 均不进版本库（`.gitignore` 已覆盖
`data/behavior/processed/` 与 `models/`），只提交脚本与本记录。
