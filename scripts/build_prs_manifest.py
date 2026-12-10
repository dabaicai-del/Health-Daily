"""把 PRS Group 28 上游清单转成本项目的行为数据 manifest。

两件事值得注意：

1. **标签只映射到公开数据能支撑的粒度。** 上游 `eating_drinking` 本来就不区分进食与
   饮水，`lying_sleeping` 也不是产品按时间窗定义的 `low_activity`。硬拆只会得到一张
   看起来很漂亮、实际不可信的混淆矩阵，所以这里映射成 `active / resting /
   eating_drinking / other` 四个粗类。
2. **group_id 用 dog_id。** 同一只犬的片段分散在多个源视频里，按源视频分组会让同犬
   泄漏到训练与测试两侧；按 dog_id 分组才能真正隔离个体。

`reviewed` 一律写 false：标签来自上游标注，本项目没有逐段人工复核。
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path

# 上游标签 -> 本项目粗类
LABEL_MAP = {
    "walking_run": "active",
    "lying_sleeping": "resting",
    "eating_drinking": "eating_drinking",
    "standing": "other",
    "sitting": "other",
    "playing_alone": "other",
}

SOURCE_URL = "https://huggingface.co/datasets/melodyyyyy123/PRS-Group28-data"
LICENSE = "CC-BY-4.0"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--clips", default="data/behavior/raw/prs-group28/dog_behavior_clips.csv",
        help="上游清单（含 clip_id / dog_id / behavior_label / valid）",
    )
    parser.add_argument("--output", default="data/behavior/manifest.prs.csv")
    parser.add_argument(
        "--video-dir", default="raw/prs-group28/all-clips",
        help="视频相对数据集根目录的路径，写入 path 列",
    )
    parser.add_argument("--include-invalid", action="store_true", help="连 valid=0 一起收进来")
    args = parser.parse_args()

    clips = Path(args.clips)
    if not clips.exists():
        print(f"找不到上游清单: {clips}")
        return 2
    with clips.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    fields = ["sample_id", "path", "label", "group_id", "species", "source_url", "license", "reviewed"]
    kept: list[dict[str, str]] = []
    skipped_label = 0
    for row in rows:
        if not args.include_invalid and row.get("valid", "1") != "1":
            continue
        label = LABEL_MAP.get(row["behavior_label"].strip())
        if label is None:
            skipped_label += 1
            continue
        kept.append({
            "sample_id": row["clip_id"].strip(),
            "path": f"{args.video_dir}/{row['clip_id'].strip()}.mp4",
            "label": label,
            "group_id": f"dog_{row['dog_id'].strip()}",
            "species": "dog",
            "source_url": SOURCE_URL,
            "license": LICENSE,
            "reviewed": "false",
        })

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(kept)

    counts = Counter(row["label"] for row in kept)
    groups = {row["label"]: len({k["group_id"] for k in kept if k["label"] == row["label"]}) for row in kept}
    print(f"写出 {output}：{len(kept)} 条，{len({r['group_id'] for r in kept})} 个分组")
    for label in sorted(counts):
        print(f"  {label:<16} {counts[label]:>4} 段 / {groups[label]:>3} 组")
    if skipped_label:
        print(f"跳过无法映射标签 {skipped_label} 条")
    print("提醒：reviewed 全部为 false，标签来自上游标注，未经本项目逐段复核。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
