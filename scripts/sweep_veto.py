"""扫描"置信度门控 + 食盆否决"的取舍：找一个既压住舔毛误判、又少误伤真进食的点。"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

rows = [json.loads(line) for line in Path(sys.argv[1]).open(encoding="utf-8")]
by_label = defaultdict(list)
for row in rows:
    by_label[row["label"]].append(row)

groom = [r for r in by_label["grooming"] if r["pred"] == "eating"]
eat = [r for r in by_label["eating"] if r["pred"] == "eating"]
rest = [r for r in by_label["resting"] if r["pred"] == "eating"]

print(f"舔毛被判进食: {len(groom)} 帧 | 真进食被判进食: {len(eat)} 帧 | 休息被判进食: {len(rest)} 帧")
print(f"\n{'阈值':>6}{'否决条件':<22}{'舔毛残留':>10}{'真进食保留':>12}{'休息残留':>10}")
print("-" * 62)

def apply(threshold: float, mode: str) -> tuple[int, int, int]:
    def vetoed(row) -> bool:
        if row["bowl"]:
            return False
        if mode == "always":
            return True
        return row["confidence"] < threshold

    g = sum(1 for r in groom if not vetoed(r))
    e = sum(1 for r in eat if not vetoed(r))
    s = sum(1 for r in rest if not vetoed(r))
    return g, e, s


for mode in ("always", "conf"):
    for threshold in (0.0, 0.4, 0.5, 0.55, 0.6, 0.65, 0.7, 0.8, 0.9, 1.1):
        if mode == "always" and threshold > 0:
            continue
        g, e, s = apply(threshold, mode)
        label = "总是否决" if mode == "always" else f"置信度 < {threshold:.2f}"
        print(f"{threshold if mode == 'conf' else '-':>6}{label:<22}"
              f"{g:>8}/{len(groom)}{e:>10}/{len(eat)}{s:>8}/{len(rest)}")
