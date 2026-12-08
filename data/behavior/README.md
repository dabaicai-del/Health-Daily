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

完整流程：

```powershell
python scripts/split_behavior_dataset.py data/behavior/manifest.csv data/behavior/splits 42

# 分别将 train/val/test.csv 抽帧到 processed/train、processed/val、processed/test
python scripts/prepare_behavior_frames.py data/behavior/splits/train.csv data/behavior data/behavior/processed/train
python scripts/prepare_behavior_frames.py data/behavior/splits/val.csv data/behavior data/behavior/processed/val
python scripts/prepare_behavior_frames.py data/behavior/splits/test.csv data/behavior data/behavior/processed/test

pip install -r backend/requirements-train.txt
python scripts/train_behavior_baseline.py --data data/behavior/processed --output models/behavior
python scripts/predict_behavior_baseline.py --model models/behavior/model.pt --data data/behavior/processed/test --output runs/behavior/predictions.csv
python scripts/evaluate_behavior_predictions.py runs/behavior/predictions.csv 0.6
```

训练脚本默认使用 ImageNet 预训练的 MobileNetV3-Small；首次运行需要下载公开预训练权重。若只检查程序能否启动，可加 `--no-pretrained`，但该结果没有产品意义。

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
