"""食盆否决：用 COCO 检测器找 bowl/cup，看"画面里有没有碗"能否区分进食与舔毛。

思路：模型把舔毛判成进食，是因为"低头"这个线索。但进食必然有容器，
舔毛必然没有。所以不做新模型，只在输出上加一条**否决规则**：
检测到碗且动物框与碗足够近 → 保留 eating；没有碗 → 把 eating 撤回到 grooming/unknown。

跑法：python scripts/bowl_veto.py <frames_root>
frames_root 下每个子目录是一段视频的帧（8 fps）。
"""
from __future__ import annotations

import sys
from pathlib import Path

import torch
from PIL import Image
from torchvision.models.detection import (
    fasterrcnn_mobilenet_v3_large_320_fpn,
    FasterRCNN_MobileNet_V3_Large_320_FPN_Weights,
)
from torchvision.transforms import functional as TF

BOWL_IDS = {"bowl", "cup", "dining table"}
CAT_IDS = {"cat", "dog"}


def iou(a, b) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    area_a = (ax2 - ax1) * (ay2 - ay1)
    area_b = (bx2 - bx1) * (by2 - by1)
    return inter / max(1e-6, area_a + area_b - inter)


def main() -> int:
    root = Path(sys.argv[1])
    weights = FasterRCNN_MobileNet_V3_Large_320_FPN_Weights.DEFAULT
    names = weights.meta["categories"]
    model = fasterrcnn_mobilenet_v3_large_320_fpn(weights=weights).eval()

    print(f"{'片段':<24}{'帧':>4}{'有碗帧':>7}{'有猫帧':>7}{'碗猫同框':>8}")
    for clip in sorted(path for path in root.iterdir() if path.is_dir()):
        frames = sorted(clip.glob("*.jpg"))
        if not frames:
            continue
        bowl = cat = together = 0
        for frame in frames:
            image = Image.open(frame).convert("RGB")
            tensor = TF.pil_to_tensor(image).float() / 255.0
            with torch.no_grad():
                output = model([tensor])[0]
            boxes, labels = output["boxes"].tolist(), output["labels"].tolist()
            cat_boxes = [box for box, label in zip(boxes, labels) if names[label] in CAT_IDS]
            bowl_boxes = [box for box, label in zip(boxes, labels) if names[label] in BOWL_IDS]
            if bowl_boxes:
                bowl += 1
            if cat_boxes:
                cat += 1
            if cat_boxes and bowl_boxes:
                if any(iou(c, b) > 0.0 for c in cat_boxes for b in bowl_boxes):
                    together += 1
        print(f"{clip.name:<24}{len(frames):>4}{bowl:>7}{cat:>7}{together:>8}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
