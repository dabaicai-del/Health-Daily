"""用训练好的基线对 ImageFolder 目录批量预测，导出统一评估 CSV。

预处理参数（输入尺寸、均值、方差）从模型包里读，不再在脚本里另写一份——
训练和预测各写一套归一化参数是这类脚本最常见的静默错误来源。
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path


def build_model(bundle: dict, models, nn):
    """按模型包里记录的 architecture 重建网络，类别数取 classes 长度。"""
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
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--batch-size", type=int, default=16)
    args = parser.parse_args()

    try:
        import torch
        from torch import nn
        from torch.utils.data import DataLoader
        from torchvision import datasets, models, transforms
    except ImportError:
        print("缺少训练依赖，请安装 backend/requirements-train.txt")
        return 2

    bundle = torch.load(args.model, map_location="cpu", weights_only=True)
    classes = bundle["classes"]
    mean = bundle.get("mean", [0.485, 0.456, 0.406])
    std = bundle.get("std", [0.229, 0.224, 0.225])
    size = int(bundle.get("input_size", 224))
    crop = int(size * 1.14)
    tf = transforms.Compose([
        transforms.Resize(crop), transforms.CenterCrop(size),
        transforms.ToTensor(), transforms.Normalize(mean, std),
    ])

    dataset = datasets.ImageFolder(args.data, tf)
    model = build_model(bundle, models, nn)
    model.load_state_dict(bundle["state_dict"])
    model.eval()

    rows: list[dict[str, str]] = []
    loader = DataLoader(dataset, batch_size=args.batch_size, shuffle=False)
    cursor = 0
    with torch.no_grad():
        for images, targets in loader:
            probs = model(images).softmax(1)
            confidence, predicted = probs.max(1)
            for offset in range(len(targets)):
                path, truth_index = dataset.samples[cursor + offset]
                rows.append({
                    "sample_id": Path(path).stem,
                    "true_label": dataset.classes[int(truth_index)],
                    "predicted_label": classes[int(predicted[offset])],
                    "confidence": f"{float(confidence[offset]):.6f}",
                })
            cursor += len(targets)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=("sample_id", "true_label", "predicted_label", "confidence")
        )
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} predictions to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
