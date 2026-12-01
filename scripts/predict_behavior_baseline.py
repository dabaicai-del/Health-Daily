"""用训练基线预测 ImageFolder 测试集并导出统一评估 CSV。"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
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
    tf = transforms.Compose([transforms.Resize(256), transforms.CenterCrop(224), transforms.ToTensor(), transforms.Normalize([0.485,0.456,0.406],[0.229,0.224,0.225])])
    dataset = datasets.ImageFolder(args.data, tf)
    model = models.mobilenet_v3_small(weights=None)
    model.classifier[3] = nn.Linear(model.classifier[3].in_features, len(classes))
    model.load_state_dict(bundle["state_dict"]); model.eval()
    rows = []
    with torch.no_grad():
        for index, (images, targets) in enumerate(DataLoader(dataset, batch_size=16, shuffle=False)):
            probs = model(images).softmax(1)
            confidence, predicted = probs.max(1)
            offset = index * 16
            for j in range(len(targets)):
                path, _ = dataset.samples[offset + j]
                rows.append({"sample_id": Path(path).stem, "true_label": dataset.classes[int(targets[j])], "predicted_label": classes[int(predicted[j])], "confidence": f"{float(confidence[j]):.6f}"})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("sample_id","true_label","predicted_label","confidence")); writer.writeheader(); writer.writerows(rows)
    print(f"wrote {len(rows)} predictions to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
