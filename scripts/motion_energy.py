"""逐帧差分能量：在检测框内算相邻帧的平均绝对差，看舔毛（持续小幅动）与进食（几乎不动）能否分开。"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

root = Path(sys.argv[1])
report = json.loads((root / "crop_report.json").read_text(encoding="utf-8"))

by_clip: dict[str, list[tuple[str, list[float]]]] = defaultdict(list)
for record in report["records"]:
    if not record.get("detected") or not record.get("box"):
        continue
    parts = Path(record["file"]).parts
    by_clip["/".join(parts[:-1])].append((parts[-1], record["box"]))

print(f"{'片段':<28}{'帧数':>5}{'差分能量':>10}{'能量std':>9}{'高分位':>9}")
for clip, frames in sorted(by_clip.items()):
    frames.sort(key=lambda item: item[0])
    energies = []
    previous = None
    for name, (x1, y1, x2, y2) in frames:
        path = root / clip / name
        if not path.exists():
            continue
        image = Image.open(path).convert("L")
        box = tuple(int(v) for v in (x1, y1, x2, y2))
        crop = image.crop(box).resize((96, 96))
        array = np.asarray(crop, dtype=np.float32) / 255.0
        if previous is not None:
            energies.append(float(np.abs(array - previous).mean()))
        previous = array
    if not energies:
        continue
    print(f"{clip:<28}{len(energies) + 1:>5}{np.mean(energies):>10.4f}"
          f"{np.std(energies):>9.4f}{np.percentile(energies, 90):>9.4f}")
