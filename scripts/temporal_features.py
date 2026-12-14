"""从检测框序列里算时序特征，比较"舔毛"与"进食"。

为什么用检测框而不是像素：框的顶边就是头/肩附近，猫低头时它会下移；
舔毛是**小幅高频往复**，进食是**持续低头**。这两个差别在 8 fps 的框轨迹里能看出来，
在 2 fps 的采样里会被抹平（所以前面 2 fps 的评测看不到它）。
"""
from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path

report = Path(sys.argv[1])
data = json.loads(report.read_text(encoding="utf-8"))

by_clip: dict[str, list[tuple[str, list[float]]]] = defaultdict(list)
for record in data["records"]:
    if not record.get("detected") or not record.get("box"):
        continue
    parts = Path(record["file"]).parts
    clip = "/".join(parts[:-1]) or "unknown"
    by_clip[clip].append((parts[-1], record["box"]))


def features(frames: list[tuple[str, list[float]]]) -> dict[str, float]:
    frames.sort(key=lambda item: item[0])
    tops: list[float] = []
    heights: list[float] = []
    for _name, (x1, y1, x2, y2) in frames:
        height = max(1.0, y2 - y1)
        heights.append(height)
        # 框顶边归一化到框高：抵消远近变化
        tops.append(y1 / height)
    if len(tops) < 4:
        return {}
    diffs = [b - a for a, b in zip(tops, tops[1:])]
    # 过零率：方向变化次数 / 采样数 —— 舔毛的往复会让它明显更高
    signs = [1 if d > 0 else (-1 if d < 0 else 0) for d in diffs]
    flips = sum(1 for a, b in zip(signs, signs[1:]) if a and b and a != b)
    mean = sum(tops) / len(tops)
    variance = sum((t - mean) ** 2 for t in tops) / len(tops)
    return {
        "frames": float(len(tops)),
        "zcr": round(flips / max(1, len(diffs)), 3),
        "std": round(math.sqrt(variance), 4),
        "mean": round(mean, 4),
        "motion": round(sum(abs(d) for d in diffs) / len(diffs), 4),
    }


print(f"{'片段':<28}{'帧数':>5}{'过零率':>8}{'std':>8}{'mean':>8}{'motion':>8}")
rows = {}
for clip, frames in sorted(by_clip.items()):
    stats = features(frames)
    if not stats:
        continue
    rows[clip] = stats
    print(f"{clip:<28}{int(stats['frames']):>5}{stats['zcr']:>8}{stats['std']:>8}"
          f"{stats['mean']:>8}{stats['motion']:>8}")

if rows:
    grooming = [s["zcr"] for c, s in rows.items() if "grooming" in c]
    eating = [s["zcr"] for c, s in rows.items() if "eating" in c]
    print()
    if grooming:
        print(f"舔毛 过零率: {grooming}  均值 {sum(grooming)/len(grooming):.3f}")
    if eating:
        print(f"进食 过零率: {eating}  均值 {sum(eating)/len(eating):.3f}")
