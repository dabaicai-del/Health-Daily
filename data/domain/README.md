# 域内评测集（本地数据目录）

这里**只提交协议与说明**。片段、标注、清单、抽好的帧都**不入库** —— 它们含真实住家画面，
且体积大。`.gitignore` 已覆盖：

```
data/domain/clips/
data/domain/labels.jsonl
data/domain/manifest.csv
data/domain/processed/
```

## 目录约定

```
data/domain/
├── clips/<group_id>/<片段>.mp4     ← 你自己采的片段，子目录名即 group_id
├── labels.jsonl                    ← 标注工具写入，append-only
├── manifest.csv                    ← 工具导出，抽帧与评测都吃它
└── processed/                      ← prepare_behavior_frames.py 的产物
```

## 三步走

```powershell
# 1. 把片段放进 clips/<group_id>/（同一只宠物的所有片段必须同组）

# 2. 打开标注工具
python scripts/label_tool.py --clips data/domain/clips --out data/domain `
  --species cat --lighting day --camera overhead --port 8020
# 浏览器打开 http://127.0.0.1:8020 ，标完点「导出清单」得到 manifest.csv

# 3. 抽帧 + 出表（完整参数见 docs/domain-dataset.md）
python scripts/prepare_behavior_frames.py data/domain/manifest.csv data/domain/clips `
  data/domain/processed --frames 8 --workers 4 `
  --ffmpeg desktop/node_modules/@ffmpeg-installer/win32-x64/ffmpeg.exe
python scripts/evaluate_behaviors.py edge --data data/domain/processed `
  --metadata data/domain/manifest.csv --group-columns lighting camera `
  --model models/behavior-prs3-native/model.pt --out runs/behavior/eval/pred-domain.csv
```

**纪律**：双人复核完成前，导出的 `reviewed` 恒为 `false`；报告里必须按它区分。
