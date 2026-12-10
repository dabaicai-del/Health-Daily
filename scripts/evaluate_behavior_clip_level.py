"""片段级评估：把一个片段抽出的多帧聚合成一次判定，再与片段真值比对。

为什么要单独做这一步：
  公开短视频的标签是**整段**行为，段内犬只可能停下、转身、被遮挡。按单帧算准确率，
  等于要求模型对每一帧都对，而标签本身并不支持这个粒度。产品侧的识别输入本来就是
  「连续三帧」，所以按片段聚合才是与实际用法一致的评估口径。

聚合方式：
  mean    —— 各帧 softmax 概率取平均后 argmax（默认，对个别异常帧更稳健）
  vote    —— 每帧各投一票，取多数
  topk2   —— 只保留每帧概率最高的两类再投票，避免平均把弱类摊平

用法：
  python scripts/evaluate_behavior_clip_level.py --model models/behavior-prs3-v2/model.pt \\
      --data data/behavior/processed/prs3/test --output runs/behavior/segment-metrics.json
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path


def clip_of(stem: str) -> str:
    """从 `<clip_id>_<帧号>` 还原片段名；没有帧号后缀时整名即片段。"""
    matched = re.match(r"^(.*?)_\d{2}$", stem)
    return matched.group(1) if matched else stem


def build_model(bundle: dict, models, nn):
    """按模型包里记录的 architecture 重建网络，与训练脚本保持一致。"""
    arch = bundle.get("architecture", "mobilenet_v3_small")
    classes = bundle["classes"]
    if arch == "mobilenet_v3_small":
        model = models.mobilenet_v3_small(weights=None)
        model.classifier[3] = nn.Linear(model.classifier[3].in_features, len(classes))
    elif arch == "mobilenet_v3_large":
        model = models.mobilenet_v3_large(weights=None)
        model.classifier[3] = nn.Linear(model.classifier[3].in_features, len(classes))
    elif arch == "resnet18":
        model = models.resnet18(weights=None)
        model.fc = nn.Linear(model.fc.in_features, len(classes))
    else:
        raise ValueError(f"不支持的 architecture: {arch}")
    return model


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("runs/behavior/segment-metrics.json"))
    parser.add_argument("--mode", choices=("mean", "vote", "topk2"), default="mean")
    args = parser.parse_args()

    try:
        import torch
        from PIL import Image
        from torch import nn
        from torchvision import models, transforms
    except ImportError:
        print("缺少训练依赖，请安装 backend/requirements-train.txt")
        return 2

    bundle = torch.load(args.model, map_location="cpu", weights_only=True)
    classes = bundle["classes"]
    size = int(bundle.get("input_size", 224))
    tf = transforms.Compose([
        transforms.Resize((size, size)),
        transforms.ToTensor(),
        transforms.Normalize(bundle.get("mean", [0.485, 0.456, 0.406]),
                             bundle.get("std", [0.229, 0.224, 0.225])),
    ])

    model = build_model(bundle, models, nn)
    model.load_state_dict(bundle["state_dict"])
    model.eval()

    # 真值取类别目录名；同一片段的多帧一定落在同一目录下
    grouped: dict[str, list[Path]] = defaultdict(list)
    truth: dict[str, str] = {}
    for folder in sorted(p for p in args.data.iterdir() if p.is_dir()):
        for image in sorted(folder.glob("*.jpg")):
            key = clip_of(image.stem)
            grouped[key].append(image)
            truth[key] = folder.name

    if not grouped:
        print(f"{args.data} 下没有找到帧")
        return 1

    clip_predictions: dict[str, str] = {}
    clip_confidence: dict[str, float] = {}
    frame_confusions = [[0] * len(classes) for _ in classes]
    for key, images in grouped.items():
        batches = []
        with torch.no_grad():
            for image in images:
                tensor = tf(Image.open(image).convert("RGB")).unsqueeze(0)
                batches.append(model(tensor).softmax(1)[0])
        stack = torch.stack(batches)
        truth_index = classes.index(truth[key])
        for row in stack:
            frame_confusions[truth_index][int(row.argmax())] += 1

        if args.mode == "vote":
            votes = torch.bincount(stack.argmax(dim=1), minlength=len(classes))
            chosen = int(votes.argmax())
        elif args.mode == "topk2":
            scores = torch.zeros(len(classes))
            for row in stack:
                top = torch.topk(row, min(2, len(classes)))
                for value, index in zip(top.values.tolist(), top.indices.tolist()):
                    scores[index] += value
            chosen = int(scores.argmax())
        else:
            averaged = stack.mean(dim=0)
            chosen = int(averaged.argmax())
        clip_predictions[key] = classes[chosen]
        clip_confidence[key] = round(float(stack.mean(dim=0)[chosen]), 4)

    def report(predictions: dict[str, str]) -> dict:
        size_n = len(classes)
        matrix = [[0] * size_n for _ in range(size_n)]
        for key, guess in predictions.items():
            matrix[classes.index(truth[key])][classes.index(guess)] += 1
        per_class = []
        for index, name in enumerate(classes):
            tp = matrix[index][index]
            support = sum(matrix[index])
            predicted_positive = sum(row[index] for row in matrix)
            precision = tp / predicted_positive if predicted_positive else 0.0
            recall = tp / support if support else 0.0
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            per_class.append({"label": name, "support": support,
                              "precision": round(precision, 4), "recall": round(recall, 4),
                              "f1": round(f1, 4)})
        scored = [item["f1"] for item in per_class if item["support"]]
        correct = sum(matrix[i][i] for i in range(size_n))
        return {
            "samples": len(predictions),
            "accuracy": round(correct / max(len(predictions), 1), 4),
            "macro_f1": round(sum(scored) / len(scored), 4) if scored else 0.0,
            "per_class": per_class,
            "confusion": matrix,
            "labels": classes,
        }

    # 帧级口径：逐帧判定。这一项不是为了好看，而是用来暴露「段内标签噪声」有多大：
    # 同一段里犬停下的那几帧，标签仍是整段的 walking_run。
    frame_total = sum(sum(row) for row in frame_confusions)
    frame_correct = sum(frame_confusions[i][i] for i in range(len(classes)))
    frame_metrics = {
        "samples": frame_total,
        "accuracy": round(frame_correct / max(frame_total, 1), 4),
        "confusion": frame_confusions,
        "_note": "帧级准确率把每帧当独立样本；段内标签噪声会直接压低这个数字",
    }

    segment_metrics = report(clip_predictions)
    payload = {
        "model": str(args.model),
        "mode": args.mode,
        "frames_per_clip": round(frame_total / max(len(grouped), 1), 2),
        "frame_level": frame_metrics,
        "segment_level": segment_metrics,
        "segments": [{"clip": key, "truth": truth[key], "predicted": value,
                      "confidence": clip_confidence[key]} for key, value in sorted(clip_predictions.items())],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"片段数 {segment_metrics['samples']} · 平均每段 {payload['frames_per_clip']} 帧 · 聚合方式 {args.mode}")
    print(f"帧级准确率 {frame_metrics['accuracy']:.4f} → 片段级准确率 {segment_metrics['accuracy']:.4f}"
          f" · 宏 F1 {segment_metrics['macro_f1']:.4f}")
    for item in segment_metrics["per_class"]:
        print(f"  {item['label']:<16} 支持 {item['support']:>3} "
              f"P {item['precision']:.3f} R {item['recall']:.3f} F1 {item['f1']:.3f}")
    print("混淆矩阵（行=真值，列=预测）: " + json.dumps(segment_metrics["confusion"]))
    print(f"明细：{args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
