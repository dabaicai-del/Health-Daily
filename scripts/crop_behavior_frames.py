"""先定位主体、再裁剪：把「宠物只占画面一小块」这个前提变成可量化的事实。

为什么要有这一步：
  产品机位是固定吸顶/桌面摄像头，猫常常只占画面一小块；而分类器的输入是把
  整帧压到 224×224，等于把主体进一步稀释。先检测出主体、裁到身上再分类，
  是这条链路最可能提分的一环，而且不需要任何新数据集就能验证。

检测器：torchvision 的 FasterRCNN-MobileNetV3-Large-320-FPN（COCO 预训练）。
  COCO 自带 `cat`/`dog` 两个类，与公开集（犬）和产品（猫）都直接对应。
  只在 CPU/GPU 本地跑，不联网上传任何画面。

裁剪策略：取置信度最高的 cat/dog 框，按 margin 向四周扩边，扩成正方形再缩放，
  避免把身体拉变形；框贴边时整体平移而非截断。

用法：
  python scripts/crop_behavior_frames.py --source data/behavior/processed/prs3 \\
      --output data/behavior/processed/prs3-crop --size 256 --margin 0.12
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

SUBJECT_CLASSES = {"cat", "dog"}
SPLITS = ("train", "val", "test")


def square_crop(box: tuple[float, float, float, float], width: int, height: int, margin: float):
    """把检测框扩成正方形并夹在画面内；返回整数像素框。"""
    left, top, right, bottom = box
    box_w, box_h = right - left, bottom - top
    side = max(box_w, box_h) * (1 + 2 * margin)
    side = min(side, min(width, height))
    center_x, center_y = (left + right) / 2, (top + bottom) / 2
    left = center_x - side / 2
    top = center_y - side / 2
    # 贴边时平移而不是截断，保证边长不变、主体不被切
    left = max(0.0, min(left, width - side))
    top = max(0.0, min(top, height - side))
    return (int(round(left)), int(round(top)), int(round(left + side)), int(round(top + side)))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path("data/behavior/processed/prs3"))
    parser.add_argument("--output", type=Path, default=Path("data/behavior/processed/prs3-crop"))
    parser.add_argument("--size", type=int, default=256, help="裁剪后保存边长；训练时仍会再缩放")
    parser.add_argument("--margin", type=float, default=0.12, help="框四周留白比例")
    parser.add_argument("--score", type=float, default=0.5, help="检测置信度下限")
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--limit", type=int, default=0, help="仅处理前 N 张，用于快速试跑")
    args = parser.parse_args()

    try:
        import torch
        from PIL import Image
        from torchvision.models.detection import (
            FasterRCNN_MobileNet_V3_Large_320_FPN_Weights,
            fasterrcnn_mobilenet_v3_large_320_fpn,
        )
        from torchvision.transforms import functional as TF
    except ImportError:
        print("缺少训练依赖，请安装 backend/requirements-train.txt")
        return 2

    weights = FasterRCNN_MobileNet_V3_Large_320_FPN_Weights.COCO_V1
    categories = weights.meta["categories"]
    subject_ids = {index for index, name in enumerate(categories) if name in SUBJECT_CLASSES}

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    detector = fasterrcnn_mobilenet_v3_large_320_fpn(weights=weights).to(device).eval()
    print(f"检测器就绪 · {device} · 主体类 {sorted(SUBJECT_CLASSES)}")

    images: list[tuple[Path, Path]] = []
    for split in SPLITS:
        for folder in sorted(p for p in (args.source / split).iterdir() if p.is_dir()):
            for image in sorted(folder.glob("*.jpg")):
                images.append((image, args.output / split / folder.name / image.name))
    if args.limit:
        images = images[: args.limit]
    if not images:
        print(f"{args.source} 下没有找到帧")
        return 1
    print(f"待处理 {len(images)} 帧 → {args.output}")

    records = []
    fallback = 0
    ratios_before: list[float] = []
    ratios_after: list[float] = []
    with torch.no_grad():
        for start in range(0, len(images), args.batch):
            chunk = images[start:start + args.batch]
            tensors, sizes = [], []
            for source, _ in chunk:
                picture = Image.open(source).convert("RGB")
                sizes.append(picture.size)
                tensors.append(TF.pil_to_tensor(picture).float().div(255))
            outputs = detector([tensor.to(device) for tensor in tensors])
            for (source, destination), output, (width, height) in zip(chunk, outputs, sizes):
                scores = output["scores"].detach().cpu()
                labels = output["labels"].detach().cpu()
                boxes = output["boxes"].detach().cpu()
                keep = torch.tensor([int(label) in subject_ids for label in labels.tolist()], dtype=torch.bool) if len(labels) else torch.zeros(0, dtype=torch.bool)
                keep &= scores >= args.score
                picture = Image.open(source).convert("RGB")
                if keep.any():
                    best = boxes[keep][int(scores[keep].argmax())].tolist()
                    detected = True
                else:
                    # 没检到就用整幅画面，并如实记下来：这些样本的裁剪不成立
                    best = [0.0, 0.0, float(width), float(height)]
                    detected = False
                    fallback += 1
                crop = square_crop(tuple(best), width, height, args.margin)
                ratios_before.append(((best[2] - best[0]) * (best[3] - best[1])) / (width * height))
                ratios_after.append(((crop[2] - crop[0]) * (crop[3] - crop[1])) / (width * height))
                destination.parent.mkdir(parents=True, exist_ok=True)
                picture.crop(crop).resize((args.size, args.size), Image.BICUBIC).save(destination, quality=92)
                records.append({
                    "file": str(destination.relative_to(args.output)),
                    "detected": detected,
                    "box": [round(value, 1) for value in best],
                    "crop": list(crop),
                    "source_size": [width, height],
                })
            done = min(start + args.batch, len(images))
            if done % 80 < args.batch:
                print(f"  {done}/{len(images)}")

    payload = {
        "source": str(args.source),
        "output": str(args.output),
        "size": args.size,
        "margin": args.margin,
        "score_threshold": args.score,
        "frames": len(records),
        "detected": len(records) - fallback,
        "fallback_frames": fallback,
        "detection_rate": round((len(records) - fallback) / max(len(records), 1), 4),
        "box_area_ratio": {
            "_note": "检测框面积 / 原画面面积；越小说明主体在画面里占比越低",
            "median": round(statistics.median(ratios_before), 4),
            "p10": round(statistics.quantiles(ratios_before, n=10)[0], 4) if len(ratios_before) > 9 else None,
            "p90": round(statistics.quantiles(ratios_before, n=10)[-1], 4) if len(ratios_before) > 9 else None,
        },
        "crop_area_ratio": {"median": round(statistics.median(ratios_after), 4)},
        "effective_side_px": {
            "_note": "把主体按原画面比例折算到 224 输入时占多少像素，这是分类器真正看到的分辨率",
            "median": round(statistics.median([(ratio ** 0.5) * 224 for ratio in ratios_before]), 1),
            "p10": round(statistics.quantiles([(ratio ** 0.5) * 224 for ratio in ratios_before], n=10)[0], 1) if len(ratios_before) > 9 else None,
        },
        "records": records,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "crop_report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"检测率 {payload['detection_rate']:.3f} · 兜底整帧 {fallback} 张")
    print(f"主体框占画面中位数 {payload['box_area_ratio']['median']:.3f} "
          f"(p10 {payload['box_area_ratio']['p10']}, p90 {payload['box_area_ratio']['p90']})")
    print(f"折算到 224 输入时主体边长中位数 {payload['effective_side_px']['median']} px")
    print(f"报告：{args.output / 'crop_report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
