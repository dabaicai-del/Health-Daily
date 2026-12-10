"""MobileNetV3 迁移学习基线：训练 + 验证 + 独立测试集评估。

与早期版本的区别（都是踩过的坑）：

1. 类别不再写死成五类。类别列表从 `train/` 的子目录推断，也可用 `--labels` 显式指定；
   公开数据往往只能支撑「活动 / 休息 / 进食饮水 / 其他」这类粗类，硬套五类会让脚本
   在第一步就退出。
2. 修掉了计数只 glob `label/*.jpg` 的问题。prepare 现在产出两层目录，计数与训练一致。
3. 训练结束会在 test 集上算一次完整指标：总体准确率、宏平均 F1、每类 precision/recall、
   混淆矩阵，并落到 `test_metrics.json`。只有 val 曲线、没有 test 数字的"基线"是不能引用的。
4. 类别不平衡时按频次反比加权；小数据下默认冻结主干、只训分类头，减少过拟合。
5. 可复现性：固定 python/ torch / cudnn 种子，记录 git 版本与超参到 `training.json`。
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
from pathlib import Path


def git_rev() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False
        ).stdout.strip() or "unknown"
    except OSError:
        return "unknown"


def image_count(directory: Path) -> int:
    return sum(1 for _ in directory.glob("*.jpg")) + sum(1 for _ in directory.glob("*.png"))


def evaluate(model, loader, device, class_names: list[str]) -> dict:
    """在给定数据集上算准确率、宏 F1、每类指标与混淆矩阵。"""
    import torch

    size = len(class_names)
    confusion = [[0] * size for _ in range(size)]
    model.eval()
    total = correct = 0
    with torch.no_grad():
        for images, targets in loader:
            images, targets = images.to(device), targets.to(device)
            predicted = model(images).argmax(1)
            correct += int((predicted == targets).sum())
            total += len(targets)
            for truth, guess in zip(targets.tolist(), predicted.tolist()):
                confusion[truth][guess] += 1

    per_class = []
    for index, name in enumerate(class_names):
        tp = confusion[index][index]
        support = sum(confusion[index])
        predicted_positive = sum(row[index] for row in confusion)
        precision = tp / predicted_positive if predicted_positive else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class.append({
            "label": name, "support": support, "precision": round(precision, 4),
            "recall": round(recall, 4), "f1": round(f1, 4),
        })
    scored = [row["f1"] for row in per_class if row["support"] > 0]
    return {
        "samples": total,
        "accuracy": round(correct / max(total, 1), 4),
        "macro_f1": round(sum(scored) / len(scored), 4) if scored else 0.0,
        "per_class": per_class,
        "confusion": confusion,
        "labels": class_names,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True, help="含 train/val/test 的 ImageFolder 根目录")
    parser.add_argument("--output", type=Path, default=Path("models/behavior"))
    parser.add_argument("--labels", nargs="*", help="显式指定类别；缺省从 train 目录推断")
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--arch", default="mobilenet_v3_small",
                        choices=("mobilenet_v3_small", "mobilenet_v3_large", "resnet18"))
    parser.add_argument("--input-size", type=int, default=224)
    parser.add_argument("--min-images-per-class", type=int, default=20)
    parser.add_argument("--freeze-backbone", action="store_true", help="只训分类头，小数据推荐")
    parser.add_argument("--no-class-weight", action="store_true", help="关闭类别反比加权")
    parser.add_argument("--aug-scale-min", type=float, default=0.6,
                        help="随机裁剪的最小面积比例；已裁到主体的数据可调大到 0.85 附近")
    parser.add_argument("--no-pretrained", action="store_true", help="仅供无网络程序冒烟")
    args = parser.parse_args()

    try:
        import numpy as np
        import torch
        from torch import nn
        from torch.utils.data import DataLoader
        from torchvision import datasets, models, transforms
    except ImportError:
        print("缺少训练依赖，请安装 backend/requirements-train.txt")
        return 2

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.cuda.manual_seed_all(args.seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False

    for split in ("train", "val", "test"):
        if not (args.data / split).exists():
            print(f"缺少目录: {args.data / split}")
            return 1

    discovered = sorted(p.name for p in (args.data / "train").iterdir() if p.is_dir())
    if not discovered:
        print("train 目录下没有任何类别子目录")
        return 1
    class_names = args.labels or discovered
    # 顺序可以自定义，但名字必须与目录一一对应，否则后面的计数与权重都会错位
    if set(class_names) != set(discovered):
        print(f"--labels 与 train 目录不一致: {class_names} vs {discovered}")
        return 1
    counts = {name: image_count(args.data / "train" / name) for name in class_names}
    missing = {k: v for k, v in counts.items() if v < args.min_images_per_class}
    if missing:
        print("训练集未达到每类最低图片数: " + json.dumps(missing, ensure_ascii=False)
              + f"（阈值 {args.min_images_per_class}，可用 --min-images-per-class 调整）")
        return 1

    mean, std = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]
    size = args.input_size
    # 家庭摄像头画面里宠物经常不在正中，CenterCrop 会把主体裁掉。
    # 训练用随机裁剪看全图、评估用整图缩放，两边的可见范围才一致。
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(size, scale=(args.aug_scale_min, 1.0), ratio=(0.75, 1.33)),
        transforms.RandomHorizontalFlip(),
        transforms.ColorJitter(0.2, 0.2, 0.15, 0.05),
        transforms.ToTensor(), transforms.Normalize(mean, std),
    ])
    eval_tf = transforms.Compose([
        transforms.Resize((size, size)),
        transforms.ToTensor(), transforms.Normalize(mean, std),
    ])
    train_set = datasets.ImageFolder(args.data / "train", train_tf)
    val_set = datasets.ImageFolder(args.data / "val", eval_tf)
    test_set = datasets.ImageFolder(args.data / "test", eval_tf)
    for name, dataset in (("train", train_set), ("val", val_set), ("test", test_set)):
        if set(dataset.classes) != set(class_names):
            print(f"{name} 的类别目录与 train 不一致: {dataset.classes}")
            return 1

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    # 只有 small 一个主干时，画面里宠物占比很小的样本（如远距离趴卧）几乎无法分辨，
    # 这里放开主干与输入尺寸，按数据量和显存做取舍。
    backbones = {
        "mobilenet_v3_small": (models.mobilenet_v3_small, models.MobileNet_V3_Small_Weights.DEFAULT),
        "mobilenet_v3_large": (models.mobilenet_v3_large, models.MobileNet_V3_Large_Weights.DEFAULT),
        "resnet18": (models.resnet18, models.ResNet18_Weights.DEFAULT),
    }
    builder, pretrained_weights = backbones[args.arch]
    weights = None if args.no_pretrained else pretrained_weights
    model = builder(weights=weights)
    if args.arch.startswith("mobilenet"):
        in_features = model.classifier[3].in_features
        model.classifier[3] = nn.Linear(in_features, len(class_names))
        feature_block = model.features
    else:
        in_features = model.fc.in_features
        model.fc = nn.Linear(in_features, len(class_names))
        feature_block = nn.Sequential(model.conv1, model.bn1, model.layer1, model.layer2, model.layer3, model.layer4)
    if args.freeze_backbone:
        for parameter in feature_block.parameters():
            parameter.requires_grad = False
    model.to(device)

    loaders = {
        "train": DataLoader(train_set, batch_size=args.batch_size, shuffle=True, num_workers=0),
        "val": DataLoader(val_set, batch_size=args.batch_size, shuffle=False, num_workers=0),
        "test": DataLoader(test_set, batch_size=args.batch_size, shuffle=False, num_workers=0),
    }

    # 类别不平衡时按频次反比加权；权重顺序必须与 ImageFolder 的类别顺序对齐，
    # 因为 CrossEntropyLoss 的目标是 ImageFolder 给出的整数下标。
    # 小数据上加权会把多数类压得太狠，所以留了 --no-class-weight 便于对比取证。
    weight_tensor = torch.tensor(
        [float(counts[name]) for name in train_set.classes], dtype=torch.float32
    )
    if args.no_class_weight:
        loss_fn = nn.CrossEntropyLoss()
    else:
        balanced = weight_tensor.sum() / (weight_tensor * len(weight_tensor))
        loss_fn = nn.CrossEntropyLoss(weight=balanced.to(device))
    trainable = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=args.lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, args.epochs))

    best, best_state, history = -1.0, None, []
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
                        loss.backward()
                        optimizer.step()
                correct += int((logits.argmax(1) == targets).sum())
                total += len(targets)
            row[f"{phase}_accuracy"] = round(correct / max(total, 1), 4)
        scheduler.step()
        history.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        if row["val_accuracy"] > best:
            best = row["val_accuracy"]
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)

    args.output.mkdir(parents=True, exist_ok=True)
    torch.save({
        "state_dict": model.state_dict(),
        "classes": train_set.classes,
        "architecture": args.arch,
        "input_size": size,
        "mean": mean,
        "std": std,
    }, args.output / "model.pt")

    test_metrics = evaluate(model, loaders["test"], device, train_set.classes)
    (args.output / "test_metrics.json").write_text(
        json.dumps(test_metrics, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (args.output / "training.json").write_text(json.dumps({
        "git": git_rev(),
        "seed": args.seed,
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "lr": args.lr,
        "freeze_backbone": args.freeze_backbone,
        "pretrained": not args.no_pretrained,
        "architecture": args.arch,
        "input_size": size,
        "classes": train_set.classes,
        "counts": {name: image_count(args.data / "train" / name) for name in train_set.classes},
        "best_val_accuracy": best,
        "history": history,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\ntest 集 {test_metrics['samples']} 张 · 准确率 {test_metrics['accuracy']:.4f}"
          f" · 宏 F1 {test_metrics['macro_f1']:.4f}")
    for item in test_metrics["per_class"]:
        print(f"  {item['label']:<16} 支持 {item['support']:>4} "
              f"P {item['precision']:.3f} R {item['recall']:.3f} F1 {item['f1']:.3f}")
    print("混淆矩阵（行=真值，列=预测）: " + json.dumps(test_metrics["confusion"]))
    print(f"saved: {args.output / 'model.pt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
