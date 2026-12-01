"""零依赖评估：读取 truth/prediction CSV，计算 Accuracy、Macro-F1、Recall 与拒识指标。"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

LABELS = ("drinking", "eating", "active", "low_activity", "scratching")


def div(a: int, b: int) -> float:
    return a / b if b else 0.0


def main() -> int:
    if len(sys.argv) not in {2, 3}:
        print("用法: python scripts/evaluate_behavior_predictions.py predictions.csv [threshold]")
        return 2
    path = Path(sys.argv[1])
    threshold = float(sys.argv[2]) if len(sys.argv) == 3 else 0.6
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    required = {"sample_id", "true_label", "predicted_label", "confidence"}
    if not rows or not required <= set(rows[0]):
        print("CSV 必须包含: " + ", ".join(sorted(required)))
        return 1

    accepted = [r for r in rows if float(r["confidence"]) >= threshold]
    per_class = {}
    f1s = []
    for label in LABELS:
        tp = sum(r["true_label"] == label and r["predicted_label"] == label for r in accepted)
        fp = sum(r["true_label"] != label and r["predicted_label"] == label for r in accepted)
        fn = sum(r["true_label"] == label and r["predicted_label"] != label for r in accepted)
        precision, recall = div(tp, tp + fp), div(tp, tp + fn)
        f1 = div(2 * precision * recall, precision + recall)
        f1s.append(f1)
        per_class[label] = {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}
    correct = sum(r["true_label"] == r["predicted_label"] for r in accepted)
    result = {
        "threshold": threshold,
        "samples": len(rows),
        "accepted": len(accepted),
        "coverage": round(div(len(accepted), len(rows)), 4),
        "selective_accuracy": round(div(correct, len(accepted)), 4),
        "macro_f1": round(sum(f1s) / len(f1s), 4),
        "per_class": per_class,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
