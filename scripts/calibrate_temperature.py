"""置信度校准：温度缩放（temperature scaling）与 ECE 前后对比。

## 为什么要做

`docs/results.md` 2.2 那张表说明了一件事：把阈值从 0.4 提到 0.8，端到端正确率从 0.722
掉到 0.278 —— 也就是说**置信度不能当风险分数用**。跨域数据上模型会"很自信地判错"，
这时任何阈值都是拍脑袋。

温度缩放是最便宜的一档校准：把 logits 除以一个标量 T（只在验证集上学 T），
不改变预测类别，只改变置信度的含义。它不能提升准确率，但能让"0.8 置信"真的接近 80% 正确。

## 口径

- **T 只在 val 上学**，test 只用来报告 —— 拿 test 学 T 等于用测试集调参。
- ECE 用等宽 10 桶：|acc - conf| 按样本数加权。
- 同时报 NLL，因为温度缩放直接优化的是它，ECE 是结果不是目标。

## 跑法

  python scripts/calibrate_temperature.py --model models/behavior-prs3-native/model.pt
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:  # 让 --help 与"缺依赖"的提示在没有 torch 的机器上也能用
    import torch
except ImportError:  # pragma: no cover
    torch = None


def load_split(root: Path, model_path: Path, torch, transforms, Image, model, size, mean, std):
    """返回 (logits, labels, classes)。logits 是未过 softmax 的原始输出。"""
    grouped: dict[str, list[Path]] = {}
    truth: dict[str, str] = {}
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        for image in sorted(folder.glob("*.jpg")):
            clip = image.stem.rsplit("_", 1)[0]
            grouped.setdefault(clip, []).append(image)
            truth[clip] = folder.name

    transform = transforms.Compose([
        transforms.Resize((size, size)),
        transforms.ToTensor(),
        transforms.Normalize(mean, std),
    ])
    logits, labels = [], []
    for clip in sorted(grouped):
        for image in grouped[clip]:
            with Image.open(image) as raw:
                tensor = transform(raw.convert("RGB")).unsqueeze(0)
            with torch.no_grad():
                out = model(tensor)[0]
            logits.append(out)
            labels.append(truth[clip])
    return torch.stack(logits), labels


def ece(probabilities, labels, classes, bins: int = 10) -> float:
    """等宽桶期望校准误差。"""
    total = len(labels)
    if not total:
        return 0.0
    confidences = probabilities.max(dim=1).values
    predictions = probabilities.argmax(dim=1)
    correct = torch.tensor([classes[int(p)] == label for p, label in zip(predictions, labels)])
    error = 0.0
    for index in range(bins):
        low = index / bins
        high = (index + 1) / bins
        mask = (confidences > low) & (confidences <= high) if index else (confidences <= high)
        count = int(mask.sum())
        if not count:
            continue
        bucket_confidence = float(confidences[mask].mean())
        bucket_accuracy = float(correct[mask].float().mean())
        error += count / total * abs(bucket_accuracy - bucket_confidence)
    return error


def nll(probabilities, labels, classes) -> float:
    index = torch.tensor([classes.index(label) for label in labels])
    return float(-torch.log(probabilities.gather(1, index.unsqueeze(1)).clamp_min(1e-12)).mean())


def accuracy(probabilities, labels, classes) -> float:
    predictions = probabilities.argmax(dim=1)
    hits = sum(1 for p, label in zip(predictions, labels) if classes[int(p)] == label)
    return hits / len(labels) if labels else 0.0


def main() -> int:
    parser = argparse.ArgumentParser(description="温度缩放校准")
    parser.add_argument("--model", default="models/behavior-prs3-native/model.pt")
    parser.add_argument("--train-dir", default="data/behavior/processed/prs3-seq/val",
                        help="学温度用的验证集；**不要**用 test")
    parser.add_argument("--test-dir", default="data/behavior/processed/prs3-seq/test")
    parser.add_argument("--out", default="runs/behavior/calibration.json")
    args = parser.parse_args()

    try:
        from PIL import Image
        from torch import nn
        from torchvision import models, transforms
    except ImportError:
        print("缺少训练依赖，请安装 backend/requirements-train.txt")
        return 2
    if torch is None:
        print("缺少训练依赖，请安装 backend/requirements-train.txt")
        return 2

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from evaluate_behaviors import build_model

    model_file = Path(args.model)
    if not model_file.exists():
        raise SystemExit(
            f"模型不存在：{model_file}\n"
            "先跑 python scripts/fetch_assets.py --base-url <发布地址>，或自己训练（见 models/README.md）。"
        )
    bundle = torch.load(model_file, map_location="cpu", weights_only=True)
    classes = bundle["classes"]
    size = int(bundle.get("input_size", 224))
    mean = bundle.get("mean", [0.485, 0.456, 0.406])
    std = bundle.get("std", [0.229, 0.224, 0.225])
    model = build_model(bundle, nn, models)
    model.load_state_dict(bundle["state_dict"])
    model.eval()

    val_logits, val_labels = load_split(Path(args.train_dir), Path(args.model),
                                        torch, transforms, Image, model, size, mean, std)
    test_logits, test_labels = load_split(Path(args.test_dir), Path(args.model),
                                          torch, transforms, Image, model, size, mean, std)
    if not val_labels or not test_labels:
        print("验证集或测试集没有帧")
        return 1

    # 温度：最小化验证集上的 NLL。log-温度做参数，保证恒正。
    log_temperature = torch.zeros(1, requires_grad=True)
    optimizer = torch.optim.LBFGS([log_temperature], lr=0.1, max_iter=100)
    target = torch.tensor([classes.index(label) for label in val_labels])
    criterion = nn.CrossEntropyLoss()

    def closure():
        optimizer.zero_grad()
        temperature = log_temperature.exp().clamp(0.05, 20.0)
        loss = criterion(val_logits / temperature, target)
        loss.backward()
        return loss

    optimizer.step(closure)
    temperature = float(log_temperature.exp().clamp(0.05, 20.0))

    payload = {"model": args.model, "classes": classes, "temperature": round(temperature, 4),
               "splits": {}}
    for name, logits, labels in (("val", val_logits, val_labels), ("test", test_logits, test_labels)):
        before = torch.softmax(logits, dim=1)
        after = torch.softmax(logits / temperature, dim=1)
        payload["splits"][name] = {
            "n_frames": len(labels),
            "accuracy": round(accuracy(before, labels, classes), 4),
            "ece_before": round(ece(before, labels, classes), 4),
            "ece_after": round(ece(after, labels, classes), 4),
            "nll_before": round(nll(before, labels, classes), 4),
            "nll_after": round(nll(after, labels, classes), 4),
            "mean_confidence_before": round(float(before.max(dim=1).values.mean()), 4),
            "mean_confidence_after": round(float(after.max(dim=1).values.mean()), 4),
        }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"温度 T = {temperature:.3f}（只在 {payload['splits']['val']['n_frames']} 帧验证集上学）")
    for name, row in payload["splits"].items():
        print(f"  {name:<4} 准确率 {row['accuracy']:.3f} · ECE {row['ece_before']:.3f} → "
              f"{row['ece_after']:.3f} · NLL {row['nll_before']:.3f} → {row['nll_after']:.3f} · "
              f"平均置信 {row['mean_confidence_before']:.3f} → {row['mean_confidence_after']:.3f}")
    print(f"明细：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
