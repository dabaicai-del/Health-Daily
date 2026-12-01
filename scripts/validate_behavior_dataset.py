"""校验行为数据清单，阻止标签、许可和分组泄漏问题进入训练。"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

LABELS = {"drinking", "eating", "active", "low_activity", "scratching"}
REQUIRED = {"sample_id", "path", "label", "group_id", "species", "source_url", "license", "reviewed"}


def main() -> int:
    if len(sys.argv) != 2:
        print("用法: python scripts/validate_behavior_dataset.py <manifest.csv>")
        return 2
    manifest = Path(sys.argv[1]).resolve()
    if not manifest.exists():
        print(f"清单不存在: {manifest}")
        return 2

    errors: list[str] = []
    rows: list[dict[str, str]] = []
    with manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            print("缺少列: " + ", ".join(sorted(missing)))
            return 1
        rows = list(reader)

    ids: set[str] = set()
    counts: Counter[str] = Counter()
    groups: dict[str, set[str]] = defaultdict(set)
    for index, row in enumerate(rows, start=2):
        sid = row["sample_id"].strip()
        label = row["label"].strip()
        group = row["group_id"].strip()
        if not sid or sid in ids:
            errors.append(f"第 {index} 行 sample_id 为空或重复: {sid!r}")
        ids.add(sid)
        if label not in LABELS:
            errors.append(f"第 {index} 行标签不合法: {label!r}")
        if not group:
            errors.append(f"第 {index} 行缺少 group_id")
        if row["species"].strip() not in {"cat", "dog"}:
            errors.append(f"第 {index} 行 species 只能是 cat/dog")
        if not row["source_url"].strip() or not row["license"].strip():
            errors.append(f"第 {index} 行缺少来源或许可")
        if row["reviewed"].strip().lower() not in {"true", "false"}:
            errors.append(f"第 {index} 行 reviewed 只能是 true/false")
        counts[label] += 1
        groups[label].add(group)

    all_groups = set().union(*groups.values()) if groups else set()
    report = {
        "samples": len(rows),
        "class_counts": dict(sorted(counts.items())),
        "group_counts": {k: len(v) for k, v in sorted(groups.items())},
        "ready_for_pilot": all(counts[x] >= 40 for x in LABELS) and len(all_groups) >= 10,
        "errors": errors,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
