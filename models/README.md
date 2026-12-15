# 模型目录说明

`models/` 在 `.gitignore` 里 —— 权重不进版本库。复现所需的三个模型由
[`assets/manifest.json`](../assets/manifest.json) 登记，用一条命令取回并校验 sha256：

猫四分类实验模型 `behavior-cat4-cpu` 使用独立的实验资产 profile：

```powershell
python scripts/pack_assets.py --profile edge-experimental
$env:PAWNEWS_ASSET_MANIFEST="$PWD/assets/edge-experimental/manifest.json"
python scripts/fetch_assets.py --base-url <发布地址>
```

其标签口径与下方 PRS 跨域基线不同，样本有限，不代表产品自动识别能力。边车位于
`scripts/edge_runner.py`。首次使用 COCO Faster R-CNN 权重时需要网络下载 torchvision 默认检测器权重。

```powershell
python scripts/fetch_assets.py --base-url <发布地址>
# 压缩包还没上传时，从本地取：
python scripts/fetch_assets.py --from ./release-assets
```

清单与模型对不上（重训过但忘了重新打包）时，`scripts/test_assets.py` 会直接失败。

## 哪些目录对应哪个数字

| 目录 | 是什么 | 支撑哪些结论 | 随包 |
|---|---|---|---|
| `behavior-prs3-native` | 三分类单帧基线（mobilenet_v3_small @224，原生分辨率 5/12 帧） | [results.md](../docs/results.md) 2.1 单帧/投票、2.2 阈值扫描、2.4 episode、2.6 误报与校准 | ✅ |
| `behavior-seq-gru` | 帧级主干冻结 + GRU 时序头 | 2.1 的「GRU 时序头 0.674」 | ✅ |
| `behavior-seq-attn` | 帧级主干冻结 + 注意力池化头 | 2.1 的「注意力池化 0.692」 | ✅ |
| `behavior-cat4-cpu` | 猫四分类实验模型（active / eating / grooming / resting） | `docs/cat-retrain.md` 小样本实验；供边车探索 | ❌ |
| `behavior-prs3-final` | 早期 5 帧投票基线 | `behavior-baseline-2026-12-10.md` 里的 0.667；已被 native 取代 | ❌ |
| `behavior-prs3-crop` / `-crop-m06` / `-crop-m12` | 主体裁剪对照实验 | `behavior-resolution-and-crop-2026-12-10.md` | ❌ |
| `behavior-prs3-large320` | 更大主干 @320 | 实验 D：数据不够时大模型过拟合 | ❌ |
| `behavior-prs3-freeze` / `-noweight` / `-v2` / `behavior-prs` | 中间实验 | 六组对照表的中间行 | ❌ |

**为什么只随包三个**：其余是过程对照，别人不需要它们就能复现 headline 数字；
把它们也塞进包里只会让下载变慢、让"哪个才是定稿模型"变模糊。

## 每个 bundle 里有什么

`torch.load(..., weights_only=True)` 读出的 dict：

| 键 | 说明 |
|---|---|
| `state_dict` | 权重 |
| `classes` | 类别顺序（**不要重排**，指标按这个顺序算） |
| `architecture` / `backbone` | 主干；时序模型另有 `head_kind` |
| `input_size` / `mean` / `std` | 预处理参数，评测脚本从这里读，不写死 |
| `frames_per_clip` | 时序模型的输入帧数；喂错帧数会告警 |
| `sequence` | `true` 表示片段级模型（内部已聚合，喂不了逐帧状态机） |
| `validation` | 训练时的验证/测试指标，仅供追溯，**不作为对外数字** |

## 重新训练

```powershell
# 三分类单帧基线
python scripts/train_behavior_baseline.py --data data/behavior/processed/prs3 `
  --output models/behavior  --epochs 30 --freeze-backbone --no-class-weight --seed 42

# 片段级时序头
python scripts/train_sequence_model.py --head gru  --out models/behavior-seq-gru
python scripts/train_sequence_model.py --head attn --out models/behavior-seq-attn
```

训练需要原始片段（`data/behavior/raw/`，不在版本库）。获取方式见
[`docs/behavior-baseline-2026-12-10.md`](../docs/behavior-baseline-2026-12-10.md) 的「复现」一节。
**PRS 的视频不随包分发**：数据卡是 CC-BY-4.0，但片段来自多个第三方来源，原视频权利
仍受各自条款约束。
