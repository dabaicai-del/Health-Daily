"""MobileNetV3 迁移学习基线；数据不足时拒绝训练。"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True, help="含 train/val/test 的 ImageFolder 根目录")
    parser.add_argument("--output", type=Path, default=Path("models/behavior"))
    parser.add_argument("--epochs", type=int, default=8)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--min-images-per-class", type=int, default=40)
    parser.add_argument("--no-pretrained", action="store_true", help="仅供无网络程序冒烟")
    args = parser.parse_args()

    try:
        import torch
        from torch import nn
        from torch.utils.data import DataLoader
        from torchvision import datasets, models, transforms
    except ImportError:
        print("缺少训练依赖，请安装 backend/requirements-train.txt")
        return 2

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    labels = ("drinking", "eating", "active", "low_activity", "scratching")
    for split in ("train", "val", "test"):
        if not (args.data / split).exists():
            print(f"缺少目录: {args.data / split}")
            return 1
    counts = {label: len(list((args.data / "train" / label).glob("*.jpg"))) for label in labels}
    if any(counts[label] < args.min_images_per_class for label in labels):
        print("训练集未达到每类最低图片数: " + json.dumps(counts, ensure_ascii=False))
        return 1

    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(224, scale=(0.75, 1.0)), transforms.RandomHorizontalFlip(),
        transforms.ColorJitter(0.15, 0.15, 0.1), transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    eval_tf = transforms.Compose([
        transforms.Resize(256), transforms.CenterCrop(224), transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    train_set = datasets.ImageFolder(args.data / "train", train_tf)
    val_set = datasets.ImageFolder(args.data / "val", eval_tf)
    if set(train_set.classes) != set(labels):
        print(f"类别目录不匹配: {train_set.classes}")
        return 1
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    weights = None if args.no_pretrained else models.MobileNet_V3_Small_Weights.DEFAULT
    model = models.mobilenet_v3_small(weights=weights)
    model.classifier[3] = nn.Linear(model.classifier[3].in_features, len(train_set.classes))
    model.to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=3e-4, weight_decay=1e-4)
    loss_fn = nn.CrossEntropyLoss()
    loaders = {
        "train": DataLoader(train_set, batch_size=args.batch_size, shuffle=True, num_workers=0),
        "val": DataLoader(val_set, batch_size=args.batch_size, shuffle=False, num_workers=0),
    }
    best, best_state = -1.0, None
    history = []
    for epoch in range(args.epochs):
        row = {"epoch": epoch + 1}
        for phase in ("train", "val"):
            model.train(phase == "train")
            correct = total = 0
            for images, targets in loaders[phase]:
                images, targets = images.to(device), targets.to(device)
                optimizer.zero_grad(set_to_none=True)
                with torch.set_grad_enabled(phase == "train"):
                    logits = model(images)
                    loss = loss_fn(logits, targets)
                    if phase == "train":
                        loss.backward(); optimizer.step()
                correct += int((logits.argmax(1) == targets).sum())
                total += len(targets)
            row[f"{phase}_accuracy"] = correct / max(total, 1)
        history.append(row)
        print(json.dumps(row))
        if row["val_accuracy"] > best:
            best, best_state = row["val_accuracy"], {k: v.cpu() for k, v in model.state_dict().items()}
    args.output.mkdir(parents=True, exist_ok=True)
    torch.save({"state_dict": best_state, "classes": train_set.classes, "architecture": "mobilenet_v3_small"}, args.output / "model.pt")
    (args.output / "training.json").write_text(json.dumps({"seed": args.seed, "counts": counts, "history": history}, indent=2), encoding="utf-8")
    print(f"saved: {args.output / 'model.pt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
