"""按 group_id 划分 train/val/test，避免同宠物或同视频泄漏。"""
from __future__ import annotations

import csv
import hashlib
import sys
from collections import defaultdict
from pathlib import Path


def bucket(group_id: str, seed: int) -> str:
    value = int(hashlib.sha256(f"{seed}:{group_id}".encode()).hexdigest()[:8], 16) % 100
    return "train" if value < 70 else "val" if value < 85 else "test"


def main() -> int:
    if len(sys.argv) not in {3, 4}:
        print("用法: python scripts/split_behavior_dataset.py manifest.csv output_dir [seed]")
        return 2
    source, output = Path(sys.argv[1]), Path(sys.argv[2])
    seed = int(sys.argv[3]) if len(sys.argv) == 4 else 42
    with source.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        fields = list(reader.fieldnames or [])
    if "group_id" not in fields:
        print("manifest 缺少 group_id")
        return 1
    output.mkdir(parents=True, exist_ok=True)
    splits: dict[str, list[dict[str, str]]] = defaultdict(list)
    seen: dict[str, str] = {}
    for row in rows:
        group = row["group_id"].strip()
        split = bucket(group, seed)
        if group in seen and seen[group] != split:
            raise RuntimeError(f"分组泄漏: {group}")
        seen[group] = split
        splits[split].append(row)
    for name in ("train", "val", "test"):
        with (output / f"{name}.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(splits[name])
        print(f"{name}: {len(splits[name])} samples, {len({r['group_id'] for r in splits[name]})} groups")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
