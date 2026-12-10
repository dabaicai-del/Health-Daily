# 行为识别数据目录

这里只提交规范和清单模板，不提交第三方视频、图片或训练产物。

每条样本写入 `manifest.csv`：

```csv
sample_id,path,label,group_id,species,source_url,license,reviewed
cat001_001,raw/cat001/drinking/001.mp4,drinking,cat001,cat,https://...,CC-BY-4.0,true
```

`group_id` 必须代表同一只宠物或同一原视频。数据切分按它分组，禁止相邻帧泄漏。

允许的训练标签：`drinking`、`eating`、`active`、`low_activity`、`scratching`。

运行校验：

```powershell
python scripts/validate_behavior_dataset.py data/behavior/manifest.csv
```

至少达到每类 40 个片段、10 个不同分组后，才进入预训练阶段。

完整流程（以公开 PRS 数据为例，路径按实际清单替换）：

```powershell
# 0. 生成清单（已有 manifest.csv 可跳过）
python scripts/build_prs_manifest.py --output data/behavior/manifest.prs.csv
python scripts/validate_behavior_dataset.py data/behavior/manifest.prs.csv

# 1. 按 group_id 切分，并自动补齐「某类在某个 split 里缺席」的情况
python scripts/split_behavior_dataset.py data/behavior/manifest.prs.csv data/behavior/splits 42

# 2. 抽帧。产出 <output>/<label>/<sample_id>_01.jpg 两层结构（ImageFolder 直接可读）
python scripts/prepare_behavior_frames.py data/behavior/splits/train.csv data/behavior data/behavior/processed/train --frames 5
python scripts/prepare_behavior_frames.py data/behavior/splits/val.csv   data/behavior data/behavior/processed/val   --frames 5
python scripts/prepare_behavior_frames.py data/behavior/splits/test.csv  data/behavior data/behavior/processed/test  --frames 5

# 3. 训练 + 在 test 上算准确率、宏 F1、每类 P/R 与混淆矩阵
pip install -r backend/requirements-train.txt
python scripts/train_behavior_baseline.py --data data/behavior/processed --output models/behavior `
    --epochs 30 --freeze-backbone --no-class-weight

# 4. 片段级评估：把一段的多帧投票成一次判定，更贴近「连续三帧识别」的实际用法
python scripts/evaluate_behavior_clip_level.py --model models/behavior/model.pt `
    --data data/behavior/processed/test --mode vote
```

抽帧依赖 `ffmpeg`；PATH 里没有时用 `--ffmpeg <路径>` 指定，缺少 `ffprobe` 会退回解析
ffmpeg 元数据输出。训练脚本默认使用 ImageNet 预训练的 MobileNetV3-Small；首次运行需要下载
公开预训练权重。若只检查程序能否启动，可加 `--no-pretrained`，但该结果没有产品意义。

类别不从代码里写死，而是从 `train/` 的子目录推断；`--labels` 可以指定顺序，但名字必须与
目录一致。`--arch` 与 `--input-size` 用于换主干与分辨率，`--no-class-weight` 关闭类别反比
加权——在小数据上它会把多数类压得过狠，实测差别很大，见 `docs/behavior-baseline-2026-12-10.md`。

## PRS 小型回归集

仓库中的 `prs-regression-24.csv` 是从 PRS Group 28 官方清单按源视频分散抽取的 24 段候选。它用于检查现有视觉接口容易在哪些场景出错，不作为五分类训练集，也不代表通用准确率。

本地下载（视频保存到被 Git 忽略的 `raw/`）：

```powershell
python scripts/fetch_prs_regression_set.py
```

下载后仍需人工确认每段画面中真正可见的动作。PRS 的 `eating_drinking` 不能直接区分进食与饮水，`lying_sleeping` 也不能直接等价于项目按时间窗定义的 `low_activity`。

抽出代表帧并启动真实后端后，可运行：

```powershell
python scripts/evaluate_prs_vlm.py
```

脚本默认在接口返回 `degraded=true` 时立即停止，避免把固定规则演示结果误写成视觉模型准确率。只有调试脚本流程时才可传 `--allow-degraded`。
