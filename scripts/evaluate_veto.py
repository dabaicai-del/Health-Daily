"""食盆否决的可复现评测：对每个片段同时跑"猫行为模型"与"碗检测"，比较否决前后。

用法：
    python scripts/evaluate_veto.py <clips_root> [--report out.csv] [--fps 2] [--bowl-every 3]

<clips_root>/<label>/<clip>.mp4，label 是 active/eating/grooming/resting/none 之一。
输出每个片段一行：帧数、模型预测分布、有碗比例、否决后分布。

只做后处理规则，不重新训练：
  预测为 eating 且该帧检测不到碗 → 改判 none（"没在吃"）。
"""
from __future__ import annotations

import argparse
import csv
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import torch
from PIL import Image
from torchvision.models.detection import (
    fasterrcnn_mobilenet_v3_large_320_fpn,
    FasterRCNN_MobileNet_V3_Large_320_FPN_Weights,
)
from torchvision.transforms import functional as TF

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

FFMPEG = ROOT / "desktop" / "node_modules" / "@ffmpeg-installer" / "win32-x64" / "ffmpeg.exe"
BOWL_IDS = {"bowl", "cup"}
CAT_IDS = {"cat", "dog"}


def extract(video: Path, target: Path, fps: float, seconds: float) -> list[Path]:
    target.mkdir(parents=True, exist_ok=True)
    if not any(target.glob("*.jpg")):
        subprocess.run(
            [str(FFMPEG), "-hide_banner", "-loglevel", "error", "-t", str(seconds),
             "-i", str(video), "-vf", f"fps={fps}", "-q:v", "3", str(target / "%03d.jpg")],
            capture_output=True,
        )
    return sorted(target.glob("*.jpg"))


def predict_behaviors(model, classes, frames: list[Path]) -> Counter:
    counts: Counter = Counter()
    for frame in frames:
        image = Image.open(frame).convert("RGB")
        tensor = TF.pil_to_tensor(image).float() / 255.0
        tensor = TF.resize(tensor, [224])
        tensor = TF.center_crop(tensor, [224, 224])
        tensor = TF.normalize(tensor, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
        with torch.no_grad():
            logits = model(tensor.unsqueeze(0))
        counts[classes[int(logits.argmax(1))]] += 1
    return counts


def has_bowl(detector, names, frame: Path) -> bool:
    image = Image.open(frame).convert("RGB")
    tensor = TF.pil_to_tensor(image).float() / 255.0
    with torch.no_grad():
        output = detector([tensor])[0]
    return any(names[label] in BOWL_IDS for label in output["labels"].tolist())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("clips_root", type=Path)
    parser.add_argument("--report", type=Path, default=Path("veto-report.csv"))
    parser.add_argument("--model", type=Path, default=ROOT / "models" / "behavior-cat4-cpu" / "model.pt")
    parser.add_argument("--fps", type=float, default=2.0)
    parser.add_argument("--seconds", type=float, default=8.0)
    parser.add_argument("--bowl-every", type=int, default=3)
    parser.add_argument("--dump", type=Path, default=None,
                        help="把逐帧记录写成 jsonl，供离线扫描阈值用")
    args = parser.parse_args()

    bundle = torch.load(args.model, map_location="cpu", weights_only=False)
    classes = bundle["classes"]
    model = build(bundle)
    model.load_state_dict(bundle["state_dict"])
    model.eval()

    weights = FasterRCNN_MobileNet_V3_Large_320_FPN_Weights.DEFAULT
    names = weights.meta["categories"]
    detector = fasterrcnn_mobilenet_v3_large_320_fpn(weights=weights).eval()

    rows = []
    records: list[dict] = []
    with tempfile.TemporaryDirectory() as tmp:
        for label_dir in sorted(p for p in args.clips_root.iterdir() if p.is_dir()):
            for video in sorted(label_dir.glob("*.mp4")):
                frames = extract(video, Path(tmp) / label_dir.name / video.stem, args.fps, args.seconds)
                if not frames:
                    continue
                before = predict_behaviors(model, classes, frames)
                sampled = frames[:: args.bowl_every]
                bowl_flags = [has_bowl(detector, names, frame) for frame in sampled]
                bowl_rate = sum(bowl_flags) / max(1, len(bowl_flags))
                # 否决：逐帧用"最近的采样帧"判断有没有碗；同时记下置信度，供阈值扫描
                after: Counter = Counter()
                for index, frame in enumerate(frames):
                    prediction = None
                    image = Image.open(frame).convert("RGB")
                    tensor = TF.normalize(
                        TF.center_crop(TF.resize(TF.pil_to_tensor(image).float() / 255.0, [224]), [224, 224]),
                        [0.485, 0.456, 0.406], [0.229, 0.224, 0.225],
                    )
                    with torch.no_grad():
                        logits = model(tensor.unsqueeze(0))
                        probabilities = torch.softmax(logits, dim=1)[0]
                        best = int(probabilities.argmax())
                        prediction = classes[best]
                        confidence = float(probabilities[best])
                    bucket = min(index // args.bowl_every, len(bowl_flags) - 1)
                    records.append({
                        "clip": video.stem,
                        "label": label_dir.name,
                        "pred": prediction,
                        "confidence": round(confidence, 4),
                        "bowl": bool(bowl_flags[bucket]),
                    })
                    if prediction == "eating" and not bowl_flags[bucket]:
                        prediction = "none"
                    after[prediction] += 1
                rows.append({
                    "clip": video.stem,
                    "label": label_dir.name,
                    "frames": len(frames),
                    "before": dict(before),
                    "bowl_rate": round(bowl_rate, 3),
                    "after": dict(after),
                })
                print(f"{label_dir.name:<9} {video.stem:<28} 帧{len(frames):>3} "
                      f"碗{bowl_rate:>5.2f} 前{dict(before)} 后{dict(after)}")

    with args.report.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["clip", "label", "frames", "before", "bowl_rate", "after"])
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "before": "|".join(f"{k}:{v}" for k, v in row["before"].items()),
                             "after": "|".join(f"{k}:{v}" for k, v in row["after"].items())})
    print(f"\n写出 {args.report}（{len(rows)} 段）")
    if args.dump:
        import json

        with args.dump.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(f"逐帧记录 {len(records)} 行 → {args.dump}")
    return 0


def build(bundle):
    import torch.nn as nn
    from torchvision import models

    architecture = bundle.get("architecture", "mobilenet_v3_small")
    classes = bundle["classes"]
    model = models.get_model(architecture, weights=None)
    if architecture.startswith("mobilenet_v3"):
        model.classifier[3] = nn.Linear(model.classifier[3].in_features, len(classes))
    return model


if __name__ == "__main__":
    raise SystemExit(main())
