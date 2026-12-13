"""训练片段级时序头（冻结 MobileNetV3 主干 + GRU / 注意力池化）。

用法（两种头各跑一次，再交给 evaluate_behaviors.py 出统一口径的报告）：

  python scripts/train_sequence_model.py --head gru  --data data/behavior/processed/prs3-seq \\
      --out models/behavior-seq-gru
  python scripts/train_sequence_model.py --head attn --data data/behavior/processed/prs3-seq \\
      --out models/behavior-seq-attn

## 为什么先缓存特征

主干冻结 → 每张图的特征只算一次，之后的训练只在 (T, 576) 的张量上做。59 段 × 12 帧
在 GPU 上提特征约半分钟，头部训练几秒收敛一次，才能把「换个头对比」变成随手可做的事。
缓存放 `data/behavior/processed/`（已 gitignore），换主干或换尺寸会自动换文件名。

## 小数据的纪律

- 冻结主干、只训头；不扩数据集、不调采样权重（`behavior-baseline` 已实测小数据上加权是负收益）；
- 早停按**验证集宏 F1**，不看训练损失；
- 帧数不足的片段用最后一帧补齐，不丢样本；
- 训练时给特征加极小高斯噪声做正则（不改变图像分布，也不引入外部分布）。
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

import torch
from torch import nn

sys.path.insert(0, str(Path(__file__).resolve().parent))

import eval_core as core  # noqa: E402
import sequence_model as sm  # noqa: E402


def load_clips(root: Path) -> list[tuple[str, str, list[Path]]]:
    """`<label>/<clip>_<NN>.jpg` → [(clip, label, [帧路径...])]，按帧号排序。"""
    clips: list[tuple[str, str, list[Path]]] = []
    for folder in sorted(path for path in root.iterdir() if path.is_dir()):
        grouped: dict[str, list[Path]] = {}
        for image in sorted(folder.glob("*.jpg")):
            grouped.setdefault(core.clip_of(image.stem), []).append(image)
        for clip, images in sorted(grouped.items()):
            clips.append((clip, folder.name, images))
    return clips


def cached_features(clips, backbone, *, arch: str, size: int, cache: Path, device: str):
    """按片段返回 (T, dim) 特征。有缓存就复用；换主干/尺寸会自动换文件名。"""
    if cache.exists():
        payload = torch.load(cache, map_location="cpu", weights_only=False)
        if payload.get("arch") == arch and payload.get("size") == size \
                and payload.get("clips") == [clip for clip, _, _ in clips]:
            return payload["features"], payload["frames"]
        print(f"[缓存] {cache.name} 与当前数据不匹配，重算")

    from PIL import Image
    from torchvision import transforms

    mean, std = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]
    transform = transforms.Compose([
        transforms.Resize((size, size)),
        transforms.ToTensor(),
        transforms.Normalize(mean, std),
    ])
    frames = min(len(images) for _, _, images in clips)
    features = []
    with torch.no_grad():
        for index, (clip, _, images) in enumerate(clips, 1):
            tensors = [transform(Image.open(image).convert("RGB")) for image in images]
            batch = torch.stack(tensors).to(device)
            feat = backbone(batch)                      # (T, dim)
            # 帧数不齐时用最后一帧补齐，保证能堆成张量
            if feat.shape[0] < frames:
                pad = feat[-1:].repeat(frames - feat.shape[0], 1)
                feat = torch.cat([feat, pad], dim=0)
            features.append(feat[:frames].cpu())
            if index % 20 == 0:
                print(f"[特征] {index}/{len(clips)}")
    stack = torch.stack(features)
    cache.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"arch": arch, "size": size, "frames": frames,
                "clips": [clip for clip, _, _ in clips], "features": stack}, cache)
    return stack, frames


def macro_f1_of(probabilities: torch.Tensor, truths: list[str], classes: list[str]) -> tuple[float, float]:
    """用 eval_core 的口径算（与最终报告同一份代码），返回 (准确率, 宏F1)。"""
    records = []
    for index, truth in enumerate(truths):
        chosen = int(probabilities[index].argmax())
        records.append(core.Record(str(index), truth, classes[chosen],
                                   float(probabilities[index][chosen])))
    summary = core.summarize(records, tuple(classes), resamples=50)
    return summary["accuracy_answered"], summary["macro_f1"]


def evaluate_head(head, features, truths, classes) -> tuple[float, float, torch.Tensor]:
    head.eval()
    with torch.no_grad():
        probabilities = torch.softmax(head(features), dim=1)
    accuracy, f1 = macro_f1_of(probabilities, truths, classes)
    return accuracy, f1, probabilities


def main() -> int:
    parser = argparse.ArgumentParser(description="训练片段级时序头")
    parser.add_argument("--data", default="data/behavior/processed/prs3-seq")
    parser.add_argument("--out", required=True)
    parser.add_argument("--head", choices=("gru", "attn"), default="gru")
    parser.add_argument("--backbone", default="mobilenet_v3_small")
    parser.add_argument("--size", type=int, default=224)
    parser.add_argument("--epochs", type=int, default=300)
    parser.add_argument("--patience", type=int, default=25)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--weight-decay", type=float, default=1e-2)
    parser.add_argument("--hidden", type=int, default=128)
    parser.add_argument("--dropout", type=float, default=0.4)
    parser.add_argument("--feature-noise", type=float, default=0.01)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    torch.manual_seed(args.seed)
    random.seed(args.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"[设备] {device}")

    root = Path(args.data)
    train = load_clips(root / "train")
    val = load_clips(root / "val")
    test = load_clips(root / "test")
    if not train or not val or not test:
        print(f"缺少数据：train={len(train)} val={len(val)} test={len(test)}")
        return 1
    classes = sorted({label for _, label, _ in train})
    print(f"[数据] train={len(train)} val={len(val)} test={len(test)} 类别={classes}")

    backbone = sm.build_backbone(args.backbone, pretrained=True).to(device)
    sm.freeze(backbone)
    cache_base = root / f"features-{args.backbone}-{args.size}"

    def feats(clips, name):
        return cached_features(clips, backbone, arch=args.backbone, size=args.size,
                               cache=Path(str(cache_base) + f"-{name}.pt"), device=device)

    train_x, frames = feats(train, "train")
    val_x, _ = feats(val, "val")
    test_x, _ = feats(test, "test")
    dim = train_x.shape[-1]
    print(f"[特征] dim={dim} frames={frames} train={tuple(train_x.shape)}")

    train_y = torch.tensor([classes.index(label) for _, label, _ in train])
    val_y = torch.tensor([classes.index(label) for _, label, _ in val])
    test_y = torch.tensor([classes.index(label) for _, label, _ in test])
    val_truths = [label for _, label, _ in val]
    test_truths = [label for _, label, _ in test]

    head = sm.make_head(args.head, dim, len(classes), hidden=args.hidden, dropout=args.dropout)
    optimizer = torch.optim.AdamW(head.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    criterion = nn.CrossEntropyLoss()

    best = {"f1": -1.0, "epoch": 0, "state": None}
    history = []
    for epoch in range(1, args.epochs + 1):
        head.train()
        order = torch.randperm(train_x.shape[0])
        total_loss = 0.0
        for start in range(0, len(order), args.batch):
            index = order[start:start + args.batch]
            batch = train_x[index]
            if args.feature_noise > 0:
                batch = batch + torch.randn_like(batch) * args.feature_noise
            optimizer.zero_grad()
            loss = criterion(head(batch), train_y[index])
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item()) * len(index)
        train_loss = total_loss / len(order)

        accuracy, f1, _ = evaluate_head(head, val_x, val_truths, classes)
        history.append({"epoch": epoch, "train_loss": round(train_loss, 4),
                        "val_accuracy": round(accuracy, 4), "val_macro_f1": round(f1, 4)})
        if f1 > best["f1"] + 1e-6:
            best = {"f1": f1, "epoch": epoch, "accuracy": accuracy,
                    "state": {k: v.detach().clone() for k, v in head.state_dict().items()}}
        elif epoch - best["epoch"] >= args.patience:
            print(f"[早停] 第 {epoch} 轮，最优在 {best['epoch']}")
            break
        if epoch % 20 == 0 or epoch == 1:
            print(f"[{epoch:03d}] loss={train_loss:.4f} val_acc={accuracy:.3f} val_macro_f1={f1:.3f}")

    head.load_state_dict(best["state"])
    test_accuracy, test_f1, _ = evaluate_head(head, test_x, test_truths, classes)
    print(f"[测试] 宏F1={test_f1:.4f} 准确率={test_accuracy:.4f}（用第 {best['epoch']} 轮的权重）")

    model = sm.SequenceClassifier(backbone, head, classes)
    sm.save_bundle(Path(args.out) / "model.pt", model, arch=args.backbone, head_kind=args.head,
                   classes=classes, size=args.size,
                   mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225], frames=frames,
                   validation={"best_epoch": best["epoch"], "val_macro_f1": round(best["f1"], 4),
                               "val_accuracy": round(best["accuracy"], 4),
                               "test_macro_f1": round(test_f1, 4),
                               "test_accuracy": round(test_accuracy, 4)})
    (Path(args.out) / "training.json").write_text(json.dumps({
        "head": args.head, "backbone": args.backbone, "size": args.size,
        "frames": frames, "classes": classes,
        "counts": {"train": len(train), "val": len(val), "test": len(test)},
        "args": vars(args), "history": history,
        "best_epoch": best["epoch"],
        "val": {"accuracy": round(best["accuracy"], 4), "macro_f1": round(best["f1"], 4)},
        "test": {"accuracy": round(test_accuracy, 4), "macro_f1": round(test_f1, 4)},
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[完成] {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
